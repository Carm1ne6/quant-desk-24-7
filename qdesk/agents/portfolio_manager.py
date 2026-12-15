"""Portfolio Manager: turns the strategies cleared for paper into one target weight per market.

1. Strategies whose daily returns correlate above 0.7 count as one bet; only the better one is kept.
2. Inverse-volatility weights, scaled to a 12% annual volatility target, at most 30% per strategy.
3. Each strategy's newest target weights times its share give the book's target per market.

The math is ``qdesk.portfolio``. This agent never sends an order: its targets go to the Risk Officer.
Output: ``.desk/state/portfolio.json``.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .. import backtest
from .. import portfolio as qportfolio
from ..store import Desk
from ..strategies import REGISTRY, universe_for
from .base import Context, decide, fnum, iso, save_state, utcnow
from .ledger import tradeable

NAME = "portfolio"


def strategy_books(names: list[str], prices: dict[str, pd.DataFrame], fee_bps: float, slip_bps: float,
                   until: pd.Timestamp | None = None) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Each strategy's daily net returns (cut at ``until``: no look-ahead) and its target-weight book."""
    rets: dict[str, pd.Series] = {}
    books: dict[str, pd.DataFrame] = {}
    for n in names:
        st = REGISTRY[n]
        px = universe_for(st, prices)
        w = st.weights(px)
        r = backtest.run(w, px, fee_bps=fee_bps, slip_bps=slip_bps).returns
        rets[n] = r.loc[:until] if until is not None else r
        books[n] = w
    return pd.DataFrame(rets).sort_index().fillna(0.0), books


def tick(desk: Desk, ctx: Context, names: list[str] | None = None) -> dict[str, Any]:
    s = ctx.settings
    names = names if names is not None else [n for n in tradeable(desk, s.jane_street_gate) if n in REGISTRY]
    if not names:
        state = {"at": iso(utcnow()), "strategies": {}, "targets": {}, "merged": {}, "gross": 0.0,
                 "note": "no strategy is cleared for paper yet"}
        save_state(desk, NAME, state)
        summary = "no strategy cleared for paper: every target is 0"
        decide(desk, NAME, summary)
        return {"agent": NAME, "summary": summary, **state}
    rets, books = strategy_books(names, ctx.prices(), s.fee_bps, s.slip_bps)
    alloc = qportfolio.allocate(rets, target_vol=s.target_vol, cap=s.strategy_cap, corr_merge=s.corr_merge)
    targets = qportfolio.book(alloc.weights, books)
    state = {
        "at": iso(utcnow()),
        "strategies": {n: fnum(alloc.weights.get(n, 0.0), 4) for n in names},
        "targets": {k: fnum(v, 4) for k, v in targets.items()},
        "gross": fnum(float(targets.abs().sum()) if len(targets) else 0.0, 4),
        "merged": dict(alloc.merged),
        "est_vol": fnum(alloc.est_vol, 4),
        "target_vol": s.target_vol,
    }
    save_state(desk, NAME, state)
    kept = len(names) - len(alloc.merged)
    summary = f"{kept} strateg{'y' if kept == 1 else 'ies'} in the book, gross {state['gross']}, est. vol {state['est_vol']}, {len(alloc.merged)} merged"
    decide(desk, NAME, summary, targets=state["targets"], merged=state["merged"])
    return {"agent": NAME, "summary": summary, **state}
