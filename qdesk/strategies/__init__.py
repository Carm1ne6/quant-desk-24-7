"""The strategy registry: published fund strategies as functions prices -> target weights.

    from qdesk.strategies import REGISTRY
    w = REGISTRY["aqr-tsmom"].weights(prices)                 # paper settings
    w = REGISTRY["aqr-tsmom"].weights(prices, lookback_days=180)

Every entry carries its paper, a short quote of the paper's own words and its rule. Ported from
github.com/Carm1ne6/quant-strategies so they run on any price dict: the synthetic market, crypto, ETFs.
"""

from __future__ import annotations

from . import (
    all_weather,
    aqr_betting_against_beta,
    aqr_century_trend,
    aqr_momentum_rank,
    aqr_tsmom,
    avellaneda_lee,
    bollerslev_vrp,
    pairs_gatev,
    thorp_kelly,
    turtle,
    worldquant_101,
)
from .base import NotApplicable, Strategy, universe_for
from .examples import coin_flip, peek_tomorrow

_ORDER = (
    aqr_tsmom,
    aqr_century_trend,
    aqr_momentum_rank,
    aqr_betting_against_beta,
    avellaneda_lee,
    pairs_gatev,
    worldquant_101,
    bollerslev_vrp,
    turtle,
    all_weather,
    thorp_kelly,
)

REGISTRY: dict[str, Strategy] = {m.STRATEGY.name: m.STRATEGY for m in _ORDER}


def get(name: str) -> Strategy:
    """A registered strategy by name, with a helpful error listing the known names."""
    try:
        return REGISTRY[name]
    except KeyError:
        raise KeyError(f"unknown strategy {name!r}; known: {', '.join(REGISTRY)}") from None


__all__ = ["REGISTRY", "Strategy", "NotApplicable", "get", "universe_for", "peek_tomorrow", "coin_flip"]
