"""Statistical arbitrage with s-scores (Avellaneda, Lee 2010), ETF version.

Each day, per asset: regress 60 days of returns on an equal-weight "sector" index of the universe, treat
the cumulative residual as an Ornstein-Uhlenbeck process (AR(1) fit), turn it into an s-score and trade
the mean reversion: buy at s < -1.25, sell at s > +1.25, close longs at s > -0.50 and shorts at s < +0.75.
Only residuals that revert faster than 30 days are traded (kappa > 252/30). Each position is hedged with
beta dollars of the sector index, held as its members. Fully vectorised over windows and assets.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from .base import Prices, Strategy, closes, need_symbols, simple_returns


def s_scores(R: np.ndarray, idx_r: np.ndarray, max_days: float = 30.0) -> tuple[np.ndarray, np.ndarray]:
    """s-scores and betas for a batch of windows.

    R: (M, N, W) asset returns, idx_r: (M, W) sector-index returns. Returns s (M, N), NaN where the residual
    does not revert fast enough, and beta (M, N).
    """
    Rm = R.mean(axis=-1)
    Im = idx_r.mean(axis=-1)
    dI = idx_r - Im[:, None]
    var_i = np.maximum((dI ** 2).sum(axis=-1), 1e-18)
    beta = np.einsum("mnw,mw->mn", R - Rm[..., None], dI) / var_i[:, None]
    a0 = Rm - beta * Im[:, None]
    e = R - a0[..., None] - beta[..., None] * idx_r[:, None, :]
    X = np.cumsum(e, axis=-1)
    x, y = X[..., :-1], X[..., 1:]
    xm, ym = x.mean(axis=-1), y.mean(axis=-1)
    dx = x - xm[..., None]
    b = (dx * (y - ym[..., None])).sum(axis=-1) / np.maximum((dx ** 2).sum(axis=-1), 1e-18)
    a = ym - b * xm
    zeta = y - a[..., None] - b[..., None] * x
    ok = (b > 0) & (b < np.exp(-1.0 / max_days))                 # kappa = -ln(b) * 252 > 252 / max_days
    bb = np.where(ok, b, 0.5)
    m = a / (1.0 - bb)
    sig = np.sqrt(np.maximum((zeta ** 2).mean(axis=-1) / (1.0 - bb ** 2), 1e-18))
    n_ok = ok.sum(axis=1, keepdims=True)
    m_bar = np.where(ok, m, 0.0).sum(axis=1, keepdims=True) / np.maximum(n_ok, 1)
    m_c = m - m_bar                                                            # centred, as in the paper
    s = (X[..., -1] - m_c) / sig                          # X at the window end is 0, so s = -m / sigma_eq
    return np.where(ok, s, np.nan), beta


def weights(prices: Prices, window: int = 60, s_open: float = 1.25, s_close_long: float = 0.50,
            s_close_short: float = 0.75, max_days: float = 30.0, chunk: int = 512) -> pd.DataFrame:
    close = closes(prices)
    R = simple_returns(close).to_numpy()
    T, N = R.shape
    window = max(int(round(window)), 10)
    avail = np.isfinite(R)
    n_avail = avail.sum(axis=1)
    sector = np.where(n_avail > 0, np.where(avail, R, 0.0).sum(axis=1) / np.maximum(n_avail, 1), np.nan)
    S = np.full((T, N), np.nan)
    B = np.zeros((T, N))
    if T >= window:
        Rw = sliding_window_view(np.nan_to_num(R), window, axis=0)            # (T-W+1, N, W)
        Iw = sliding_window_view(np.nan_to_num(sector), window, axis=0)            # (T-W+1, W)
        bad = sliding_window_view(~avail, window, axis=0).any(axis=-1)        # (T-W+1, N)
        bad |= sliding_window_view(~np.isfinite(sector), window, axis=0).any(axis=-1)[:, None]
        for c0 in range(0, Rw.shape[0], chunk):
            sl = slice(c0, min(c0 + chunk, Rw.shape[0]))
            s, beta = s_scores(Rw[sl], Iw[sl], max_days)
            S[window - 1 + sl.start: window - 1 + sl.stop] = np.where(bad[sl], np.nan, s)
            B[window - 1 + sl.start: window - 1 + sl.stop] = np.where(bad[sl], 0.0, beta)
    state = np.zeros(N)
    pos = np.zeros((T, N))
    for t in range(T):
        s = S[t]
        flat = state == 0
        with np.errstate(invalid="ignore"):
            state = np.where(flat & (s < -s_open), 1.0, np.where(flat & (s > s_open), -1.0, state))
            state = np.where((state == 1) & ~(s < -s_close_long), 0.0, state)     # close long once s > -0.50
            state = np.where((state == -1) & ~(s > s_close_short), 0.0, state)    # close short once s < +0.75
        state = np.where(np.isnan(s), 0.0, state)
        pos[t] = state
    live = avail | np.isfinite(close.to_numpy())
    n_live = np.maximum(live.sum(axis=1, keepdims=True), 1)
    hedge = (pos * B).sum(axis=1, keepdims=True) / N                              # beta dollars of the index
    w = pos / N - hedge * live / n_live
    return pd.DataFrame(w, index=close.index, columns=close.columns)


STRATEGY = Strategy(
    name="avellaneda-lee-stat-arb",
    firm="Avellaneda & Lee (NYU Courant)",
    paper="Avellaneda, Lee (2010), Statistical Arbitrage in the U.S. Equities Market, Quantitative Finance 10(7)",
    quote=("we consider the residuals, or idiosyncratic components of stock returns, and model them as a "
           "mean-reverting process"),
    params={"window": 60, "s_open": 1.25, "s_close_long": 0.50, "s_close_short": 0.75, "max_days": 30.0},
    fn=weights,
    rule=("Daily: 60-day regression on an equal-weight sector index, OU fit of the cumulative residual, "
          "s-score bands 1.25 / 0.50 / 0.75, only if kappa > 252/30. Long = buy $1/N, sell beta dollars of "
          "the index."),
    url="https://math.nyu.edu/~avellane/AvellanedaLeeStatArb071108.pdf",
    tune=("window", "s_open"),
    universe="stock",
    requires=need_symbols(3),
)
