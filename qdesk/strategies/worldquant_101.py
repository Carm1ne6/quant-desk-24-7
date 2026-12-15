"""A handful of WorldQuant's 101 Formulaic Alphas (Kakushadze 2016) that need only daily OHLCV.

Formulas, verbatim from Appendix A.1 of arXiv:1601.00991 (the paper states they are published with the
permission of WorldQuant LLC, which keeps all rights in them):

    Alpha#101: ((close - open) / ((high - low) + .001))
    Alpha#12:  (sign(delta(volume, 1)) * (-1 * delta(close, 1)))
    Alpha#6:   (-1 * correlation(open, volume, 10))
    Alpha#53:  (-1 * delta((((close - low) - (high - close)) / (close - low)), 9))

Each alpha is ranked across assets every day, demeaned and scaled to $0.5 long / $0.5 short; the book is
the equal-weight average of the alphas. Daily rebalance, so costs matter a lot.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Prices, Strategy, closes, panel, tradable

FORMULAS = {
    101: "((close - open) / ((high - low) + .001))",
    12: "(sign(delta(volume, 1)) * (-1 * delta(close, 1)))",
    6: "(-1 * correlation(open, volume, 10))",
    53: "(-1 * delta((((close - low) - (high - close)) / (close - low)), 9))",
}
NEEDS_VOLUME = {12, 6}


def _fields(prices: Prices) -> dict[str, pd.DataFrame]:
    c = closes(prices)
    out = {"close": c}
    for f in ("open", "high", "low", "volume"):
        out[f] = panel(prices, f).reindex(index=c.index, columns=c.columns)
    return out


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    return df.replace([np.inf, -np.inf], np.nan)


def alpha(n: int, d: dict[str, pd.DataFrame], corr_window: int = 10, delta_window: int = 9) -> pd.DataFrame:
    """Raw value of Alpha#n (dates x assets) with the paper's operators."""
    o, h, lo, c, v = d["open"], d["high"], d["low"], d["close"], d["volume"]
    if n == 101:
        return (c - o) / ((h - lo) + 0.001)
    if n == 12:
        return np.sign(v.diff(1)) * (-1.0 * c.diff(1))
    if n == 6:
        w = max(int(corr_window), 2)
        r = o.rolling(w).corr(v)
        return -1.0 * r.where(r.notna() | o.rolling(w).count().lt(w), 0.0)   # zero variance in a full window -> 0
    if n == 53:
        x = _clean(((c - lo) - (h - c)) / (c - lo))
        return -1.0 * x.diff(max(int(delta_window), 1))
    raise ValueError(f"Alpha#{n} is not implemented here")


def _dollar_neutral(a: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional rank, demeaned, scaled to gross 1 ($0.5 long, $0.5 short)."""
    r = _clean(a).rank(axis=1)
    dz = r.sub(r.mean(axis=1), axis=0)
    gross = dz.abs().sum(axis=1).where(lambda s: s > 0)
    return dz.div(gross, axis=0)


def requires(prices: Prices, alphas: tuple[int, ...] = (101, 12, 6, 53), **_: Any) -> str | None:
    assets = tradable(prices)
    if len(assets) < 3:
        return "cross-sectional alphas need at least 3 assets"
    missing = [f for f in ("open", "high", "low") if not all(f in df.columns for df in assets.values())]
    if missing:
        return f"needs {', '.join(missing)} prices"
    return None


def weights(prices: Prices, alphas: tuple[int, ...] = (101, 12, 6, 53), corr_window: int = 10,
            delta_window: int = 9) -> pd.DataFrame:
    d = _fields(prices)
    has_volume = d["volume"].notna().any().all()
    use = [n for n in alphas if has_volume or n not in NEEDS_VOLUME]
    books = [_dollar_neutral(alpha(n, d, int(round(corr_window)), int(round(delta_window)))) for n in use]
    w = sum(b.fillna(0.0) for b in books) / max(len(books), 1)
    gross = w.abs().sum(axis=1).where(lambda s: s > 0)
    return w.div(gross, axis=0)


STRATEGY = Strategy(
    name="worldquant-101",
    firm="WorldQuant (formulas by Zura Kakushadze)",
    paper="Kakushadze (2016), 101 Formulaic Alphas, Wilmott 2016(84), arXiv:1601.00991",
    quote='the 101 alphas we present here are not "toy" alphas but real-life trading alphas used in production',
    params={"alphas": (101, 12, 6, 53), "corr_window": 10, "delta_window": 9},
    fn=weights,
    rule=("Daily: Alphas #101, #12, #6 and #53 (OHLCV only), each ranked across assets and made dollar "
          "neutral, averaged, gross 1."),
    url="https://arxiv.org/abs/1601.00991",
    tune=("corr_window", "delta_window"),
    universe="stock",
    requires=requires,
)
