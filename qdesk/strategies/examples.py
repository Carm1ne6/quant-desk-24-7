"""Two strategies that must NOT survive, kept out of the REGISTRY on purpose.

peek_tomorrow()  a planted look-ahead bug: it reads tomorrow's open and close. Its backtest looks
                 spectacular and it passes the 7 statistical tests. The Critic must catch it.
coin_flip()      random long / short positions. The gate must reject it.

The tests use both, and the demo can show them as controls.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Prices, Strategy, closes, field_or_close, hold


def _peek(prices: Prices, scale: float = 1.0) -> pd.DataFrame:
    close = closes(prices)
    open_ = field_or_close(prices, "open")
    tomorrow = np.sign(close.shift(-1) / open_.shift(-1) - 1.0)    # BUG on purpose: uses the next day's prices
    return tomorrow.fillna(0.0) * scale / close.shape[1]


def _coin(prices: Prices, seed: int = 0, rebalance: str = "M") -> pd.DataFrame:
    close = closes(prices)
    rng = np.random.default_rng(int(seed))
    flips = np.sign(rng.standard_normal(close.shape))
    return hold(pd.DataFrame(flips / close.shape[1], index=close.index, columns=close.columns), rebalance)


def peek_tomorrow() -> Strategy:
    return Strategy(
        name="peek-tomorrow",
        firm="(planted bug, not a real strategy)",
        paper="none: a deliberate look-ahead bug the Critic must catch",
        quote="",
        params={"scale": 1.0},
        fn=_peek,
        rule="Goes long when tomorrow's close is above tomorrow's open. It reads the future.",
        tune=("scale",),
    )


def coin_flip(seed: int = 0) -> Strategy:
    return Strategy(
        name=f"coin-flip-{seed}",
        firm="(control, not a real strategy)",
        paper="none: random monthly long / short positions",
        quote="",
        params={"seed": seed, "rebalance": "M"},
        fn=_coin,
        rule="Random long or short in every asset, re-drawn monthly.",
    )
