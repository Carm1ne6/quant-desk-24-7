"""``qdesk demo``: the whole desk on the synthetic market, offline, in seconds.

What it does, in order. Every step calls the same code the 24/7 desk runs.

1. Market Scout reads the synthetic market. The research window ends 252 trading days before the last bar;
   those last 252 days are never shown to the research and are kept for the paper replay.
2. Strategy Researcher backtests every strategy at its paper settings plus a sweep of its tuned parameters,
   then gates each strategy against all the trials (Deflated Sharpe with correlation-clustered trials).
3. Two controls the desk must catch: a planted look-ahead bug and a coin flip. Never registered, never traded.
4. Validator re-tests the survivors at 1.5x costs and the Critic tries to kill each one.
5. Jane Street gate: the approved strategies wait for the human's quiz. The replay assumes it was passed.
6. Portfolio Manager sizes the book, the Risk Officer applies the limits every day, and the paper broker
   fills at the next open, one bar at a time through the 252 unseen days.

Every number comes from a file the run wrote under ``.desk-demo/`` (``demo.json`` has the summary,
``demo_log.jsonl`` every printed line with its time). The market is synthetic with planted edges, so the
results show that the machinery works, not that any strategy makes money.

``qdesk demo --pace 55`` spreads the same output over about 55 seconds for a screen recording.
"""

from __future__ import annotations

import json
import math
import shutil
import time
from pathlib import Path
from typing import Any

import pandas as pd

from . import backtest
from . import critic as qcritic
from . import data as qdata
from . import gate
from . import portfolio as qportfolio
from . import risk as qrisk
from .agents import portfolio_manager, researcher, scout, validator
from .agents.base import Context, clean, decide, iso, save_state
from .agents.ledger import record_verdict
from .broker import PaperBroker
from .config import Settings
from .store import Desk
from .strategies import REGISTRY, coin_flip, peek_tomorrow
from .ui import Out, bar, table

REPLAY_DAYS = 252
MARKER = "QDESK_DEMO"

# where each section ends, as a share of the paced duration (qdesk demo --pace N)
PLAN = {"intro": 0.04, "market": 0.10, "backtests": 0.40, "verdicts": 0.50, "controls": 0.56, "funnel": 0.63,
        "critic": 0.75, "jsgate": 0.78, "book": 0.82, "replay": 0.95, "end": 1.0}

SHORT = {"trades": "trades", "sharpe_is": "IS", "sharpe_oos": "OOS", "max_dd": "DD", "walk_forward": "WF",
         "cost_2x": "2x", "dsr": "DSR"}
FUNNEL_LABELS = {"tested": "tested", "trades": "20+ trades", "sharpe_is": "Sharpe IS >= 0.5",
                 "sharpe_oos": "Sharpe OOS >= 0.5", "max_dd": "max drawdown <= 35%",
                 "walk_forward": "walk-forward >= 60%", "cost_2x": "profitable at 2x costs",
                 "dsr": "deflated Sharpe >= 0.90"}


def prepare_root(root: Path) -> None:
    """Start the demo desk from scratch. Only a folder the demo made itself is ever deleted."""
    if root.exists():
        if not (root / MARKER).exists():
            raise RuntimeError(f"{root} exists and was not made by qdesk demo; pass another --root")
        shutil.rmtree(root)
    root.mkdir(parents=True)
    (root / MARKER).write_text("made by qdesk demo; safe to delete\n", encoding="utf-8")


def planted_text(prices: dict[str, pd.DataFrame]) -> str:
    """'trend in TR1-TR8, mean reversion in MR1-MR6, ...' from the frames' own tags."""
    groups: dict[str, list[str]] = {}
    for sym, kind in qdata.planted_edges(prices).items():
        groups.setdefault(kind, []).append(sym)
    words = {"trend": "trend in", "mean_reversion": "mean reversion in", "noise": "noise in", "market": "the market factor is"}
    parts = []
    for kind in ("trend", "mean_reversion", "noise", "market"):
        syms = groups.get(kind) or []
        if syms:
            parts.append(f"{words[kind]} {syms[0]}-{syms[-1]}" if len(syms) > 2 else f"{words[kind]} {', '.join(syms)}")
    return ", ".join(parts)


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(float(x))


def _pct(x: Any, nd: int = 1) -> str:
    return f"{float(x) * 100:.{nd}f}%" if _finite(x) else "n/a"


def _num(x: Any, nd: int = 2) -> str:
    return f"{float(x):.{nd}f}" if _finite(x) else "n/a"


def test_cells(o: Out, rep: gate.GateReport) -> str:
    cells = []
    for t in rep.tests:
        label = SHORT.get(t.name, t.name)
        if not _finite(t.value):
            v = "n/a"
        elif t.name in ("max_dd", "walk_forward", "cost_2x"):
            pct = float(t.value) * 100
            v = f"{pct:.1f}%" if pct != 0 and round(pct) == 0 else f"{pct:.0f}%"   # -0.4%, never "-0%"
        elif t.name == "trades":
            v = f"{int(t.value)}"
        else:
            v = f"{float(t.value):.2f}"
        cells.append(f"{label} {v}{o.ok('+') if t.passed else o.bad('x')}")
    return "  ".join(cells)


def check_text(c: Any) -> str:
    """One Critic check in one line."""
    name = getattr(c, "name", "check")
    value = getattr(c, "value", float("nan"))
    shown = f"{float(value):.2f}" if _finite(value) and name != "future data" else ("0" if name == "future data" and _finite(value) and float(value) == 0 else _num(value, 3))
    mark = "ok  " if getattr(c, "passed", False) else "FAIL"
    return f"{name:<13} {shown:>7}  {mark}  {getattr(c, 'detail', '')}"


def stats(eq: pd.Series) -> dict[str, float | None]:
    r = eq.pct_change().dropna()
    m = backtest.metrics(r)
    return {"return": float(eq.iloc[-1] / eq.iloc[0] - 1), "sharpe": m.get("sharpe"), "max_dd": m.get("max_dd"),
            "vol": m.get("vol")}


def replay(alloc: pd.Series, books: dict[str, pd.DataFrame], prices: dict[str, pd.DataFrame], days: pd.DatetimeIndex,
           desk: Desk, settings: Settings, o: Out) -> dict[str, Any]:
    """Paper-trade the unseen days: targets at the close of t, the Risk Officer, a fill at the open of t+1."""
    opens = qdata.panel(prices, "open")
    closes = qdata.panel(prices, "close")
    broker = PaperBroker(cash=settings.capital, root=desk.root, fee_bps=settings.fee_bps, slip_bps=settings.slip_bps)
    officer = qrisk.RiskOfficer(qrisk.Limits(**settings.risk), root=desk.root)
    marks: list[float] = []
    stamps: list[pd.Timestamp] = []
    fills_n, halted = 0, 0
    lowest = 1.0
    every = 4
    n = len(days) - 1
    f0, f1 = PLAN["book"], PLAN["replay"]
    for i in range(n):
        t, t1 = days[i], days[i + 1]
        close_t = closes.loc[t].dropna().to_dict()
        equity = broker.mark(close_t)
        marks.append(equity)
        stamps.append(t)
        curve = pd.Series(marks, index=pd.DatetimeIndex(stamps))
        targets = qportfolio.book(alloc, books, at=t)
        current = broker.weights(close_t)
        ok, mult, _reasons = officer.check(curve, current, t, now=t)
        lowest = min(lowest, float(mult))
        halted += int(not ok)
        approved = officer.approve(targets, current, ok, mult)
        fills = broker.rebalance(approved, opens.loc[t1].dropna().to_dict(), at=t1)
        fills_n += len(fills)
        if i % every == 0 or i == n - 1:
            dd = 1 - equity / max(marks)
            o.live(f"  {o.dim('replay')} {bar(i + 1, n, 28)} {i + 1:>3}/{n}  {t1.date()}  equity "
                   f"{o.c(f'${equity:,.0f}', 'bold')}  drawdown {_pct(dd)}  fills {fills_n}",
                   at=f0 + (f1 - f0 - 0.02) * (i + 1) / n, keep=(i % 63 == 62 or i == n - 1))
    last = days[-1]
    final_close = closes.loc[last].dropna().to_dict()
    marks.append(broker.mark(final_close))
    stamps.append(last)
    o.end_live()
    eq = pd.Series(marks, index=pd.DatetimeIndex(stamps))
    return {"equity": eq, "fills": fills_n, "lowest_multiplier": lowest, "halted_days": halted, "broker": broker,
            "weights": broker.weights(final_close), "killed": officer.killed()}


def run(seed: int = 7, root: str | Path = ".desk-demo", pace: float | None = None, color: bool | None = None) -> dict[str, Any]:
    t_start = time.time()
    root = Path(root)
    prepare_root(root)
    o = Out(color=color, pace_s=pace, log_path=root / "demo_log.jsonl")
    settings = Settings(root=str(root), source="synthetic", seed=seed)
    desk = Desk(root=str(root)).init()
    ctx = Context(settings=settings)

    # ------------------------------------------------------------------ intro
    full = qdata.synthetic_market(seed=seed)
    idx = qdata.panel(full).index
    cut = idx[-REPLAY_DAYS - 1]
    research_px = {k: v.loc[:cut] for k, v in full.items()}
    o.line()
    o.line("  " + o.c(" QUANT DESK 24/7 ", "bold") + o.dim(" | ") + o.warn("SYNTHETIC DEMO")
           + o.dim(" | offline | no keys | paper only"), at=0.0)
    o.line(o.dim("  Astra builds -> 7-test gate -> Critic -> Jane Street gate -> paper account"), at=0.02)
    o.line(o.dim(f"  {len(REGISTRY)} fund strategies, {len(full)} synthetic markets, seed {seed}"), at=PLAN["intro"])

    # ------------------------------------------------------------------ market scout
    o.line()
    o.line(o.head("MARKET SCOUT") + o.dim("  a synthetic market with planted edges, not market data"), at=PLAN["intro"] + 0.005)
    o.line(f"  {idx[0].date()} .. {idx[-1].date()}, {len(idx)} business days, {len(full)} markets")
    o.line(f"  planted: {planted_text(full)}")
    o.line(f"  research sees {idx[0].date()} .. {cut.date()}. The last {REPLAY_DAYS} days stay locked for the paper replay.")
    rows = []
    for sym in [s for s in ("MKT", "TR1", "TR2", "MR1", "MR2", "NZ1") if s in full]:
        m = scout.read_market(research_px[sym])
        rows.append([sym, str(m["regime"]), _pct(m.get("ret_60d")), _pct(m.get("vol_20d"), 0), qdata.planted_kind(sym)])
    lines = table(rows, ["market", "regime", "60d", "vol", "planted"], "llrrl")
    for i, ln in enumerate(lines):
        o.line(ln, at=PLAN["intro"] + (PLAN["market"] - PLAN["intro"]) * (i + 1) / len(lines))

    # ------------------------------------------------------------------ researcher: backtests, then verdicts
    o.line()
    o.line(o.head("STRATEGY RESEARCHER") + o.dim(f"  every strategy at its paper settings + a sweep of its tuned settings, "
                                                 f"{settings.fee_bps:g} bps fee + {settings.slip_bps:g} bps slippage"),
           at=PLAN["market"] + 0.005)
    t_research = time.time()

    def on_backtest(b: researcher.Backtest) -> None:
        frac = PLAN["market"] + 0.01 + (PLAN["backtests"] - PLAN["market"] - 0.01) * b.index / b.total
        if b.trial is None:
            o.line(f"  {o.dim(f'bt {b.index:03d}/{b.total:03d}')}  {b.strategy:<26} {o.warn('skipped: needs an input the synthetic market lacks')}", at=frac)
            return
        changed = {k: v for k, v in b.params.items() if REGISTRY[b.strategy].params.get(k) != v}
        what = "paper settings" if b.paper else ", ".join(f"{k}={v:g}" if isinstance(v, (int, float)) else f"{k}={v}"
                                                         for k, v in changed.items())
        sr = b.sharpe
        colour = "bgreen" if _finite(sr) and sr >= 0.5 else ("bred" if _finite(sr) and sr < 0 else "white")
        o.line(f"  {o.dim(f'bt {b.index:03d}/{b.total:03d}')}  {b.strategy:<26} {what:<26} Sharpe "
               f"{o.c(f'{sr:6.2f}', colour)}  trades {b.trades:>6}", at=frac)

    reports_seen: list[gate.GateReport] = []

    def on_report(rep: gate.GateReport) -> None:
        reports_seen.append(rep)
        k, total = len(reports_seen), len(REGISTRY)
        frac = PLAN["backtests"] + (PLAN["verdicts"] - PLAN["backtests"]) * k / total
        if rep.skipped:
            o.line(f"  {o.dim(f'[{k:02d}/{total:02d}]')} {o.c(rep.name, 'bold'):<26}  {o.warn('not run on this market')}",
                   at=frac - 0.004)
            o.line(f"    {o.verdict(rep.verdict)}", at=frac)
            return
        o.line(f"  {o.dim(f'[{k:02d}/{total:02d}]')} {o.c(rep.name, 'bold'):<26}  {test_cells(o, rep)}", at=frac - 0.004)
        o.line(f"    {o.verdict(rep.verdict)}", at=frac)

    res = researcher.tick(desk, ctx, prices=research_px, on_backtest=on_backtest, on_report=lambda r: None)
    research_s = time.time() - t_research
    o.line()
    o.line(o.head("THE GATE, PER STRATEGY") + o.dim(f"  {res['backtests']} backtests clustered into {res['effective_trials']} "
                                                     "independent ideas for the Deflated Sharpe"), at=PLAN["backtests"] + 0.005)
    for rep in res["reports"]:
        on_report(rep)

    # ------------------------------------------------------------------ controls
    o.line()
    o.line(o.head("CONTROLS") + o.dim("  two fakes the desk must catch; never registered, never traded"), at=PLAN["verdicts"] + 0.005)
    controls = []
    for st, what in ((peek_tomorrow(), "a planted look-ahead bug: it reads tomorrow's prices"),
                     (coin_flip(0), "random long / short positions")):
        rep = gate.test_strategy(st, research_px, n_trials=max(res["effective_trials"], 1),
                                 fee_bps=settings.fee_bps, slip_bps=settings.slip_bps)
        crit = qcritic.review(st, research_px, rep, fee_bps=settings.fee_bps, slip_bps=settings.slip_bps)
        record_verdict(desk, "demo-control", st.name, rep, critic=crit, control=True)
        caught_by = "the gate" if not rep.passed else ("the Critic" if crit.verdict == "DISAGREE" else None)
        controls.append({"strategy": st.name, "verdict": rep.verdict, "critic": crit.line(), "caught_by": caught_by})
        o.line(f"  {o.c(st.name, 'bold')}  {o.dim(what)}", at=PLAN["verdicts"] + 0.01 + 0.02 * len(controls) - 0.015)
        o.line(f"    {o.verdict(rep.verdict)}")
        o.line(f"    {o.verdict(crit.line())}")
        o.line("    " + (o.ok(f"CAUGHT by {caught_by}") if caught_by else o.bad("MISSED")),
               at=PLAN["verdicts"] + 0.01 + 0.02 * len(controls))

    # ------------------------------------------------------------------ funnel
    o.line()
    fun = res["funnel"]
    o.line(o.head("THE GATE") + o.dim(f"  {res['tested']} strategies, 7 tests, in order"), at=PLAN["controls"] + 0.005)
    top = max(fun[0][1], 1)
    for k, (nm, cnt) in enumerate(fun):
        colour = "bgreen" if k == len(fun) - 1 else "cyan"
        o.line(f"  {FUNNEL_LABELS.get(nm, nm):<24} {cnt:>3}  {o.c(bar(cnt, top, 32), colour)}",
               at=PLAN["controls"] + (PLAN["funnel"] - PLAN["controls"]) * (k + 1) / len(fun))
    survivors = list(res["survivors"])
    if res.get("skipped"):
        o.line(o.dim(f"  skipped (needs an input the synthetic market does not have): {', '.join(res['skipped'])}"))

    # ------------------------------------------------------------------ validator + critic
    o.line()
    o.line(o.head("VALIDATOR + CRITIC") + o.dim(f"  survivors again at {settings.validator_cost_mult:g}x costs, then the Critic "
                                                 "tries to kill each one"), at=PLAN["funnel"] + 0.005)
    seen = 0

    def on_valid(name: str, rep: gate.GateReport, crit: Any) -> None:
        nonlocal seen
        seen += 1
        frac = PLAN["funnel"] + 0.04 + (PLAN["critic"] - PLAN["funnel"] - 0.04) * seen / max(len(survivors), 1)
        o.line(f"  {o.c(name, 'bold')}", at=frac - 0.02)
        o.line(f"    {o.verdict(rep.verdict)}", at=frac - 0.016)
        for c in getattr(crit, "checks", []) or []:
            o.line("    " + o.dim(check_text(c)), at=frac - 0.01)
        line = crit.line() if crit is not None else "CRITIC | not run | gate failed at higher costs | -"
        o.line(f"    {o.verdict(line)}", at=frac)

    def on_vbt(b: researcher.Backtest) -> None:
        if b.index % 3 == 0 or b.index == b.total:
            o.live(f"  {o.dim('re-testing every trial at')} {settings.validator_cost_mult:g}x {o.dim('costs')} "
                   f"{bar(b.index, b.total, 24)} {b.index:>3}/{b.total}  {o.dim(b.strategy)}",
                   at=PLAN["funnel"] + 0.01 + 0.03 * b.index / b.total, keep=b.index == b.total)
        if b.index == b.total:
            o.end_live()

    val = validator.tick(desk, ctx, prices=research_px, on_result=on_valid, on_backtest=on_vbt)
    approved = list(val["approved"])
    if not survivors:
        o.line("  nothing survived the gate, so nothing to validate. A night with zero survivors is a good night.",
               at=PLAN["critic"])

    # ------------------------------------------------------------------ jane street gate
    o.line()
    o.line(o.head("JANE STREET GATE") + o.dim("  janestreet/agent_skills socratic-tutor quizzes YOU before paper"),
           at=PLAN["critic"] + 0.005)
    if approved:
        o.line(f"  waiting for your quiz: {', '.join(approved)}")
        o.line(o.dim("  level 4 of 5 on every subskill, then: qdesk clear <strategy> --map .desk/gate/<strategy>.md"))
        o.line(o.warn("  the replay below assumes you passed, to show what the paper account would have done"), at=PLAN["jsgate"])
    else:
        o.line("  nothing approved, so nothing to quiz. The paper account stays flat.", at=PLAN["jsgate"])

    # ------------------------------------------------------------------ portfolio + risk + replay
    replay_out: dict[str, Any] | None = None
    book_rows: list[list[str]] = []
    if approved:
        o.line()
        o.line(o.head("PORTFOLIO MANAGER + RISK OFFICER") + o.dim(f"  corr > {settings.corr_merge:g} merged, inverse vol, "
                                                                  f"{settings.target_vol:.0%} vol target, cap {settings.strategy_cap:.0%}"),
               at=PLAN["jsgate"] + 0.005)
        rets, books = portfolio_manager.strategy_books(approved, full, settings.fee_bps, settings.slip_bps, until=cut)
        alloc = qportfolio.allocate(rets, target_vol=settings.target_vol, cap=settings.strategy_cap, corr_merge=settings.corr_merge)
        for nm in approved:
            share = float(alloc.weights.get(nm, 0.0))
            book_rows.append([nm, f"{share:.2f}x" if share else f"merged into {alloc.merged.get(nm, '?')}"])
        lines = table(book_rows, ["strategy", "weight in the book"], "lr")
        for k, ln in enumerate(lines):
            o.line(ln, at=PLAN["jsgate"] + (PLAN["book"] - PLAN["jsgate"]) * (k + 1) / (len(lines) + 1))
        lim = settings.risk
        o.line(o.dim(f"  limits in code: throttle to 0 at {lim['max_dd']:.0%} drawdown, daily halt {lim['daily_loss']:.0%}, "
                     f"gross <= {lim['max_gross']:g}x, kill switch"), at=PLAN["book"])
        o.line()
        o.line(o.head("PAPER REPLAY") + o.dim(f"  the {REPLAY_DAYS} locked days, one bar at a time: signal at the close, "
                                              "fill at the next open"), at=PLAN["book"] + 0.005)
        days = idx[idx >= cut]
        replay_out = replay(alloc.weights, books, full, days, desk, settings, o)
        eq = replay_out["equity"]
        bh = qdata.panel(full, "close").loc[days].pct_change().mean(axis=1).fillna(0.0)
        bh_eq = settings.capital * (1 + bh).cumprod()
        ds, bs = stats(eq), stats(bh_eq)
        rows = [["desk, paper", _pct(ds["return"]), _num(ds["sharpe"]), _pct(ds["max_dd"])],
                [f"equal weight, all {len(full)} markets", _pct(bs["return"]), _num(bs["sharpe"]), _pct(bs["max_dd"])]]
        for ln in table(rows, ["", "return", "Sharpe", "max drawdown"], "lrrr"):
            o.line(ln)
        o.line(o.dim(f"  {replay_out['fills']} paper fills, lowest risk multiplier {replay_out['lowest_multiplier']:.2f}, "
                     f"{replay_out['halted_days']} day{'' if replay_out['halted_days'] == 1 else 's'} halted by the daily loss limit. "
                     "Synthetic data: not a forecast."), at=PLAN["replay"])
        curve = [[iso(t), float(v)] for t, v in eq.items()]
        save_state(desk, "execution", {"at": iso(days[-1]), "broker": "paper", "equity": float(eq.iloc[-1]),
                                        "cash": replay_out["broker"].cash, "start_equity": settings.capital,
                                        "total_return": ds["return"], "drawdown": float(1 - eq.iloc[-1] / eq.max()),
                                        "weights": replay_out["weights"], "curve": curve, "errors": []})
        replay_out["desk_stats"], replay_out["bh_stats"] = ds, bs

    # ------------------------------------------------------------------ end
    o.wait_until(PLAN["end"] - 0.002)
    elapsed = time.time() - t_start
    summary = {
        "label": "SYNTHETIC DEMO: planted edges, not market data",
        "seed": seed,
        "market": {"start": str(idx[0].date()), "end": str(idx[-1].date()), "symbols": list(full),
                   "research_until": str(cut.date()), "replay_days": REPLAY_DAYS},
        "tested": res["tested"], "backtests": res["backtests"], "effective_trials": res["effective_trials"],
        "funnel": res["funnel"], "verdicts": res["verdicts"], "skipped": res.get("skipped", {}),
        "survivors": survivors, "validator": val["lines"], "approved": approved, "controls": controls,
        "book": book_rows,
        "replay": None if replay_out is None else {
            "desk": replay_out["desk_stats"], "equal_weight": replay_out["bh_stats"], "fills": replay_out["fills"],
            "lowest_risk_multiplier": replay_out["lowest_multiplier"], "halted_days": replay_out["halted_days"],
            "kill_switch": replay_out["killed"]},
        "seconds": round(elapsed, 1), "research_seconds": round(research_s, 1),
    }
    (root / "demo.json").write_text(json.dumps(clean(summary), indent=2), encoding="utf-8")
    decide(desk, "demo", f"demo finished in {elapsed:.1f}s", approved=approved)
    o.line()
    o.line(o.head("DONE") + f"  {elapsed:.1f}s  " + o.dim(f"every number above is in {root.as_posix()}/: demo.json, "
                                                          "verdicts.jsonl, winners.json, fills.jsonl"))
    o.line(o.dim("  next: qdesk init, qdesk run --once, then GROKBOT.md for 24/7 or astra/night.sh for the night shift"))
    o.line()
    o.save_log()
    return summary
