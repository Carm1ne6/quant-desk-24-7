"""Chief of Staff: one brief from the files the other agents wrote. It decides nothing itself.

The brief leads with what needs the human, then the paper account, the strategies by status, last night's
hunt, the Validator and Critic lines, the markets, today's fills and the health of every agent. Every number
in it is read from a file under ``.desk/``. Output: ``.desk/briefs/<date>-<HHMM>.md`` and ``briefs/latest.md``.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .. import gate
from .. import risk as qrisk
from ..store import Desk
from .base import AGENT_NAMES, Context, alerts, decide, iso, load_state, read_jsonl, root, save_state, utcnow
from .ledger import winners

NAME = "chief"


def _pct(x: Any, nd: int = 1) -> str:
    try:
        v = round(float(x) * 100, nd)
    except (TypeError, ValueError):
        return "n/a"
    return f"{0.0 if v == 0 else v:+.{nd}f}%"


def _money(x: Any) -> str:
    try:
        return f"${float(x):,.2f}"
    except (TypeError, ValueError):
        return "n/a"


def needs_decision(desk: Desk) -> list[str]:
    out: list[str] = []
    killed = qrisk.RiskOfficer(root=desk.root).killed()
    if killed is not None:
        out.append(f"KILL SWITCH ON ({killed or 'no reason given'}). Trading is stopped. Only you can run `qdesk resume`.")
    book = winners(desk)
    for n, r in sorted(book.items()):
        if r.get("status") == "approved":
            out.append(f"`{n}` passed the gate, the Validator and the Critic. It waits for your Jane Street gate quiz "
                       f"(firms/jane-street-gate/SKILL.md), then `qdesk clear {n} --map .desk/gate/{n}.md`.")
    risk = load_state(desk, "risk") or {}
    ex = load_state(desk, "execution") or {}
    max_dd = float((risk.get("limits") or {}).get("max_dd", 0.15))
    for reason in alerts(risk, ex.get("drawdown"), max_dd):
        out.append(f"Risk Officer: {reason}")
    status = desk.status() or {}
    for n in AGENT_NAMES:
        a = status.get(n) if isinstance(status.get(n), dict) else {}
        if a.get("status") == "error":
            out.append(f"Agent `{n}` failed at {a.get('last_run')}: {a.get('summary')}")
    return out


def build(desk: Desk, ctx: Context) -> str:
    s = ctx.settings
    tz = ZoneInfo(s.briefs_tz)
    now_local = datetime.now(tz)
    lines = [f"# Desk brief {now_local:%Y-%m-%d %H:%M} {s.briefs_tz}",
             "",
             f"Source: {s.source}{' (SYNTHETIC: not market data)' if s.source == 'synthetic' else ''}. Paper only.",
             "", "## Needs your decision", ""]
    decisions = needs_decision(desk)
    lines += [f"- {d}" for d in decisions] or ["- Nothing. The desk is inside its rules."]

    ex = load_state(desk, "execution") or {}
    risk = load_state(desk, "risk") or {}
    lines += ["", "## Paper account", ""]
    if ex:
        dd = abs(float(ex.get("drawdown") or 0.0))
        lines.append(f"- equity {_money(ex.get('equity'))}, cash {_money(ex.get('cash'))}, "
                     f"since start {_pct(ex.get('total_return'))}, today {_pct(ex.get('day_return'))}, "
                     f"drawdown {dd * 100:.1f}%")
        pos = ex.get("weights") or {}
        if pos:
            lines.append("- positions: " + ", ".join(f"{k} {float(v) * 100:+.1f}%" for k, v in sorted(pos.items())))
        else:
            lines.append("- positions: none")
    else:
        lines.append("- no paper trades yet")
    if risk:
        lines.append(f"- risk multiplier {risk.get('multiplier')}, gross approved {risk.get('gross')}")

    book = winners(desk)
    lines += ["", "## Strategies", ""]
    by: dict[str, list[str]] = {}
    for n, r in book.items():
        by.setdefault(str(r.get("status")), []).append(n)
    for st, label in (("cleared", "cleared for paper"), ("approved", "approved, waiting for the Jane Street gate"),
                      ("candidate", "candidates for the Validator"), ("demoted", "demoted"), ("rejected", "rejected")):
        if by.get(st):
            lines.append(f"- {label}: {', '.join(sorted(by[st]))}")
    if not book:
        lines.append("- none yet: the Researcher has not run")

    res = load_state(desk, "researcher")
    if res:
        lines += ["", "## Last hunt", "",
                  f"- {res.get('at')} (data until {str(res.get('data_until', ''))[:10]}): {res.get('tested')} strategies, "
                  f"{res.get('backtests')} backtests, {res.get('effective_trials')} independent ideas, "
                  f"{res.get('passed')} passed the gate"]
        fun = res.get("funnel") or []
        if fun:
            lines.append("- funnel: " + " -> ".join(f"{gate.TEST_LABELS.get(k, k)} {v}" for k, v in fun))
        for v in res.get("verdicts", []) or []:
            if " | SURVIVES | " in v:
                lines.append(f"- `{v}`")
    val = load_state(desk, "validator")
    if val and val.get("lines"):
        lines += ["", f"## Validator ({val.get('cost_mult')}x costs) and Critic", ""]
        for row in val["lines"]:
            lines.append(f"- `{row['verdict']}`")
            lines.append(f"  `{row['critic']}`")

    sc = load_state(desk, "scout")
    if sc:
        lines += ["", "## Markets", ""]
        ch = sc.get("changes") or []
        lines.append("- regime changes: " + ("; ".join(ch) if ch else "none"))
        if sc.get("stale"):
            lines.append("- stale data (no new risk): " + ", ".join(sc["stale"]))
        tv = (sc.get("tradingview") or {}).get("charts") or []
        for c in tv[:5]:
            lines.append(f"- TradingView {c.get('chart')}: {c.get('event')} {c.get('regime')} "
                         f"long {c.get('long_score')} / short {c.get('short_score')}")

    fills = read_jsonl(desk, "fills.jsonl", last=200)
    today = iso(ctx.clock())[:10]                     # the desk clock: the last bar's close on synthetic data
    todays = [f for f in fills if str(f.get("at", f.get("time", ""))).startswith(today)]
    lines += ["", "## Fills today", ""]
    lines += [f"- {f.get('side', '')} {f.get('symbol', '')} qty {f.get('qty', '')} at {f.get('price', '')}" for f in todays[-10:]] or ["- none"]

    status = desk.status() or {}
    lines += ["", "## Desk health", ""]
    for n in AGENT_NAMES:
        a = status.get(n) if isinstance(status.get(n), dict) else None
        lines.append(f"- {n}: {a.get('status')} at {a.get('last_run')}" if a else f"- {n}: not run yet")
    return "\n".join(lines) + "\n"


def tick(desk: Desk, ctx: Context) -> dict[str, Any]:
    text = build(desk, ctx)
    path = desk.write_brief(text)
    (root(desk) / "briefs" / "latest.md").write_text(text, encoding="utf-8")
    n_dec = len(needs_decision(desk))
    save_state(desk, NAME, {"at": iso(utcnow()), "brief": str(path), "needs_decision": n_dec})
    summary = f"brief written to {Path(path).as_posix()}, {n_dec} item(s) need the human"
    decide(desk, NAME, summary, brief=str(path))
    return {"agent": NAME, "summary": summary, "path": str(path), "text": text}
