"""The Strategy record and the helpers every strategy module shares.

A strategy is a pure function prices -> target weights. Row t of the weights uses data up to and including
the close of day t and nothing after it. The backtest fills that row at the next open, so a weight can
never earn the move it was computed from. tests/test_no_lookahead.py checks this for every strategy by
changing future prices and asserting that past weights stay identical.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

import numpy as np
import pandas as pd

from ..data import panel, periods_per_year, universe

Prices = Mapping[str, pd.DataFrame]
VOL_INDEXES = ("VIX", "^VIX", "DVOL", "BTC-DVOL", "ETH-DVOL")


class NotApplicable(Exception):
    """Raised when a strategy cannot run on the given price set (for example no market proxy, no implied vol)."""


@dataclass
class Strategy:
    """One published strategy.

    name     registry key, e.g. "aqr-tsmom"
    firm     who runs or published it
    paper    citation of the paper the rule comes from
    quote    a short quote of the paper's own words
    params   the paper's settings (our guards are marked in `rule`)
    fn       fn(prices, **params) -> DataFrame of target weights (dates x symbols)
    rule     the rule in one or two plain sentences
    url      link to the paper
    tune     the parameters the Critic moves by +-50% (plateau check)
    universe the asset class the paper trades ("future", "stock") or None for any; see universe_for()
    """

    name: str
    firm: str
    paper: str
    quote: str
    params: dict[str, Any]
    fn: Callable[..., pd.DataFrame]
    rule: str = ""
    url: str = ""
    tune: tuple[str, ...] = ()
    universe: str | None = None
    requires: Callable[..., str | None] | None = field(default=None, repr=False)

    def weights(self, prices: Prices, **overrides: Any) -> pd.DataFrame:
        """Target weights (fraction of equity per symbol; negative = short), one row per price date."""
        unknown = set(overrides) - set(self.params)
        if unknown:
            raise TypeError(f"{self.name}: unknown parameter(s) {sorted(unknown)}; known: {sorted(self.params)}")
        p = {**self.params, **overrides}
        reason = self.applicable(prices, **p)
        if reason:
            raise NotApplicable(reason)
        w = self.fn(prices, **p)
        return finalize(w, prices)

    def applicable(self, prices: Prices, **params: Any) -> str | None:
        """None if the strategy can run on `prices`, else the reason it cannot."""
        if not prices:
            return "no prices"
        if self.requires is None:
            return None
        return self.requires(prices, **{**self.params, **params})

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "firm": self.firm, "paper": self.paper, "quote": self.quote,
                "rule": self.rule, "url": self.url, "params": dict(self.params), "tune": list(self.tune),
                "universe": self.universe}


def universe_for(strategy: Strategy, prices: Prices) -> dict[str, pd.DataFrame]:
    """The part of a price set a strategy trades: its paper's asset class, plus inputs it names.

    Frames tagged attrs["asset_class"] (the synthetic market does this) are kept when they match
    strategy.universe; untagged frames are always kept. Symbols named in the strategy's params (a market
    proxy) and volatility indexes are kept too. If nothing matches, the whole set is used.
    """
    keep = universe(prices, strategy.universe)
    named = {v for v in strategy.params.values() if isinstance(v, str)}
    extra = {s: df for s, df in prices.items() if s not in keep and (s in named or is_vol_index(s, df))}
    out = {**keep, **extra}
    return {s: prices[s] for s in prices if s in out}


# ----------------------------------------------------------------------------------------- shared helpers
def finalize(w: pd.DataFrame, prices: Prices) -> pd.DataFrame:
    """Align weights to the price dates and symbols, as floats, with 0 where a strategy has no view."""
    idx = panel(prices).index
    cols = list(prices)
    out = w.reindex(index=idx, columns=cols).astype(float)
    out = out.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    for s, df in prices.items():
        if is_vol_index(s, df):
            out[s] = 0.0                                            # inputs, never positions
    out.index.name = "date"
    return out


def is_vol_index(symbol: str, df: pd.DataFrame) -> bool:
    """Volatility indexes (VIX, Deribit DVOL) are inputs, not assets: strategies never trade them."""
    return symbol.upper() in VOL_INDEXES or df.attrs.get("kind") == "vol_index"


def tradable(prices: Prices) -> dict[str, pd.DataFrame]:
    return {s: df for s, df in prices.items() if not is_vol_index(s, df)}


def closes(prices: Prices) -> pd.DataFrame:
    """Close prices of the tradable assets, dates x symbols. Gaps up to 5 rows are carried forward."""
    return panel(tradable(prices), "close").ffill(limit=5)


def field_or_close(prices: Prices, name: str) -> pd.DataFrame:
    """A field (open / high / low) per symbol, falling back to the close where a frame lacks it."""
    c = closes(prices)
    f = panel(prices, name).reindex(index=c.index, columns=c.columns)
    return f.where(f.notna(), c)


def simple_returns(close: pd.DataFrame) -> pd.DataFrame:
    return close / close.shift(1) - 1.0


def ppy(index: pd.DatetimeIndex) -> int:
    return periods_per_year(index)


def ewm_vol(rets: pd.DataFrame, com: float, periods: int) -> pd.DataFrame:
    """Annualised exponentially weighted volatility with centre of mass `com` days."""
    com = max(float(com), 1.0)
    return np.sqrt(rets.ewm(com=com, min_periods=int(com)).var(bias=True) * periods)


def past_return(close: pd.DataFrame, days: float, skip_days: float = 0.0) -> pd.DataFrame:
    """Return from `days` calendar days ago to `skip_days` ago, for every date (last price on or before)."""
    idx = close.index
    start = close.reindex(idx - pd.Timedelta(days=float(days)), method="pad")
    end = close.reindex(idx - pd.Timedelta(days=float(skip_days)), method="pad") if skip_days else close
    out = pd.DataFrame(end.to_numpy() / start.to_numpy() - 1.0, index=idx, columns=close.columns)
    return out


def rebalance_mask(index: pd.DatetimeIndex, every: str = "M") -> np.ndarray:
    """True on the first trading day of each month ("M") or week ("W"), every day for "D".

    Using the FIRST day of a period keeps the schedule causal: whether today is a rebalance day only
    depends on today's and yesterday's dates.
    """
    index = pd.DatetimeIndex(index)
    if every == "D" or len(index) == 0:
        return np.ones(len(index), dtype=bool)
    if every == "M":
        key = index.year * 12 + index.month
    elif every == "W":
        iso = index.isocalendar()
        key = (iso.year * 100 + iso.week).to_numpy()
    else:
        raise ValueError(f"rebalance must be 'D', 'W' or 'M', not {every!r}")
    key = np.asarray(key)
    mask = np.ones(len(index), dtype=bool)
    mask[1:] = key[1:] != key[:-1]
    return mask


def hold(w: pd.DataFrame, every: str = "M") -> pd.DataFrame:
    """Keep the weights of rebalance days and hold them until the next one (no view = 0)."""
    if every == "D":
        return w.fillna(0.0)
    mask = rebalance_mask(w.index, every)
    a = w.fillna(0.0).to_numpy(dtype=float, copy=True)
    a[~mask] = np.nan
    return pd.DataFrame(a, index=w.index, columns=w.columns).ffill().fillna(0.0)


def cap_gross(w: pd.DataFrame, max_gross: float) -> pd.DataFrame:
    """Scale down any row whose sum of |weights| is above max_gross."""
    gross = w.abs().sum(axis=1)
    k = (max_gross / gross).where(gross > max_gross, 1.0)
    return w.mul(k, axis=0)


def need_symbols(n: int) -> Callable[..., str | None]:
    def check(prices: Prices, **_: Any) -> str | None:
        k = len(tradable(prices))
        return None if k >= n else f"needs at least {n} assets, got {k}"
    return check
