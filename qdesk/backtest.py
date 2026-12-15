"""Vectorised daily backtest with honest timing and costs.

Timing (no look-ahead by construction)
    A weight row dated t is decided with data up to the CLOSE of t. It is filled at the OPEN of day t+lag
    (lag=1: the next session) and held until the next fill. A frame without an "open" column is filled at
    the close of day t+lag instead. lag must be at least 1.

Returns
    Day s has two legs: overnight (close s-1 -> open s) on the weights held before the fill, intraday
    (open s -> close s) on the weights after it. Weights drift with prices between fills; the trade at each
    open is the gap between the drifted weights and the targets.

Costs
    (fee_bps + slip_bps) per unit of traded notional, every fill, charged at the open. Defaults 5 + 5 bps.

A trade is an order that opens or closes a position, or moves it by at least `min_trade` of equity (1%).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

import numpy as np
import pandas as pd

from .data import panel, periods_per_year


@dataclass
class Result:
    returns: pd.Series                  # net daily returns, from the first day with a position
    equity: pd.Series                   # growth of 1.0
    trades: int                         # orders that open, close, or move a position by >= min_trade
    turnover: float                     # traded notional per year, as a multiple of equity
    gross: pd.Series = field(repr=False, default_factory=lambda: pd.Series(dtype=float))
    costs: pd.Series = field(repr=False, default_factory=lambda: pd.Series(dtype=float))
    positions: pd.DataFrame = field(repr=False, default_factory=pd.DataFrame)
    pnl_by_symbol: pd.Series = field(repr=False, default_factory=lambda: pd.Series(dtype=float))
    periods_per_year: int = 252

    def metrics(self) -> dict[str, float]:
        out = metrics(self.returns, self.periods_per_year)
        out.update(trades=float(self.trades), turnover=float(self.turnover))
        return out


def metrics(returns: pd.Series, ppy: int | None = None) -> dict[str, float]:
    """sharpe, cagr, vol, max_dd (a positive fraction), hit_rate, n_days. Sharpe and vol are annualised."""
    r = pd.Series(returns, dtype=float).dropna()
    n = len(r)
    if ppy is None:
        ppy = periods_per_year(r.index) if isinstance(r.index, pd.DatetimeIndex) else 252
    out = dict(sharpe=np.nan, cagr=np.nan, vol=np.nan, max_dd=np.nan, hit_rate=np.nan, n_days=float(n))
    if n < 2:
        return out
    sd = float(r.std(ddof=1))
    eq = np.cumprod(1.0 + r.to_numpy())
    peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]
    active = r[r != 0]
    out.update(
        sharpe=float(r.mean() / sd * np.sqrt(ppy)) if sd > 1e-15 else 0.0,
        cagr=float(eq[-1] ** (ppy / n) - 1.0) if eq[-1] > 0 else -1.0,
        vol=sd * float(np.sqrt(ppy)),
        max_dd=float(np.max(1.0 - eq / peak)),
        hit_rate=float((active > 0).mean()) if len(active) else 0.0,
    )
    return out


def sharpe(returns: pd.Series, ppy: int | None = None) -> float:
    """Annualised Sharpe ratio (0 risk-free rate). NaN for fewer than 2 observations."""
    return metrics(returns, ppy)["sharpe"]


def _opens(prices: Mapping[str, pd.DataFrame], close: pd.DataFrame) -> pd.DataFrame:
    """Open prices aligned to the closes; the close stands in where a frame has no open."""
    f = panel(prices, "open").reindex(index=close.index, columns=close.columns)
    return f.where(f.notna(), close)


def run(weights: pd.DataFrame, prices: Mapping[str, pd.DataFrame], fee_bps: float = 5.0, slip_bps: float = 5.0,
        lag: int = 1, min_trade: float = 0.01) -> Result:
    """Backtest target weights on daily prices. See the module docstring for timing and costs."""
    if int(lag) != lag or lag < 1:
        raise ValueError("lag must be an integer >= 1: a signal from the close of t trades at t+1 or later")
    lag = int(lag)
    close = panel(prices, "close")
    if close.empty:
        raise ValueError("no prices")
    close = close.ffill()
    open_ = _opens(prices, close)
    idx, cols = close.index, list(close.columns)
    ppy = periods_per_year(idx)

    W = weights.reindex(columns=cols).astype(float).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    W = W[~W.index.duplicated(keep="last")].sort_index()
    W = W.reindex(idx, method="ffill").fillna(0.0)
    W = W.where(close.notna(), 0.0)                                   # nothing before an asset has a price
    H = W.shift(lag).fillna(0.0).to_numpy()                           # weights held after the fill of day s

    cl, op = close.to_numpy(), open_.to_numpy()
    prev_c = np.vstack([np.full((1, len(cols)), np.nan), cl[:-1]])
    g = np.nan_to_num(op / prev_c - 1.0)                              # overnight
    i = np.nan_to_num(cl / op - 1.0)                                  # intraday

    H_prev = np.vstack([np.zeros((1, len(cols))), H[:-1]])
    i_prev = np.vstack([np.zeros((1, len(cols))), i[:-1]])
    D_prev = np.maximum(1.0 + (H_prev * i_prev).sum(axis=1), 1e-9)
    w_close = H_prev * (1.0 + i_prev) / D_prev[:, None]               # drifted weights at yesterday's close
    G = np.maximum(1.0 + (w_close * g).sum(axis=1), 1e-9)              # overnight growth
    w_pre = w_close * (1.0 + g) / G[:, None]                          # drifted weights at today's open
    traded = np.abs(H - w_pre).sum(axis=1)
    cost = traded * (fee_bps + slip_bps) / 1e4
    D = np.maximum(1.0 + (H * i).sum(axis=1), 1e-9)                    # intraday growth
    gross = G * D - 1.0
    net = G * (1.0 - cost) * D - 1.0

    live = np.flatnonzero(np.abs(H).sum(axis=1) > 0)
    start = int(live[0]) if len(live) else len(idx)
    sl = slice(start, None)
    net_s = pd.Series(net[sl], index=idx[sl], name="returns")
    years = max(len(net_s) / ppy, 1e-9)
    dH = np.abs(H - H_prev)
    opened_or_closed = (H == 0) != (H_prev == 0)
    flipped = np.sign(H) * np.sign(H_prev) < 0
    n_trades = int(((dH >= min_trade) | opened_or_closed | flipped)[sl].sum())
    contrib = (w_close * g + H * i)[sl].sum(axis=0)
    return Result(
        returns=net_s,
        equity=(1.0 + net_s).cumprod().rename("equity"),
        trades=n_trades,
        turnover=float(traded[sl].sum() / years),
        gross=pd.Series(gross[sl], index=idx[sl], name="gross"),
        costs=pd.Series((gross - net)[sl], index=idx[sl], name="costs"),
        positions=pd.DataFrame(H[sl], index=idx[sl], columns=cols),
        pnl_by_symbol=pd.Series(contrib, index=cols, name="pnl"),
        periods_per_year=ppy,
    )
