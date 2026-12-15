"""AQR, A Century of Evidence on Trend-Following Investing (Hurst, Ooi, Pedersen 2017).

Three trend strategies (sign of the 1-, 3- and 12-month return), each position sized to the same
volatility, averaged with equal weight, and the whole book scaled to 10% annualised ex-ante volatility
from a covariance of up to three years of daily returns. Monthly rebalance.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import (
    Prices,
    Strategy,
    closes,
    hold,
    past_return,
    ppy,
    rebalance_mask,
    simple_returns,
)


def weights(prices: Prices, lookbacks: tuple[float, ...] = (30, 91, 365), lookback_scale: float = 1.0,
            target_vol: float = 0.10, cov_days: int = 756, min_days: int = 252, max_lev: float = 6.0,
            rebalance: str = "M") -> pd.DataFrame:
    close = closes(prices)
    rets = simple_returns(close)
    n_year = ppy(close.index)
    cov_days = max(int(round(cov_days)), 20)
    min_days = min(int(min_days), cov_days)
    vol = rets.rolling(cov_days, min_periods=min_days).std() * np.sqrt(n_year)
    signal = sum(np.sign(past_return(close, max(1.0, lb * lookback_scale))) for lb in lookbacks) / len(lookbacks)
    raw = signal / vol                                            # equal-vol positions, three look-backs averaged
    out = np.full(close.shape, np.nan)
    R = rets.to_numpy()
    W = raw.to_numpy()
    for i in np.flatnonzero(rebalance_mask(close.index, rebalance)):
        cols = np.flatnonzero(np.isfinite(W[i]) & (W[i] != 0))
        if len(cols) == 0 or i + 1 < min_days:
            continue
        hist = R[max(0, i + 1 - cov_days): i + 1][:, cols]
        hist = hist[~np.isnan(hist).any(axis=1)]
        if len(hist) < min_days:
            continue
        w = W[i, cols]
        cov = np.atleast_2d(np.cov(hist, rowvar=False)) * n_year
        pv = float(np.sqrt(max(w @ cov @ w, 0.0)))
        k = min(target_vol / pv, max_lev) if pv > 0 else 0.0     # 10% ex-ante volatility target
        out[i] = 0.0
        out[i, cols] = w * k
    return hold(pd.DataFrame(out, index=close.index, columns=close.columns), rebalance)


STRATEGY = Strategy(
    name="aqr-century-trend",
    firm="AQR Capital Management",
    paper=("Hurst, Ooi, Pedersen (2017), A Century of Evidence on Trend-Following Investing, "
           "Journal of Portfolio Management"),
    quote=("we construct an equal-weighted combination of 1-month, 3-month, and 12-month time-series "
           "momentum strategies for the 67 markets"),
    params={"lookbacks": (30, 91, 365), "lookback_scale": 1.0, "target_vol": 0.10, "cov_days": 756,
            "min_days": 252, "max_lev": 6.0, "rebalance": "M"},
    fn=weights,
    rule=("Monthly: average of the 1, 3 and 12-month return signs, each position sized 1/volatility, the book "
          "scaled to 10% ex-ante volatility from up to 3 years of covariance (at least 1 year). Our guard: "
          "scale factor at most 6x."),
    url="https://fairmodel.econ.yale.edu/ec439/hurst.pdf",
    tune=("lookback_scale", "cov_days"),
    universe="future",
)
