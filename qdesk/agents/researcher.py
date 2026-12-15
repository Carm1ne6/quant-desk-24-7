"""Strategy Researcher: every night, every strategy in the registry goes through the 7-test gate.

1. Backtest every strategy at its paper settings, plus a sweep: each parameter the Critic may move
   (``Strategy.tune``) at 0.5x, 0.75x, 1.25x and 1.5x. Every backtest is a trial.
2. Gate each strategy **at its paper settings**. The Deflated Sharpe Ratio counts every trial of the night,
   correlation-clustered, so nine settings of one idea count as about one idea, and ten different ideas
   count as ten.

Survivors become candidates for the Validator. Nothing the Researcher finds trades until the Validator, the
Critic and the Jane Street gate have all said yes. Output: ``.desk/state/researcher.json`` and one line per
strategy in ``.desk/verdicts.jsonl``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import pandas as pd

from .. import gate
from ..strategies import REGISTRY, NotApplicable, Strategy, universe_for
from ..store import Desk
from .base import Context, decide, fnum, iso, save_state, utcnow
from .ledger import record_verdict, set_status, winners

NAME = "researcher"
SWEEP = (0.5, 0.75, 1.25, 1.5)


@dataclass
class Backtest:
    """One trial of the night, as the logs show it."""
    strategy: str
    params: dict[str, Any]
    paper: bool                  # True for the paper's own settings
    trial: gate.Trial | None
    index: int                   # 1-based position in the night's run
    total: int

    @property
    def sharpe(self) -> float:
        if self.trial is None:
            return float("nan")
        return float(self.trial.result.metrics().get("sharpe", float("nan")))

    @property
    def trades(self) -> int:
        return 0 if self.trial is None else int(self.trial.result.trades)


def selected(ctx: Context) -> list[str]:
    want = ctx.settings.strategies
    if want == "all" or not want:
        return list(REGISTRY)
    unknown = [n for n in want if n not in REGISTRY]
    if unknown:
        raise ValueError(f"unknown strategies in desk.yaml: {unknown}. Known: {', '.join(REGISTRY)}")
    return list(want)


def lock(prices: dict[str, pd.DataFrame], months: int) -> dict[str, pd.DataFrame]:
    """Hide the last ``months`` months of every series (the locked years in RESEARCH.md)."""
    if months <= 0:
        return prices
    end = max(df.index[-1] for df in prices.values())
    cut = pd.Timestamp(end) - pd.DateOffset(months=months)
    out = {k: v.loc[:cut] for k, v in prices.items()}
    return {k: v for k, v in out.items() if len(v)}


def costs(ctx: Context, cost_mult: float = 1.0) -> dict[str, float]:
    return {"fee_bps": ctx.settings.fee_bps * cost_mult, "slip_bps": ctx.settings.slip_bps * cost_mult}


def run_gate(st: Strategy, prices: dict[str, pd.DataFrame], ctx: Context, n_trials: int = 1,
             cost_mult: float = 1.0) -> gate.GateReport:
    """One strategy through the gate on its own (``qdesk gate``)."""
    return gate.test_strategy(st, prices, n_trials=n_trials, **costs(ctx, cost_mult))


def variants(st: Strategy, sweep: tuple[float, ...] = SWEEP) -> list[dict[str, Any]]:
    """Overrides for the sweep: each tuned parameter alone at each multiple. The paper settings come first."""
    out: list[dict[str, Any]] = [{}]
    for p in st.tune:
        base = st.params.get(p)
        if isinstance(base, bool) or not isinstance(base, (int, float)):
            continue
        for k in sweep:
            v: float | int = base * k
            if isinstance(base, int):
                v = max(1, int(round(v)))
            if v != base:
                out.append({p: v})
    return out


def sweep_and_gate(strats: list[Strategy], prices: dict[str, pd.DataFrame], ctx: Context, cost_mult: float = 1.0,
                   sweep: tuple[float, ...] = SWEEP, on_backtest: Callable[[Backtest], None] | None = None,
                   on_report: Callable[[gate.GateReport], None] | None = None) -> tuple[list[gate.GateReport], int]:
    """Backtest every strategy and its sweep, then gate the paper settings against all the night's trials.

    Returns (one report per strategy, number of trials).
    """
    skipped: dict[str, str] = {}
    plan: list[tuple[Strategy, dict[str, Any]]] = []
    for st in strats:
        reason = st.applicable(universe_for(st, prices))
        if reason:
            skipped[st.name] = reason
            plan.append((st, {}))                    # one log line for a strategy that cannot run here
        else:
            plan += [(st, ov) for ov in variants(st, sweep)]
    kw = costs(ctx, cost_mult)
    paper: dict[str, gate.Trial] = {}
    trials: list[gate.Trial] = []
    for i, (st, ov) in enumerate(plan, 1):
        if st.name in skipped:
            if on_backtest:
                on_backtest(Backtest(st.name, dict(st.params), True, None, i, len(plan)))
            continue
        t: gate.Trial | None
        try:
            t = gate.prepare(st, prices, **kw, **ov)
        except NotApplicable as e:
            t, why = None, str(e)
        except Exception as e:  # a bug in one strategy never stops the night
            t, why = None, f"error: {type(e).__name__}: {e}"
        if t is None and not ov:
            skipped[st.name] = why                   # the paper settings cannot run: the strategy is skipped
        if t is not None:
            t.name = st.name if not ov else f"{st.name}[{','.join(f'{k}={v}' for k, v in ov.items())}]"
            trials.append(t)
            if not ov:
                paper[st.name] = t
        if on_backtest:
            on_backtest(Backtest(st.name, {**st.params, **ov}, not ov, t, i, len(plan)))
    matrix = gate.trial_matrix(trials) if trials else None
    reports: list[gate.GateReport] = []
    for st in strats:
        if st.name in skipped:
            rep = gate.skipped_report(st.name, skipped[st.name])
        else:
            t = paper[st.name]
            res = t.result
            rep = gate.evaluate(st.name, t.returns_is, t.returns_oos, t.returns_2x_cost, t.wf_sharpes, res.trades,
                                n_trials=len(trials), trial_matrix=matrix, ppy=res.periods_per_year,
                                stats={"turnover": float(res.turnover), "trials_tonight": len(trials)})
        reports.append(rep)
        if on_report:
            on_report(rep)
    return reports, len(trials)


def funnel(reports: list[gate.GateReport]) -> list[tuple[str, int]]:
    """How many strategies are still alive after each test, in the gate's order (skipped ones excluded)."""
    tested = [r for r in reports if not r.skipped and r.tests]
    if not tested:
        return [("tested", 0)]
    names = [t.name for t in tested[0].tests]
    alive = [True] * len(tested)
    out = [("tested", len(tested))]
    for i, nm in enumerate(names):
        for j, rep in enumerate(tested):
            alive[j] = alive[j] and bool(rep.tests[i].passed)
        out.append((nm, sum(alive)))
    return out


def tick(desk: Desk, ctx: Context, prices: dict[str, pd.DataFrame] | None = None,
         on_backtest: Callable[[Backtest], None] | None = None,
         on_report: Callable[[gate.GateReport], None] | None = None) -> dict[str, Any]:
    prices = prices if prices is not None else ctx.prices(refresh=True)
    strats = [REGISTRY[n] for n in selected(ctx)]
    book = winners(desk)
    reports, n_trials = sweep_and_gate(strats, prices, ctx, on_backtest=on_backtest, on_report=on_report)
    survivors: list[str] = []
    new_candidates: list[str] = []
    skipped: dict[str, str] = {}
    for rep in reports:
        if rep.skipped:
            skipped[rep.name] = rep.skipped
            continue
        record_verdict(desk, NAME, rep.name, rep)
        status = (book.get(rep.name) or {}).get("status")
        if rep.passed:
            survivors.append(rep.name)
            if status not in ("approved", "cleared"):
                set_status(desk, rep.name, "candidate", rep.verdict)
                if status != "candidate":
                    new_candidates.append(rep.name)
        elif status in ("candidate", "approved", "cleared"):
            set_status(desk, rep.name, "demoted", rep.verdict)
    tested = [r for r in reports if not r.skipped]
    n_eff = max((r.n_trials_eff for r in tested), default=0)
    state = {
        "at": iso(utcnow()),
        "data_until": iso(max(pd.Timestamp(df.index[-1]) for df in prices.values())),
        "tested": len(tested),
        "backtests": n_trials,
        "effective_trials": n_eff,
        "passed": len(survivors),
        "survivors": survivors,
        "new_candidates": new_candidates,
        "funnel": funnel(reports),
        "verdicts": [r.verdict for r in tested],
        "skipped": skipped,
        "costs_bps": costs(ctx),
        "dsr": {r.name: fnum(r.dsr, 3) for r in tested},
    }
    save_state(desk, NAME, state)
    summary = (f"{len(tested)} strategies tested ({n_trials} backtests, {n_eff} independent ideas), "
               f"{len(survivors)} passed the gate")
    decide(desk, NAME, summary, survivors=survivors, skipped=list(skipped))
    return {"agent": NAME, "summary": summary, **state, "reports": reports}
