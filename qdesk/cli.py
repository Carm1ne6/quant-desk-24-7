"""``qdesk``: the command line of the desk.

    qdesk demo                       the whole desk on the synthetic market, offline, under a minute
    qdesk doctor                     check Python, the engine, the config, data, broker and tools
    qdesk init                       write desk.yaml: markets, source, paper capital, broker
    qdesk run [--once]               the desk 24/7 in the foreground (or one full cycle)
    qdesk start | stop               the desk 24/7 in the background
    qdesk tick <agent>               one agent now: scout researcher validator portfolio risk execution chief
                                     (also: trade = portfolio+risk+execution, night = researcher+validator)
    qdesk gate <strategy|file.json>  the 7-test gate on one strategy
    qdesk critic <strategy>          the Critic's reruns on one strategy
    qdesk status [--json]            desk process, agents, paper account, flags
    qdesk brief [--raw]              a fresh Chief of Staff brief
    qdesk strategies [--json]        the registry: firm, paper, rule
    qdesk research <TICKER>          cited research from TradingAgents (if installed)
    qdesk packets [serve]            TradingView packets: status, or run the webhook receiver
    qdesk 13f                        what the big funds bought and sold (SEC EDGAR, needs network)
    qdesk clear <strategy> --map F   record a passed Jane Street gate quiz (the human runs this)
    qdesk kill [reason] | resume     the kill switch
"""

from __future__ import annotations

import argparse
import dataclasses
import inspect
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__
from . import config as qconfig
from .ui import Out, table

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2


# ---------------------------------------------------------------- helpers

def _settings(args: argparse.Namespace) -> qconfig.Settings:
    s = qconfig.load(getattr(args, "config", None))
    if getattr(args, "root", None):
        s.root = args.root
    return s


def _desk(s: qconfig.Settings):
    from .store import Desk
    return Desk(root=s.root)


def _out(args: argparse.Namespace) -> Out:
    return Out(color=False if getattr(args, "no_color", False) else None)


def _jsonable(obj: Any) -> Any:
    from .agents.base import clean
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items() if k not in ("reports", "text")}
    return clean(obj)


def _print_json(obj: Any) -> None:
    print(json.dumps(_jsonable(obj), indent=2, default=str))


def _strategy(name: str):
    from .strategies import REGISTRY
    if name not in REGISTRY:
        close = [n for n in REGISTRY if name.lower() in n]
        hint = f" Did you mean: {', '.join(close)}?" if close else f" Known: {', '.join(REGISTRY)}"
        raise SystemExit(f"unknown strategy {name!r}.{hint}")
    return REGISTRY[name]


def _strategy_from_arg(arg: str) -> tuple[Any, dict[str, Any]]:
    """A registry name, or a JSON file {"strategy": name, "params": {...}} (what Astra writes when it re-tunes)."""
    p = Path(arg)
    if arg.endswith(".json") and p.exists():
        spec = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(spec, dict) or "strategy" not in spec:
            raise SystemExit(f"{arg}: expected a JSON object with a 'strategy' key and optional 'params'")
        st = _strategy(str(spec["strategy"]))
        params = dict(spec.get("params") or {})
        unknown = set(params) - set(st.params)
        if unknown:
            raise SystemExit(f"{arg}: unknown params {sorted(unknown)} for {st.name}; known: {sorted(st.params)}")
        return dataclasses.replace(st, params={**st.params, **params}), spec
    return _strategy(arg), {}


# ---------------------------------------------------------------- commands

def cmd_demo(args: argparse.Namespace) -> int:
    from . import demo
    demo.run(seed=args.seed, root=args.root or ".desk-demo", pace=args.pace, color=False if args.no_color else None)
    return EXIT_OK


def cmd_init(args: argparse.Namespace) -> int:
    path = Path(args.config or qconfig.CONFIG_FILE)
    if path.exists() and not args.force:
        print(f"{path} already exists. Use --force to overwrite it.")
        return EXIT_FAIL
    s = qconfig.Settings()
    s.source = args.source
    s.symbols = [x.strip() for x in (args.symbols or "").split(",") if x.strip()]
    s.capital = float(args.capital)
    s.broker = args.broker
    if args.root:
        s.root = args.root
    s.warnings = qconfig.validate(s)
    qconfig.write(s, path)
    Path(s.root).mkdir(parents=True, exist_ok=True)
    print(f"wrote {path}: source {s.source}, symbols {', '.join(s.symbols) or 'default'}, paper capital ${s.capital:,.0f}, "
          f"broker {s.broker}")
    for w in s.warnings:
        print(f"note: {w}")
    if s.broker == "alpaca-paper":
        print("Alpaca paper: put ALPACA_API_KEY and ALPACA_SECRET_KEY in the environment (paper keys only). Never in desk.yaml.")
    print("next: qdesk doctor, then qdesk run --once")
    return EXIT_OK


def cmd_doctor(args: argparse.Namespace) -> int:
    o = _out(args)
    rows: list[list[str]] = []
    worst = 0  # 0 ok, 1 warn, 2 fail

    def add(name: str, level: int, detail: str) -> None:
        nonlocal worst
        worst = max(worst, level)
        mark = {0: o.ok("OK"), 1: o.warn("WARN"), 2: o.bad("FAIL")}[level]
        rows.append([name, mark, detail])

    v = sys.version_info
    add("python", 0 if v >= (3, 10) else 2, f"{v.major}.{v.minor}.{v.micro}")
    try:
        import numpy as np
        import pandas as pd
        add("numpy / pandas", 0 if int(pd.__version__.split(".")[0]) >= 2 else 2, f"{np.__version__} / {pd.__version__}")
    except ImportError as e:
        add("numpy / pandas", 2, str(e))
    try:
        from . import backtest, broker, critic, gate, portfolio, risk, store  # noqa: F401
        from .strategies import REGISTRY
        add("engine", 0, f"{len(REGISTRY)} strategies, gate, critic, portfolio, risk, paper broker")
    except Exception as e:
        add("engine", 2, f"{type(e).__name__}: {e}")
        REGISTRY = {}
    try:
        s = _settings(args)
        src = args.config or (qconfig.CONFIG_FILE if Path(qconfig.CONFIG_FILE).exists() else "defaults (no desk.yaml)")
        add("config", 1 if s.warnings else 0, f"{src}: source {s.source}, broker {s.broker}" +
            (f"; {len(s.warnings)} note(s): {s.warnings[0]}" if s.warnings else ""))
    except Exception as e:
        add("config", 2, f"{type(e).__name__}: {e}")
        s = qconfig.Settings()
    try:
        root = Path(s.root)
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".doctor"
        probe.write_text("ok")
        probe.unlink()
        add("desk folder", 0, f"{root.resolve()} is writable")
    except OSError as e:
        add("desk folder", 2, str(e))
    try:
        from . import risk as qrisk
        reason = qrisk.RiskOfficer(root=s.root).killed()
        add("kill switch", 1 if reason is not None else 0, f"ON: {reason}" if reason is not None else "off")
    except Exception as e:
        add("kill switch", 1, f"could not read: {e}")
    if s.source == "synthetic":
        try:
            from . import data as qdata
            px = qdata.synthetic_market(n_days=300, seed=s.seed)
            add("market data", 0, f"synthetic, {len(px)} symbols (offline)")
        except Exception as e:
            add("market data", 2, f"{type(e).__name__}: {e}")
    elif args.offline:
        add("market data", 1, f"{s.source}: not checked (--offline)")
    else:
        try:
            from .agents.base import load_market
            px = load_market(s)
            last = max(df.index[-1] for df in px.values())
            add("market data", 0, f"{s.source}: {len(px)} symbols, last bar {last.date()}")
        except Exception as e:
            add("market data", 2, f"{s.source}: {type(e).__name__}: {e}")
    if s.broker == "paper":
        add("broker", 0, "built-in paper simulator (no live trading code exists)")
    else:
        have = bool(os.environ.get("ALPACA_API_KEY")) and bool(os.environ.get("ALPACA_SECRET_KEY"))
        add("broker", 0 if have else 2, "Alpaca paper: keys found in the environment" if have
            else "Alpaca paper: set ALPACA_API_KEY and ALPACA_SECRET_KEY (paper keys)")
    for tool, why in (("codex", "Astra night shift"), ("tradingagents", "qdesk research"), ("gh", "Astra opens PRs"),
                      ("git", "Critic reviews PRs")):
        add(tool, 0 if shutil.which(tool) else 1, (shutil.which(tool) or "not on PATH") + f" ({why}, optional)")
    add("SEC_USER_AGENT", 0 if os.environ.get("SEC_USER_AGENT") else 1,
        "set" if os.environ.get("SEC_USER_AGENT") else "not set (needed only for qdesk 13f)")
    for ln in table(rows, ["check", "", "detail"]):
        print(ln)
    print()
    if worst == 2:
        print(o.bad("DOCTOR FAILED"))
        return EXIT_FAIL
    print(o.ok("DOCTOR PASSED") + (" " + o.warn("WITH WARNINGS (optional items)") if worst == 1 else ""))
    return EXIT_OK


def cmd_run(args: argparse.Namespace) -> int:
    from . import supervisor
    s = _settings(args)
    for w in s.warnings:
        print(f"note: {w}")
    try:
        supervisor.run(s, forever=not args.once)
    except RuntimeError as e:
        print(str(e))
        return EXIT_FAIL
    return EXIT_OK


def cmd_start(args: argparse.Namespace) -> int:
    from . import supervisor
    s = _settings(args)
    desk = _desk(s)
    pid = supervisor.running_pid(desk)
    if pid:
        print(f"DESK ALREADY RUNNING (pid {pid})")
        return EXIT_OK
    root = Path(s.root)
    root.mkdir(parents=True, exist_ok=True)
    log = root / supervisor.LOG_FILE
    cmd = [sys.executable, "-m", "qdesk", "run"]
    if args.config:
        cmd += ["--config", args.config]
    if args.root:
        cmd += ["--root", args.root]
    with log.open("a", encoding="utf-8") as fh:
        proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=True, cwd=os.getcwd())
    for _ in range(40):
        time.sleep(0.25)
        if supervisor.running_pid(desk):
            print(f"DESK STARTED (pid {proc.pid}), log: {log}")
            return EXIT_OK
        if proc.poll() is not None:
            break
    print(f"the desk did not start. Last lines of {log}:")
    print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]))
    return EXIT_FAIL


def cmd_stop(args: argparse.Namespace) -> int:
    from . import supervisor
    s = _settings(args)
    desk = _desk(s)
    pid = supervisor.running_pid(desk)
    if not pid:
        print("desk is not running")
        return EXIT_OK
    os.kill(pid, signal.SIGTERM)
    for _ in range(120):
        time.sleep(0.25)
        if not supervisor.pid_alive(pid):
            print(f"DESK STOPPED (pid {pid})")
            return EXIT_OK
    print(f"pid {pid} is still running after 30 s (an agent is finishing its work). Check again with qdesk status.")
    return EXIT_FAIL


def cmd_tick(args: argparse.Namespace) -> int:
    from . import supervisor
    from .agents import resolve
    from .agents.base import Context
    s = _settings(args)
    try:
        names = resolve(args.agent)
    except KeyError as e:
        print(str(e.args[0]))
        return EXIT_USAGE
    desk = _desk(s)
    ctx = Context(settings=s)
    results = {n: supervisor.run_agent(desk, ctx, n) for n in names}
    if args.json:
        _print_json(results)
    else:
        for n, r in results.items():
            print(f"{n:<11} {'ERROR ' + r['error'] if 'error' in r else r.get('summary', '')}")
    return EXIT_FAIL if any("error" in r for r in results.values()) else EXIT_OK


def _fmt_test(t: Any) -> tuple[str, str]:
    """(value, threshold) of one gate test, in the units people read."""
    def pct(x: float) -> str:
        return f"{x * 100:.1f}%"
    v, thr = t.value, t.threshold
    finite = isinstance(v, (int, float)) and v == v and abs(v) != float("inf")
    if t.name == "trades":
        return (f"{int(v)}" if finite else "n/a"), f">= {int(thr)}"
    if t.name == "max_dd":
        return (pct(v) if finite else "n/a"), f"<= {pct(thr)}"
    if t.name == "walk_forward":
        return (f"{pct(v)} positive" if finite else "n/a"), f">= {pct(thr)}"
    if t.name == "cost_2x":
        return (f"CAGR {pct(v)}" if finite else "n/a"), f"> {pct(thr)}"
    return (f"{v:.2f}" if finite else "n/a"), f">= {thr:.2f}"


def _gate_table(o: Out, rep: Any) -> list[str]:
    from .gate import TEST_LABELS
    rows = []
    for t in rep.tests:
        value, thr = _fmt_test(t)
        rows.append([TEST_LABELS.get(t.name, t.name), value, thr, o.ok("PASS") if t.passed else o.bad("FAIL")])
    return table(rows, ["test", "value", "bar", ""], "lrrl")


def _prior_trials(desk: Any, name: str) -> int:
    """How many times `qdesk gate` already ran this strategy on this desk (each run is a trial)."""
    return sum(1 for r in desk.read_jsonl("verdicts.jsonl") if r.get("agent") == "cli" and r.get("strategy") == name)


def cmd_gate(args: argparse.Namespace) -> int:
    from .agents import researcher
    from .agents.base import Context
    from .agents.ledger import record_verdict, report_dict
    o = _out(args)
    s = _settings(args)
    st, spec = _strategy_from_arg(args.strategy)
    ctx = Context(settings=s)
    desk = _desk(s)
    if args.cost_mult < 1.0:
        print(f"note: --cost-mult {args.cost_mult:g} would lower costs; using 1 (RESEARCH.md: never lower a cost)")
        args.cost_mult = 1.0
    trials = args.trials if args.trials else _prior_trials(desk, st.name) + 1
    prices = researcher.lock(ctx.prices(), args.lock_months)
    rep = researcher.run_gate(st, prices, ctx, n_trials=trials, cost_mult=args.cost_mult)
    record_verdict(desk, "cli", st.name, rep, lock_months=args.lock_months, cost_mult=args.cost_mult,
                   params=st.params, trials=trials)
    if args.json:
        _print_json({"strategy": st.name, "params": st.params, "lock_months": args.lock_months, "trials": trials,
                     **report_dict(rep)})
        return EXIT_OK
    lock = f", last {args.lock_months} months locked" if args.lock_months else ""
    print(o.head(f"{st.name}") + o.dim(f"  {st.firm}; source {s.source}{lock}; costs x{args.cost_mult:g}; "
                                       f"trials {trials} (every qdesk gate run of it on this desk counts)"))
    for ln in _gate_table(o, rep):
        print(ln)
    print()
    print(o.verdict(rep.verdict))
    return EXIT_OK


def cmd_critic(args: argparse.Namespace) -> int:
    from . import critic as qcritic
    from .agents import researcher
    from .agents.base import Context
    from .agents.ledger import record_verdict
    from .demo import check_text
    o = _out(args)
    s = _settings(args)
    st, _ = _strategy_from_arg(args.strategy)
    ctx = Context(settings=s)
    prices = ctx.prices()
    rep = researcher.run_gate(st, prices, ctx, n_trials=args.trials)
    crit = qcritic.review(st, prices, rep, fee_bps=s.fee_bps, slip_bps=s.slip_bps, full=args.full)
    record_verdict(_desk(s), "critic", st.name, rep, critic=crit)
    if args.json:
        _print_json({"strategy": st.name, "gate": rep.verdict, "verdict": crit.verdict, "flaw": crit.flaw,
                     "test": crit.test, "checks": crit.checks, "line": crit.line()})
        return EXIT_OK
    print(o.head(st.name) + o.dim(f"  source {s.source}"))
    print("gate:   " + o.verdict(rep.verdict))
    for chk in crit.checks:
        print("  " + check_text(chk))
    print(o.verdict(crit.line()))
    return EXIT_OK


def status_dict(s: qconfig.Settings) -> dict[str, Any]:
    from . import risk as qrisk
    from . import supervisor
    from .agents.base import load_state
    from .agents.ledger import winners
    desk = _desk(s)
    proc = (desk.status() or {}).get("desk") or {}
    pid = supervisor.running_pid(desk)
    ex = load_state(desk, "execution") or {}
    rk = load_state(desk, "risk") or {}
    sc = load_state(desk, "scout") or {}
    book = winners(desk)
    by: dict[str, list[str]] = {}
    for n, r in book.items():
        by.setdefault(str(r.get("status")), []).append(n)
    kill = qrisk.RiskOfficer(root=s.root).killed()
    from .agents.base import alerts
    flags = alerts(rk, ex.get("drawdown"), float(s.risk.get("max_dd", 0.15)))
    flags += [f"stale data: {m}" for m in sc.get("stale") or [] if f"stale data in {m}: reduce-only" not in flags]
    agents = supervisor.agent_status(desk)
    flags += [f"agent error: {n}: {a.get('summary')}" for n, a in agents.items() if a.get("status") == "error"]
    if kill is not None:
        flags.insert(0, f"kill switch on: {kill}")
    return {
        "desk_running": pid is not None,
        "pid": pid,
        "source": s.source,
        "paper_only": True,
        "killed": kill is not None,
        "kill_reason": kill,
        "flags": flags,
        "equity": ex.get("equity"),
        "drawdown": ex.get("drawdown"),
        "risk_multiplier": rk.get("multiplier"),
        "strategies": {k: sorted(v) for k, v in by.items()},
        "awaiting_quiz": sorted(by.get("approved", [])),
        "agents": agents,
        "heartbeat": proc.get("heartbeat"),
        "started": proc.get("started"),
    }


def cmd_status(args: argparse.Namespace) -> int:
    o = _out(args)
    s = _settings(args)
    d = status_dict(s)
    if args.json:
        _print_json(d)
        return EXIT_OK
    run = o.ok("RUNNING") + f" (pid {d['pid']})" if d["desk_running"] else o.warn("NOT RUNNING") + " (qdesk start)"
    print(f"desk process: {run}   source: {d['source']}   paper only")
    print(f"kill switch:  {o.bad('ON: ' + str(d['kill_reason'])) if d['killed'] else 'off'}")
    eq = d.get("equity")
    print(f"paper equity: {'$' + format(eq, ',.2f') if isinstance(eq, (int, float)) else 'n/a'}   "
          f"drawdown: {format(d['drawdown'], '.1%') if isinstance(d['drawdown'], (int, float)) else 'n/a'}   "
          f"risk multiplier: {d['risk_multiplier']}")
    for k in ("cleared", "approved", "candidate", "demoted", "rejected"):
        if d["strategies"].get(k):
            label = "approved (waiting for the Jane Street gate)" if k == "approved" else k
            print(f"{label}: {', '.join(d['strategies'][k])}")
    rows = [[n, a.get("status", ""), str(a.get("last_run", "")), str(a.get("summary", ""))[:70]] for n, a in d["agents"].items()]
    if rows:
        print()
        for ln in table(rows, ["agent", "status", "last run", "summary"]):
            print(ln)
    if d["flags"]:
        print()
        for f in d["flags"]:
            print(o.warn("flag: ") + f)
    return EXIT_OK


def cmd_brief(args: argparse.Namespace) -> int:
    from . import supervisor
    from .agents.base import Context
    s = _settings(args)
    out = supervisor.run_agent(_desk(s), Context(settings=s), "chief")
    if "error" in out:
        print(out["error"])
        return EXIT_FAIL
    print(out["text"], end="")
    return EXIT_OK


def cmd_strategies(args: argparse.Namespace) -> int:
    from .strategies import REGISTRY
    rows = []
    for n, st in REGISTRY.items():
        try:
            src = str(Path(inspect.getsourcefile(st.fn) or "").resolve().relative_to(Path.cwd()))
        except (TypeError, ValueError):
            src = inspect.getsourcefile(st.fn) or ""
        rows.append({"name": n, "firm": st.firm, "paper": st.paper, "url": getattr(st, "url", ""),
                     "quote": st.quote, "rule": getattr(st, "rule", ""), "params": st.params, "file": src})
    if args.json:
        _print_json(rows)
        return EXIT_OK
    o = _out(args)
    for r in rows:
        print(o.c(r["name"], "bold") + o.dim(f"  {r['firm']}"))
        print(f"  {r['paper']}")
        if r["quote"]:
            print(o.dim(f"  \"{r['quote']}\""))
        print(f"  rule: {r['rule']}")
    return EXIT_OK


def cmd_research(args: argparse.Namespace) -> int:
    from . import research
    s = _settings(args)
    st = _strategy(args.strategy) if args.strategy else None
    try:
        res = research.research(args.ticker, st, out_dir=Path(s.root) / "research", extra=args.question or "",
                                timeout_s=args.timeout, dry_run=args.dry_run)
    except ValueError as e:
        print(str(e))
        return EXIT_USAGE
    if args.dry_run:
        print(res.question)
        print()
        print("command: tradingagents -p \"<the question above>\"" + (" --limit question.time=20m"))
        return EXIT_OK
    print(res.message)
    if res.ok and res.path:
        print(f"answer saved: {res.path}")
    return EXIT_OK if res.ok else EXIT_FAIL


def cmd_packets(args: argparse.Namespace) -> int:
    from . import tradingview
    s = _settings(args)
    folder = args.dir or s.tradingview_dir
    if args.action == "serve":
        token = args.token or os.environ.get("QDESK_TV_TOKEN", "")
        tradingview.serve(folder, host=args.host, port=args.port, token=token)
        return EXIT_OK
    st = tradingview.status(folder)
    if args.json:
        _print_json(st)
        return EXIT_OK
    print(f"TradingView packets in {st['dir']}: {st['packets']} received, {len(st['charts'])} chart(s)")
    if not st["charts"]:
        print("none yet. Start the receiver: qdesk packets serve --port 8080 --token <secret>")
        return EXIT_OK
    rows = [[c["chart"], str(c["event"]), str(c["regime"]), str(c["long_score"]), str(c["short_score"]),
             str(c["close"]), f"{c['age_hours']}h" if c["age_hours"] is not None else "?"] for c in st["charts"]]
    for ln in table(rows, ["chart", "event", "regime", "long", "short", "close", "age"]):
        print(ln)
    return EXIT_OK


def cmd_13f(args: argparse.Namespace) -> int:
    from . import sec13f
    s = _settings(args)
    funds = [x.strip() for x in args.funds.split(",")] if args.funds else None
    try:
        rep = sec13f.run(funds=funds, top=args.top, out_dir=Path(s.root) / "13f")
    except sec13f.MissingUserAgent as e:
        print(str(e))
        return EXIT_USAGE
    except (ValueError, RuntimeError) as e:
        print(str(e))
        return EXIT_FAIL
    if args.json:
        _print_json(rep)
        return EXIT_OK
    for lab, f in rep["funds"].items():
        print(f"\n{lab}  {f['period']} vs {f['prior_period']}  (filed {f['filed']})")
        for k in ("new", "added", "cut", "sold"):
            print(f"  {k:<6} {', '.join(x[:24] for x in f[k][:args.top]) or 'none'}")
    for k, rows in rep["consensus"].items():
        print(f"\nMost funds {k.upper()} (over $1M est.)")
        for r in rows[:args.top]:
            print(f"  {r['funds']} funds  {r['traded']:>10}  {r['name'][:28]:<28}  {r['who']}")
    print("\nwrote " + ", ".join(rep["files"]))
    print("A 13F shows long US positions only, filed up to 45 days after the quarter. Context, not a signal.")
    return EXIT_OK


LEVEL_RE = re.compile(r"\]\s*([0-5])\s*/\s*5\b")


def parse_skill_map(text: str) -> list[tuple[str, int]]:
    """Subskill levels from a socratic-tutor skill map: lines like 'name  [####..]  4/5'."""
    out = []
    for line in text.splitlines():
        m = LEVEL_RE.search(line)
        if m:
            out.append((line[: line.find("[")].strip() or "subskill", int(m.group(1))))
    return out


def cmd_clear(args: argparse.Namespace) -> int:
    from .agents.base import decide
    from .agents.ledger import set_status, winners
    s = _settings(args)
    desk = _desk(s)
    st = _strategy(args.strategy)
    row = winners(desk).get(st.name) or {}
    if row.get("status") != "approved":
        print(f"{st.name} is '{row.get('status', 'not tested')}', not 'approved'. Only a strategy the Validator and the "
              "Critic approved can be cleared.")
        return EXIT_FAIL
    mp = Path(args.map)
    if not mp.exists():
        print(f"map not found: {mp}. Save the final socratic-tutor map there first (firms/jane-street-gate/SKILL.md).")
        return EXIT_FAIL
    levels = parse_skill_map(mp.read_text(encoding="utf-8", errors="replace"))
    if len(levels) < 4:
        print(f"{mp}: found {len(levels)} subskill level(s); the gate needs a map with at least 4 subskills at n/5.")
        return EXIT_FAIL
    weak = [(n, lv) for n, lv in levels if lv < 4]
    if weak:
        print("not cleared. Below level 4: " + ", ".join(f"{n} {lv}/5" for n, lv in weak))
        return EXIT_FAIL
    gate_dir = Path(s.root) / "gate"
    gate_dir.mkdir(parents=True, exist_ok=True)
    dest = gate_dir / f"{st.name}.md"
    if mp.resolve() != dest.resolve():
        shutil.copyfile(mp, dest)
    set_status(desk, st.name, "cleared", f"Jane Street gate passed: {len(levels)} subskills at 4+", map=str(dest))
    decide(desk, "human", f"{st.name} cleared for paper after the Jane Street gate", map=str(dest))
    print(f"CLEARED FOR PAPER: {st.name} ({len(levels)} subskills, lowest {min(lv for _, lv in levels)}/5). "
          "The Portfolio Manager includes it from its next run.")
    return EXIT_OK


def cmd_kill(args: argparse.Namespace) -> int:
    from . import risk as qrisk
    from .agents.base import decide
    s = _settings(args)
    reason = " ".join(args.reason) or "manual"
    qrisk.RiskOfficer(root=s.root).kill(reason)
    decide(_desk(s), "human", f"kill switch on: {reason}")
    print(f"KILL SWITCH ON: {reason}. The next trade loop closes every paper position. Undo with: qdesk resume")
    return EXIT_OK


def cmd_resume(args: argparse.Namespace) -> int:
    from . import risk as qrisk
    from .agents.base import decide
    s = _settings(args)
    if qrisk.RiskOfficer(root=s.root).killed() is None:
        print("kill switch is already off")
        return EXIT_OK
    qrisk.RiskOfficer(root=s.root).resume()
    decide(_desk(s), "human", "kill switch off")
    print("kill switch off. Trading resumes on the next trade loop.")
    return EXIT_OK


# ---------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=None, help="settings file (default: desk.yaml if it exists)")
    common.add_argument("--root", default=None, help="desk folder (default: .desk, or desk.root in desk.yaml)")
    common.add_argument("--no-color", action="store_true", help="plain text output")

    p = argparse.ArgumentParser(prog="qdesk", description="Quant Desk 24/7: a paper-trading research desk. Paper only.")
    p.add_argument("--version", action="version", version=f"qdesk {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="<command>")

    def add(name: str, fn, help_: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, parents=[common], help=help_, description=help_)
        sp.set_defaults(func=fn)
        return sp

    sp = add("demo", cmd_demo, "the whole desk on the synthetic market, offline, under a minute")
    sp.add_argument("--seed", type=int, default=7)
    sp.add_argument("--pace", type=float, default=None, metavar="SECONDS",
                    help="spread the output over about this many seconds (for screen recordings)")

    sp = add("doctor", cmd_doctor, "check Python, engine, config, data, broker and optional tools")
    sp.add_argument("--offline", action="store_true", help="do not fetch live market data")

    sp = add("init", cmd_init, "write desk.yaml")
    sp.add_argument("--source", choices=qconfig.SOURCES, default="synthetic")
    sp.add_argument("--symbols", default="", help="comma list, e.g. BTCUSDT,ETHUSDT,SOLUSDT (binance) or SPY,QQQ,TLT,GLD (yfinance)")
    sp.add_argument("--capital", type=float, default=10_000.0, help="paper capital in dollars")
    sp.add_argument("--broker", choices=qconfig.BROKERS, default="paper")
    sp.add_argument("--force", action="store_true")

    sp = add("run", cmd_run, "run the desk 24/7 in the foreground")
    sp.add_argument("--once", action="store_true", help="every agent once, then exit")
    add("start", cmd_start, "start the desk 24/7 in the background")
    add("stop", cmd_stop, "stop the background desk")

    sp = add("tick", cmd_tick, "run one agent now")
    sp.add_argument("agent", help="scout, researcher, validator, portfolio, risk, execution, chief, trade or night")
    sp.add_argument("--json", action="store_true")

    sp = add("gate", cmd_gate, "the 7-test gate on one strategy")
    sp.add_argument("strategy", help="a name from qdesk strategies, or a JSON file {\"strategy\": ..., \"params\": {...}}")
    sp.add_argument("--lock-months", type=int, default=0, help="hide the last N months (RESEARCH.md: 24 while tuning)")
    sp.add_argument("--trials", type=int, default=None,
                    help="trials for the Deflated Sharpe (default: every qdesk gate run of this strategy on this desk, this one included)")
    sp.add_argument("--cost-mult", type=float, default=1.0, help="multiply fees and slippage (at least 1)")
    sp.add_argument("--json", action="store_true")

    sp = add("critic", cmd_critic, "the Critic's reruns: future cut off, +1 day lag, 2x costs, best market out, params +-50%%")
    sp.add_argument("strategy")
    sp.add_argument("--trials", type=int, default=1)
    sp.add_argument("--full", action="store_true",
                    help="run the five reruns even when the gate already killed the strategy")
    sp.add_argument("--json", action="store_true")

    sp = add("status", cmd_status, "desk process, agents, paper account and flags")
    sp.add_argument("--json", action="store_true")

    sp = add("brief", cmd_brief, "write and print a fresh Chief of Staff brief")
    sp.add_argument("--raw", action="store_true", help="markdown only (the default output is the same markdown)")

    sp = add("strategies", cmd_strategies, "the strategy registry")
    sp.add_argument("--json", action="store_true")

    sp = add("research", cmd_research, "cited research from TradingAgents")
    sp.add_argument("ticker")
    sp.add_argument("--strategy", default=None)
    sp.add_argument("--question", default=None, help="one more thing to ask")
    sp.add_argument("--timeout", type=int, default=1800, help="seconds before qdesk stops the run")
    sp.add_argument("--dry-run", action="store_true", help="print the question, send nothing")

    sp = add("packets", cmd_packets, "TradingView packets: status, or 'serve' to run the webhook receiver")
    sp.add_argument("action", nargs="?", choices=("status", "serve"), default="status")
    sp.add_argument("--dir", default=None, help="packet folder (default: tradingview.dir in desk.yaml)")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8080)
    sp.add_argument("--token", default=None, help="shared secret expected as ?token=... (or QDESK_TV_TOKEN)")
    sp.add_argument("--json", action="store_true")

    sp = add("13f", cmd_13f, "what the big funds bought and sold last quarter (SEC EDGAR)")
    sp.add_argument("--funds", default=None, help="comma list, e.g. 'Citadel Advisors,Jane Street'")
    sp.add_argument("--top", type=int, default=10)
    sp.add_argument("--json", action="store_true")

    sp = add("clear", cmd_clear, "record a passed Jane Street gate quiz (run by the human)")
    sp.add_argument("strategy")
    sp.add_argument("--map", required=True, help="the final socratic-tutor skill map, saved as a file")

    sp = add("kill", cmd_kill, "turn the kill switch on: every target becomes 0")
    sp.add_argument("reason", nargs="*")
    add("resume", cmd_resume, "turn the kill switch off (human only)")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:  # e.g. qdesk status | head
        return 0


if __name__ == "__main__":
    sys.exit(main())
