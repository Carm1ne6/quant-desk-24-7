"""The seven agents of the desk. Each module has ``tick(desk, ctx) -> dict``.

    scout        Market Scout          trend, volatility regime, data age, TradingView packets
    researcher   Strategy Researcher   every strategy through the 7-test gate
    validator    Validator             survivors again at 1.5x costs, then the Critic
    portfolio    Portfolio Manager     correlation merge, inverse vol, 12% volatility target
    risk         Risk Officer          drawdown throttle, daily loss halt, gross cap, stale data, kill switch
    execution    Execution Trader      paper fills only
    chief        Chief of Staff        the brief
"""

from __future__ import annotations

from types import ModuleType

from . import chief, execution, portfolio_manager, researcher, risk_officer, scout, validator

AGENTS: dict[str, ModuleType] = {
    "scout": scout,
    "researcher": researcher,
    "validator": validator,
    "portfolio": portfolio_manager,
    "risk": risk_officer,
    "execution": execution,
    "chief": chief,
}

TRADE_LOOP = ("portfolio", "risk", "execution")

# names people and Bots also use
ALIASES: dict[str, tuple[str, ...]] = {
    "research": ("researcher",),
    "validate": ("validator",),
    "portfolio_manager": ("portfolio",),
    "risk_officer": ("risk",),
    "execute": ("execution",),
    "trade": TRADE_LOOP,
    "night": ("researcher", "validator"),
    "brief": ("chief",),
}


def resolve(name: str) -> tuple[str, ...]:
    """Agent name or alias -> the agents to run, in order."""
    key = name.strip().lower().replace("-", "_")
    if key in AGENTS:
        return (key,)
    if key in ALIASES:
        return ALIASES[key]
    raise KeyError(f"unknown agent {name!r}. Use one of: {', '.join([*AGENTS, 'trade', 'night'])}")


__all__ = ["AGENTS", "ALIASES", "TRADE_LOOP", "resolve"]
