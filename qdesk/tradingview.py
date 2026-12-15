"""TradingView webhook receiver for ``gpt-6.3-astra/v1`` packets (standard library only).

The packet format comes from roan-maverick/tradingview-indicator-for-GPT-6.3-ASTRA (MIT): the Pine
indicator sends one JSON packet per closed candle. This receiver checks the schema and an optional
shared token, then saves the packet where the desk can read it::

    <dir>/latest.json                    newest packet from any chart
    <dir>/latest/<SYMBOL>_<TF>.json      newest packet per chart
    <dir>/history.jsonl                  every packet, one per line

The Market Scout reads these files as context. A packet is never an order: nothing here trades.

    qdesk packets serve --port 8080 --token CHANGE_ME
    qdesk packets                        # what has arrived so far
"""

from __future__ import annotations

import hmac
import json
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

SCHEMA = "gpt-6.3-astra/v1"
MAX_BODY = 64 * 1024
_LOCK = threading.Lock()


def safe_name(text: str) -> str:
    """Turn 'BINANCE:BTCUSDT.P_60' into a safe file name."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text)[:80] or "unknown"


def check_packet(packet: Any) -> str | None:
    """Return None if the packet is acceptable, else the reason it is not."""
    if not isinstance(packet, dict):
        return "packet must be a JSON object"
    if packet.get("schema") != SCHEMA:
        return f"expected schema {SCHEMA}"
    for key in ("symbol", "timeframe"):
        if not isinstance(packet.get(key), (str, int)) or str(packet.get(key)).strip() == "":
            return f"missing field: {key}"
    return None


def save_packet(out_dir: str | Path, packet: dict[str, Any]) -> Path:
    """Write the packet to latest.json, latest/<chart>.json and history.jsonl. Returns the per-chart path."""
    out = Path(out_dir)
    with _LOCK:
        (out / "latest").mkdir(parents=True, exist_ok=True)
        chart = safe_name(f"{packet.get('symbol', 'unknown')}_{packet.get('timeframe', 'na')}")
        text = json.dumps(packet, indent=2)
        (out / "latest.json").write_text(text, encoding="utf-8")
        per_chart = out / "latest" / f"{chart}.json"
        per_chart.write_text(text, encoding="utf-8")
        with (out / "history.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(packet, separators=(",", ":")) + "\n")
    return per_chart


def make_handler(out_dir: str | Path, token: str = "", quiet: bool = False) -> type[BaseHTTPRequestHandler]:
    """Build a request handler class bound to one output folder and token."""
    folder = Path(out_dir)

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code: int, message: str) -> None:
            body = json.dumps({"ok": code == 200, "message": message}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 (http.server naming)
            if urlparse(self.path).path == "/health":
                self._reply(200, "qdesk TradingView receiver is running")
            else:
                self._reply(404, "not found")

        def do_POST(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            if url.path != "/webhook":
                return self._reply(404, "not found")
            if token:
                given = parse_qs(url.query).get("token", [""])[0]
                if not hmac.compare_digest(given.encode(), token.encode()):
                    return self._reply(401, "bad token")
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY:
                return self._reply(400, "empty or oversized body")
            raw = self.rfile.read(length)
            try:
                packet = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                return self._reply(400, "body is not valid JSON")
            problem = check_packet(packet)
            if problem:
                return self._reply(400, problem)
            packet["_received_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            save_packet(folder, packet)
            if not quiet:
                print(f"[{packet['_received_at']}] {packet.get('symbol')} {packet.get('timeframe')} "
                      f"{packet.get('event', '?')} {packet.get('state_code', '')}", flush=True)
            return self._reply(200, "saved")

        def log_message(self, *args: Any) -> None:  # keep the console clean
            pass

    return Handler


def make_server(out_dir: str | Path, host: str = "127.0.0.1", port: int = 8080, token: str = "",
                quiet: bool = False) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(out_dir, token, quiet))


def serve(out_dir: str | Path, host: str = "127.0.0.1", port: int = 8080, token: str = "") -> None:
    """Run the receiver until Ctrl+C."""
    if not token:
        print("WARNING: no --token set. Anyone who finds your URL can post packets.")
    server = make_server(out_dir, host, port, token)
    print(f"Listening on http://{host}:{server.server_address[1]}/webhook  (saving to {Path(out_dir).resolve()})")
    print("TradingView only posts to ports 80 and 443 over HTTPS: put a tunnel in front, for example")
    print(f"  cloudflared tunnel --url http://localhost:{server.server_address[1]}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nreceiver stopped")
    finally:
        server.server_close()


def status(out_dir: str | Path, now: datetime | None = None) -> dict[str, Any]:
    """Summary of what has arrived: count, newest packet and the newest packet per chart with its age."""
    folder = Path(out_dir)
    now = now or datetime.now(timezone.utc)
    hist = folder / "history.jsonl"
    count = 0
    if hist.exists():
        with hist.open(encoding="utf-8") as f:
            count = sum(1 for line in f if line.strip())
    charts: list[dict[str, Any]] = []
    latest_dir = folder / "latest"
    if latest_dir.is_dir():
        for p in sorted(latest_dir.glob("*.json")):
            try:
                pk = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            charts.append(summarize(pk, now))
    return {"dir": str(folder), "packets": count, "charts": charts}


def summarize(pk: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """One chart's newest packet in a few fields."""
    now = now or datetime.now(timezone.utc)
    age_h = None
    stamp = pk.get("_received_at") or pk.get("time")
    if isinstance(stamp, str):
        try:
            t = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=timezone.utc)
            age_h = round((now - t).total_seconds() / 3600, 2)
        except ValueError:
            age_h = None
    scores = pk.get("scores") or {}
    return {
        "chart": f"{pk.get('symbol')} {pk.get('timeframe')}",
        "event": pk.get("event"),
        "regime": pk.get("regime"),
        "long_score": scores.get("long"),
        "short_score": scores.get("short"),
        "close": (pk.get("candle") or {}).get("close"),
        "time": pk.get("time"),
        "age_hours": age_h,
    }
