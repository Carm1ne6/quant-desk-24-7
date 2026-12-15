"""The strategy ledger: ``winners.json`` holds each strategy's status, ``verdicts.jsonl`` every verdict.

Statuses, in the order a strategy earns them:

    candidate      passed the 7-test gate (Researcher)
    approved       passed again at 1.5x costs and the Critic agreed (Validator); waits for the Jane Street gate
    cleared        the human passed the Jane Street gate quiz (``qdesk clear``); the Portfolio Manager trades it
    demoted        failed a later check; out of the paper book until it passes again
    rejected       a candidate the Validator or the Critic turned down
"""

from __future__ import annotations

from typing import Any

from ..store import Desk
from .base import _LOCK, clean, fnum, iso, utcnow

TRADEABLE = ("cleared",)
STATUSES = ("candidate", "approved", "cleared", "demoted", "rejected")


def winners(desk: Desk) -> dict[str, dict[str, Any]]:
    """Every strategy the desk has a status for, by name (winners.json keeps them as a list)."""
    return {str(r["name"]): r for r in desk.winners() if isinstance(r, dict) and r.get("name")}


def save_winners(desk: Desk, book: dict[str, dict[str, Any]]) -> None:
    desk.set_winners([clean({**row, "name": name}) for name, row in sorted(book.items())])


def set_status(desk: Desk, name: str, status: str, why: str = "", **extra: Any) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    with _LOCK:
        book = winners(desk)
        row = dict(book.get(name) or {})
        if row.get("status") != status:
            row["since"] = iso(utcnow())
        row.update(status=status, why=why, updated=iso(utcnow()), **clean(extra))
        book[name] = row
        save_winners(desk, book)
    return row


def tradeable(desk: Desk, jane_street_gate: bool = True) -> list[str]:
    ok = TRADEABLE if jane_street_gate else ("approved", "cleared")
    return sorted(n for n, r in winners(desk).items() if r.get("status") in ok)


def awaiting_quiz(desk: Desk) -> list[str]:
    return sorted(n for n, r in winners(desk).items() if r.get("status") == "approved")


def report_dict(rep: Any) -> dict[str, Any]:
    """A GateReport as plain data (no return series)."""
    d = rep.to_dict()
    d.pop("name", None)
    d["dsr"] = fnum(rep.dsr, 4)
    return clean(d)


def record_verdict(desk: Desk, agent: str, name: str, rep: Any, critic: Any | None = None, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"at": iso(utcnow()), "agent": agent, "strategy": name, **report_dict(rep), **clean(extra)}
    if critic is not None:
        row["critic"] = critic.line()
        row["critic_verdict"] = critic.verdict
    with _LOCK:
        return desk.log_verdict(row)
