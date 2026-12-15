"""Risk Officer: every target passes through hard limits in code before anything trades. Its veto is final.

    drawdown throttle   every target x m, m = max(0, 1 - D / 15%), D = drawdown from the equity peak;
                        at 15% the book is flat and the kill switch engages
    daily loss halt     down 2% today: reduce-only until tomorrow
    gross cap           total exposure at most 1x equity
    stale data          a market whose last price is older than 72 hours: reduce-only in that market
    kill switch         while .desk/KILL exists every target is 0

The limits and the math are ``qdesk.risk``; ``desk.yaml`` can only make the limits stricter. Output:
``.desk/state/risk.json`` with the approved targets the Execution Trader may trade.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .. import risk as qrisk
from ..store import Desk
from .base import Context, decide, fnum, iso, load_state, save_state, utcnow

NAME = "risk"


def equity_curve(desk: Desk) -> pd.Series:
    """The paper account's equity marks, as the Execution Trader recorded them."""
    ex = load_state(desk, "execution") or {}
    pts = ex.get("curve") or []
    if not pts:
        return pd.Series(dtype=float)
    return pd.Series([p[1] for p in pts], index=pd.to_datetime([p[0] for p in pts], utc=True), dtype=float)


def approve(officer: qrisk.RiskOfficer, targets: dict[str, float], current: dict[str, float], ok: bool,
            multiplier: float, stale: list[str]) -> dict[str, float]:
    """The engine's approval (throttle, gross cap, reduce-only, kill), then reduce-only in stale markets."""
    out = officer.approve(targets, current, ok, multiplier)
    for sym in stale:
        if sym in out:
            out[sym] = qrisk.reduce_only(out[sym], float(current.get(sym, 0.0)))
    return out


def tick(desk: Desk, ctx: Context) -> dict[str, Any]:
    limits = qrisk.Limits(**ctx.settings.risk)
    officer = qrisk.RiskOfficer(limits, root=desk.root)
    pf = load_state(desk, "portfolio") or {}
    ex = load_state(desk, "execution") or {}
    sc = load_state(desk, "scout") or {}
    targets = {k: float(v) for k, v in (pf.get("targets") or {}).items()}
    current = {k: float(v) for k, v in (ex.get("weights") or {}).items()}
    prices = ctx.prices()
    newest_bar = max(pd.Timestamp(df.index[-1]) for df in prices.values())
    last_close = newest_bar + pd.Timedelta(days=1)            # a daily bar is stamped at its open
    ok, mult, reasons = officer.check(equity_curve(desk), current, last_close, now=pd.Timestamp(ctx.clock()))
    stale = [m for m in (sc.get("stale") or []) if m in set(targets) | set(current)]
    approved = approve(officer, targets, current, ok, mult, stale)
    killed = officer.killed()
    state = {
        "at": iso(utcnow()),
        "ok": bool(ok),
        "multiplier": fnum(mult, 4),
        "reasons": list(reasons) + [f"stale data in {m}: reduce-only" for m in stale],
        "killed": killed is not None,
        "kill_reason": killed,
        "limits": {"max_dd": limits.max_dd, "daily_loss": limits.daily_loss, "max_gross": limits.max_gross,
                   "stale_hours": limits.stale_hours},
        "approved": {k: fnum(v, 4) for k, v in approved.items()},
        "gross": fnum(sum(abs(v) for v in approved.values()), 4),
    }
    save_state(desk, NAME, state)
    if killed:
        summary = f"KILL SWITCH ON ({killed}): every target is 0"
    else:
        summary = f"multiplier {state['multiplier']}, gross {state['gross']}" + (f"; {'; '.join(state['reasons'])}" if state["reasons"] else "")
    decide(desk, NAME, summary, reasons=state["reasons"], multiplier=state["multiplier"])
    return {"agent": NAME, "summary": summary, **state}
