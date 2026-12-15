import numpy as np
import pandas as pd
import pytest

from qdesk.strategies import REGISTRY, NotApplicable, get, universe_for
from qdesk.strategies.base import past_return, rebalance_mask
from qdesk.strategies.thorp_kelly import kelly_bet
from qdesk.strategies.worldquant_101 import FORMULAS, alpha

REQUIRED = {"aqr-tsmom", "aqr-century-trend", "aqr-momentum-rank", "aqr-betting-against-beta",
            "avellaneda-lee-stat-arb", "pairs-trading-gatev", "worldquant-101", "bollerslev-vrp",
            "turtle-trading", "bridgewater-all-weather", "thorp-kelly-sizing"}


def test_registry_has_every_fund_strategy_with_its_paper():
    assert REQUIRED <= set(REGISTRY)
    for name, s in REGISTRY.items():
        assert s.name == name and s.firm and s.paper and s.rule and s.url.startswith("https://")
        assert s.quote and "\u2014" not in s.quote + s.rule + s.paper
        assert set(s.tune) <= set(s.params)
        assert s.describe()["name"] == name


def test_weights_shape_and_overrides(market):
    s = REGISTRY["aqr-tsmom"]
    px = universe_for(s, market)
    w = s.weights(px)
    assert list(w.columns) == list(px) and w.index.equals(next(iter(px.values())).index)
    assert w.notna().all().all()
    w6 = s.weights(px, lookback_days=182)
    assert not w6.equals(w)
    with pytest.raises(TypeError):
        s.weights(px, nonsense=1)
    with pytest.raises(KeyError):
        get("no-such-strategy")


def test_strategies_trade_their_papers_asset_class(market):
    assert set(universe_for(REGISTRY["aqr-tsmom"], market)) == {"MKT"} | {f"TR{i}" for i in range(1, 9)}
    stocks = universe_for(REGISTRY["aqr-betting-against-beta"], market)
    assert "MKT" in stocks and not any(s.startswith("TR") for s in stocks)  # keeps the market proxy it names
    assert set(universe_for(REGISTRY["bridgewater-all-weather"], market)) == set(market)


def test_bab_needs_a_market_proxy(market):
    stocks = {s: df for s, df in market.items() if s.startswith(("MR", "NZ"))}
    s = REGISTRY["aqr-betting-against-beta"]
    assert "market proxy" in s.applicable(stocks)
    with pytest.raises(NotApplicable):
        s.weights(stocks)


def test_vrp_runs_with_an_implied_vol_series(market):
    c = market["MKT"]["close"]
    iv = (c.pct_change().rolling(21).std() * np.sqrt(252) * 100).bfill() + 3.0
    prices = {"MKT": market["MKT"], "VIX": pd.DataFrame({"close": iv})}
    s = REGISTRY["bollerslev-vrp"]
    assert s.applicable(prices) is None
    w = s.weights(prices)
    assert set(np.unique(w["MKT"])) <= {0.0, 1.0} and (w["VIX"] == 0).all()   # vol indexes are never traded
    assert w["MKT"].sum() > 0


def test_worldquant_formulas_by_hand():
    idx = pd.bdate_range("2024-01-01", periods=12)
    d = {k: pd.DataFrame({"A": v}, index=idx) for k, v in {
        "open": np.linspace(10, 11, 12), "close": np.linspace(10.2, 11.5, 12),
        "high": np.linspace(10.5, 12, 12), "low": np.linspace(9.8, 10.8, 12),
        "volume": np.r_[1e6, 1.1e6, 1.05e6, np.full(9, 1.2e6)]}.items()}
    a101 = alpha(101, d)
    np.testing.assert_allclose(a101["A"], (d["close"]["A"] - d["open"]["A"]) / (d["high"]["A"] - d["low"]["A"] + 0.001))
    a12 = alpha(12, d)
    assert a12["A"].iloc[2] == pytest.approx(-1 * -1 * (d["close"]["A"].iloc[2] - d["close"]["A"].iloc[1]))
    assert FORMULAS[101] == "((close - open) / ((high - low) + .001))"


def test_kelly_bet_and_helpers():
    assert kelly_bet(0.55, 1.0) == pytest.approx(0.10)
    idx = pd.to_datetime(["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02", "2024-03-01"])
    assert rebalance_mask(idx, "M").tolist() == [True, False, True, False, True]
    close = pd.DataFrame({"A": [100.0, 110.0, 121.0]}, index=pd.to_datetime(["2024-01-01", "2024-01-31", "2024-03-01"]))
    r = past_return(close, 30)
    assert np.isnan(r["A"].iloc[0]) and r["A"].iloc[1] == pytest.approx(0.10) and r["A"].iloc[2] == pytest.approx(0.10)
