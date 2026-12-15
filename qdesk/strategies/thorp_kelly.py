"""Kelly sizing (Edward O. Thorp, The Kelly Criterion in Blackjack, Sports Betting, and the Stock Market).

Discrete bet:  f* = (b p - q) / b          (p win probability, q = 1 - p, b net odds)
Stock (7.3):   f* = (m - r) / s^2          (m expected return, r risk-free rate, s volatility)

As a strategy: each month, every asset is sized by the stock formula from its own trailing year, times a
Kelly fraction (0.5), long only, total exposure capped at 2x. r is taken as 0 because the price sets here
carry no rate series. qdesk.portfolio.kelly_fraction applies the same formula as an overlay on a whole
strategy's return stream.
"""

from __future__ import annotations

import pandas as pd

from .base import Prices, Strategy, cap_gross, closes, hold, ppy, simple_returns


def kelly_bet(p: float, b: float) -> float:
    """Kelly fraction of a discrete bet that wins b per 1 staked with probability p."""
    if b <= 0:
        raise ValueError("odds b must be positive")
    return (b * p - (1.0 - p)) / b


def weights(prices: Prices, fraction: float = 0.5, window: int = 252, max_gross: float = 2.0,
            rebalance: str = "M") -> pd.DataFrame:
    close = closes(prices)
    rets = simple_returns(close)
    n = ppy(close.index)
    window = max(int(round(window)), 20)
    m = rets.rolling(window, min_periods=window).mean() * n
    s2 = rets.rolling(window, min_periods=window).var() * n
    f = (m / s2.where(s2 > 0)).clip(lower=0.0) * fraction               # long only, fractional Kelly
    return hold(cap_gross(f, max_gross), rebalance)


STRATEGY = Strategy(
    name="thorp-kelly-sizing",
    firm="Edward O. Thorp",
    paper=("Thorp (2006), The Kelly Criterion in Blackjack, Sports Betting, and the Stock Market, Handbook "
           "of Asset and Liability Management"),
    quote="the optimal fraction of current capital which should be wagered on each play",
    params={"fraction": 0.5, "window": 252, "max_gross": 2.0, "rebalance": "M"},
    fn=weights,
    rule=("Monthly: f* = m / s^2 per asset from the trailing 252 days, times 0.5 (half Kelly), long only, "
          "total exposure capped at 2x. Also a sizing overlay: qdesk.portfolio.kelly_fraction."),
    url="https://www.gwern.net/doc/statistics/decision/2006-thorp.pdf",
    tune=("window", "fraction"),
)
