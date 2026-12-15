"""AQR time series momentum (Moskowitz, Ooi, Pedersen 2012).

Each month: long every instrument whose past 12-month return is positive, short the others, each sized to
40% annualised volatility (EWMA, centre of mass 60 days), averaged over the instruments available.
Ported from quant-strategies/strategies/aqr-tsmom (ETF version) to any price set.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import (
    Prices,
    Strategy,
    closes,
    ewm_vol,
    hold,
    past_return,
    ppy,
    simple_returns,
)


def weights(prices: Prices, lookback_days: float = 365, target_vol: float = 0.40, vol_com: float = 60,
            max_lev: float = 10.0, rebalance: str = "M") -> pd.DataFrame:
    close = closes(prices)
    vol = ewm_vol(simple_returns(close), vol_com, ppy(close.index))
    signal = np.sign(past_return(close, lookback_days))
    size = (target_vol / vol).clip(upper=max_lev)
    w = signal * size
    n = w.notna().sum(axis=1).replace(0, np.nan)
    return hold(w.div(n, axis=0), rebalance)                      # 1/S_t over instruments available at t


STRATEGY = Strategy(
    name="aqr-tsmom",
    firm="AQR Capital Management",
    paper="Moskowitz, Ooi, Pedersen (2012), Time Series Momentum, Journal of Financial Economics 104, 228-250",
    quote=("We document significant 'time series momentum' in equity index, currency, commodity, and bond "
           "futures for each of the 58 liquid instruments we consider."),
    params={"lookback_days": 365, "target_vol": 0.40, "vol_com": 60, "max_lev": 10.0, "rebalance": "M"},
    fn=weights,
    rule=("Monthly: sign of each instrument's 12-month return, sized to 40% volatility (EWMA, centre of mass "
          "60 days), divided by the number of instruments. Our guard: at most 10x per instrument."),
    url="https://w4.stern.nyu.edu/facdir/lpederse/papers/TimeSeriesMomentum.pdf",
    tune=("lookback_days", "vol_com"),
    universe="future",
)
