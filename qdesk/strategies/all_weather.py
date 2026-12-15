"""Bridgewater All Weather: the same risk in each of four growth / inflation environments.

Bridgewater's paper gives the structure (four environments, the same risk in each, assets mapped to the
environment they do well in) but no weights, window or rebalance rule. Our choices:
    * with the paper's ETF map present (SPY, DBC, LQD, EMB, IEF, TLT, TIP): inverse volatility inside each
      environment, equal risk contribution across the four, one year of daily returns, monthly rebalance;
    * on any other universe (the synthetic market, crypto): equal risk per asset, i.e. inverse-volatility
      weights, long only, unlevered, monthly.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Prices, Strategy, closes, hold, rebalance_mask, simple_returns

ENVIRONMENTS = {                      # asset lists as read from Bridgewater's four-environment diagram
    "growth_rising": ["SPY", "DBC", "LQD", "EMB"],
    "growth_falling": ["IEF", "TLT", "TIP"],
    "inflation_rising": ["TIP", "DBC", "EMB"],
    "inflation_falling": ["SPY", "IEF", "TLT"],
}
ETF_MAP = sorted({a for v in ENVIRONMENTS.values() for a in v})


def equal_risk_weights(cov: np.ndarray, iters: int = 200) -> np.ndarray:
    """Weights whose risk contributions w_i (C w)_i are equal (fixed-point iteration, sum to 1)."""
    n = cov.shape[0]
    w = np.ones(n) / n
    for _ in range(iters):
        rc = w * (cov @ w)
        if np.any(rc <= 0):
            break
        w = w * np.sqrt(rc.mean() / rc)
        w /= w.sum()
    return w


def _environment_weights(hist: pd.DataFrame) -> pd.Series:
    vol = hist.std()
    sleeves = {}
    for env, assets in ENVIRONMENTS.items():
        iv = 1.0 / vol[assets]
        sleeves[env] = iv / iv.sum()
    env_rets = pd.DataFrame({e: hist[w.index] @ w for e, w in sleeves.items()})
    b = equal_risk_weights(env_rets.cov().to_numpy())
    out = pd.Series(0.0, index=ETF_MAP)
    for bi, w in zip(b, sleeves.values()):
        out[w.index] += bi * w
    return out


def weights(prices: Prices, vol_days: int = 252, rebalance: str = "M") -> pd.DataFrame:
    close = closes(prices)
    rets = simple_returns(close)
    vol_days = max(int(round(vol_days)), 20)
    if all(a in close.columns for a in ETF_MAP):
        out = pd.DataFrame(np.nan, index=close.index, columns=close.columns)
        for i in np.flatnonzero(rebalance_mask(close.index, rebalance)):
            hist = rets[ETF_MAP].iloc[max(0, i + 1 - vol_days): i + 1]
            if len(hist) < vol_days or hist.isna().any().any():
                continue
            row = pd.Series(0.0, index=close.columns)
            row[ETF_MAP] = _environment_weights(hist)
            out.iloc[i] = row.to_numpy()
        return hold(out, rebalance)
    inv = 1.0 / rets.rolling(vol_days, min_periods=vol_days).std()
    w = inv.div(inv.sum(axis=1).where(lambda s: s > 0), axis=0)
    return hold(w, rebalance)


STRATEGY = Strategy(
    name="bridgewater-all-weather",
    firm="Bridgewater Associates",
    paper="Bridgewater Associates (2012), The All Weather Story",
    quote="It is as simple as holding four different portfolios each with the same risk",
    params={"vol_days": 252, "rebalance": "M"},
    fn=weights,
    rule=("Monthly, long only, unlevered: equal risk. With the paper's ETF map, inverse vol inside each of the "
          "four environments and equal risk across them; otherwise inverse-vol weights per asset."),
    url="https://www.bridgewater.com/resources/all-weather-story.pdf",
    tune=("vol_days",),
)
