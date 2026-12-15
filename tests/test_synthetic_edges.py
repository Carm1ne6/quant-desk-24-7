"""The desk finds what was planted in the synthetic market and rejects what was not."""

import pytest

from qdesk import backtest, gate
from qdesk.data import synthetic_market
from qdesk.strategies import REGISTRY, coin_flip


def test_the_gate_finds_trend_and_mean_reversion_on_the_default_market(market):
    reports = {r.name: r for r in gate.gate_all(REGISTRY.values(), market)}
    survivors = {n for n, r in reports.items() if r.passed}
    assert {"aqr-century-trend", "pairs-trading-gatev", "avellaneda-lee-stat-arb"} <= survivors
    # nothing planted for these, so they must not survive
    for name in ("aqr-momentum-rank", "aqr-betting-against-beta", "worldquant-101"):
        assert not reports[name].passed, reports[name].verdict
    assert reports["bollerslev-vrp"].skipped                      # no implied volatility in a synthetic market


@pytest.mark.parametrize("seed", [7, 11, 13])
def test_trend_rules_see_the_trend_markets_not_the_noise(seed):
    m = synthetic_market(seed=seed)
    trend = {s: df for s, df in m.items() if s.startswith("TR")}
    noise = {s: df for s, df in m.items() if s.startswith("NZ")}
    for name in ("aqr-tsmom", "aqr-century-trend", "turtle-trading"):
        st = REGISTRY[name]
        s_trend = backtest.sharpe(backtest.run(st.weights(trend), trend).returns)
        s_noise = backtest.sharpe(backtest.run(st.weights(noise), noise).returns)
        assert s_trend > 0.8 and s_noise < 0.7 and s_trend > s_noise + 0.5, (name, seed, s_trend, s_noise)
        assert not gate.test_strategy(st, noise, n_trials=10).passed


@pytest.mark.parametrize("seed", [7, 11, 13])
def test_residual_rules_see_mean_reversion_not_noise(seed):
    m = synthetic_market(seed=seed)
    mr = {s: df for s, df in m.items() if s.startswith("MR")}
    noise = {s: df for s, df in m.items() if s.startswith("NZ")}
    for name in ("avellaneda-lee-stat-arb", "pairs-trading-gatev"):
        st = REGISTRY[name]
        s_mr = backtest.sharpe(backtest.run(st.weights(mr), mr, fee_bps=0, slip_bps=0).returns)
        s_noise = backtest.sharpe(backtest.run(st.weights(noise), noise, fee_bps=0, slip_bps=0).returns)
        assert s_mr > 1.5 and s_noise < 0.7, (name, seed, s_mr, s_noise)
        assert not gate.test_strategy(st, noise, n_trials=10).passed


@pytest.mark.parametrize("seed", range(4))
def test_coin_flips_die(market, seed):
    assert not gate.test_strategy(coin_flip(seed), market, n_trials=10).passed
