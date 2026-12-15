"""The TradingView receiver: schema and token checks, files on disk, status."""

import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone

import pytest

from qdesk import tradingview as tv

PACKET = {
    "schema": "gpt-6.3-astra/v1", "event": "LONG_SETUP", "symbol": "BINANCE:BTCUSDT.P", "timeframe": "60",
    "time": "2026-12-12T14:00:00Z", "regime": "TREND_UP", "candle": {"close": 104602.7},
    "scores": {"long": 86, "short": 0},
}


@pytest.fixture()
def server(tmp_path):
    srv = tv.make_server(tmp_path, host="127.0.0.1", port=0, token="s3cret", quiet=True)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", tmp_path
    srv.shutdown()
    srv.server_close()


def post(url, body):
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_good_packet_is_saved(server):
    base, folder = server
    code, body = post(f"{base}/webhook?token=s3cret", json.dumps(PACKET).encode())
    assert code == 200 and body["ok"]
    assert json.loads((folder / "latest.json").read_text())["symbol"] == "BINANCE:BTCUSDT.P"
    assert (folder / "latest" / "BINANCE_BTCUSDT.P_60.json").exists()
    assert len((folder / "history.jsonl").read_text().splitlines()) == 1


def test_bad_token_bad_schema_bad_json(server):
    base, folder = server
    assert post(f"{base}/webhook?token=wrong", json.dumps(PACKET).encode())[0] == 401
    assert post(f"{base}/webhook?token=s3cret", json.dumps({**PACKET, "schema": "x"}).encode())[0] == 400
    assert post(f"{base}/webhook?token=s3cret", b"{not json")[0] == 400
    assert post(f"{base}/other?token=s3cret", json.dumps(PACKET).encode())[0] == 404
    assert not (folder / "history.jsonl").exists()


def test_health(server):
    base, _ = server
    with urllib.request.urlopen(f"{base}/health", timeout=5) as r:
        assert r.status == 200


def test_status_summarizes_each_chart(tmp_path):
    tv.save_packet(tmp_path, {**PACKET, "_received_at": "2026-12-12T14:00:05+00:00"})
    tv.save_packet(tmp_path, {**PACKET, "symbol": "BINANCE:ETHUSDT.P", "_received_at": "2026-12-12T15:00:00+00:00"})
    st = tv.status(tmp_path, now=datetime(2026, 12, 12, 16, 0, tzinfo=timezone.utc))
    assert st["packets"] == 2
    assert len(st["charts"]) == 2
    btc = [c for c in st["charts"] if "BTC" in c["chart"]][0]
    assert btc["long_score"] == 86 and btc["regime"] == "TREND_UP"
    assert btc["age_hours"] == pytest.approx(2.0, abs=0.01)


def test_check_packet():
    assert tv.check_packet(PACKET) is None
    assert tv.check_packet([]) is not None
    assert tv.check_packet({**PACKET, "symbol": ""}) is not None


def test_empty_folder_status(tmp_path):
    assert tv.status(tmp_path / "none") == {"dir": str(tmp_path / "none"), "packets": 0, "charts": []}
