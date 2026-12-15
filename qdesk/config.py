"""Desk settings: one file, ``desk.yaml``, read with a small YAML-subset parser (no PyYAML needed).

The parser understands what ``desk.example.yaml`` uses: nested mappings by indentation, ``key: value``
scalars (strings, numbers, booleans, null), inline lists ``[a, b]`` and ``#`` comments.

Risk limits are special. Their defaults live in code (:class:`qdesk.risk.Limits`). ``desk.yaml`` may
make a limit stricter, never looser: a looser value is replaced by the code default and reported.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .risk import Limits

CONFIG_FILE = "desk.yaml"

SOURCES = ("synthetic", "binance", "yfinance")
BROKERS = ("paper", "alpaca-paper")

# The code limits (qdesk.risk.Limits). desk.yaml can only tighten these (see clamp_risk).
RISK_DEFAULTS: dict[str, float] = {k: float(v) for k, v in asdict(Limits()).items()}


# ---------------------------------------------------------------- a small YAML subset

def _scalar(text: str) -> Any:
    t = text.strip()
    if t == "" or t in ("~", "null", "None"):
        return None
    if t in ("true", "True", "yes"):
        return True
    if t in ("false", "False", "no"):
        return False
    if (t.startswith('"') and t.endswith('"')) or (t.startswith("'") and t.endswith("'")):
        return t[1:-1]
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1].strip()
        return [] if not inner else [_scalar(x) for x in _split_list(inner)]
    if re.fullmatch(r"[+-]?\d+", t):
        return int(t)
    if re.fullmatch(r"[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?", t):
        return float(t)
    return t


def _split_list(inner: str) -> list[str]:
    out, cur, quote = [], "", ""
    for ch in inner:
        if quote:
            cur += ch
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
            cur += ch
        elif ch == ",":
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return [x.strip() for x in out if x.strip()]


def _strip_comment(line: str) -> str:
    quote = ""
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def parse_yaml(text: str) -> dict[str, Any]:
    """Parse the YAML subset described in the module docstring into nested dicts."""
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]
    for n, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw).rstrip()
        if not line.strip():
            continue
        if "\t" in line[: len(line) - len(line.lstrip())]:
            raise ValueError(f"line {n}: use spaces, not tabs, for indentation")
        indent = len(line) - len(line.lstrip(" "))
        body = line.strip()
        if body.startswith("- "):
            raise ValueError(f"line {n}: block lists are not supported, write [a, b] on one line")
        if ":" not in body:
            raise ValueError(f"line {n}: expected 'key: value', got {body!r}")
        key, _, value = body.partition(":")
        key = key.strip().strip("\"'")
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if value.strip() == "":
            child: dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = _scalar(value)
    return root


def dump_yaml(data: dict[str, Any], indent: int = 0) -> str:
    """Write nested dicts back in the same subset (used by ``qdesk init``)."""
    lines: list[str] = []
    pad = " " * indent
    for k, v in data.items():
        if isinstance(v, dict):
            lines.append(f"{pad}{k}:")
            lines.append(dump_yaml(v, indent + 2))
        else:
            lines.append(f"{pad}{k}: {_fmt(v)}")
    return "\n".join(x for x in lines if x != "")


def _fmt(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_fmt(x) for x in v) + "]"
    if isinstance(v, str):
        needs_quotes = v == "" or ":" in v or "#" in v or v.strip() != v or _scalar(v) != v
        return f'"{v}"' if needs_quotes else v
    return str(v)


# ---------------------------------------------------------------- settings

@dataclass
class Settings:
    root: str = ".desk"
    source: str = "synthetic"
    symbols: list[str] = field(default_factory=list)  # empty = the source's default universe
    interval: str = "1d"
    seed: int = 7
    broker: str = "paper"
    capital: float = 10_000.0
    strategies: list[str] | str = "all"
    fee_bps: float = 5.0
    slip_bps: float = 5.0
    validator_cost_mult: float = 1.5
    jane_street_gate: bool = True
    target_vol: float = 0.12
    strategy_cap: float = 0.30
    corr_merge: float = 0.7
    risk: dict[str, float] = field(default_factory=lambda: dict(RISK_DEFAULTS))
    scout_every_min: float = 60.0
    researcher_at_utc: str = "22:00"
    validator_every_hours: float = 6.0
    trade_every_min: float = 15.0
    briefs_at: list[str] = field(default_factory=lambda: ["07:30", "16:30"])
    briefs_tz: str = "America/New_York"
    tradingview_dir: str = ".desk/packets"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("warnings", None)
        return d

    def to_yaml_dict(self) -> dict[str, Any]:
        """The nested layout of desk.yaml."""
        return {
            "desk": {"root": self.root},
            "market": {"source": self.source, "symbols": list(self.symbols), "interval": self.interval, "seed": self.seed},
            "paper": {"broker": self.broker, "capital": self.capital},
            "research": {
                "strategies": self.strategies if isinstance(self.strategies, str) else list(self.strategies),
                "fee_bps": self.fee_bps,
                "slip_bps": self.slip_bps,
                "validator_cost_mult": self.validator_cost_mult,
                "jane_street_gate": self.jane_street_gate,
            },
            "portfolio": {"target_vol": self.target_vol, "cap": self.strategy_cap, "corr_merge": self.corr_merge},
            "risk": dict(self.risk),
            "schedule": {
                "scout_every_min": self.scout_every_min,
                "researcher_at_utc": self.researcher_at_utc,
                "validator_every_hours": self.validator_every_hours,
                "trade_every_min": self.trade_every_min,
                "briefs_at": list(self.briefs_at),
                "briefs_tz": self.briefs_tz,
            },
            "tradingview": {"dir": self.tradingview_dir},
        }


def clamp_risk(user: dict[str, Any] | None) -> tuple[dict[str, float], list[str]]:
    """Merge user risk values with the code defaults, keeping only changes that make a limit stricter."""
    out = dict(RISK_DEFAULTS)
    notes: list[str] = []
    for k, v in (user or {}).items():
        if k not in RISK_DEFAULTS:
            notes.append(f"risk.{k} is not a known limit and was ignored")
            continue
        try:
            val = float(v)
        except (TypeError, ValueError):
            notes.append(f"risk.{k}={v!r} is not a number; kept {RISK_DEFAULTS[k]}")
            continue
        if val <= 0:
            notes.append(f"risk.{k}={val} must be above 0; kept {RISK_DEFAULTS[k]}")
            continue
        if val > RISK_DEFAULTS[k]:
            notes.append(f"risk.{k}={val} is looser than the code limit {RISK_DEFAULTS[k]}; kept {RISK_DEFAULTS[k]}")
            continue
        out[k] = val
    return out, notes


def from_dict(d: dict[str, Any]) -> Settings:
    s = Settings()
    g = lambda sec, key, default: (d.get(sec) or {}).get(key, default)  # noqa: E731
    s.root = str(g("desk", "root", s.root))
    s.source = str(g("market", "source", s.source))
    syms = g("market", "symbols", s.symbols)
    s.symbols = [str(x) for x in syms] if isinstance(syms, list) else [x.strip() for x in str(syms or "").split(",") if x.strip()]
    s.interval = str(g("market", "interval", s.interval))
    s.seed = int(g("market", "seed", s.seed))
    s.broker = str(g("paper", "broker", s.broker))
    s.capital = float(g("paper", "capital", s.capital))
    strat = g("research", "strategies", s.strategies)
    s.strategies = "all" if strat in (None, "all") else ([str(x) for x in strat] if isinstance(strat, list) else [str(strat)])
    s.fee_bps = float(g("research", "fee_bps", s.fee_bps))
    s.slip_bps = float(g("research", "slip_bps", s.slip_bps))
    s.validator_cost_mult = float(g("research", "validator_cost_mult", s.validator_cost_mult))
    s.jane_street_gate = bool(g("research", "jane_street_gate", s.jane_street_gate))
    s.target_vol = float(g("portfolio", "target_vol", s.target_vol))
    s.strategy_cap = float(g("portfolio", "cap", s.strategy_cap))
    s.corr_merge = float(g("portfolio", "corr_merge", s.corr_merge))
    s.risk, notes = clamp_risk(d.get("risk"))
    s.scout_every_min = float(g("schedule", "scout_every_min", s.scout_every_min))
    s.researcher_at_utc = str(g("schedule", "researcher_at_utc", s.researcher_at_utc))
    s.validator_every_hours = float(g("schedule", "validator_every_hours", s.validator_every_hours))
    s.trade_every_min = float(g("schedule", "trade_every_min", s.trade_every_min))
    b = g("schedule", "briefs_at", s.briefs_at)
    s.briefs_at = [str(x) for x in b] if isinstance(b, list) else [str(b)]
    s.briefs_tz = str(g("schedule", "briefs_tz", s.briefs_tz))
    s.tradingview_dir = str(g("tradingview", "dir", s.tradingview_dir))
    s.warnings = notes + validate(s)
    return s


def validate(s: Settings) -> list[str]:
    """Hard errors raise; soft problems come back as warnings."""
    if s.source not in SOURCES:
        raise ValueError(f"market.source must be one of {', '.join(SOURCES)} (got {s.source!r})")
    if s.broker not in BROKERS:
        raise ValueError(f"paper.broker must be one of {', '.join(BROKERS)}; there is no live broker (got {s.broker!r})")
    if s.capital <= 0:
        raise ValueError("paper.capital must be above 0")
    for hhmm in [s.researcher_at_utc, *s.briefs_at]:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hhmm):
            raise ValueError(f"schedule time {hhmm!r} must be HH:MM")
    warns: list[str] = []
    if s.validator_cost_mult < 1.0:
        warns.append(f"research.validator_cost_mult={s.validator_cost_mult} is below 1.0; the Validator uses 1.0")
        s.validator_cost_mult = 1.0
    for name, every in (("scout_every_min", s.scout_every_min), ("trade_every_min", s.trade_every_min)):
        if every < 5:
            warns.append(f"schedule.{name}={every} is below 5 minutes; set to 5")
            setattr(s, name, 5.0)
    if s.source == "synthetic" and s.symbols:
        warns.append("market.source is synthetic: market.symbols is ignored, the synthetic universe is used")
    return warns


def load(path: str | Path | None = None) -> Settings:
    """Read desk.yaml (or the given file). No file means the defaults: the offline synthetic market."""
    p = Path(path) if path else Path(CONFIG_FILE)
    if not p.exists():
        if path:
            raise FileNotFoundError(f"config file not found: {p}")
        return from_dict({})
    return from_dict(parse_yaml(p.read_text(encoding="utf-8")))


def write(s: Settings, path: str | Path = CONFIG_FILE) -> Path:
    p = Path(path)
    header = "# Quant Desk 24/7 settings, written by `qdesk init`. Every key is explained in desk.example.yaml.\n"
    p.write_text(header + dump_yaml(s.to_yaml_dict()) + "\n", encoding="utf-8")
    return p
