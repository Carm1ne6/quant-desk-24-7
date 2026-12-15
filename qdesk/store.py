"""The desk's memory: plain JSON and JSONL files under one folder (default .desk/).

    decisions.jsonl   one line per agent decision (agent, action, details), append-only
    verdicts.jsonl    one line per gate / critic verdict, append-only
    fills.jsonl       paper fills (written by qdesk.broker)
    winners.json      the strategies currently approved for the paper book
    status.json       the latest status of every agent
    account.json      the paper account (written by qdesk.broker)
    briefs/           the Chief of Staff's briefs, one Markdown file each
    KILL              the kill switch file (qdesk.risk)

Everything is human-readable and safe to inspect while the desk runs. Writes of .json files are atomic.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pandas as pd


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_jsonable(x: Any) -> Any:
    """numpy / pandas / dataclass-ish values to plain JSON types (NaN and inf become None)."""
    if isinstance(x, dict):
        return {str(k): to_jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [to_jsonable(v) for v in x]
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        f = float(x)
        return f if math.isfinite(f) else None
    if isinstance(x, (pd.Timestamp, datetime, date)):
        return x.isoformat()
    if isinstance(x, pd.Series):
        return {str(k): to_jsonable(v) for k, v in x.items()}
    if isinstance(x, pd.DataFrame):
        return [to_jsonable(r) for r in x.reset_index().to_dict(orient="records")]
    if isinstance(x, np.ndarray):
        return [to_jsonable(v) for v in x.tolist()]
    if hasattr(x, "to_dict") and callable(x.to_dict):
        return to_jsonable(x.to_dict())
    return x


class Desk:
    """Read and write the desk's files. Cheap to create; holds no state besides the folder."""

    def __init__(self, root: str | Path = ".desk"):
        self.root = Path(root)

    def init(self) -> Desk:
        (self.root / "briefs").mkdir(parents=True, exist_ok=True)
        return self

    def path(self, name: str) -> Path:
        return self.root / name

    # ---- JSON
    def read_json(self, name: str, default: Any = None) -> Any:
        p = self.path(name)
        if not p.exists():
            return default
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return default

    def write_json(self, name: str, obj: Any) -> Path:
        p = self.path(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(to_jsonable(obj), indent=2, sort_keys=False), encoding="utf-8")
        tmp.replace(p)
        return p

    # ---- JSONL
    def append(self, name: str, record: dict[str, Any]) -> dict[str, Any]:
        """Append one record (an "at" timestamp is added when missing). Returns the stored record."""
        rec = {"at": now_iso(), **to_jsonable(record)}
        p = self.path(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        return rec

    def read_jsonl(self, name: str, limit: int | None = None) -> list[dict[str, Any]]:
        """All records, or the last `limit`. Broken lines are skipped."""
        p = self.path(name)
        if not p.exists():
            return []
        out = list(self._lines(p))
        return out[-limit:] if limit else out

    @staticmethod
    def _lines(p: Path) -> Iterator[dict[str, Any]]:
        with p.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue

    # ---- the desk's files
    def log_decision(self, agent: str, action: str, **details: Any) -> dict[str, Any]:
        return self.append("decisions.jsonl", {"agent": agent, "action": action, **details})

    def decisions(self, limit: int | None = None, agent: str | None = None) -> list[dict[str, Any]]:
        rows = self.read_jsonl("decisions.jsonl")
        if agent:
            rows = [r for r in rows if r.get("agent") == agent]
        return rows[-limit:] if limit else rows

    def log_verdict(self, verdict: Any) -> dict[str, Any]:
        """A GateReport, CriticReport or plain dict."""
        return self.append("verdicts.jsonl", to_jsonable(verdict))

    def verdicts(self, limit: int | None = None) -> list[dict[str, Any]]:
        return self.read_jsonl("verdicts.jsonl", limit)

    def winners(self) -> list[dict[str, Any]]:
        return self.read_json("winners.json", {}).get("winners", [])

    def set_winners(self, winners: list[dict[str, Any]]) -> Path:
        return self.write_json("winners.json", {"updated": now_iso(), "winners": winners})

    def status(self) -> dict[str, Any]:
        return self.read_json("status.json", {})

    def set_status(self, agent: str, **fields: Any) -> dict[str, Any]:
        st = self.status()
        st[agent] = {"at": now_iso(), **to_jsonable(fields)}
        self.write_json("status.json", st)
        return st

    def write_brief(self, text: str, name: str | None = None) -> Path:
        stamp = name or datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M")
        p = self.path("briefs") / f"{stamp}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def latest_brief(self) -> tuple[Path, str] | None:
        d = self.path("briefs")
        files = sorted(d.glob("*.md")) if d.exists() else []
        if not files:
            return None
        return files[-1], files[-1].read_text(encoding="utf-8")

    # ---- kill switch (same file the RiskOfficer uses)
    def killed(self) -> str | None:
        p = self.path("KILL")
        return (p.read_text(encoding="utf-8").strip() or "kill switch engaged") if p.exists() else None

    def kill(self, reason: str) -> Path:
        p = self.path("KILL")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{reason} ({now_iso()})\n", encoding="utf-8")
        return p

    def resume(self) -> bool:
        p = self.path("KILL")
        if p.exists():
            p.unlink()
            return True
        return False
