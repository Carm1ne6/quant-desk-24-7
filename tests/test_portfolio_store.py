import numpy as np
import pandas as pd
import pytest

from qdesk.portfolio import allocate, book, combine, kelly_fraction
from qdesk.store import Desk, to_jsonable


def _streams(seed=0, n=1500):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2018-01-01", periods=n)
    a = rng.normal(0.0004, 0.004, n)
    return pd.DataFrame({
        "trend": a,
        "trend-copy": a + rng.normal(0, 0.0008, n),                  # the same bet
        "carry": rng.normal(0.0003, 0.008, n),
        "arb": rng.normal(0.0002, 0.002, n),
    }, index=idx)


def test_correlated_strategies_merge_and_inverse_vol_orders_the_rest():
    R = _streams()
    alloc = allocate(R, target_vol=0.12, cap=10.0)                       # no cap: pure inverse vol
    assert alloc.merged == {"trend-copy": "trend"} or alloc.merged == {"trend": "trend-copy"}
    kept = alloc.weights[alloc.weights > 0]
    assert len(kept) == 3
    vols = R[kept.index].std()
    np.testing.assert_allclose((kept * vols) / (kept * vols).iloc[0], 1.0, rtol=1e-9)   # equal risk each
    assert alloc.est_vol == pytest.approx(0.12, rel=1e-6)                 # hits the volatility target


def test_cap_wins_over_the_vol_target():
    w = combine(_streams(), target_vol=0.12, cap=0.30)
    assert w.max() <= 0.30 + 1e-12 and (w >= 0).all()
    assert (w == 0).sum() == 1


def test_book_sums_strategy_rows_known_at_the_date():
    idx = pd.bdate_range("2024-01-01", periods=3)
    books = {"s1": pd.DataFrame({"A": [0.1, 0.2, 0.3], "B": [0.0, 0.0, -0.4]}, index=idx),
             "s2": pd.DataFrame({"A": [1.0, 1.0, 1.0]}, index=idx)}
    out = book({"s1": 0.5, "s2": 0.25}, books, at=idx[1])
    assert out.to_dict() == pytest.approx({"A": 0.5 * 0.2 + 0.25})
    last = book(pd.Series({"s1": 1.0, "s2": 0.0}), books)
    assert last.to_dict() == pytest.approx({"A": 0.3, "B": -0.4})


def test_kelly_fraction():
    r = pd.Series([0.01, -0.005, 0.002, 0.004] * 50)
    f_full = r.mean() / r.var()
    assert kelly_fraction(r, fraction=1.0, max_gross=1e9) == pytest.approx(f_full)
    assert kelly_fraction(r, fraction=0.25, max_gross=1.5) == pytest.approx(min(0.25 * f_full, 1.5))
    assert kelly_fraction(-r) == 0.0                                    # no bet without an edge


def test_desk_files_round_trip(tmp_path):
    d = Desk(tmp_path / ".desk").init()
    d.log_decision("validator", "approve", strategy="aqr-tsmom", sharpe=np.float64(1.234), ok=np.bool_(True))
    d.log_decision("risk", "throttle", m=0.5)
    rows = d.decisions()
    assert [r["agent"] for r in rows] == ["validator", "risk"] and rows[0]["sharpe"] == 1.234
    assert d.decisions(agent="risk")[0]["m"] == 0.5 and "at" in rows[0]
    d.log_verdict({"name": "x", "dsr": float("nan")})
    assert d.verdicts()[-1]["dsr"] is None
    d.set_winners([{"name": "aqr-century-trend", "weight": 0.3}])
    assert d.winners()[0]["name"] == "aqr-century-trend"
    d.set_status("scout", note="ok", when=pd.Timestamp("2024-01-02"))
    assert d.status()["scout"]["when"].startswith("2024-01-02")
    p = d.write_brief("# Brief\nall quiet\n", name="2024-01-02_0730")
    assert p.name == "2024-01-02_0730.md" and d.latest_brief()[1].startswith("# Brief")
    assert d.killed() is None and d.kill("test") and d.killed().startswith("test") and d.resume()
    with (tmp_path / ".desk" / "decisions.jsonl").open("a") as f:
        f.write("not json\n")
    assert len(d.decisions()) == 2                                       # a broken line is skipped


def test_to_jsonable_handles_numpy_and_pandas():
    out = to_jsonable({"a": np.int64(3), "b": np.array([1.5, np.inf]), "c": pd.Series({"x": 1.0})})
    assert out == {"a": 3, "b": [1.5, None], "c": {"x": 1.0}}
