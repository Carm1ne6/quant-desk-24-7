"""Execution Trader: trades only what the Risk Officer approved, on the paper broker. Nothing else.

- The built-in paper broker (``qdesk.broker.PaperBroker``) fills at the newest price the desk has, plus
  slippage and a fee, and keeps the account in ``.desk/account.json``. Or an Alpaca **paper** account.
- A change smaller than 2% of equity is skipped, so the book does not churn; closing a position always trades.
- Every fill goes to ``.desk/fills.jsonl``. The equity curve the Risk Officer reads is kept here.

There is no live-trading code in this repository. Output: ``.desk/state/execution.json``.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .. import risk as qrisk
from ..broker import AlpacaPaper, PaperBroker
from ..store import Desk
from .base import Context, decide, fnum, iso, load_state, save_state

NAME = "execution"
MIN_CHANGE = 0.02        # skip weight changes smaller than this (fraction of equity)
CURVE_MAX = 20_000       # equity marks kept (15-minute marks: about seven months)


def skip_small(targets: dict[str, float], current: dict[str, float], min_change: float = MIN_CHANGE) -> dict[str, float]:
    """Keep the current weight where the change is too small to be worth a trade (closing always trades)."""
    out = dict(targets)
    for sym in set(targets) | set(current):
        t, c = float(targets.get(sym, 0.0)), float(current.get(sym, 0.0))
        if t != 0.0 and abs(t - c) < min_change:
            out[sym] = c
    return out


def tick(desk: Desk, ctx: Context) -> dict[str, Any]:
    s = ctx.settings
    rk = load_state(desk, "risk") or {}
    prev = load_state(desk, "execution") or {}
    approved = {k: float(v) for k, v in (rk.get("approved") or {}).items()}
    if qrisk.RiskOfficer(root=desk.root).killed():
        approved = {k: 0.0 for k in approved}             # belt and braces: the kill switch wins here too
    prices = ctx.prices()
    last = {sym: float(df["close"].dropna().iloc[-1]) for sym, df in prices.items() if len(df["close"].dropna())}
    now = ctx.clock()
    errors: list[str] = []
    if s.broker == "alpaca-paper":
        try:
            ab = AlpacaPaper(root=desk.root)
            held = ab.positions()
            eq0 = ab.equity()
            current = {k: q * last.get(k, 0.0) / eq0 for k, q in held.items()} if eq0 > 0 else {}
            fills = ab.rebalance(skip_small(approved, current), last, at=now)
            equity, cash = ab.equity(), None
            positions = ab.positions()
            weights = {k: q * last.get(k, 0.0) / equity for k, q in positions.items()} if equity > 0 else {}
        except Exception as e:  # the paper account is unreachable: report it, trade nothing
            fills, equity, cash, positions, weights = [], prev.get("equity"), prev.get("cash"), prev.get("positions", {}), prev.get("weights", {})
            errors.append(f"alpaca paper: {type(e).__name__}: {e}")
    else:
        b = PaperBroker.load(root=desk.root, cash=s.capital, fee_bps=s.fee_bps, slip_bps=s.slip_bps)
        current = b.weights(last)
        fills = b.rebalance(skip_small(approved, current), last, at=now)
        equity, cash, positions, weights = b.equity(last), b.cash, dict(b.positions), b.weights(last)
    curve = list(prev.get("curve") or [])
    if equity is not None:
        curve.append([iso(now), float(equity)])
    curve = curve[-CURVE_MAX:]
    eq = pd.Series([p[1] for p in curve], index=pd.to_datetime([p[0] for p in curve], utc=True), dtype=float)
    start = float(prev.get("start_equity") or (curve[0][1] if curve else s.capital))
    state = {
        "at": iso(now),
        "broker": s.broker,
        "equity": fnum(equity, 2),
        "cash": fnum(cash, 2),
        "start_equity": start,
        "total_return": fnum(float(equity) / start - 1.0, 6) if equity and start else None,
        "day_return": fnum(qrisk.RiskOfficer.day_return(eq), 6) if len(eq) else None,
        "drawdown": fnum(qrisk.RiskOfficer.drawdown(eq), 6) if len(eq) else None,
        "positions": {k: fnum(v, 6) for k, v in positions.items()},
        "weights": {k: fnum(v, 4) for k, v in weights.items() if abs(v) > 1e-9},
        "fills_this_run": len(fills),
        "errors": errors,
        "curve": curve,
    }
    save_state(desk, NAME, state)
    summary = f"{len(fills)} paper fills, equity {state['equity']}" + (f"; ERROR {errors[0]}" if errors else "")
    decide(desk, NAME, summary, fills=[f.to_dict() for f in fills][:50], errors=errors)
    return {"agent": NAME, "summary": summary, **{k: v for k, v in state.items() if k != "curve"}}
