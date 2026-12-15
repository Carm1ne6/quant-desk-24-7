"""The robustness gate: a strategy is called a survivor only if it passes all 7 tests.

    1  at least 20 trades                                         a handful of lucky trades
    2  Sharpe >= 0.5 in-sample (first 70%)                        no edge
    3  Sharpe >= 0.5 out-of-sample (last 30%, never used to pick)  overfitting
    4  max drawdown <= 35%                                        a book no one could hold
    5  positive Sharpe in >= 60% of walk-forward periods          one lucky stretch carrying the result
    6  still profitable at 2x fees and slippage                   edges that exist only before costs
    7  Deflated Sharpe Ratio >= 0.90                              selection luck from testing many ideas

The test list and thresholds follow roan-maverick/ai-trading-strategy-agents (MIT). The Deflated Sharpe
Ratio is Bailey and Lopez de Prado (2014). Trials are correlation-clustered before they are counted, so
30 re-tunes of one idea count as one idea. The paper estimates the variance of the trials' Sharpe ratios
across the trials (sr_var="trials" here). The default is 1/(T-1), the variance of a Sharpe estimate when
there is no skill: the gate then asks how good the best of N zero-skill ideas could look by luck alone.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import NormalDist
from typing import Any, Callable, Iterable, Mapping, NamedTuple, Sequence

import numpy as np
import pandas as pd

from . import backtest
from .strategies import NotApplicable, Strategy, universe_for

MIN_TRADES = 20
MIN_SHARPE_IS = 0.5
MIN_SHARPE_OOS = 0.5
MAX_DRAWDOWN = 0.35
MIN_WF_POSITIVE = 0.60
COST_STRESS = 2.0          # fees and slippage multiplied by this
MIN_CAGR_STRESSED = 0.0    # "still profitable": CAGR above zero at 2x costs
MIN_DSR = 0.90
OOS_FRACTION = 0.30
WF_PERIODS = 5
CLUSTER_CORR = 0.70

EULER_GAMMA = 0.5772156649015329
_N = NormalDist()

TEST_LABELS = {
    "trades": "trades",
    "sharpe_is": "IS Sharpe",
    "sharpe_oos": "OOS Sharpe",
    "max_dd": "max DD",
    "walk_forward": "walk-forward",
    "cost_2x": "2x costs",
    "dsr": "DSR",
}


class GateTest(NamedTuple):
    name: str
    value: float
    threshold: float
    passed: bool

    @property
    def label(self) -> str:
        return TEST_LABELS.get(self.name, self.name)

    def describe(self) -> str:
        """e.g. 'OOS Sharpe 0.21 < 0.50'."""
        v, t = self.value, self.threshold
        if self.name == "trades":
            return f"trades {v:.0f} {'>=' if self.passed else '<'} {t:.0f}"
        if self.name == "max_dd":
            return f"max DD {v:.1%} {'<=' if self.passed else '>'} {t:.0%}"
        if self.name == "walk_forward":
            return f"walk-forward {v:.0%} positive {'>=' if self.passed else '<'} {t:.0%}"
        if self.name == "cost_2x":
            return f"CAGR at 2x costs {v:+.1%} {'>' if self.passed else '<='} {t:.0%}"
        op = ">=" if self.passed else "<"
        return f"{self.label} {_fmt(v)} {op} {t:.2f}"


def _fmt(x: float) -> str:
    return "nan" if x is None or not np.isfinite(x) else f"{x:.2f}"


@dataclass
class GateReport:
    name: str
    tests: list[GateTest]
    passed: bool
    dsr: float
    verdict: str
    sharpe_is: float = float("nan")
    sharpe_oos: float = float("nan")
    max_dd: float = float("nan")
    n_trials: int = 1
    n_trials_eff: int = 1
    killer: str | None = None
    skipped: str | None = None
    stats: dict[str, Any] = field(default_factory=dict)
    returns: pd.Series | None = field(default=None, repr=False)

    @property
    def status(self) -> str:
        return "SKIPPED" if self.skipped else "SURVIVES" if self.passed else "DIES"

    @property
    def failed(self) -> list[GateTest]:
        return [t for t in self.tests if not t.passed]

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready (no return series)."""
        return {
            "name": self.name, "status": self.status, "passed": self.passed, "verdict": self.verdict,
            "dsr": _num(self.dsr), "sharpe_is": _num(self.sharpe_is), "sharpe_oos": _num(self.sharpe_oos),
            "max_dd": _num(self.max_dd), "n_trials": self.n_trials, "n_trials_eff": self.n_trials_eff,
            "killer": self.killer, "skipped": self.skipped,
            "tests": [{"name": t.name, "value": _num(t.value), "threshold": t.threshold, "passed": bool(t.passed)}
                      for t in self.tests],
            "stats": {k: _num(v) if isinstance(v, (float, np.floating)) else v for k, v in self.stats.items()},
        }


def _num(x: Any) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, 6) if math.isfinite(x) else None


# ----------------------------------------------------------------------------------------- statistics
def moments(returns: Sequence[float] | pd.Series) -> tuple[float, float, float, int]:
    """Per-period Sharpe (not annualised), skewness, kurtosis (normal = 3) and number of observations."""
    r = np.asarray(pd.Series(returns, dtype=float).dropna())
    T = len(r)
    if T < 4 or r.std() <= 1e-15:
        return 0.0, 0.0, 3.0, T
    sr = r.mean() / r.std(ddof=1)
    z = (r - r.mean()) / r.std()
    return float(sr), float(np.mean(z ** 3)), float(np.mean(z ** 4)), T


def expected_max_sharpe(n_trials: float, sr_var: float) -> float:
    """Expected maximum per-period Sharpe of n_trials unskilled trials whose Sharpe variance is sr_var.

    E[max SR] = sqrt(V) x ((1 - gamma) Z^-1(1 - 1/N) + gamma Z^-1(1 - 1/(N e))), gamma = Euler-Mascheroni.
    """
    n = float(n_trials)
    if n <= 1 or sr_var <= 0:
        return 0.0
    a = _N.inv_cdf(1.0 - 1.0 / n)
    b = _N.inv_cdf(1.0 - 1.0 / (n * math.e))
    return math.sqrt(sr_var) * ((1.0 - EULER_GAMMA) * a + EULER_GAMMA * b)


def deflated_sharpe(sr: float, n_trials: float, T: int, skew: float, kurt: float, sr_var: float) -> float:
    """Deflated Sharpe Ratio (Bailey and Lopez de Prado, 2014).

    sr       per-period (not annualised) Sharpe of the selected strategy
    n_trials number of independent trials
    T        number of return observations
    skew     skewness of the returns; kurt: kurtosis (normal = 3)
    sr_var   variance of the per-period Sharpe ratios across the trials

    DSR = Z[ (SR - SR0) sqrt(T - 1) / sqrt(1 - skew SR + (kurt - 1) / 4 SR^2) ], SR0 = expected_max_sharpe.
    """
    if T < 2:
        return 0.0
    sr0 = expected_max_sharpe(n_trials, sr_var)
    denom = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if denom <= 1e-12:
        return 0.0
    return float(_N.cdf((sr - sr0) * math.sqrt(T - 1) / math.sqrt(denom)))


def _matrix(returns_matrix: pd.DataFrame | np.ndarray) -> np.ndarray:
    """Trials as columns: a DataFrame (dates x trials) or an array of shape (n_obs, n_trials)."""
    if isinstance(returns_matrix, pd.DataFrame):
        m = returns_matrix.to_numpy(dtype=float)
    else:
        m = np.asarray(returns_matrix, dtype=float)
        if m.ndim == 1:
            m = m[:, None]
    return np.nan_to_num(m)


def cluster_trials(returns_matrix: pd.DataFrame | np.ndarray,
                   corr: float = CLUSTER_CORR) -> tuple[np.ndarray, np.ndarray]:
    """Greedy correlation clustering of trials (columns). Returns (label per trial, per-period Sharpe per cluster).

    Trials are taken in order of |Sharpe|; each unassigned trial starts a cluster that absorbs every
    unassigned trial correlated with it at >= corr. A cluster's Sharpe is its members' average.
    Flat trials (no variance) get label -1 and form no cluster.
    """
    m = _matrix(returns_matrix)
    k = m.shape[1]
    labels = np.full(k, -1, dtype=int)
    sd = m.std(axis=0)
    live = np.flatnonzero(sd > 1e-15)
    if len(live) == 0:
        return labels, np.array([])
    srs = np.array([moments(m[:, j])[0] for j in range(k)])
    z = (m[:, live] - m[:, live].mean(axis=0)) / sd[live]
    c = (z.T @ z) / z.shape[0]
    unassigned = set(range(len(live)))
    cluster_srs: list[float] = []
    for a in np.argsort(-np.abs(srs[live]), kind="stable"):
        if a not in unassigned:
            continue
        members = [b for b in sorted(unassigned) if c[a, b] >= corr]
        unassigned.difference_update(members)
        labels[live[members]] = len(cluster_srs)
        cluster_srs.append(float(np.mean(srs[live][members])))
    return labels, np.array(cluster_srs)


def effective_trials(returns_matrix: pd.DataFrame | np.ndarray, corr: float = CLUSTER_CORR) -> int:
    """Number of independent ideas among the trials (columns), after correlation clustering at `corr`."""
    return max(len(cluster_trials(returns_matrix, corr)[1]), 1)


def walk_forward_sharpes(returns: pd.Series, periods: int = WF_PERIODS, ppy: int | None = None) -> list[float]:
    """Sharpe of each of `periods` consecutive, equal slices of the return series."""
    r = pd.Series(returns, dtype=float).dropna()
    if len(r) < periods * 2:
        return []
    return [backtest.sharpe(chunk, ppy) for chunk in np.array_split(r, periods)]


# ----------------------------------------------------------------------------------------- the gate
def evaluate(name: str, returns_is: pd.Series, returns_oos: pd.Series, returns_2x_cost: pd.Series,
             wf_sharpes: Sequence[float], trades: int, n_trials: int = 1,
             trial_matrix: pd.DataFrame | np.ndarray | None = None, ppy: int | None = None,
             stats: dict[str, Any] | None = None, sr_var: float | str | None = None) -> GateReport:
    """Run the 7 tests on a strategy's return streams.

    returns_is / returns_oos   net daily returns, first 70% and last 30% of the history
    returns_2x_cost            the same backtest rerun with 2x fees and slippage
    wf_sharpes                 Sharpe of each walk-forward period
    n_trials, trial_matrix     how many trials were run. With trial_matrix (dates x trials, this strategy
                               included) the count is the number of correlation clusters instead.
    sr_var                     variance of the trials' per-period Sharpe used by the DSR. None (default):
                               1/(T-1), the sampling variance of a Sharpe estimate when there is no skill,
                               so SR0 is the best Sharpe that n zero-skill trials would show by luck.
                               "trials": measured across the clusters of trial_matrix (never below
                               1/(T-1)); this is stricter when the trial set mixes very good and very bad
                               ideas. A float: used as given.
    """
    full = pd.concat([pd.Series(returns_is, dtype=float), pd.Series(returns_oos, dtype=float)]).dropna()
    if ppy is None:
        ppy = backtest.periods_per_year(full.index) if isinstance(full.index, pd.DatetimeIndex) else 252
    m_is = backtest.metrics(returns_is, ppy)
    m_oos = backtest.metrics(returns_oos, ppy)
    m_full = backtest.metrics(full, ppy)
    m_2x = backtest.metrics(returns_2x_cost, ppy)
    wf = [s for s in wf_sharpes if s is not None and np.isfinite(s)]
    wf_pos = float(np.mean([s > 0 for s in wf])) if wf else 0.0

    sr, skew, kurt, T = moments(full)
    null_var = 1.0 / max(T - 1, 1)                                    # sampling variance of SR under no skill
    cluster_srs = cluster_trials(trial_matrix)[1] if trial_matrix is not None else np.array([])
    n_eff = max(len(cluster_srs), 1) if trial_matrix is not None else max(int(n_trials), 1)
    if sr_var is None:
        v = null_var
    elif sr_var == "trials":
        v = max(float(np.var(cluster_srs, ddof=1)) if len(cluster_srs) > 1 else null_var, null_var)
    else:
        v = float(sr_var)
    dsr = deflated_sharpe(sr, n_eff, T, skew, kurt, v) if T >= 4 else 0.0

    def nz(x: float, bad: float) -> float:
        return float(x) if x is not None and np.isfinite(x) else bad

    tests = [
        GateTest("trades", float(trades), MIN_TRADES, trades >= MIN_TRADES),
        GateTest("sharpe_is", nz(m_is["sharpe"], np.nan), MIN_SHARPE_IS, nz(m_is["sharpe"], -9) >= MIN_SHARPE_IS),
        GateTest("sharpe_oos", nz(m_oos["sharpe"], np.nan), MIN_SHARPE_OOS, nz(m_oos["sharpe"], -9) >= MIN_SHARPE_OOS),
        GateTest("max_dd", nz(m_full["max_dd"], np.nan), MAX_DRAWDOWN, nz(m_full["max_dd"], 9) <= MAX_DRAWDOWN),
        GateTest("walk_forward", wf_pos, MIN_WF_POSITIVE, wf_pos >= MIN_WF_POSITIVE),
        GateTest("cost_2x", nz(m_2x["cagr"], np.nan), MIN_CAGR_STRESSED, nz(m_2x["cagr"], -9) > MIN_CAGR_STRESSED),
        GateTest("dsr", dsr, MIN_DSR, dsr >= MIN_DSR),
    ]
    passed = all(t.passed for t in tests)
    failed = [t for t in tests if not t.passed]
    killer = None
    if failed:
        killer = failed[0].describe() + (f" (+{len(failed) - 1} more)" if len(failed) > 1 else "")
    st = {"sharpe": m_full["sharpe"], "cagr": m_full["cagr"], "vol": m_full["vol"], "hit_rate": m_full["hit_rate"],
          "n_days": m_full["n_days"], "sharpe_2x": m_2x["sharpe"], "cagr_2x": m_2x["cagr"],
          "wf_sharpes": [round(float(s), 3) for s in wf], "wf_positive": wf_pos, "trades": int(trades),
          "sr_per_period": sr, "skew": skew, "kurt": kurt, "sr_var": v, "sr0": expected_max_sharpe(n_eff, v),
          "n_trials_eff": n_eff}
    st.update(stats or {})
    report = GateReport(name=name, tests=tests, passed=passed, dsr=dsr, verdict="",
                        sharpe_is=m_is["sharpe"], sharpe_oos=m_oos["sharpe"], max_dd=m_full["max_dd"],
                        n_trials=max(int(n_trials), 1), n_trials_eff=n_eff, killer=killer, stats=st,
                        returns=full)
    report.verdict = verdict_line(report)
    return report


def verdict_line(r: GateReport) -> str:
    """STRATEGY | SURVIVES or DIES | SHARPE IS / OOS | MAX DD | DSR | WHAT KILLED IT"""
    if r.skipped:
        return f"{r.name} | SKIPPED | - | - | - | {r.skipped}"
    return (f"{r.name} | {r.status} | Sharpe {_fmt(r.sharpe_is)} / {_fmt(r.sharpe_oos)} | "
            f"max DD {r.max_dd:.1%} | DSR {_fmt(r.dsr)} | {r.killer or '-'}")


def skipped_report(name: str, reason: str) -> GateReport:
    r = GateReport(name=name, tests=[], passed=False, dsr=float("nan"), verdict="", skipped=reason)
    r.verdict = verdict_line(r)
    return r


# ----------------------------------------------------------------------------------------- convenience
@dataclass
class Trial:
    """One strategy's backtest, split the way the gate needs it."""
    name: str
    result: backtest.Result
    returns_is: pd.Series
    returns_oos: pd.Series
    returns_2x_cost: pd.Series
    wf_sharpes: list[float]
    params: dict[str, Any] = field(default_factory=dict)
    symbols: list[str] = field(default_factory=list)
    weights: pd.DataFrame | None = field(default=None, repr=False)


def prepare(strategy: Strategy, prices: Mapping[str, pd.DataFrame], fee_bps: float = 5.0, slip_bps: float = 5.0,
            lag: int = 1, oos_fraction: float = OOS_FRACTION, wf_periods: int = WF_PERIODS,
            weights: pd.DataFrame | None = None, use_universe: bool = True, **overrides: Any) -> Trial:
    """Weights -> backtest -> in-sample / out-of-sample split, walk-forward Sharpes and the 2x cost rerun.

    With use_universe the strategy runs on its paper's asset class (qdesk.strategies.universe_for).
    Raises NotApplicable when the strategy cannot run on these prices.
    """
    px = universe_for(strategy, prices) if use_universe else dict(prices)
    w = strategy.weights(px, **overrides) if weights is None else weights
    res = backtest.run(w, px, fee_bps, slip_bps, lag)
    stressed = backtest.run(w, px, fee_bps * COST_STRESS, slip_bps * COST_STRESS, lag)
    r = res.returns
    split = int(len(r) * (1.0 - oos_fraction))
    return Trial(
        name=strategy.name, result=res, returns_is=r.iloc[:split], returns_oos=r.iloc[split:],
        returns_2x_cost=stressed.returns, wf_sharpes=walk_forward_sharpes(r, wf_periods, res.periods_per_year),
        params={**strategy.params, **overrides}, symbols=list(px), weights=w,
    )


def _mean_gross(res: backtest.Result) -> float:
    return float(res.positions.abs().sum(axis=1).mean()) if len(res.positions) else 0.0


def _evaluate_trial(t: Trial, n_trials: int, trial_matrix: Any) -> GateReport:
    res = t.result
    return evaluate(t.name, t.returns_is, t.returns_oos, t.returns_2x_cost, t.wf_sharpes, res.trades,
                    n_trials=n_trials, trial_matrix=trial_matrix, ppy=res.periods_per_year,
                    stats={"turnover": float(res.turnover),
                           "gross_exposure": _mean_gross(res)})


def test_strategy(strategy: Strategy, prices: Mapping[str, pd.DataFrame], n_trials: int = 1,
                  trial_matrix: pd.DataFrame | np.ndarray | None = None, **kwargs: Any) -> GateReport:
    """Backtest one strategy and run the gate. kwargs go to prepare() (fee_bps, slip_bps, lag, overrides...)."""
    try:
        trial = prepare(strategy, prices, **kwargs)
    except NotApplicable as e:
        return skipped_report(strategy.name, str(e))
    return _evaluate_trial(trial, n_trials, trial_matrix)


test_strategy.__test__ = False  # type: ignore[attr-defined]  # not a pytest test


def trial_matrix(trials: Iterable[Trial]) -> pd.DataFrame:
    """Net returns of several trials as one dates x trials frame (0 where a trial had no position)."""
    cols = {t.name: t.result.returns for t in trials}
    if not cols:
        return pd.DataFrame()
    return pd.concat(cols, axis=1, sort=True).sort_index().fillna(0.0)


def gate_all(strategies: Iterable[Strategy], prices: Mapping[str, pd.DataFrame],
             on_backtest: Callable[[Trial], None] | None = None,
             on_report: Callable[[GateReport], None] | None = None, **kwargs: Any) -> list[GateReport]:
    """Backtest every strategy, then gate each one against the whole trial set (multiple-testing control).

    The Deflated Sharpe of each strategy counts every strategy tried here, clustered by correlation.
    Callbacks fire as each backtest and each verdict is ready (for live logs). Order is preserved.
    """
    trials: list[Trial | GateReport] = []
    for s in strategies:
        try:
            t = prepare(s, prices, **kwargs)
        except NotApplicable as e:
            rep = skipped_report(s.name, str(e))
            trials.append(rep)
            continue
        trials.append(t)
        if on_backtest:
            on_backtest(t)
    tested = [t for t in trials if isinstance(t, Trial)]
    matrix = trial_matrix(tested) if tested else None
    out: list[GateReport] = []
    for t in trials:
        rep = t if isinstance(t, GateReport) else _evaluate_trial(t, len(tested), matrix)
        out.append(rep)
        if on_report:
            on_report(rep)
    return out
