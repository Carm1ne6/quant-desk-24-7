"""Risk Officer: hard limits in code. No prompt can change them; only a human edits Limits.

    drawdown throttle   m = max(0, 1 - D / Dmax), D = drawdown from the equity peak. At D >= Dmax the
                        multiplier is 0 and the kill switch engages.
    daily loss halt     down `daily_loss` or more since the previous day's close: reduce-only orders
    gross cap           sum of |weights| <= max_gross
    stale prices        last price older than `stale_hours`: reduce-only orders
    kill switch         the file .desk/KILL. While it exists every target is 0. Only a human removes it
                        (RiskOfficer.resume or `qdesk resume`).

The math follows roan-maverick/Grok-Bot-Trader's Risk Officer (MIT).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Limits:
    max_dd: float = 0.15          # drawdown that flattens the book and engages the kill switch
    daily_loss: float = 0.02      # loss since yesterday's close that halts new risk
    max_gross: float = 1.0        # total exposure as a multiple of equity
    stale_hours: float = 72.0     # prices older than this: reduce-only


def throttle(drawdown: float, max_dd: float) -> float:
    """m = max(0, 1 - D / Dmax)."""
    return max(0.0, 1.0 - drawdown / max_dd) if max_dd > 0 else 1.0


def reduce_only(target: float, current: float) -> float:
    """Allow a move only if it shrinks the position toward zero: no new positions, no flips, no adding."""
    if current == 0 or target * current <= 0:
        return 0.0
    return target if abs(target) < abs(current) else current


def _utc(t: datetime | pd.Timestamp | str) -> pd.Timestamp:
    ts = pd.Timestamp(t)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


class RiskOfficer:
    """check() measures, approve() enforces. The kill file lives in `root` (default .desk/)."""

    def __init__(self, limits: Limits | None = None, root: str | Path = ".desk"):
        self.limits = limits or Limits()
        self.root = Path(root)

    # ---- kill switch
    @property
    def kill_file(self) -> Path:
        return self.root / "KILL"

    def killed(self) -> str | None:
        """The kill reason while the switch is engaged, else None."""
        if self.kill_file.exists():
            return self.kill_file.read_text(encoding="utf-8").strip() or "kill switch engaged"
        return None

    def kill(self, reason: str) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.kill_file.write_text(f"{reason} ({stamp})\n", encoding="utf-8")

    def resume(self) -> bool:
        """Remove the kill switch (a human decision). True if it was engaged."""
        if self.kill_file.exists():
            self.kill_file.unlink()
            return True
        return False

    # ---- measurements
    @staticmethod
    def drawdown(equity_curve: pd.Series | Sequence[float]) -> float:
        eq = np.asarray(pd.Series(equity_curve, dtype=float).dropna())
        if len(eq) == 0:
            return 0.0
        peak = float(np.max(eq))
        return float(1.0 - eq[-1] / peak) if peak > 0 else 0.0

    @staticmethod
    def day_return(equity_curve: pd.Series | Sequence[float]) -> float:
        """Return since the previous day's last mark (or the previous point when there are no dates)."""
        s = pd.Series(equity_curve, dtype=float).dropna()
        if len(s) < 2:
            return 0.0
        if isinstance(s.index, pd.DatetimeIndex):
            day = s.index[-1].normalize()
            before = s[s.index.normalize() < day]
            if before.empty:
                return 0.0
            return float(s.iloc[-1] / before.iloc[-1] - 1.0)
        return float(s.iloc[-1] / s.iloc[-2] - 1.0)

    def check(self, equity_curve: pd.Series | Sequence[float], positions: Mapping[str, float] | pd.Series,
              last_prices_time: datetime | pd.Timestamp | str | None,
              now: datetime | pd.Timestamp | str | None = None) -> tuple[bool, float, list[str]]:
        """(ok, multiplier, reasons). ok is False when new risk is not allowed (halt, stale, kill).

        positions: current weights per symbol (fraction of equity). now defaults to the current UTC time;
        pass the replay clock when replaying history.
        """
        lim = self.limits
        reasons: list[str] = []
        dd = self.drawdown(equity_curve)
        m = throttle(dd, lim.max_dd)
        if dd >= lim.max_dd and not self.killed():
            self.kill(f"drawdown {dd:.1%} hit the {lim.max_dd:.0%} limit")
        if dd > 0:
            reasons.append(f"drawdown {dd:.1%}, throttle {m:.2f}")
        ok = True
        day = self.day_return(equity_curve)
        if day <= -lim.daily_loss:
            ok = False
            reasons.append(f"HALT: down {-day:.1%} today (limit {lim.daily_loss:.0%}), reduce-only")
        gross = float(sum(abs(float(v)) for v in dict(positions).values()))
        if gross > lim.max_gross + 1e-9:
            reasons.append(f"gross {gross:.2f} above {lim.max_gross:.2f}, scaled down")
        if last_prices_time is not None:
            clock = _utc(now if now is not None else datetime.now(timezone.utc))
            age = (clock - _utc(last_prices_time)).total_seconds() / 3600
            if age > lim.stale_hours:
                ok = False
                reasons.append(f"STALE: prices {age:.0f}h old (limit {lim.stale_hours:.0f}h), reduce-only")
        killed = self.killed()
        if killed:
            ok, m = False, 0.0
            reasons.append(f"KILL SWITCH: {killed}")
        return ok, m, reasons

    def approve(self, targets: Mapping[str, float] | pd.Series, current: Mapping[str, float] | pd.Series,
                ok: bool, multiplier: float) -> dict[str, float]:
        """Apply a check() result to target weights: throttle, gross cap, reduce-only when not ok, 0 if killed."""
        tg = {k: float(v) for k, v in dict(targets).items()}
        cur = {k: float(v) for k, v in dict(current).items()}
        syms = sorted(set(tg) | set(cur))
        out = {s: tg.get(s, 0.0) * multiplier for s in syms}
        gross = sum(abs(v) for v in out.values())
        if gross > self.limits.max_gross:
            out = {s: v * self.limits.max_gross / gross for s, v in out.items()}
        if self.killed():
            return {s: 0.0 for s in syms}
        if not ok:
            out = {s: reduce_only(out[s], cur.get(s, 0.0)) for s in syms}
        return out
