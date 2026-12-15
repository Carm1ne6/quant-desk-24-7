"""Terminal output: ANSI colours when stdout is a terminal, plain text otherwise, and optional pacing.

Colours are off when stdout is not a TTY, when ``NO_COLOR`` is set, or with ``--no-color``.
``Out`` can also pace its lines to a target duration (``qdesk demo --pace 55``) for screen recordings, and
keeps a plain-text log of every line with its time offset.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import TextIO

_ANSI = re.compile(r"\x1b\[[0-9;]*m")

CODES = {
    "bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "blue": "34", "magenta": "35",
    "cyan": "36", "white": "37", "grey": "90", "bred": "91", "bgreen": "92", "byellow": "93", "bcyan": "96",
}


def use_color(stream: TextIO, flag: bool | None = None) -> bool:
    if flag is not None:
        return flag
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return bool(getattr(stream, "isatty", lambda: False)())


def strip(text: str) -> str:
    return _ANSI.sub("", text)


class Out:
    """Line printer with colours, pacing and a timed log."""

    def __init__(self, stream: TextIO | None = None, color: bool | None = None, pace_s: float | None = None,
                 log_path: str | Path | None = None):
        self.stream = stream or sys.stdout
        self.color = use_color(self.stream, color)
        self.tty = bool(getattr(self.stream, "isatty", lambda: False)())
        self.pace_s = pace_s if pace_s and pace_s > 0 else None
        self.t0 = time.time()
        self.log: list[dict[str, object]] = []
        self.log_path = Path(log_path) if log_path else None
        self._live = False
        try:                                              # a console that cannot print the bar blocks gets # and .
            "\u2588\u2591".encode(getattr(self.stream, "encoding", None) or "utf-8")
            self._ascii = False
        except (UnicodeEncodeError, LookupError):
            self._ascii = True

    def _text(self, text: str) -> str:
        return text.replace("\u2588", "#").replace("\u2591", ".") if self._ascii else text

    # colours -----------------------------------------------------------------
    def c(self, text: object, *styles: str) -> str:
        if not self.color or not styles:
            return str(text)
        seq = ";".join(CODES[s] for s in styles if s in CODES)
        return f"\x1b[{seq}m{text}\x1b[0m"

    def ok(self, text: object) -> str:
        return self.c(text, "bgreen", "bold")

    def bad(self, text: object) -> str:
        return self.c(text, "bred", "bold")

    def warn(self, text: object) -> str:
        return self.c(text, "byellow")

    def dim(self, text: object) -> str:
        return self.c(text, "grey")

    def head(self, text: object) -> str:
        return self.c(text, "bcyan", "bold")

    def verdict(self, line: str) -> str:
        """Colour the SURVIVES / DIES / AGREE / DISAGREE word of a verdict or critic line."""
        for word, fn in ((" SURVIVES ", self.ok), (" DIES ", self.bad), (" DISAGREE ", self.bad), (" AGREE ", self.ok),
                         (" SKIPPED ", self.warn)):
            if word in line:
                return line.replace(word, f" {fn(word.strip())} ", 1)
        return line

    # pacing ------------------------------------------------------------------
    def wait_until(self, frac: float) -> None:
        """With --pace, hold until ``frac`` (0..1) of the target duration has passed."""
        if self.pace_s is None:
            return
        target = self.t0 + max(0.0, min(1.0, frac)) * self.pace_s
        delay = target - time.time()
        if delay > 0:
            time.sleep(delay)

    # printing ----------------------------------------------------------------
    def line(self, text: str = "", at: float | None = None) -> None:
        if at is not None:
            self.wait_until(at)
        if self._live:
            self.stream.write("\r\x1b[2K" if self.tty else "\n")
            self._live = False
        text = self._text(text)
        self.stream.write(text + "\n")
        self.stream.flush()
        self.log.append({"t": round(time.time() - self.t0, 3), "line": strip(text)})

    def live(self, text: str, at: float | None = None, keep: bool = False) -> None:
        """A progress line that rewrites itself in place on a terminal.

        Off a terminal (a pipe, a log file) only the calls with ``keep=True`` are printed, as normal lines.
        """
        if at is not None:
            self.wait_until(at)
        text = self._text(text)
        if self.tty:
            cols = shutil.get_terminal_size((120, 24)).columns
            if len(strip(text)) > cols - 1:          # a wrapped live line cannot be rewritten in place
                text = strip(text)[: cols - 1]
            self.stream.write("\r\x1b[2K" + text)
            self.stream.flush()
            self._live = True
            self.log.append({"t": round(time.time() - self.t0, 3), "line": strip(text), "live": True})
        elif keep:
            self.line(text)

    def end_live(self) -> None:
        if self._live:
            self.stream.write("\n")
            self.stream.flush()
            self._live = False

    def save_log(self) -> Path | None:
        if not self.log_path:
            return None
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("w", encoding="utf-8") as f:
            for row in self.log:
                f.write(json.dumps(row) + "\n")
        return self.log_path


def bar(n: float, total: float, width: int = 24, full: str = "█", empty: str = "░") -> str:
    k = 0 if total <= 0 else int(round(width * max(0.0, min(1.0, n / total))))
    return full * k + empty * (width - k)


def table(rows: list[list[str]], header: list[str] | None = None, align: str | None = None, indent: int = 2) -> list[str]:
    """Fixed-width text table. ``align`` is one letter per column: l or r. Width ignores ANSI codes."""
    allrows = ([header] if header else []) + rows
    if not allrows:
        return []
    n = max(len(r) for r in allrows)
    w = [max(len(strip(str(r[i]))) if i < len(r) else 0 for r in allrows) for i in range(n)]
    al = (align or "l" * n).ljust(n, "l")

    def fmt(r: list[str]) -> str:
        cells = []
        for i in range(n):
            v = str(r[i]) if i < len(r) else ""
            pad = w[i] - len(strip(v))
            cells.append(" " * pad + v if al[i] == "r" else v + " " * pad)
        return " " * indent + "  ".join(cells).rstrip()

    out = []
    if header:
        out.append(fmt(header))
        out.append(" " * indent + "  ".join("-" * x for x in w))
    out += [fmt(r) for r in rows]
    return out
