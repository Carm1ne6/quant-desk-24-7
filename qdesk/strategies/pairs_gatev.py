"""Pairs trading, distance method (Gatev, Goetzmann, Rouwenhorst 2006).

Formation 12 months: match assets by the smallest sum of squared differences between their normalised
price indexes and keep the closest pairs. Trading 6 months: open a pair when the spread passes 2 formation
standard deviations (short the higher, long the lower), close when it crosses zero, force-close on the last
day of the trading period. Periods roll every 6 months from the start of the data.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Prices, Strategy, closes, need_symbols, panel


def pick_pairs(form: np.ndarray, n_pairs: int) -> list[tuple[int, int, float]]:
    """Closest pairs in a formation window (rows = days, columns = assets, no NaN): (i, j, spread sd)."""
    norm = form / form[0]
    sq = (norm ** 2).sum(axis=0)
    ssd = sq[:, None] + sq[None, :] - 2.0 * norm.T @ norm
    iu, ju = np.triu_indices(form.shape[1], k=1)
    order = np.argsort(ssd[iu, ju], kind="stable")[:n_pairs]
    return [(int(iu[k]), int(ju[k]), float((norm[:, iu[k]] - norm[:, ju[k]]).std())) for k in order]


def pair_position(spread: np.ndarray, sd: float, k: float) -> np.ndarray:
    """+1 = short the first leg and long the second (spread above k sd), -1 = the reverse, 0 = flat.

    Open beyond k sd, close at the next zero crossing. Vectorised: the two sides can never be open together.
    """
    up = np.where(spread > k * sd, 1.0, np.where(spread <= 0, 0.0, np.nan))
    dn = np.where(spread < -k * sd, -1.0, np.where(spread >= 0, 0.0, np.nan))
    up = pd.Series(up).ffill().fillna(0.0).to_numpy()
    dn = pd.Series(dn).ffill().fillna(0.0).to_numpy()
    return up + dn


def weights(prices: Prices, formation_days: int = 252, trading_days: int = 126, n_pairs: int = 5,
            entry_sd: float = 2.0) -> pd.DataFrame:
    close = closes(prices)
    vol = panel(prices, "volume").reindex(index=close.index, columns=close.columns)
    C = close.to_numpy()
    V = vol.to_numpy()
    T, N = C.shape
    F, H = max(int(round(formation_days)), 20), max(int(round(trading_days)), 5)
    W = np.zeros((T, N))
    for t0 in range(F, T, H):
        form = C[t0 - F: t0]
        ok = np.isfinite(form).all(axis=0)
        vf = V[t0 - F: t0]
        ok &= ~((np.isfinite(vf)) & (vf <= 0)).any(axis=0)       # no asset with a no-trade day in formation
        cols = np.flatnonzero(ok)
        if len(cols) < 2:
            continue
        pairs = pick_pairs(form[:, cols], n_pairs)
        t1 = min(t0 + H, T)
        base = form[0, cols]
        for i, j, sd in pairs:
            x, y = cols[i], cols[j]
            spread = C[t0:t1, x] / base[i] - C[t0:t1, y] / base[j]
            pos = pair_position(np.nan_to_num(spread), sd, entry_sd)
            if t0 + H <= T:
                pos[-1] = 0.0                                      # no crossing: close on the last day
            W[t0:t1, x] -= pos / len(pairs)
            W[t0:t1, y] += pos / len(pairs)
    return pd.DataFrame(W, index=close.index, columns=close.columns)


STRATEGY = Strategy(
    name="pairs-trading-gatev",
    firm="Gatev, Goetzmann & Rouwenhorst (Yale)",
    paper=("Gatev, Goetzmann, Rouwenhorst (2006), Pairs Trading: Performance of a Relative-Value Arbitrage "
           "Rule, Review of Financial Studies 19(3) (NBER Working Paper 7032)"),
    quote=("Find two stocks whose prices have moved together historically. When the spread between them "
           "widens, short the winner and buy the loser."),
    params={"formation_days": 252, "trading_days": 126, "n_pairs": 5, "entry_sd": 2.0},
    fn=weights,
    rule=("12-month formation picks the 5 closest pairs by squared distance of normalised prices; 6-month "
          "trading opens at 2 formation sd, closes at the crossing or on the last day."),
    url="https://www.nber.org/papers/w7032",
    tune=("formation_days", "entry_sd"),
    universe="stock",
    requires=need_symbols(2),
)
