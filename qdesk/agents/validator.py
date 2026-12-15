"""Validator: every 6 hours, re-test each candidate and approved strategy at 1.5x costs, then the Critic.

The night's whole set (every strategy and its sweep) is re-run at 1.5x fees and slippage on fresh data, so
the Deflated Sharpe counts the same trials as the Researcher's. A strategy is approved only if it passes
all 7 tests at 1.5x costs **and** the Critic agrees. An approved or cleared strategy that fails later is
demoted and leaves the paper book. Output: ``.desk/state/validator.json``.
"""

from __future__ import annotations

from typing import Any, Callable

import pandas as pd

from .. import critic as qcritic
from ..store import Desk
from ..strategies import REGISTRY
from .base import Context, decide, iso, save_state, utcnow
from .ledger import awaiting_quiz, record_verdict, set_status, winners
from .researcher import selected, sweep_and_gate

NAME = "validator"
CHECK = ("candidate", "approved", "cleared")


def tick(desk: Desk, ctx: Context, prices: dict[str, pd.DataFrame] | None = None,
         on_result: Callable[[str, Any, Any], None] | None = None,
         on_backtest: Callable[[Any], None] | None = None) -> dict[str, Any]:
    book = winners(desk)
    names = [n for n, r in book.items() if r.get("status") in CHECK and n in REGISTRY]
    mult = max(1.0, float(ctx.settings.validator_cost_mult))
    approved: list[str] = []
    demoted: list[str] = []
    rejected: list[str] = []
    lines: list[dict[str, str]] = []
    if names:
        prices = prices if prices is not None else ctx.prices(refresh=True)
        pool = list(dict.fromkeys([*selected(ctx), *names]))
        reports, _ = sweep_and_gate([REGISTRY[n] for n in pool], prices, ctx, cost_mult=mult, on_backtest=on_backtest)
        by_name = {r.name: r for r in reports}
        for name in names:
            st, rep = REGISTRY[name], by_name[name]
            status = book[name].get("status")
            crit = None
            if rep.passed:
                try:
                    crit = qcritic.review(st, prices, rep, fee_bps=ctx.settings.fee_bps, slip_bps=ctx.settings.slip_bps)
                except Exception as e:  # a Critic that cannot run is a failed check
                    crit = None
                    why = f"critic error: {type(e).__name__}: {e}"
                else:
                    why = crit.line()
            else:
                why = rep.verdict
            record_verdict(desk, NAME, name, rep, critic=crit, cost_mult=mult)
            lines.append({"strategy": name, "verdict": rep.verdict, "critic": crit.line() if crit else "CRITIC | not run | gate failed first | -"})
            ok = bool(rep.passed) and crit is not None and crit.verdict == "AGREE"
            if ok:
                approved.append(name)
                set_status(desk, name, "approved" if status == "candidate" else status, rep.verdict, critic=why)
            elif status == "candidate":
                rejected.append(name)
                set_status(desk, name, "rejected", why)
            else:
                demoted.append(name)
                set_status(desk, name, "demoted", why)
            if on_result:
                on_result(name, rep, crit)
    waiting = awaiting_quiz(desk)
    state = {
        "at": iso(utcnow()),
        "cost_mult": mult,
        "checked": names,
        "approved": approved,
        "demoted": demoted,
        "rejected": rejected,
        "awaiting_quiz": waiting,
        "lines": lines,
    }
    save_state(desk, NAME, state)
    summary = (f"{len(names)} checked at {mult:g}x costs: {len(approved)} approved, {len(demoted)} demoted, "
               f"{len(rejected)} rejected, {len(waiting)} waiting for the Jane Street gate")
    decide(desk, NAME, summary, approved=approved, demoted=demoted, rejected=rejected)
    return {"agent": NAME, "summary": summary, **state}
