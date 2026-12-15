import numpy as np
import pandas as pd
import pytest

from qdesk import backtest
from qdesk.backtest import metrics, run


def _px(close, open_=None):
    idx = pd.bdate_range("2021-01-04", periods=len(close))
    df = pd.DataFrame({"close": np.asarray(close, float)}, index=idx)
    if open_ is not None:
        df.insert(0, "open", np.asarray(open_, float))
    return df


CLOSE = [100, 102, 101, 104, 103]
OPEN = [100, 101, 103, 102, 104]


def test_signal_at_close_fills_at_next_open_with_costs():
    prices = {"A": _px(CLOSE, OPEN)}
    w = pd.DataFrame({"A": 1.0}, index=prices["A"].index)
    res = run(w, prices, fee_bps=5, slip_bps=5)
    expected = [0.999 * 102 / 101 - 1, 101 / 102 - 1, 104 / 101 - 1, 103 / 104 - 1]
    np.testing.assert_allclose(res.returns.to_numpy(), expected, rtol=0, atol=1e-12)
    assert res.returns.index[0] == prices["A"].index[1]           # first P&L day is the day after the signal
    assert res.trades == 1
    np.testing.assert_allclose(res.costs.iloc[0], 1 - 0.999 * 102 / 101 + (102 / 101 - 1), atol=1e-12)


def test_lag_two_waits_one_more_day():
    prices = {"A": _px(CLOSE, OPEN)}
    w = pd.DataFrame({"A": 1.0}, index=prices["A"].index)
    res = run(w, prices, fee_bps=0, slip_bps=0, lag=2)
    assert res.returns.index[0] == prices["A"].index[2]
    np.testing.assert_allclose(res.returns.iloc[0], 101 / 103 - 1, atol=1e-12)


def test_close_only_frames_fill_at_the_next_close():
    prices = {"A": _px(CLOSE)}
    w = pd.DataFrame({"A": 1.0}, index=prices["A"].index)
    res = run(w, prices, fee_bps=0, slip_bps=0)
    np.testing.assert_allclose(res.returns.to_numpy(), [0.0, 101 / 102 - 1, 104 / 101 - 1, 103 / 104 - 1], atol=1e-12)


def test_drifting_weights_match_a_share_by_share_simulation():
    rng = np.random.default_rng(0)
    n = 300
    closes = {s: 50 * np.exp(np.cumsum(rng.normal(0, 0.02, n))) for s in "AB"}
    opens = {s: closes[s] * np.exp(rng.normal(0, 0.005, n)) for s in "AB"}
    prices = {s: _px(closes[s], opens[s]) for s in "AB"}
    idx = prices["A"].index
    target = {"A": 0.6, "B": -0.3}
    w = pd.DataFrame(target, index=idx)
    res = run(w, prices, fee_bps=0, slip_bps=0)
    cash, shares, eq = 1.0, {"A": 0.0, "B": 0.0}, []
    for t in range(1, n):
        e_open = cash + sum(shares[s] * opens[s][t] for s in "AB")
        for s in "AB":                                            # rebalance at the open
            new = target[s] * e_open / opens[s][t]
            cash -= (new - shares[s]) * opens[s][t]
            shares[s] = new
        eq.append(cash + sum(shares[s] * closes[s][t] for s in "AB"))
    np.testing.assert_allclose(res.equity.to_numpy(), eq, rtol=1e-10)


def test_future_prices_do_not_change_past_returns():
    rng = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 200)))
    prices = {"A": _px(close, close * 1.001)}
    w = pd.DataFrame({"A": np.sign(rng.normal(size=200))}, index=prices["A"].index)
    base = run(w, prices).returns
    shocked = prices["A"].copy()
    shocked.iloc[150:] *= 1.5
    after = run(w, {"A": shocked}).returns
    pd.testing.assert_series_equal(base.iloc[:148], after.iloc[:148])


def test_lag_below_one_is_refused():
    prices = {"A": _px(CLOSE, OPEN)}
    w = pd.DataFrame({"A": 1.0}, index=prices["A"].index)
    with pytest.raises(ValueError):
        run(w, prices, lag=0)


def test_metrics_by_hand():
    r = pd.Series([0.01, -0.02, 0.03, 0.0, -0.01], index=pd.bdate_range("2021-01-04", periods=5))
    m = metrics(r)
    assert m["n_days"] == 5
    np.testing.assert_allclose(m["sharpe"], r.mean() / r.std() * np.sqrt(252))
    eq = np.cumprod(1 + r.to_numpy())
    np.testing.assert_allclose(m["max_dd"], 1 - eq[1] / eq[0])           # 1.01 -> 0.9898
    np.testing.assert_allclose(m["hit_rate"], 2 / 4)
    np.testing.assert_allclose(m["cagr"], eq[-1] ** (252 / 5) - 1)


def test_weights_on_monthly_rows_are_held_and_missing_symbols_are_flat():
    idx = pd.bdate_range("2021-01-04", periods=40)
    prices = {"A": _px(np.linspace(100, 120, 40), np.linspace(100, 120, 40)),
              "B": _px(np.linspace(50, 40, 40), np.linspace(50, 40, 40))}
    w = pd.DataFrame({"A": [0.5]}, index=[idx[0]])                        # one row, no column for B
    res = run(w, prices, fee_bps=0, slip_bps=0)
    assert (res.positions["A"] > 0).all() and (res.positions["B"] == 0).all()
    assert backtest.sharpe(res.returns) > 0
