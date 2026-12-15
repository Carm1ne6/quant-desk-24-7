"""Variance risk premium as a return predictor (Bollerslev, Tauchen, Zhou 2009).

VRP = implied variance - realised variance. The paper regresses future index returns on the lagged VRP.
The trading rule is ours, not the paper's: every h days, fit that regression on past data only (targets
already realised) and hold the market when the predicted h-day return is positive, cash otherwise.
The first fit waits for 36 non-overlapping observations (about 3 years of 21-day windows).

Implied volatility comes from one of:
    * a vol-index frame in the price set: VIX or ^VIX (pairs with SPY / ^GSPC), DVOL (pairs with BTC),
      its close in vol points (20.0 = 20%)
    * an "iv" column on the market frame (vol points or decimals)
The synthetic market has no implied volatility, so this strategy is skipped there rather than faked.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Prices, Strategy, is_vol_index, ppy


def _natural_market(iv_symbol: str) -> tuple[str, ...]:
    s = iv_symbol.upper()
    if "VIX" in s:
        return ("SPY", "^GSPC", "MKT")
    if s.startswith("ETH"):
        return ("ETHUSDT", "ETH-USD", "ETH")
    return ("BTCUSDT", "BTC-USD", "BTC")


def _decimals(iv: pd.Series) -> pd.Series:
    """Implied vol in decimals. Vol points (20.0 = 20%) are recognised row by row from the median of the
    values so far, so no row depends on a later value."""
    iv = iv.astype(float)
    points = iv.expanding().median() > 3
    return iv.where(~points, iv / 100.0)


def _find(prices: Prices, market: str | None, iv_symbol: str | None) -> tuple[str, pd.Series] | None:
    """(market symbol, implied vol in decimals) or None."""
    ivs = [iv_symbol] if iv_symbol else [s for s, df in prices.items() if is_vol_index(s, df)]
    tradables = [s for s, df in prices.items() if not is_vol_index(s, df) and s != iv_symbol]
    if market and market not in tradables:
        return None
    candidates = [market] if market else tradables
    for m in candidates:
        if "iv" in prices[m].columns and prices[m]["iv"].notna().any():
            return m, _decimals(prices[m]["iv"])
    for s in ivs:
        if s and s in prices and candidates:
            m = candidates[0]
            if not market:                                          # pair a vol index with its natural market
                m = next((p for p in _natural_market(s) if p in tradables), m)
            return m, _decimals(prices[s]["close"])
    return None


def requires(prices: Prices, market: str | None = None, iv_symbol: str | None = None, **_: Any) -> str | None:
    if _find(prices, market, iv_symbol) is None:
        return "needs implied volatility: a VIX or DVOL frame, or an 'iv' column"
    return None


def weights(prices: Prices, market: str | None = None, iv_symbol: str | None = None, horizon: int = 21,
            rv_days: int = 21, min_obs: int = 36) -> pd.DataFrame:
    m, iv = _find(prices, market, iv_symbol)
    close = prices[m]["close"].astype(float)
    idx = close.index
    h = max(int(round(horizon)), 1)
    rv_days = max(int(round(rv_days)), 5)
    r = close / close.shift(1) - 1.0
    rv2 = (r ** 2).rolling(rv_days).mean() * ppy(idx)                    # annualised realised variance
    iv2 = iv.reindex(idx).ffill(limit=5) ** 2
    vrp = (iv2 - rv2).to_numpy()
    fwd = (close.shift(-h) / close - 1.0).to_numpy()                      # target, used only once realised
    w = np.full(len(idx), np.nan)
    valid = np.flatnonzero(np.isfinite(vrp))
    if len(valid):
        for i in range(int(valid[0]), len(idx), h):                       # grid anchored at the first VRP value
            train = np.arange(int(valid[0]), i - h + 1, h)                # targets realised by day i, non-overlapping
            train = train[np.isfinite(vrp[train]) & np.isfinite(fwd[train])]
            if len(train) < min_obs or not np.isfinite(vrp[i]):
                w[i] = 0.0
                continue
            slope, icpt = np.polyfit(vrp[train], fwd[train], 1)
            w[i] = 1.0 if icpt + slope * vrp[i] > 0 else 0.0
    out = pd.DataFrame(0.0, index=idx, columns=list(prices))
    out[m] = pd.Series(w, index=idx).ffill().fillna(0.0).to_numpy()
    return out


STRATEGY = Strategy(
    name="bollerslev-vrp",
    firm="Bollerslev, Tauchen & Zhou (Duke, Federal Reserve Board)",
    paper=("Bollerslev, Tauchen, Zhou (2009), Expected Stock Returns and Variance Risk Premia, Review of "
           "Financial Studies 22(11)"),
    quote="the difference between implied and realized variances, or the variance risk premium",
    params={"market": None, "iv_symbol": None, "horizon": 21, "rv_days": 21, "min_obs": 36},
    fn=weights,
    rule=("VRP = implied variance - 21-day realised variance. Our rule: every 21 days refit future 21-day "
          "return on VRP with realised targets only; hold the market if the forecast is positive, else cash."),
    url="https://www.federalreserve.gov/econres/feds/expected-stock-returns-and-variance-risk-premia.htm",
    tune=("horizon", "rv_days"),
    requires=requires,
)
