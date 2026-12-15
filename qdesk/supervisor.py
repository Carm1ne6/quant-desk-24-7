"""The 24/7 desk process: every agent on its own schedule, in parallel threads.

    Market Scout          every 60 minutes
    Strategy Researcher   every night at 22:00 UTC (and right away on the first start)
    Validator             every 6 hours, at 1.5x costs, with the Critic
    Portfolio Manager  \\
    Risk Officer        >  the trade loop, every 15 minutes, in this order
    Execution Trader   /
    Chief of Staff        briefs at 07:30 and 16:30 New York

A long research night never blocks the trade loop. Every run updates ``.desk/status.json``; an agent that
fails is marked ``error`` with its message and the desk keeps going.

    qdesk run            # forever, in the foreground (qdesk start puts it in the background)
    qdesk run --once     # one full cycle, every agent once, then exit
"""

from __future__ import annotations

import os
import signal
import threading
import time
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .agents import AGENTS, TRADE_LOOP
from .agents.base import Context, _LOCK, clean, iso, open_desk, utcnow
from .config import Settings
from .store import Desk

PID_FILE = "desk.pid"
LOG_FILE = "desk.log"


# ---------------------------------------------------------------- one agent run, with bookkeeping

_AGENT_LOCKS: dict[str, threading.Lock] = {n: threading.Lock() for n in AGENTS}


def run_agent(desk: Desk, ctx: Context, name: str) -> dict[str, Any]:
    """Run one agent's tick, record it in status.json, and never raise. One run per agent at a time."""
    with _AGENT_LOCKS[name]:
        return _run_agent(desk, ctx, name)


def _run_agent(desk: Desk, ctx: Context, name: str) -> dict[str, Any]:
    mod = AGENTS[name]
    t0 = time.time()
    started = utcnow()
    try:
        out = mod.tick(desk, ctx)
        row = {"status": "ok", "summary": out.get("summary", ""), "last_run": iso(started),
               "seconds": round(time.time() - t0, 2)}
    except Exception as e:  # an agent error is reported, not fatal
        out = {"agent": name, "error": f"{type(e).__name__}: {e}"}
        row = {"status": "error", "summary": out["error"], "last_run": iso(started), "seconds": round(time.time() - t0, 2),
               "trace": traceback.format_exc(limit=4)[-2000:]}
    with _LOCK:
        desk.set_status(name, **row)
    return out


def update_status(desk: Desk, **fields: Any) -> dict[str, Any]:
    """Merge fields into the desk process entry of status.json (pid, heartbeat, jobs...)."""
    with _LOCK:
        cur = (desk.status() or {}).get("desk") or {}
        cur = {k: v for k, v in cur.items() if k != "at"}
        return desk.set_status("desk", **{**cur, **clean(fields)})


def agent_status(desk: Desk) -> dict[str, dict[str, Any]]:
    """The last run of every agent, from status.json."""
    st = desk.status() or {}
    return {n: st[n] for n in AGENTS if isinstance(st.get(n), dict)}


def run_cycle(desk: Desk, ctx: Context, names: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Run agents once, in desk order: scout, researcher, validator, portfolio, risk, execution, chief."""
    order = names or ["scout", "researcher", "validator", *TRADE_LOOP, "chief"]
    return {n: run_agent(desk, ctx, n) for n in order}


# ---------------------------------------------------------------- schedules

@dataclass
class Job:
    name: str
    fn: Callable[[], Any]
    every_min: float | None = None
    at: list[str] = field(default_factory=list)  # "HH:MM" in tz
    tz: str = "UTC"
    last_run: datetime | None = None
    last_slot: str | None = None

    def due(self, now: datetime) -> bool:
        if self.every_min is not None:
            return self.last_run is None or now - self.last_run >= timedelta(minutes=self.every_min)
        local = now.astimezone(ZoneInfo(self.tz))
        for hhmm in self.at:
            h, m = (int(x) for x in hhmm.split(":"))
            slot = f"{local:%Y-%m-%d} {hhmm}"
            minutes_after = local.hour * 60 + local.minute - (h * 60 + m)
            if 0 <= minutes_after < 60 and self.last_slot != slot:
                return True
        return False

    def mark(self, now: datetime) -> None:
        self.last_run = now
        local = now.astimezone(ZoneInfo(self.tz))
        passed = [t for t in self.at if (local.hour, local.minute) >= tuple(int(x) for x in t.split(":"))]
        if passed:
            self.last_slot = f"{local:%Y-%m-%d} {max(passed)}"


def build_jobs(desk: Desk, ctx: Context) -> list[Job]:
    s: Settings = ctx.settings

    def trade() -> None:
        for n in TRADE_LOOP:
            run_agent(desk, ctx, n)

    def night() -> None:
        run_agent(desk, ctx, "researcher")
        run_agent(desk, ctx, "validator")

    jobs = [
        Job("scout", lambda: run_agent(desk, ctx, "scout"), every_min=s.scout_every_min),
        Job("researcher", night, at=[s.researcher_at_utc], tz="UTC"),
        Job("validator", lambda: run_agent(desk, ctx, "validator"), every_min=s.validator_every_hours * 60),
        Job("trade", trade, every_min=s.trade_every_min),
        Job("chief", lambda: run_agent(desk, ctx, "chief"), at=list(s.briefs_at), tz=s.briefs_tz),
    ]
    if desk.read_json("state/researcher.json", default=None) is None:
        jobs.append(Job("first_hunt", night, every_min=10.0 ** 9))  # first start: research now, not tonight
    return jobs


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running_pid(desk: Desk) -> int | None:
    p = Path(desk.root) / PID_FILE
    try:
        pid = int(p.read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if pid_alive(pid) else None


def run(settings: Settings, forever: bool = True, poll_s: float = 5.0, stop: threading.Event | None = None,
        echo: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Run the desk. ``forever=False`` runs one full cycle and returns its results."""
    echo = echo or (lambda line: print(line, flush=True))      # flushed, so `tail -f .desk/desk.log` works
    desk = open_desk(settings)
    ctx = Context(settings=settings, echo=echo)
    if not forever:
        out = run_cycle(desk, ctx)
        for n, r in out.items():
            echo(f"{n:<11} {'ERROR ' + r['error'] if 'error' in r else r.get('summary', '')}")
        return out
    other = running_pid(desk)
    if other and other != os.getpid():
        raise RuntimeError(f"the desk is already running (pid {other}). Stop it with: qdesk stop")
    stop = stop or threading.Event()
    pid_file = Path(desk.root) / PID_FILE
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(os.getpid()))
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
    jobs = build_jobs(desk, ctx)
    running: dict[str, Future] = {}
    update_status(desk, pid=os.getpid(), started=iso(utcnow()), stopped=None, source=settings.source)
    echo(f"desk started: pid {os.getpid()}, {len(jobs)} schedules, source {settings.source}, paper only")
    try:
        with ThreadPoolExecutor(max_workers=5, thread_name_prefix="agent") as pool:
            while not stop.is_set():
                now = datetime.now(timezone.utc)
                for job in jobs:
                    busy = job.name in running and not running[job.name].done()
                    if not busy and job.due(now):
                        job.mark(now)
                        echo(f"{iso(now)} run {job.name}")
                        running[job.name] = pool.submit(job.fn)
                update_status(desk, heartbeat=iso(now),
                              jobs={j.name: {"last_run": iso(j.last_run), "running": j.name in running and not running[j.name].done()}
                                    for j in jobs})
                stop.wait(poll_s)
    except KeyboardInterrupt:
        pass
    finally:
        if pid_file.exists() and pid_file.read_text().strip() == str(os.getpid()):
            pid_file.unlink()
        update_status(desk, stopped=iso(utcnow()))
        echo("desk stopped")
    return {}
