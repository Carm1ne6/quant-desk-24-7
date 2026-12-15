"""TradingAgents bridge: ask TauricResearch's research terminal a cited question before a strategy is approved.

TradingAgents (Apache-2.0) is not vendored here. The desk calls its command line::

    tradingagents -p "<question>"

which answers one question and prints the answer with a numbered list of sources. The answer is saved
to ``.desk/research/<date>-<ticker>[-<strategy>].md`` together with the exact question and exit code.
TradingAgents researches and answers; it does not trade, and neither does this module.

Install it with one of::

    curl -fsSL https://tauric.ai/tradingagents/install.sh | sh
    npm i -g @tauric/tradingagents

then sign in once (``tradingagents login chatgpt`` uses a ChatGPT plan).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BINARY = "tradingagents"
INSTALL_HELP = """TradingAgents is not on PATH. Install it with one of:
  curl -fsSL https://tauric.ai/tradingagents/install.sh | sh
  npm i -g @tauric/tradingagents
Then sign in once, for example:  tradingagents login chatgpt
Run 'qdesk research <TICKER> --dry-run' to see the question without running it."""

# Exit codes documented by TradingAgents for `tradingagents -p`.
EXIT_MEANING = {0: "answered", 1: "failed", 2: "wrong usage, or no model set", 3: "stopped at a limit; the answer may be partial",
                130: "stopped"}


@dataclass
class ResearchResult:
    ticker: str
    strategy: str | None
    question: str
    command: list[str]
    exit_code: int | None
    answer: str
    path: Path | None
    ok: bool
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {"ticker": self.ticker, "strategy": self.strategy, "exit_code": self.exit_code, "ok": self.ok,
                "path": str(self.path) if self.path else None, "message": self.message}


def available() -> str | None:
    """Path of the tradingagents binary, or None."""
    return shutil.which(BINARY)


def clean_ticker(ticker: str) -> str:
    t = ticker.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-=^/]{0,19}", t):
        raise ValueError(f"not a ticker: {ticker!r}")
    return t


def build_question(ticker: str, strategy: Any | None = None, extra: str = "") -> str:
    """The research question the desk asks before a strategy on ``ticker`` is approved.

    ``strategy`` is a :class:`qdesk.strategies.Strategy` (name, firm, paper, quote, params) or None.
    """
    t = clean_ticker(ticker)
    lines = [f"Research {t} for a paper-trading desk. Cite every figure with its source."]
    if strategy is not None:
        lines += [
            f"The desk wants to run '{strategy.name}' ({strategy.firm}; {strategy.paper}) on {t}.",
            f"Its rule, in the source's words: \"{strategy.quote}\"",
            f"Its settings: {strategy.params}.",
        ]
    lines += [
        "Answer in this order, short:",
        f"1. Regime: how {t} has traded over the last 12 months (trend, volatility, drawdowns, correlation to its benchmark).",
        f"2. Fit: does that history suit the rule above, and in which conditions has this kind of rule lost money on {t}?" if strategy
        else f"2. What drives {t} now, and what has moved it most in the last quarter?",
        f"3. Risks: the events in the next 3 months that could make a position in {t} lose (earnings, macro dates, flows).",
        "4. What would show early that the strategy is not working.",
        "No price targets and no trade recommendation. Say what the data shows and where it came from.",
    ]
    if extra.strip():
        lines.append(f"Also: {extra.strip()}")
    return "\n".join(lines)


def research(ticker: str, strategy: Any | None = None, out_dir: str | Path = ".desk/research", extra: str = "",
             timeout_s: int = 1800, limit_time: str | None = "20m", dry_run: bool = False,
             binary: str | None = None) -> ResearchResult:
    """Run TradingAgents on one question and save the cited answer. Never raises for a missing binary."""
    t = clean_ticker(ticker)
    q = build_question(t, strategy, extra)
    exe = binary or available()
    cmd = [exe or BINARY, "-p", q]
    if limit_time:
        cmd += ["--limit", f"question.time={limit_time}"]
    name = getattr(strategy, "name", None)
    if dry_run:
        return ResearchResult(t, name, q, cmd, None, "", None, True, "dry run: the question was not sent")
    if not exe:
        return ResearchResult(t, name, q, cmd, None, "", None, False, INSTALL_HELP)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        code: int | None = p.returncode
        answer, err = p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        code = None
        answer = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = f"stopped by qdesk after {timeout_s} s"
    except OSError as e:
        return ResearchResult(t, name, q, cmd, None, "", None, False, f"could not start {exe}: {e}")
    meaning = EXIT_MEANING.get(code, "unknown exit code") if code is not None else "timed out"
    path = save(out_dir, t, name, q, cmd, code, meaning, answer, err)
    ok = code in (0, 3) and bool(answer.strip())
    has_sources = bool(re.search(r"^\s*\[\d+\]", answer, re.M))
    msg = f"tradingagents exit {code} ({meaning}); saved {path}"
    if ok and not has_sources:
        msg += "; WARNING: no numbered sources found in the answer, treat its figures as unverified"
    return ResearchResult(t, name, q, cmd, code, answer, path, ok, msg)


def save(out_dir: str | Path, ticker: str, strategy: str | None, question: str, cmd: list[str], code: int | None,
         meaning: str, answer: str, err: str) -> Path:
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    stem = f"{now:%Y-%m-%d}-{ticker.replace('/', '_')}" + (f"-{strategy}" if strategy else "")
    path = folder / f"{stem}.md"
    n = 2
    while path.exists():
        path = folder / f"{stem}-{n}.md"
        n += 1
    shown = " ".join(c if c != question else '"<question below>"' for c in cmd)
    body = [
        f"# TradingAgents research: {ticker}" + (f" for {strategy}" if strategy else ""),
        "",
        f"- asked: {now.isoformat(timespec='seconds')}",
        f"- command: `{shown}`",
        f"- exit code: {code} ({meaning})",
        "- source: TradingAgents by TauricResearch (Apache-2.0), called through its CLI. Every figure should carry a [n] source.",
        "",
        "## Question",
        "",
        question,
        "",
        "## Answer",
        "",
        answer.strip() or "(no answer printed)",
    ]
    if err.strip():
        body += ["", "## stderr", "", "```", err.strip()[-4000:], "```"]
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return path
