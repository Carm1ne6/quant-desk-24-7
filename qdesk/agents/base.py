"""What every agent shares: the tick context, market loading and the files on the desk.

Every agent is a module with ``tick(desk, ctx) -> dict``. A tick reads files, does its math, writes its
own state file (``.desk/state/<agent>.json``) and appends one line to ``.desk/decisions.jsonl``. Agents
talk to each other only through these files, so any decision can be checked afterwards.
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from .. import data as qdata
from ..config import Settings
from ..store import Desk

_LOCK = threading.RLock()

AGENT_NAMES = ("scout", "researcher", "validator", "portfolio", "risk", "execution", "chief")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(t: datetime | pd.Timestamp | None) -> str | None:
    if t is None:
        return None
    ts = pd.Timestamp(t)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return ts.isoformat(timespec="seconds")


@dataclass
class Context:
    """Everything a tick needs besides the desk files."""

    settings: Settings
    now: datetime | None = None  # None: the wall clock; synthetic data uses its own last bar
    echo: Callable[[str], None] = lambda s: None
    _prices: dict[str, pd.DataFrame] | None = field(default=None, repr=False)

    def prices(self, refresh: bool = False) -> dict[str, pd.DataFrame]:
        if self._prices is None or refresh:
            self._prices = load_market(self.settings)
        return self._prices

    def clock(self) -> datetime:
        """Wall clock, or the synthetic market's last bar when the desk runs on synthetic data."""
        if self.now is not None:
            return self.now
        if self.settings.source == "synthetic":
            last = max(df.index[-1] for df in self.prices().values())
            ts = pd.Timestamp(last)
            ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
            return (ts + pd.Timedelta(days=1)).to_pydatetime()      # the moment the newest daily bar closed
        return utcnow()


def load_market(s: Settings) -> dict[str, pd.DataFrame]:
    """Daily OHLCV per symbol from the configured source."""
    if s.source == "synthetic":
        return qdata.synthetic_market(seed=s.seed)
    if s.source == "binance":
        syms = s.symbols or ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]
        return {sym: qdata.load_binance(sym, interval=s.interval) for sym in syms}
    if s.source == "yfinance":
        syms = s.symbols or ["SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "GLD", "DBC"]
        return qdata.load_yfinance(syms)
    raise ValueError(f"unknown source {s.source!r}")


def open_desk(s: Settings) -> Desk:
    return Desk(root=s.root)


# ---------------------------------------------------------------- files

def root(desk: Desk) -> Path:
    return Path(desk.root)


def save_state(desk: Desk, agent: str, obj: dict[str, Any]) -> Path:
    p = root(desk) / "state" / f"{agent}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{threading.get_ident()}.tmp")      # one temp file per thread
    tmp.write_text(json.dumps(clean(obj), indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


def load_state(desk: Desk, agent: str) -> dict[str, Any] | None:
    p = root(desk) / "state" / f"{agent}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def decide(desk: Desk, agent: str, summary: str, **data: Any) -> dict[str, Any]:
    """Append one decision line to decisions.jsonl (agent, action, details) and return it."""
    with _LOCK:
        return desk.log_decision(agent, summary, **clean(data))


def read_jsonl(desk: Desk, name: str, last: int | None = None) -> list[dict[str, Any]]:
    return desk.read_jsonl(name, last)


def clean(o: Any) -> Any:
    """Make numpy / pandas values JSON-safe; NaN and inf become None."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (pd.Timestamp, datetime)):
        return iso(o)
    return o


def fnum(x: Any, nd: int = 2) -> float | None:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, nd)


ALERT_WORDS = ("HALT", "STALE", "stale data", "gross")
DRAWDOWN_ALERT = 1 / 3          # alert once the drawdown passes a third of the limit (5% of 15%)


def alerts(risk_state: dict[str, Any] | None, drawdown: float | None, max_dd: float) -> list[str]:
    """The Risk Officer's reasons worth a human's attention: halts, stale data, a gross cut, and a drawdown
    past a third of the limit. A drawdown of a few basis points is not an alert.

    The kill switch is left out on purpose: the saved risk state can be older than a `qdesk resume`, so the
    callers read the live .desk/KILL file instead (RiskOfficer.killed()).
    """
    out = [r for r in (risk_state or {}).get("reasons", []) or []
           if any(w in r for w in ALERT_WORDS) and not r.startswith("KILL SWITCH")]
    if drawdown is not None and max_dd > 0 and float(drawdown) >= DRAWDOWN_ALERT * max_dd:
        out.append(f"drawdown {float(drawdown):.1%} (limit {max_dd:.0%}, positions are being cut)")
    return out

