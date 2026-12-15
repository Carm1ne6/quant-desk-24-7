import pandas as pd
import pytest

from qdesk.risk import Limits, RiskOfficer, reduce_only, throttle


def curve(values, start="2024-03-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="D"), dtype=float)


def test_defaults_are_the_desk_limits():
    lim = Limits()
    assert (lim.max_dd, lim.daily_loss, lim.max_gross, lim.stale_hours) == (0.15, 0.02, 1.0, 72)


def test_throttle_math():
    assert throttle(0.0, 0.15) == 1.0
    assert throttle(0.075, 0.15) == pytest.approx(0.5)
    assert throttle(0.03, 0.15) == pytest.approx(0.8)
    assert throttle(0.15, 0.15) == 0.0
    assert throttle(0.30, 0.15) == 0.0


def test_reduce_only():
    assert reduce_only(0.5, 0.0) == 0.0          # no new position
    assert reduce_only(-0.2, 0.3) == 0.0         # no flip
    assert reduce_only(0.4, 0.3) == 0.3          # no adding
    assert reduce_only(0.1, 0.3) == 0.1          # shrinking is fine


def test_drawdown_throttles_without_halting(tmp_path):
    ro = RiskOfficer(root=tmp_path)
    eq = curve([100, 110, 103, 101.75])          # 7.5% below the 110 peak; today -1.2%, not a halt
    ok, m, reasons = ro.check(eq, {"A": 0.5}, eq.index[-1], now=eq.index[-1])
    assert ok and m == pytest.approx(0.5) and not ro.killed()
    assert any("drawdown 7.5%" in r for r in reasons)


def test_max_drawdown_flattens_and_engages_the_kill_switch(tmp_path):
    ro = RiskOfficer(root=tmp_path)
    eq = curve([100, 100, 90, 86, 85])           # 15% from the peak
    ok, m, reasons = ro.check(eq, {"A": 0.5}, eq.index[-1], now=eq.index[-1])
    assert not ok and m == 0.0
    assert (tmp_path / "KILL").exists() and "drawdown 15.0%" in ro.killed()
    assert ro.approve({"A": 0.5, "B": -0.2}, {"A": 0.5}, ok, m) == {"A": 0.0, "B": 0.0}
    assert ro.resume() and not ro.killed()


def test_daily_loss_halts_new_risk_but_allows_reducing(tmp_path):
    ro = RiskOfficer(root=tmp_path)
    eq = curve([100, 101, 98.9])                 # -2.08% since yesterday
    ok, m, reasons = ro.check(eq, {"A": 0.4}, eq.index[-1], now=eq.index[-1])
    assert not ok and any(r.startswith("HALT") for r in reasons)
    out = ro.approve({"A": 0.6, "B": 0.2, "C": 0.1}, {"A": 0.4, "C": 0.3}, ok, 1.0)
    assert out == {"A": 0.4, "B": 0.0, "C": 0.1}


def test_stale_prices_and_gross_cap(tmp_path):
    ro = RiskOfficer(root=tmp_path)
    eq = curve([100, 100.5])
    ok, _, reasons = ro.check(eq, {"A": 0.7, "B": -0.6}, "2024-03-01", now="2024-03-06")
    assert not ok and any(r.startswith("STALE") for r in reasons)
    assert any("gross 1.30" in r for r in reasons)
    out = ro.approve({"A": 0.8, "B": -0.8}, {}, True, 1.0)
    assert sum(abs(v) for v in out.values()) == pytest.approx(1.0)
    assert out["A"] == pytest.approx(0.5) and out["B"] == pytest.approx(-0.5)


def test_manual_kill_zeroes_everything(tmp_path):
    ro = RiskOfficer(root=tmp_path)
    ro.kill("operator")
    ok, m, reasons = ro.check(curve([100, 101]), {}, None)
    assert not ok and m == 0.0 and any("KILL SWITCH: operator" in r for r in reasons)
