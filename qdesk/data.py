"""Market data for the desk.

synthetic_market()   offline and deterministic. The demo and every test run on it.
load_binance()       public daily klines from data-api.binance.vision (no key), cached in .cache/
load_deribit_dvol()  Deribit's DVOL implied-volatility index for BTC or ETH (no key), cached in .cache/
load_yfinance()      Yahoo Finance via the optional yfinance package
panel()              one field of many frames as a dates x symbols DataFrame

Every frame has a timezone-naive DatetimeIndex (UTC dates for Binance and Deribit) and float columns
open, high, low, close, volume.

The synthetic market
--------------------
It is NOT market data. It is a one-factor market with three kinds of planted, known behaviour, so the
desk can be checked: a good research process should find the first two and reject the third.

    futures-like markets (attrs["asset_class"] = "future")
    MKT        the market factor itself: 6% drift, 16% volatility, slow stochastic volatility, fat tails
    TR1..TR8   TREND: low beta to MKT plus a persistent drift that wanders between up and down
               (AR(1), memory about one year, 28% annual standard deviation). Time-series momentum and
               breakout rules should work here.

    stocks (attrs["asset_class"] = "stock")
    MR1..MR6   MEAN REVERSION: beta about 1 to MKT plus an Ornstein-Uhlenbeck residual with a 4 to 8 day
               half-life. Residual (stat-arb) and pairs rules should work here.
    NZ1..NZ5   NOISE: beta to MKT plus white noise. Nothing to find.

Names decide the behaviour: a symbol starting with "TR" trends, "MR" mean-reverts, "MKT" is the market,
anything else is noise. Each symbol's path depends only on (seed, name), so subsets are reproducible.
Strategies run on the asset class their paper used (trend rules on futures, stock rules on stocks), see
qdesk.strategies.universe_for. The edges are planted on purpose and are stronger than real ones. A strategy
that survives here has shown that the engine can see an edge, not that the strategy makes money.
"""

from __future__ import annotations

import os
import time
import zlib
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
import pandas as pd

FIELDS = ("open", "high", "low", "close", "volume")
SYNTHETIC_START = "2015-01-02"
DEFAULT_SYMBOLS = (
    ["MKT"]
    + [f"TR{i}" for i in range(1, 9)]
    + [f"MR{i}" for i in range(1, 7)]
    + [f"NZ{i}" for i in range(1, 6)]
)
SYNTHETIC_NOTE = (
    "synthetic market with planted edges (trend in TR*, mean reversion in MR*, noise in NZ*); "
    "not market data, results only show that the machinery works"
)
BINANCE_URL = "https://data-api.binance.vision/api/v3/klines"
DERIBIT_DVOL_URL = "https://www.deribit.com/api/v2/public/get_volatility_index_data"
CACHE_DIR = Path(os.environ.get("QDESK_CACHE", ".cache"))

# planted-edge parameters (documented above; change them and the tests that check the planted edges)
_MKT_DRIFT, _MKT_VOL = 0.06, 0.16
_TREND_MEMORY_DAYS = 250.0        # AR(1) drift persistence
_TREND_DRIFT_SD = 0.28            # annualised standard deviation of the wandering drift
_MR_HALF_LIFE = (4.0, 8.0)        # days
_MR_RESID_SD = (0.025, 0.035)     # equilibrium standard deviation of the OU residual (log price)


# ----------------------------------------------------------------------------------------- synthetic
def planted_kind(symbol: str) -> str:
    """'market', 'trend', 'mean_reversion' or 'noise', from the symbol name (see the module docstring)."""
    s = symbol.upper()
    if s == "MKT":
        return "market"
    if s.startswith("TR"):
        return "trend"
    if s.startswith("MR"):
        return "mean_reversion"
    return "noise"


def asset_class(symbol: str) -> str:
    """'future' for the market and trend symbols, 'stock' for the rest (synthetic market convention)."""
    return "future" if planted_kind(symbol) in ("market", "trend") else "stock"


def planted_edges(prices: Mapping[str, pd.DataFrame]) -> dict[str, str]:
    """What was planted in each synthetic symbol: {symbol: kind}."""
    return {s: str(df.attrs.get("planted", planted_kind(s))) for s, df in prices.items()}


def _rng(seed: int, name: str) -> np.random.Generator:
    return np.random.default_rng([int(seed) & 0xFFFFFFFF, zlib.crc32(name.encode())])


def _fat_tails(rng: np.random.Generator, n: int, df: float = 5.0) -> np.ndarray:
    """Student-t shocks scaled to unit variance."""
    return rng.standard_t(df, n) / np.sqrt(df / (df - 2.0))


def _ar1(rng: np.random.Generator, n: int, phi: float, sd_stationary: float) -> np.ndarray:
    """AR(1) path x_t = phi x_{t-1} + e_t with the given stationary standard deviation, started at stationarity."""
    e = rng.standard_normal(n) * sd_stationary * np.sqrt(1.0 - phi * phi)
    x = np.empty(n)
    x[0] = rng.standard_normal() * sd_stationary
    # vectorised in blocks: x[b+k] = phi^k (x[b] + sum_{j<=k} e[b+j] phi^-j), block length keeps phi^-k finite
    block = max(1, min(n, int(30.0 / max(-np.log(phi), 1e-12))))
    b = 0
    while b < n - 1:
        k = np.arange(1, min(block, n - 1 - b) + 1)
        p = phi ** k
        x[b + k] = p * (x[b] + np.cumsum(e[b + k] / p))
        b += len(k)
    return x


def _market_factor(n: int, seed: int) -> np.ndarray:
    rng = _rng(seed, "__market_factor__")
    h = _ar1(rng, n, 0.98, 0.25)                       # log-volatility, slow
    vol_mult = np.exp(h - 0.25 ** 2)                    # E[vol_mult^2] = 1
    sd = _MKT_VOL / np.sqrt(252.0)
    return (_MKT_DRIFT / 252.0 - 0.5 * sd * sd) + sd * vol_mult * _fat_tails(rng, n)


def _ohlcv(rng: np.random.Generator, logret: np.ndarray, p0: float, day_sd: float) -> dict[str, np.ndarray]:
    n = len(logret)
    logret = logret.copy()
    logret[0] = 0.0
    close = p0 * np.exp(np.cumsum(logret))
    gap = 0.3 * logret + rng.normal(0.0, 0.15 * day_sd, n)        # part of the day's move happens overnight
    gap[0] = 0.0
    prev = np.concatenate([[close[0]], close[:-1]])
    open_ = prev * np.exp(gap)
    wick = np.abs(rng.normal(0.0, 0.5 * day_sd, (2, n)))
    high = np.maximum(open_, close) * np.exp(wick[0])
    low = np.minimum(open_, close) * np.exp(-wick[1])
    volume = np.round(1e6 * np.exp(rng.normal(0.0, 0.25, n)) * (1.0 + 25.0 * np.abs(logret)))
    return {"open": open_, "high": high, "low": low, "close": close, "volume": volume}


def synthetic_market(n_days: int = 2520, symbols: Iterable[str] | None = None,
                     seed: int = 7) -> dict[str, pd.DataFrame]:
    """A deterministic synthetic market: {symbol: daily OHLCV DataFrame} on business days from 2015-01-02.

    See the module docstring for what is planted where. `df.attrs["planted"]` names it per symbol.
    """
    if n_days < 30:
        raise ValueError("n_days must be at least 30")
    names = list(symbols) if symbols is not None else list(DEFAULT_SYMBOLS)
    if len(set(names)) != len(names):
        raise ValueError("symbols must be unique")
    idx = pd.bdate_range(SYNTHETIC_START, periods=n_days, name="date")
    f = _market_factor(n_days, seed)
    out: dict[str, pd.DataFrame] = {}
    for name in names:
        rng = _rng(seed, name)
        kind = planted_kind(name)
        if kind == "market":
            r, day_sd = f.copy(), _MKT_VOL / np.sqrt(252.0)
        elif kind == "trend":
            beta = rng.uniform(0.1, 0.4)
            idio_sd = rng.uniform(0.010, 0.014)
            drift = _ar1(rng, n_days, 1.0 - 1.0 / _TREND_MEMORY_DAYS, _TREND_DRIFT_SD / 252.0)
            r = beta * f + drift + idio_sd * _fat_tails(rng, n_days)
            day_sd = idio_sd
        elif kind == "mean_reversion":
            beta = rng.uniform(0.9, 1.1)
            half_life = rng.uniform(*_MR_HALF_LIFE)
            resid = _ar1(rng, n_days, float(np.exp(-np.log(2.0) / half_life)), rng.uniform(*_MR_RESID_SD))
            noise_sd = 0.004
            r = beta * f + np.diff(resid, prepend=resid[0]) + noise_sd * rng.standard_normal(n_days)
            day_sd = 0.012
        else:
            beta = rng.uniform(0.6, 1.4)
            idio_sd = rng.uniform(0.012, 0.020)
            r = beta * f + idio_sd * _fat_tails(rng, n_days)
            day_sd = idio_sd
        cols = _ohlcv(rng, r, float(rng.uniform(20.0, 200.0)), day_sd)
        df = pd.DataFrame(cols, index=idx, columns=list(FIELDS))
        df.attrs.update({"source": "synthetic", "planted": kind, "asset_class": asset_class(name), "seed": int(seed)})
        out[name] = df
    return out


# ----------------------------------------------------------------------------------------- helpers
def panel(frames: Mapping[str, pd.DataFrame], field: str = "close") -> pd.DataFrame:
    """One field of many frames, aligned on the union of their dates: a dates x symbols DataFrame."""
    cols = {s: df[field].astype(float) for s, df in frames.items() if field in df.columns}
    if not cols:
        return pd.DataFrame()
    out = pd.concat(cols, axis=1, sort=True).sort_index()
    out.columns = list(cols)
    return out


def universe(prices: Mapping[str, pd.DataFrame], asset_class: str | None) -> dict[str, pd.DataFrame]:
    """Frames tagged with this asset class (attrs["asset_class"]) plus untagged ones.

    asset_class None keeps everything. If nothing is tagged with the class, everything is kept, so real data
    (which carries no tag) is never filtered.
    """
    if asset_class is None:
        return dict(prices)
    keep = {s: df for s, df in prices.items() if df.attrs.get("asset_class", asset_class) == asset_class}
    return keep if keep else dict(prices)


def periods_per_year(index: pd.DatetimeIndex) -> int:
    """365 for markets that trade every day (crypto), 252 for business-day data."""
    if len(index) == 0:
        return 252
    weekend = float(np.mean(pd.DatetimeIndex(index).day_of_week >= 5))
    return 365 if weekend > 0.10 else 252


def _cache_path(name: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / name


def _fresh(path: Path, max_age_hours: float) -> bool:
    return path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600.0


def _requests():
    try:
        import requests
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("live data needs requests: pip install 'quant-desk-24-7[live]'") from e
    return requests


# ----------------------------------------------------------------------------------------- Binance
def parse_binance_klines(rows: list, now_ms: int | None = None) -> pd.DataFrame:
    """Binance kline rows -> OHLCV frame indexed by the candle's open time. Candles still open are dropped."""
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    closed = [r for r in rows if int(r[6]) < now_ms]
    if not closed:
        return pd.DataFrame(columns=list(FIELDS), index=pd.DatetimeIndex([], name="date"), dtype=float)
    a = np.array([[float(r[i]) for i in (1, 2, 3, 4, 5)] for r in closed])
    idx = pd.to_datetime([int(r[0]) for r in closed], unit="ms").rename("date")
    df = pd.DataFrame(a, index=idx, columns=list(FIELDS))
    return df[~df.index.duplicated(keep="last")].sort_index()


def load_binance(symbol: str = "BTCUSDT", interval: str = "1d", limit: int = 1500,
                 max_age_hours: float = 12.0, session=None) -> pd.DataFrame:
    """Closed candles from Binance's public market-data mirror (no key, no account), newest `limit` rows.

    Pages backwards 1000 candles at a time. The result is cached as CSV in .cache/ for `max_age_hours`.
    """
    path = _cache_path(f"binance_{symbol}_{interval}_{limit}.csv")
    if _fresh(path, max_age_hours):
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        df.index.name = "date"
        df.attrs.update({"source": "binance", "symbol": symbol})
        return df
    http = session or _requests()
    rows: list = []
    end: int | None = None
    while len(rows) < limit:
        params = {"symbol": symbol, "interval": interval, "limit": min(1000, limit - len(rows))}
        if end is not None:
            params["endTime"] = end
        r = http.get(BINANCE_URL, params=params, timeout=30)
        r.raise_for_status()
        page = r.json()
        if not page:
            break
        rows = page + rows
        end = int(page[0][0]) - 1
        if len(page) < params["limit"]:
            break
    df = parse_binance_klines(rows)
    df.to_csv(path)
    df.attrs.update({"source": "binance", "symbol": symbol})
    return df


# ----------------------------------------------------------------------------------------- Deribit DVOL
def load_deribit_dvol(currency: str = "BTC", days: int = 1500, max_age_hours: float = 12.0,
                      session=None) -> pd.DataFrame:
    """Deribit's DVOL index (30-day implied volatility, in vol points: 55.0 means 55%), daily OHLC.

    Use it as the implied-volatility input of the bollerslev-vrp strategy:
    prices["DVOL"] = load_deribit_dvol("BTC") next to prices["BTCUSDT"] = load_binance("BTCUSDT").
    """
    path = _cache_path(f"deribit_dvol_{currency}_{days}.csv")
    if _fresh(path, max_age_hours):
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        df.index.name = "date"
        df.attrs.update({"source": "deribit", "symbol": f"{currency}-DVOL", "kind": "vol_index"})
        return df
    http = session or _requests()
    end = int(time.time() * 1000)
    start = end - int(days) * 86_400_000
    rows: list = []
    for _ in range(20):
        params = {"currency": currency, "start_timestamp": start, "end_timestamp": end, "resolution": "1D"}
        r = http.get(DERIBIT_DVOL_URL, params=params, timeout=30)
        r.raise_for_status()
        res = r.json()["result"]
        rows.extend(res.get("data", []))
        cont = res.get("continuation")
        if not cont or int(cont) <= start:
            break
        end = int(cont)
    if not rows:
        raise RuntimeError(f"Deribit returned no DVOL data for {currency}")
    a = np.array([[float(x) for x in row[1:5]] for row in rows])
    idx = pd.to_datetime([int(row[0]) for row in rows], unit="ms").rename("date")
    df = pd.DataFrame(a, index=idx, columns=["open", "high", "low", "close"])
    df["volume"] = np.nan
    df = df[~df.index.duplicated(keep="last")].sort_index()
    today = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    df = df[df.index < today]                                       # today's value is still moving
    df.to_csv(path)
    df.attrs.update({"source": "deribit", "symbol": f"{currency}-DVOL", "kind": "vol_index"})
    return df


# ----------------------------------------------------------------------------------------- yfinance
def load_yfinance(tickers: str | Iterable[str], start: str = "2008-01-01", end: str | None = None,
                  max_age_hours: float = 12.0) -> dict[str, pd.DataFrame]:
    """Adjusted daily OHLCV from Yahoo Finance (optional extra: pip install 'quant-desk-24-7[live]').

    Returns {ticker: frame}. Tickers without data are left out. Cached as CSV in .cache/.
    """
    names = [tickers] if isinstance(tickers, str) else list(tickers)
    out: dict[str, pd.DataFrame] = {}
    todo = []
    for t in names:
        path = _cache_path(f"yf_{t.replace('^', '_')}_{start}_{end}.csv")
        if _fresh(path, max_age_hours):
            df = pd.read_csv(path, index_col=0, parse_dates=True)
            df.index.name = "date"
            out[t] = df
        else:
            todo.append(t)
    if todo:
        try:
            import yfinance as yf
        except ImportError as e:  # pragma: no cover - depends on the environment
            raise ImportError("load_yfinance needs yfinance: pip install 'quant-desk-24-7[live]'") from e
        for t in todo:
            raw = yf.download(t, start=start, end=end, auto_adjust=True, progress=False)
            if raw is None or raw.empty:
                continue
            if isinstance(raw.columns, pd.MultiIndex):
                level = 0 if "Close" in raw.columns.get_level_values(0) else 1
                raw.columns = raw.columns.get_level_values(level)
            df = raw.rename(columns=str.lower)
            df = df[[c for c in FIELDS if c in df.columns]].astype(float).dropna(subset=["close"])
            df.index = pd.DatetimeIndex(df.index).tz_localize(None)
            df.index.name = "date"
            df.to_csv(_cache_path(f"yf_{t.replace('^', '_')}_{start}_{end}.csv"))
            out[t] = df
    for t, df in out.items():
        df.attrs.update({"source": "yfinance", "symbol": t})
    return {t: out[t] for t in names if t in out}


def describe(prices: Mapping[str, pd.DataFrame]) -> str:
    """One line about a price set: how many symbols, which dates, and where it came from."""
    if not prices:
        return "no prices"
    idx = panel(prices).index
    sources = sorted({str(df.attrs.get("source", "user")) for df in prices.values()})
    return (f"{len(prices)} symbols, {len(idx)} days {idx[0].date()}..{idx[-1].date()}, "
            f"source: {', '.join(sources)}")
