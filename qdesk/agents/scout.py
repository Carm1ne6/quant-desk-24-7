"""Market Scout: reads every market each hour. Trend, volatility regime, data age, TradingView packets.

It describes the market and never recommends a trade. Output: ``.desk/state/scout.json``.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from .. import tradingview
from ..store import Desk
from .base import Context, decide, fnum, iso, load_state, save_state, utcnow

NAME = "scout"


def read_market(df: pd.DataFrame) -> dict[str, Any]:
    """Trend and volatility regime of one daily series (data up to its last close only)."""
    c = df["close"].dropna()
    r = c.pct_change().dropna()
    out: dict[str, Any] = {"last": fnum(c.iloc[-1], 4), "last_bar": iso(c.index[-1])}
    if len(c) < 61:
        out.update(trend="unknown", vol="unknown", regime="unknown/unknown")
        return out
    sma200 = c.tail(200).mean()
    r60 = c.iloc[-1] / c.iloc[-61] - 1
    if c.iloc[-1] > sma200 and r60 > 0:
        trend = "uptrend"
    elif c.iloc[-1] < sma200 and r60 < 0:
        trend = "downtrend"
    else:
        trend = "range"
    roll = r.rolling(20).std().dropna() * math.sqrt(252)
    vol_now = float(roll.iloc[-1]) if len(roll) else float("nan")
    hist = roll.tail(252)
    pct = float((hist <= vol_now).mean()) if len(hist) else float("nan")
    vol = "calm" if pct < 1 / 3 else ("high" if pct > 2 / 3 else "normal")
    out.update(trend=trend, vol=vol, regime=f"{trend}/{vol}", ret_60d=fnum(r60, 4), vol_20d=fnum(vol_now, 4),
               vol_pctile=fnum(pct, 2), above_sma200=bool(c.iloc[-1] > sma200))
    return out


def tick(desk: Desk, ctx: Context) -> dict[str, Any]:
    prices = ctx.prices(refresh=True)
    now = pd.Timestamp(ctx.clock())
    prev = (load_state(desk, NAME) or {}).get("markets", {})
    stale_h = float(ctx.settings.risk.get("stale_hours", 72))
    markets: dict[str, Any] = {}
    changes: list[str] = []
    stale: list[str] = []
    for sym, df in prices.items():
        m = read_market(df)
        last = pd.Timestamp(df.index[-1])
        last = last.tz_localize("UTC") if last.tzinfo is None else last.tz_convert("UTC")
        # a daily bar is stamped at its open; its close is a day later
        age_h = (now - (last + pd.Timedelta(days=1))).total_seconds() / 3600
        m["age_hours"] = fnum(max(age_h, 0.0), 1)
        if age_h > stale_h:
            stale.append(sym)
        old = (prev.get(sym) or {}).get("regime")
        if old and old != m["regime"]:
            changes.append(f"{sym}: {old} -> {m['regime']}")
        markets[sym] = m
    packets = tradingview.status(ctx.settings.tradingview_dir)
    state = {
        "at": iso(utcnow()),
        "clock": iso(now),
        "source": ctx.settings.source,
        "markets": markets,
        "changes": changes,
        "stale": stale,
        "tradingview": {"packets": packets["packets"], "charts": packets["charts"]},
    }
    save_state(desk, NAME, state)
    summary = f"{len(markets)} markets read, {len(changes)} regime changes, {len(stale)} stale"
    decide(desk, NAME, summary, changes=changes, stale=stale)
    return {"agent": NAME, "summary": summary, **state}
