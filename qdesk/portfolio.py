"""Portfolio Manager math: from surviving strategies to one book.

combine()         1. strategies correlated above 0.7 are one bet: only the best Sharpe of the group is kept
                  2. inverse-volatility weights (w_i proportional to 1 / sigma_i)
                  3. scaled so the combined return stream has 12% annualised volatility
                  4. each strategy capped at 0.30 (the cap wins over the volatility target)
                  The weights multiply each strategy's own book of target weights.
book()            the symbol-level target weights for one date: sum over strategies of weight x row
kelly_fraction()  Thorp's fractional Kelly leverage for a return stream, capped

The steps follow roan-maverick/Grok-Bot-Trader's Portfolio Manager (MIT). Hard risk limits are applied
after this, in qdesk.risk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

import numpy as np
import pandas as pd

from .data import periods_per_year

TARGET_VOL = 0.12
CAP = 0.30
CORR_MERGE = 0.70


@dataclass
class Allocation:
    weights: pd.Series                       # multiplier per strategy (0 for merged ones)
    merged: dict[str, str] = field(default_factory=dict)   # merged strategy -> the one it was merged into
    scale: float = 1.0                       # factor applied to the inverse-vol weights to hit the target
    est_vol: float = 0.0                     # annualised volatility of the combined stream after caps
    vols: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))


def _ann(r: pd.DataFrame | pd.Series) -> int:
    return periods_per_year(r.index) if isinstance(r.index, pd.DatetimeIndex) else 252


def allocate(strategy_returns: pd.DataFrame, target_vol: float = TARGET_VOL, cap: float = CAP,
             corr_merge: float = CORR_MERGE) -> Allocation:
    """Full allocation with the merge map, scale and estimated volatility. See the module docstring."""
    R = strategy_returns.astype(float).sort_index()
    R = R.loc[R.notna().any(axis=1)].fillna(0.0)
    names = list(R.columns)
    if not names:
        return Allocation(pd.Series(dtype=float))
    n = _ann(R)
    vol = R.std(ddof=1) * np.sqrt(n)
    sharpe = (R.mean() / R.std(ddof=1)).replace([np.inf, -np.inf], np.nan).fillna(-np.inf)
    corr = R.corr().fillna(0.0)
    kept: list[str] = []
    merged: dict[str, str] = {}
    for s in sorted(names, key=lambda x: (-sharpe[x], names.index(x))):   # best first, stable
        if not (vol[s] > 0):
            merged[s] = "(flat)"
            continue
        clash = next((k for k in kept if corr.loc[s, k] > corr_merge), None)
        if clash is None:
            kept.append(s)
        else:
            merged[s] = clash
    w = pd.Series(0.0, index=names)
    if not kept:
        return Allocation(w, merged, 0.0, 0.0, vol)
    inv = 1.0 / vol[kept]
    base = inv / inv.sum()
    port_vol = float(np.sqrt(base.to_numpy() @ R[kept].cov().to_numpy() @ base.to_numpy()) * np.sqrt(n))
    scale = target_vol / port_vol if port_vol > 1e-12 else 0.0
    w[kept] = (base * scale).clip(upper=cap)
    est = float(np.sqrt(w[kept].to_numpy() @ R[kept].cov().to_numpy() @ w[kept].to_numpy()) * np.sqrt(n))
    return Allocation(w, merged, scale, est, vol)


def combine(strategy_returns: pd.DataFrame, target_vol: float = TARGET_VOL, cap: float = CAP,
            corr_merge: float = CORR_MERGE) -> pd.Series:
    """Weight per strategy (a multiplier on its own target-weight book). Merged strategies get 0."""
    return allocate(strategy_returns, target_vol, cap, corr_merge).weights


def book(strategy_weights: Allocation | pd.Series | Mapping[str, float], books: Mapping[str, pd.DataFrame],
         at: pd.Timestamp | str | None = None) -> pd.Series:
    """Symbol target weights on date `at` (default: the last date): sum of strategy weight x its book row.

    strategy_weights: an Allocation or {strategy: weight}. books: {strategy name: target-weight frame from
    Strategy.weights}. The row used is the last one on or before `at`, so the book only uses what was known then.
    """
    if isinstance(strategy_weights, Allocation):
        strategy_weights = strategy_weights.weights
    total: pd.Series | None = None
    for name, k in dict(strategy_weights).items():
        if not k or name not in books:
            continue
        b = books[name]
        b = b.loc[:pd.Timestamp(at)] if at is not None else b
        if b.empty:
            continue
        row = b.iloc[-1] * float(k)
        total = row if total is None else total.add(row, fill_value=0.0)
    if total is None:
        return pd.Series(dtype=float)
    return total[total.abs() > 1e-12]


def kelly_fraction(returns: pd.Series, fraction: float = 0.25, max_gross: float = 1.5) -> float:
    """Fractional Kelly leverage for a return stream: fraction x mean / variance, clipped to [0, max_gross].

    Thorp's stock formula f* = (m - r) / s^2 with r = 0, per period. A quarter Kelly by default, because
    the mean is a noisy estimate.
    """
    r = pd.Series(returns, dtype=float).dropna()
    if len(r) < 2:
        return 0.0
    var = float(r.var(ddof=1))
    if var <= 0:
        return 0.0
    f = float(r.mean()) / var * float(fraction)
    return float(np.clip(f, 0.0, max_gross))
