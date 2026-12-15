import numpy as np
import pandas as pd
import pytest

import qdesk.data as data
from qdesk.data import (
    DEFAULT_SYMBOLS,
    panel,
    parse_binance_klines,
    periods_per_year,
    planted_edges,
    synthetic_market,
    universe,
)


def test_synthetic_is_deterministic_and_seeded():
    a, b = synthetic_market(n_days=300), synthetic_market(n_days=300)
    for s in a:
        pd.testing.assert_frame_equal(a[s], b[s], obj=s)
    c = synthetic_market(n_days=300, seed=8)
    assert not np.allclose(a["TR1"]["close"], c["TR1"]["close"])


def test_synthetic_shape_and_ohlc_consistency(market):
    assert list(market) == list(DEFAULT_SYMBOLS)
    for df in market.values():
        assert list(df.columns) == ["open", "high", "low", "close", "volume"]
        assert isinstance(df.index, pd.DatetimeIndex) and len(df) == 2520
        assert df.notna().all().all()
        assert (df["high"] >= df[["open", "close"]].max(axis=1) - 1e-12).all()
        assert (df["low"] <= df[["open", "close"]].min(axis=1) + 1e-12).all()
        assert (df["close"] > 0).all()


def test_planted_labels_and_asset_classes(market):
    kinds = planted_edges(market)
    assert kinds["MKT"] == "market" and kinds["TR3"] == "trend" and kinds["MR2"] == "mean_reversion"
    assert kinds["NZ5"] == "noise"
    assert market["TR1"].attrs["asset_class"] == "future" and market["MR1"].attrs["asset_class"] == "stock"


def test_a_symbol_path_depends_only_on_seed_and_name(market):
    alone = synthetic_market(symbols=["TR1"])["TR1"]
    pd.testing.assert_frame_equal(alone, market["TR1"])


def test_universe_filter_keeps_untagged_and_falls_back(market):
    fut = universe(market, "future")
    assert set(fut) == {"MKT"} | {f"TR{i}" for i in range(1, 9)}
    stocks_only = {s: market[s] for s in ("MR1", "NZ1")}
    assert set(universe(stocks_only, "future")) == {"MR1", "NZ1"}          # nothing matches: keep all
    untagged = {"BTC": market["TR1"].copy()}
    untagged["BTC"].attrs = {}
    assert set(universe(untagged, "stock")) == {"BTC"}


def test_panel_and_periods_per_year(market):
    p = panel(market, "close")
    assert p.shape == (2520, len(market))
    assert periods_per_year(p.index) == 252
    assert periods_per_year(pd.date_range("2024-01-01", periods=100, freq="D")) == 365


def _kline(open_ms, close_ms, o, h, lo, c, v):
    return [open_ms, str(o), str(h), str(lo), str(c), str(v), close_ms, "0", 1, "0", "0", "0"]


def test_parse_binance_drops_the_open_candle():
    day = 86_400_000
    rows = [_kline(0, day - 1, 1, 2, 0.5, 1.5, 10), _kline(day, 2 * day - 1, 1.5, 2, 1, 1.8, 11)]
    df = parse_binance_klines(rows, now_ms=2 * day - 10)                       # second candle still open
    assert len(df) == 1 and df["close"].iloc[0] == 1.5
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]


def test_load_binance_pages_and_caches_without_network(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "CACHE_DIR", tmp_path)
    day = 86_400_000
    all_rows = [_kline(i * day, (i + 1) * day - 1, 1, 1, 1, 1 + i, 1) for i in range(1500)]
    calls = []

    class Resp:
        def __init__(self, rows):
            self.rows = rows

        def raise_for_status(self):
            pass

        def json(self):
            return self.rows

    class Session:
        def get(self, url, params, timeout):
            calls.append(dict(params))
            end = params.get("endTime")
            rows = [r for r in all_rows if end is None or r[0] <= end]
            return Resp(rows[-params["limit"]:])

    df = data.load_binance("BTCUSDT", limit=1200, session=Session())
    assert len(df) == 1200 and len(calls) == 2
    assert df.index.is_monotonic_increasing and df["close"].iloc[-1] == 1500
    again = data.load_binance("BTCUSDT", limit=1200, session=None)             # from the cache, no session
    assert len(again) == 1200


def test_synthetic_rejects_bad_input():
    with pytest.raises(ValueError):
        synthetic_market(n_days=5)
    with pytest.raises(ValueError):
        synthetic_market(n_days=100, symbols=["A", "A"])
