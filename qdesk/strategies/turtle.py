"""The Turtle trading rules (Richard Dennis and William Eckhardt's trainees), vectorised.

System 1: enter on a 20-day breakout, exit on the 10-day opposite extreme.
System 2: enter on a 55-day breakout, exit on the 20-day opposite extreme.
Size: one unit per market, 1% of equity per N, N = 20-day average true range (N = (19 x N + TR) / 20).
Half the book per system. Our simplifications (the full rules are in quant-strategies/turtle-trading):
breakouts are judged on the close against the prior highs and lows and filled at the next open, one unit
per market (no pyramiding, no 2N stop, no skip-after-winner filter), gross capped at 2x equity.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Prices, Strategy, cap_gross, closes, field_or_close


def breakout_position(close: pd.DataFrame, high: pd.DataFrame, low: pd.DataFrame, n_in: int,
                      n_out: int) -> pd.DataFrame:
    """+1 after a close above the prior n_in-day high until a close below the prior n_out-day low; -1 mirrored.

    With n_in >= n_out a long entry always closes a short and vice versa, so the two states never overlap.
    """
    hi_in, lo_in = high.shift(1).rolling(n_in).max(), low.shift(1).rolling(n_in).min()
    hi_out, lo_out = high.shift(1).rolling(n_out).max(), low.shift(1).rolling(n_out).min()
    nan = np.nan

    def frame(a: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(a, index=close.index, columns=close.columns).ffill().fillna(0.0)

    long_ = frame(np.where(close > hi_in, 1.0, np.where(close < lo_out, 0.0, nan)))
    short = frame(np.where(close < lo_in, -1.0, np.where(close > hi_out, 0.0, nan)))
    return long_ + short


def average_true_range(close: pd.DataFrame, high: pd.DataFrame, low: pd.DataFrame, days: int) -> pd.DataFrame:
    """N = (19 x previous N + TR) / 20 for days=20 (Wilder smoothing)."""
    pc = close.shift(1)
    tr = np.maximum(np.maximum(high - low, (high - pc).abs()), (low - pc).abs())
    return tr.ewm(alpha=1.0 / days, adjust=False, min_periods=days).mean()


def weights(prices: Prices, entry_fast: int = 20, exit_fast: int = 10, entry_slow: int = 55, exit_slow: int = 20,
            channel_scale: float = 1.0, atr_days: int = 20, risk: float = 0.01, max_gross: float = 2.0) -> pd.DataFrame:
    close = closes(prices)
    high, low = field_or_close(prices, "high"), field_or_close(prices, "low")

    def n(x: float) -> int:
        return max(int(round(x * channel_scale)), 2)

    pos = 0.5 * (breakout_position(close, high, low, n(entry_fast), n(exit_fast))
                 + breakout_position(close, high, low, n(entry_slow), n(exit_slow)))
    N = average_true_range(close, high, low, max(int(round(atr_days)), 2))
    unit = risk * close / N                                       # a 1 N move costs `risk` of equity
    return cap_gross(pos * unit, max_gross)


STRATEGY = Strategy(
    name="turtle-trading",
    firm="Richard Dennis & William Eckhardt (the Turtles)",
    paper="Original Turtle Trading Rules, published by an original Turtle and hosted by Trading Blox",
    quote="No quote: the original rules PDF is a scan without a text layer.",
    params={"entry_fast": 20, "exit_fast": 10, "entry_slow": 55, "exit_slow": 20, "channel_scale": 1.0,
            "atr_days": 20, "risk": 0.01, "max_gross": 2.0},
    fn=weights,
    rule=("Donchian breakouts: 20-day in / 10-day out and 55-day in / 20-day out, half the book each; "
          "1% of equity per N (20-day ATR); one unit per market; gross capped at 2x."),
    url="https://www.tradingblox.com/originalturtles/originalturtlerules.pdf",
    tune=("channel_scale", "atr_days"),
    universe="future",
)
