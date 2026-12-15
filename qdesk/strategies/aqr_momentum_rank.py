"""AQR cross-sectional momentum, the momentum leg of Value and Momentum Everywhere (Asness, Moskowitz, Pedersen 2013).

Each month: rank instruments on the return from 12 months ago to 1 month ago (MOM 2-12),
weight = c x (rank - mean rank), with c set so the long side is $1 and the short side is $1.
The value leg needs book values and is not run here.
"""

from __future__ import annotations

import pandas as pd

from .base import Prices, Strategy, closes, hold, need_symbols, past_return


def weights(prices: Prices, lookback_days: float = 365, skip_days: float = 30, rebalance: str = "M") -> pd.DataFrame:
    close = closes(prices)
    signal = past_return(close, lookback_days, skip_days=min(skip_days, lookback_days - 1))
    rank = signal.rank(axis=1)
    dz = rank.sub(rank.mean(axis=1), axis=0)
    c = 1.0 / dz.clip(lower=0).sum(axis=1).where(lambda s: s > 0)
    w = dz.mul(c, axis=0).where(signal.notna())
    enough = signal.notna().sum(axis=1) >= 3                      # a ranking needs at least three names
    return hold(w.where(enough, 0.0, axis=0), rebalance)


STRATEGY = Strategy(
    name="aqr-momentum-rank",
    firm="AQR Capital Management",
    paper="Asness, Moskowitz, Pedersen (2013), Value and Momentum Everywhere, Journal of Finance 68(3)",
    quote=("We find consistent value and momentum return premia across eight diverse markets and asset "
           "classes, and a strong common factor structure among their returns."),
    params={"lookback_days": 365, "skip_days": 30, "rebalance": "M"},
    fn=weights,
    rule=("Monthly: rank on the 12-month return skipping the latest month, weight = c x (rank - mean rank), "
          "$1 long and $1 short. Momentum leg only."),
    url="https://w4.stern.nyu.edu/facdir/lpederse/papers/ValMomEverywhere.pdf",
    tune=("lookback_days", "skip_days"),
    universe="stock",
    requires=need_symbols(3),
)
