"""AQR betting against beta (Frazzini, Pedersen 2014).

Each month: estimate every asset's beta to a market proxy (1-year volatility ratio, 5-year correlation of
overlapping 3-day returns, shrunk towards 1), go long low-beta and short high-beta assets by beta rank,
and lever each side to a beta of 1. Needs a market proxy in the price set (default "MKT"; "SPY" also works).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Prices, Strategy, closes, hold, tradable

MARKET_PROXIES = ("MKT", "SPY", "^GSPC", "VTI")


def _market(prices: Prices, market: str | None) -> str | None:
    if market and market in prices:
        return market
    return next((m for m in MARKET_PROXIES if m in prices), None)


def requires(prices: Prices, market: str | None = "MKT", **_: Any) -> str | None:
    m = _market(prices, market)
    if m is None:
        return f"needs a market proxy ({market or 'MKT'}, SPY or ^GSPC) in the price set"
    if len(tradable(prices)) - 1 < 4:
        return "needs at least 4 assets besides the market proxy"
    return None


def weights(prices: Prices, market: str | None = "MKT", vol_days: int = 252, corr_days: int = 1260,
            min_corr_days: int = 750, shrink: float = 0.6, rebalance: str = "M") -> pd.DataFrame:
    m = _market(prices, market)
    close = closes(prices)
    mkt = close.pop(m)
    vol_days = max(int(round(vol_days)), 20)
    corr_days = max(int(round(corr_days)), 60)
    min_corr = min(int(min_corr_days), corr_days)
    lp, lm = np.log(close), np.log(mkt)
    sig = lp.diff().rolling(vol_days, min_periods=min(120, vol_days)).std()
    sig_m = lm.diff().rolling(vol_days, min_periods=min(120, vol_days)).std()
    rho = lp.diff(3).rolling(corr_days, min_periods=min_corr).corr(lm.diff(3))   # overlapping 3-day returns
    beta_ts = rho * sig.div(sig_m, axis=0)
    beta = shrink * beta_ts + (1.0 - shrink) * 1.0                                # shrink towards 1
    z = beta.rank(axis=1)
    dz = z.sub(z.mean(axis=1), axis=0)
    k = 2.0 / dz.abs().sum(axis=1).where(lambda s: s > 0)
    wh = dz.mul(k, axis=0).clip(lower=0)                                          # high-beta side
    wl = (-dz).mul(k, axis=0).clip(lower=0)                                       # low-beta side
    bh = (wh * beta).sum(axis=1).where(lambda s: s > 0)
    bl = (wl * beta).sum(axis=1).where(lambda s: s > 0)
    w = wl.div(bl, axis=0) - wh.div(bh, axis=0)                                   # each side levered to beta 1
    w = w.where(beta.notna().sum(axis=1) >= 4, np.nan, axis=0)
    w[m] = 0.0
    return hold(w, rebalance)


STRATEGY = Strategy(
    name="aqr-betting-against-beta",
    firm="AQR Capital Management",
    paper="Frazzini, Pedersen (2014), Betting Against Beta, Journal of Financial Economics 111(1)",
    quote=("A betting-against-beta (BAB) factor, which is long leveraged low-beta assets and short "
           "high-beta assets"),
    params={"market": "MKT", "vol_days": 252, "corr_days": 1260, "min_corr_days": 750, "shrink": 0.6,
            "rebalance": "M"},
    fn=weights,
    rule=("Monthly: beta = 5-year correlation (3-day returns) x 1-year volatility ratio, shrunk 0.6 x beta + "
          "0.4; long low-beta, short high-beta by rank, each side levered to beta 1."),
    url="https://w4.stern.nyu.edu/facdir/lpederse/papers/BettingAgainstBeta.pdf",
    tune=("vol_days", "shrink"),
    universe="stock",
    requires=requires,
)
