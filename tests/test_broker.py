import json

import pytest

from qdesk.broker import ALPACA_PAPER_URL, AlpacaPaper, PaperBroker


def test_buy_from_cash(tmp_path):
    b = PaperBroker(cash=10_000, root=tmp_path, fee_bps=5, slip_bps=5)
    fills = b.rebalance({"A": 0.5}, {"A": 100.0}, at="2024-01-02")
    assert len(fills) == 1
    f = fills[0]
    assert f.side == "buy" and f.qty == pytest.approx(50.0)
    assert f.price == pytest.approx(100.05)                         # 5 bps slippage against us
    assert f.fee == pytest.approx(50 * 100.05 * 5e-4)
    assert b.cash == pytest.approx(10_000 - 50 * 100.05 - f.fee)
    assert b.positions == {"A": pytest.approx(50.0)}
    lines = (tmp_path / "fills.jsonl").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["symbol"] == "A"


def test_round_trip_costs_and_closing(tmp_path):
    b = PaperBroker(cash=10_000, root=tmp_path, fee_bps=5, slip_bps=5)
    b.rebalance({"A": 0.5, "B": -0.25}, {"A": 100.0, "B": 40.0})
    assert b.positions["B"] < 0                                     # shorts are allowed on paper
    b.rebalance({}, {"A": 100.0, "B": 40.0})                         # missing from targets -> closed
    assert b.positions == {}
    traded = (5_000 + 2_500) * 2
    assert b.equity() == pytest.approx(10_000 - traded * 10e-4, rel=1e-3)
    assert len((tmp_path / "fills.jsonl").read_text().splitlines()) == 4


def test_sells_go_first_and_small_orders_are_skipped(tmp_path):
    b = PaperBroker(cash=1_000, root=tmp_path, fee_bps=0, slip_bps=0, min_notional=5)
    b.rebalance({"A": 1.0}, {"A": 10.0})
    fills = b.rebalance({"A": 0.002, "B": 0.998}, {"A": 10.0, "B": 20.0})
    assert [f.side for f in fills] == ["sell", "buy"]
    assert b.rebalance({"A": 0.002, "B": 0.999}, {"A": 10.0, "B": 20.0}) == []   # $1 change < $5 minimum


def test_account_survives_a_restart(tmp_path):
    b = PaperBroker(cash=10_000, root=tmp_path)
    b.rebalance({"A": 0.3}, {"A": 50.0})
    b.mark({"A": 55.0})
    again = PaperBroker.load(tmp_path)
    assert again.cash == pytest.approx(b.cash) and again.positions == pytest.approx(b.positions)
    assert again.equity() == pytest.approx(b.equity())
    assert again.weights()["A"] == pytest.approx(b.positions["A"] * 55.0 / b.equity())


def test_alpaca_is_paper_only(monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    with pytest.raises(ValueError):
        AlpacaPaper(base_url="https://api.alpaca.markets", session=object())
    with pytest.raises(RuntimeError):
        AlpacaPaper()                                               # no keys in the environment


class FakeSession:
    def __init__(self):
        self.posted = []

    class R:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self.payload

    def get(self, url, timeout):
        assert url.startswith(ALPACA_PAPER_URL)
        if url.endswith("/v2/account"):
            return self.R({"equity": "10000"})
        return self.R([{"symbol": "SPY", "qty": "10"}])

    def post(self, url, json, timeout):
        assert url == ALPACA_PAPER_URL + "/v2/orders"
        self.posted.append(json)
        return self.R({"filled_avg_price": None})


def test_alpaca_paper_orders(tmp_path):
    s = FakeSession()
    a = AlpacaPaper(session=s, root=tmp_path)
    fills = a.rebalance({"QQQ": 0.2}, {"SPY": 500.0, "QQQ": 400.0})
    assert {f.symbol: f.side for f in fills} == {"QQQ": "buy", "SPY": "sell"}
    by = {p["symbol"]: p for p in s.posted}
    assert by["QQQ"]["qty"] == "5.000000" and by["SPY"]["qty"] == "10.000000"
    assert all(p["type"] == "market" for p in s.posted)
