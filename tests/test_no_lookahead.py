"""Changing future prices must not change past weights, for every strategy in the registry."""

import numpy as np
import pytest

from qdesk.strategies import REGISTRY, coin_flip, peek_tomorrow, universe_for


def _with_vix(market):
    """Add a VIX-like series (vol points) so bollerslev-vrp has an implied-volatility input."""
    c = market["MKT"]["close"]
    rv = c.pct_change().rolling(21).std() * np.sqrt(252) * 100
    vix = (rv.bfill() * 1.15 + 2.0).to_frame("close")
    for f in ("open", "high", "low"):
        vix[f] = vix["close"]
    return {**market, "VIX": vix}


def _shock_future(prices, cut):
    """Multiply every price after `cut` by a random walk: the future changes, the past does not."""
    rng = np.random.default_rng(99)
    out = {}
    for s, df in prices.items():
        df = df.copy()
        after = df.index > cut
        k = np.exp(np.cumsum(rng.normal(0, 0.03, after.sum())))
        gap = np.exp(rng.normal(0, 0.02, after.sum()))                 # opens move differently from closes
        for f in ("open", "high", "low", "close"):
            if f in df:
                df.loc[after, f] = df.loc[after, f].to_numpy() * k * (gap if f == "open" else 1.0)
        if "volume" in df:
            df.loc[after, "volume"] = df.loc[after, "volume"].to_numpy() * 3.0
        df.attrs = dict(prices[s].attrs)
        out[s] = df
    return out


def _past_unchanged(strategy, prices):
    px = universe_for(strategy, prices)
    idx = next(iter(px.values())).index
    cut = idx[int(len(idx) * 0.8)]
    w0 = strategy.weights(px)
    w1 = strategy.weights(_shock_future(px, cut))
    return np.allclose(w0.loc[:cut].to_numpy(), w1.loc[:cut].to_numpy(), rtol=1e-9, atol=1e-12), w0


@pytest.mark.parametrize("name", list(REGISTRY))
def test_registry_strategy_has_no_lookahead(name, short_market):
    prices = _with_vix(short_market)
    ok, w = _past_unchanged(REGISTRY[name], prices)
    assert ok, f"{name}: past weights changed when only future prices changed"
    assert np.abs(w.to_numpy()).sum() > 0, f"{name}: never took a position, so the check would be empty"


def test_coin_flip_has_no_lookahead(short_market):
    assert _past_unchanged(coin_flip(3), short_market)[0]


def test_the_check_catches_the_planted_bug(short_market):
    assert not _past_unchanged(peek_tomorrow(), short_market)[0]


def _cut(prices, cut):
    out = {}
    for s, df in prices.items():
        d = df.loc[:cut].copy()
        d.attrs = dict(df.attrs)
        out[s] = d
    return out


@pytest.mark.parametrize("name", list(REGISTRY))
def test_registry_strategy_same_weights_when_the_future_is_cut_off(name, short_market):
    """The same row computed with and without the later data must match (catches whole-sample statistics)."""
    strategy = REGISTRY[name]
    px = universe_for(strategy, _with_vix(short_market))
    idx = next(iter(px.values())).index
    w_full = strategy.weights(px)
    for frac in (0.55, 0.9):
        cut = idx[int(len(idx) * frac)]
        w_cut = strategy.weights(_cut(px, cut))
        assert np.allclose(w_full.loc[:cut].to_numpy(), w_cut.loc[:cut].to_numpy(), rtol=1e-9, atol=1e-12), \
            f"{name}: weights up to {cut.date()} change when later prices are removed"


def test_vrp_reads_implied_vol_in_points_or_decimals_without_lookahead(short_market):
    """An 'iv' column in decimals and the same series in vol points give the same weights."""
    vrp = REGISTRY["bollerslev-vrp"]
    mkt = short_market["MKT"].copy()
    iv = (mkt["close"].pct_change().rolling(21).std() * np.sqrt(252)).bfill() * 1.15 + 0.02
    a = {"MKT": mkt.assign(iv=iv)}
    b = {"MKT": mkt.assign(iv=iv * 100.0)}
    assert np.allclose(vrp.weights(a).to_numpy(), vrp.weights(b).to_numpy())
