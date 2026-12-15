"""The Critic: independent reruns that try to kill every strategy the gate let through.

It does not trust the gate's numbers. It recomputes the weights and the backtest itself and asks five
questions. Each rerun must keep at least half of the strategy's own Sharpe (KEEP = 0.5):

    future data   weights computed on prices cut at 70% must equal the full-history weights on those dates
                  (if changing the future changes the past, the strategy reads the future)
    lag +1        one more day between signal and fill (a look-ahead or timing bug collapses here)
    costs x2      fees and slippage doubled
    best market   the market that made the most money removed from the universe
    params +-50%  each tuned parameter moved by -50% and +50%, one at a time: the nearest settings (4 for
                  two parameters) must all keep half the Sharpe, so the result sits on a plateau, not a peak

Verdict: AGREE when the Critic reaches the gate's conclusion (a survivor that passes all five reruns, or a
strategy the gate already killed). DISAGREE when it kills a survivor; `flaw` says why, `test` says which.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

import numpy as np
import pandas as pd

from . import backtest
from .gate import GateReport
from .strategies import NotApplicable, Strategy, universe_for

KEEP = 0.5            # every rerun must keep at least this share of the base Sharpe
CUT = 0.70            # the future-data check cuts the history here
STEP = 0.5            # parameters move by -50% and +50%


@dataclass
class CriticCheck:
    name: str
    value: float          # Sharpe of the rerun (max abs weight difference for "future data")
    threshold: float
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["value"] = None if not np.isfinite(self.value) else round(float(self.value), 6)
        return d


@dataclass
class CriticReport:
    strategy: str
    verdict: str                      # "AGREE" | "DISAGREE"
    flaw: str
    test: str
    checks: list[CriticCheck] = field(default_factory=list)
    base_sharpe: float = float("nan")

    @property
    def kills(self) -> bool:
        """True when the Critic overrules a gate survivor."""
        return self.verdict == "DISAGREE"

    def line(self) -> str:
        return f"CRITIC | {self.verdict} | {self.flaw} | {self.test}"

    def to_dict(self) -> dict[str, Any]:
        return {"strategy": self.strategy, "verdict": self.verdict, "flaw": self.flaw, "test": self.test,
                "base_sharpe": None if not np.isfinite(self.base_sharpe) else round(float(self.base_sharpe), 6),
                "checks": [c.to_dict() for c in self.checks], "line": self.line()}


def _sharpe(w: pd.DataFrame, prices: Mapping[str, pd.DataFrame], fee_bps: float, slip_bps: float, lag: int) -> float:
    s = backtest.sharpe(backtest.run(w, prices, fee_bps, slip_bps, lag).returns)
    return float(s) if np.isfinite(s) else 0.0


def _neighbours(strategy: Strategy) -> list[tuple[str, Any]]:
    """(param, value) for every tuned parameter at -50% and +50% (integers rounded, at least 1)."""
    out = []
    for p in strategy.tune:
        base = strategy.params.get(p)
        if isinstance(base, bool) or not isinstance(base, (int, float)) or base == 0:
            continue
        for k in (1.0 - STEP, 1.0 + STEP):
            v: Any = base * k
            if isinstance(base, int):
                v = max(int(round(v)), 1)
                if v == base:
                    continue
            out.append((p, v))
    return out


def _keeps(sharpe: float, base: float) -> bool:
    return base > 0 and sharpe >= KEEP * base


def review(strategy: Strategy, prices: Mapping[str, pd.DataFrame], report: GateReport | None = None,
           fee_bps: float = 5.0, slip_bps: float = 5.0, lag: int = 1, full: bool = False,
           use_universe: bool = True) -> CriticReport:
    """Rerun the strategy five ways and try to kill it. See the module docstring.

    With a gate report that already failed, the Critic agrees and skips the reruns (unless full=True).
    """
    if report is not None and not report.passed and not full:
        why = report.skipped or report.killer or "failed the gate"
        test = "applicability" if report.skipped else (report.failed[0].label if report.failed else "gate")
        return CriticReport(strategy.name, "AGREE", why, test)

    px = universe_for(strategy, prices) if use_universe else dict(prices)
    try:
        w = strategy.weights(px)
    except NotApplicable as e:
        return CriticReport(strategy.name, "AGREE", str(e), "applicability")
    base_res = backtest.run(w, px, fee_bps, slip_bps, lag)
    base = backtest.sharpe(base_res.returns)
    base = float(base) if np.isfinite(base) else 0.0
    checks: list[CriticCheck] = []

    # 1. future data: change the future, the past must not move
    idx = w.index
    cut = idx[int(len(idx) * CUT)]
    w_cut = strategy.weights({s: df.loc[:cut] for s, df in px.items()})
    a = w.loc[:cut].to_numpy()
    b = w_cut.reindex(index=w.loc[:cut].index, columns=w.columns).fillna(0.0).to_numpy()
    diff = float(np.max(np.abs(a - b))) if a.size else 0.0
    ok = diff <= 1e-9 + 1e-7 * float(np.max(np.abs(a))) if a.size else True
    checks.append(CriticCheck("future data", diff, 0.0, ok,
                              "past weights unchanged when the future is removed" if ok else
                              f"look-ahead: weights up to {cut.date()} move by {diff:.3g} when later prices are cut"))

    # 2. one more day of lag
    s_lag = _sharpe(w, px, fee_bps, slip_bps, lag + 1)
    ok = _keeps(s_lag, base)
    checks.append(CriticCheck("lag +1", s_lag, KEEP * base, ok,
                              f"Sharpe {base:.2f} -> {s_lag:.2f} with one more day of lag" +
                              ("" if ok else " (look-ahead or timing-fragile)")))

    # 3. costs x2
    s_cost = _sharpe(w, px, fee_bps * 2, slip_bps * 2, lag)
    ok = _keeps(s_cost, base)
    checks.append(CriticCheck("costs x2", s_cost, KEEP * base, ok,
                              f"Sharpe {base:.2f} -> {s_cost:.2f} at 2x fees and slippage"))

    # 4. best market removed
    pnl = base_res.pnl_by_symbol
    if len(px) >= 3 and len(pnl) and pnl.max() > 0:
        best = str(pnl.idxmax())
        rest = {s: df for s, df in px.items() if s != best}
        try:
            s_best = _sharpe(strategy.weights(rest), rest, fee_bps, slip_bps, lag)
        except NotApplicable:
            s_best = 0.0
        ok = _keeps(s_best, base)
        checks.append(CriticCheck("best market", s_best, KEEP * base, ok,
                                  f"Sharpe {base:.2f} -> {s_best:.2f} without {best}, its best market"))
    else:
        checks.append(CriticCheck("best market", base, KEEP * base, True, "fewer than 3 markets: not applicable"))

    # 5. parameter plateau
    worst: tuple[float, str] | None = None
    for p, v in _neighbours(strategy):
        try:
            s_p = _sharpe(strategy.weights(px, **{p: v}), px, fee_bps, slip_bps, lag)
        except NotApplicable:
            s_p = 0.0
        if worst is None or s_p < worst[0]:
            worst = (s_p, f"{p}={v:g}" if isinstance(v, (int, float)) else f"{p}={v}")
    if worst is None:
        checks.append(CriticCheck("params +-50%", base, KEEP * base, True, "no tunable parameters"))
    else:
        ok = _keeps(worst[0], base)
        n = len(_neighbours(strategy))
        checks.append(CriticCheck("params +-50%", worst[0], KEEP * base, ok,
                                  f"worst of {n} nearest settings: {worst[1]} gives Sharpe "
                                  f"{worst[0]:.2f} vs {base:.2f}" +
                                  ("" if ok else " (a peak, not a plateau)")))

    failed = [c for c in checks if not c.passed]
    if report is not None and not report.passed:                     # full=True on a strategy the gate killed
        test = report.failed[0].label if report.failed else "gate"
        return CriticReport(strategy.name, "AGREE", report.killer or "failed the gate", test, checks, base)
    if not failed:
        return CriticReport(strategy.name, "AGREE", "none found", f"{len(checks)} reruns passed", checks, base)
    first = failed[0]
    return CriticReport(strategy.name, "DISAGREE", first.detail, first.name, checks, base)
