"""Paper execution. There is no live-trading code in this project.

PaperBroker   built in: no account, no keys. Fills at the given price plus slippage, charges a fee,
              keeps the account in .desk/account.json and logs every fill to .desk/fills.jsonl.
AlpacaPaper   optional adapter for an Alpaca PAPER account. The base URL is fixed to
              https://paper-api.alpaca.markets and any other URL is refused. Keys come from the environment
              (ALPACA_API_KEY, ALPACA_SECRET_KEY), never from code or files.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

ALPACA_PAPER_URL = "https://paper-api.alpaca.markets"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso(at: Any) -> str:
    if at is None:
        return _now()
    return pd.Timestamp(at).isoformat()


@dataclass
class Fill:
    at: str
    symbol: str
    side: str           # "buy" | "sell"
    qty: float          # shares, always positive
    price: float        # fill price after slippage
    fee: float
    notional: float     # qty x price

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PaperBroker:
    """Rebalance to target weights at given prices. Long and short, fractional shares, no margin interest."""

    name = "paper"

    def __init__(self, cash: float = 10_000.0, root: str | Path | None = ".desk", fee_bps: float = 5.0,
                 slip_bps: float = 5.0, min_notional: float = 1.0):
        self.cash = float(cash)
        self.start_cash = float(cash)
        self.positions: dict[str, float] = {}
        self.last_prices: dict[str, float] = {}
        self.fee_bps, self.slip_bps = float(fee_bps), float(slip_bps)
        self.min_notional = float(min_notional)
        self.root = Path(root) if root is not None else None

    # ---- persistence
    @property
    def account_file(self) -> Path | None:
        return self.root / "account.json" if self.root else None

    @property
    def fills_file(self) -> Path | None:
        return self.root / "fills.jsonl" if self.root else None

    def save(self) -> None:
        if not self.root:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        doc = {"cash": self.cash, "start_cash": self.start_cash, "positions": self.positions,
               "last_prices": self.last_prices, "fee_bps": self.fee_bps, "slip_bps": self.slip_bps,
               "updated": _now()}
        tmp = self.account_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        tmp.replace(self.account_file)

    @classmethod
    def load(cls, root: str | Path = ".desk", cash: float = 10_000.0, **kwargs: Any) -> PaperBroker:
        """The account saved in root/account.json, or a fresh one with `cash`."""
        b = cls(cash=cash, root=root, **kwargs)
        f = b.account_file
        if f is not None and f.exists():
            doc = json.loads(f.read_text(encoding="utf-8"))
            b.cash = float(doc["cash"])
            b.start_cash = float(doc.get("start_cash", cash))
            b.positions = {k: float(v) for k, v in doc.get("positions", {}).items()}
            b.last_prices = {k: float(v) for k, v in doc.get("last_prices", {}).items()}
            b.fee_bps = float(doc.get("fee_bps", b.fee_bps))
            b.slip_bps = float(doc.get("slip_bps", b.slip_bps))
        return b

    # ---- read
    def equity(self, prices: Mapping[str, float] | None = None) -> float:
        px = {**self.last_prices, **{k: float(v) for k, v in dict(prices or {}).items()}}
        return self.cash + sum(q * px.get(s, 0.0) for s, q in self.positions.items())

    def weights(self, prices: Mapping[str, float] | None = None) -> dict[str, float]:
        px = {**self.last_prices, **{k: float(v) for k, v in dict(prices or {}).items()}}
        eq = self.equity(px)
        if eq <= 0:
            return {s: 0.0 for s in self.positions}
        return {s: q * px.get(s, 0.0) / eq for s, q in self.positions.items()}

    # ---- write
    def rebalance(self, target_weights: Mapping[str, float] | pd.Series, prices_open: Mapping[str, float] | pd.Series,
                  at: Any = None) -> list[Fill]:
        """Trade every position to target_weight x equity at prices_open (sells first). Returns the fills.

        Symbols held but missing from the targets are closed. Orders below min_notional are skipped.
        """
        px = {k: float(v) for k, v in dict(prices_open).items() if v is not None and float(v) > 0}
        self.last_prices.update(px)
        targets = {k: float(v) for k, v in dict(target_weights).items()}
        eq = self.equity(px)
        orders = []
        for sym in sorted(set(targets) | set(self.positions)):
            if sym not in px:
                continue                                    # no price, no trade
            want = targets.get(sym, 0.0) * eq / px[sym]
            delta = want - self.positions.get(sym, 0.0)
            if abs(delta) * px[sym] >= self.min_notional:
                orders.append((sym, delta))
        orders.sort(key=lambda o: o[1] > 0)                 # sells first
        fills = []
        stamp = _iso(at)
        for sym, delta in orders:
            side = "buy" if delta > 0 else "sell"
            price = px[sym] * (1.0 + (1 if delta > 0 else -1) * self.slip_bps / 1e4)
            qty = abs(delta)
            fee = qty * price * self.fee_bps / 1e4
            self.cash -= delta * price + fee
            q = self.positions.get(sym, 0.0) + delta
            if abs(q) * px[sym] < 1e-9:
                self.positions.pop(sym, None)
            else:
                self.positions[sym] = q
            fills.append(Fill(stamp, sym, side, qty, price, fee, qty * price))
        self._log(fills)
        self.save()
        return fills

    def mark(self, prices: Mapping[str, float] | pd.Series) -> float:
        """Update last prices (e.g. at the close) and return equity."""
        self.last_prices.update({k: float(v) for k, v in dict(prices).items() if v is not None})
        self.save()
        return self.equity()

    def _log(self, fills: list[Fill]) -> None:
        if not fills or not self.root:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        with self.fills_file.open("a", encoding="utf-8") as f:
            for x in fills:
                f.write(json.dumps({**x.to_dict(), "broker": self.name}) + "\n")


class AlpacaPaper:
    """Alpaca PAPER account adapter (pip install 'quant-desk-24-7[alpaca]').

    Paper only: the base URL is fixed. Keys are read from ALPACA_API_KEY and ALPACA_SECRET_KEY.
    `session` lets tests pass a fake HTTP session.
    """

    name = "alpaca_paper"

    def __init__(self, base_url: str = ALPACA_PAPER_URL, session: Any = None, root: str | Path | None = ".desk"):
        if base_url.rstrip("/") != ALPACA_PAPER_URL:
            raise ValueError(f"paper trading only: base_url must be {ALPACA_PAPER_URL}")
        key, secret = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_SECRET_KEY")
        if session is None and not (key and secret):
            raise RuntimeError("set ALPACA_API_KEY and ALPACA_SECRET_KEY (paper account keys) in the environment")
        if session is None:
            try:
                import requests
            except ImportError as e:  # pragma: no cover - depends on the environment
                raise ImportError("AlpacaPaper needs requests: pip install 'quant-desk-24-7[alpaca]'") from e
            session = requests.Session()
            session.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
        self.base_url = ALPACA_PAPER_URL
        self.http = session
        self.root = Path(root) if root is not None else None

    def _get(self, path: str) -> Any:
        r = self.http.get(self.base_url + path, timeout=20)
        r.raise_for_status()
        return r.json()

    def equity(self) -> float:
        return float(self._get("/v2/account")["equity"])

    def positions(self) -> dict[str, float]:
        return {p["symbol"]: float(p["qty"]) for p in self._get("/v2/positions")}

    def submit(self, symbol: str, qty: float, side: str) -> dict[str, Any]:
        if side not in ("buy", "sell"):
            raise ValueError("side must be 'buy' or 'sell'")
        body = {"symbol": symbol, "qty": f"{abs(qty):.6f}", "side": side, "type": "market", "time_in_force": "day"}
        r = self.http.post(self.base_url + "/v2/orders", json=body, timeout=20)
        r.raise_for_status()
        return r.json()

    def rebalance(self, target_weights: Mapping[str, float] | pd.Series, prices: Mapping[str, float] | pd.Series,
                  at: Any = None) -> list[Fill]:
        """Market orders on the paper account toward target weights (sizes from the latest equity)."""
        eq = self.equity()
        held = self.positions()
        px = {k: float(v) for k, v in dict(prices).items()}
        targets = {k: float(v) for k, v in dict(target_weights).items()}
        fills = []
        for sym in sorted(set(targets) | set(held)):
            if sym not in px or px[sym] <= 0:
                continue
            delta = targets.get(sym, 0.0) * eq / px[sym] - held.get(sym, 0.0)
            if abs(delta) * px[sym] < 1.0:
                continue
            side = "buy" if delta > 0 else "sell"
            order = self.submit(sym, abs(delta), side)
            price = float(order.get("filled_avg_price") or px[sym])
            fills.append(Fill(_iso(at), sym, side, abs(delta), price, 0.0, abs(delta) * price))
        if fills and self.root:
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / "fills.jsonl").open("a", encoding="utf-8") as f:
                for x in fills:
                    f.write(json.dumps({**x.to_dict(), "broker": self.name}) + "\n")
        return fills
