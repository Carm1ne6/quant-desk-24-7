"""The 24/7 desk on the synthetic market: every agent, the ledger, the risk rules and the scheduler."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from qdesk import risk as qrisk
from qdesk import supervisor
from qdesk.agents import AGENTS, resolve
from qdesk.agents.base import Context
from qdesk.agents.ledger import awaiting_quiz, set_status, tradeable, winners
from qdesk.agents.risk_officer import approve
from qdesk.config import Settings
from qdesk.store import Desk


@pytest.fixture()
def desk(tmp_path):
    s = Settings(root=str(tmp_path / ".desk"), source="synthetic")
    return Desk(root=s.root), Context(settings=s)


@pytest.fixture(scope="module")
def cycled(tmp_path_factory):
    """One full cycle of every agent, shared by the tests that only read its results."""
    root = tmp_path_factory.mktemp("cycle") / ".desk"
    s = Settings(root=str(root), source="synthetic")
    d, ctx = Desk(root=s.root), Context(settings=s)
    return d, ctx, supervisor.run_cycle(d, ctx)


def test_full_cycle_runs_every_agent(cycled):
    d, ctx, out = cycled
    assert list(out) == ["scout", "researcher", "validator", "portfolio", "risk", "execution", "chief"]
    assert all("error" not in r for r in out.values()), {k: v.get("error") for k, v in out.items()}
    st = supervisor.agent_status(d)
    assert set(st) == set(AGENTS) and all(a["status"] == "ok" for a in st.values())
    decisions = d.read_jsonl("decisions.jsonl")
    assert {r["agent"] for r in decisions} >= set(AGENTS)
    res = out["researcher"]
    assert res["tested"] >= 8 and res["backtests"] > res["tested"]
    assert res["funnel"][0] == ("tested", res["tested"])


def test_nothing_trades_before_the_jane_street_gate(cycled):
    d, ctx, _ = cycled
    assert tradeable(d, jane_street_gate=True) == [n for n, r in winners(d).items() if r["status"] == "cleared"]
    pf = json.loads((Path(ctx.settings.root) / "state" / "portfolio.json").read_text())
    assert tradeable(d) == []                        # nobody passed the quiz in a test
    assert pf["targets"] == {}
    ex = json.loads((Path(ctx.settings.root) / "state" / "execution.json").read_text())
    assert ex["weights"] == {} and ex["fills_this_run"] == 0


def test_cleared_strategy_is_traded_on_paper(desk):
    d, ctx = desk
    set_status(d, "aqr-tsmom", "cleared", "test")
    for n in ("portfolio", "risk", "execution", "chief"):
        out = supervisor.run_agent(d, ctx, n)
        assert "error" not in out, out
    ex = json.loads((Path(ctx.settings.root) / "state" / "execution.json").read_text())
    assert ex["equity"] > 0
    brief = (Path(ctx.settings.root) / "briefs" / "latest.md").read_text()
    assert "## Paper account" in brief


def test_ledger_statuses(desk):
    d, _ = desk
    set_status(d, "a", "approved", "x")
    set_status(d, "b", "cleared", "y")
    assert awaiting_quiz(d) == ["a"]
    assert tradeable(d) == ["b"] and tradeable(d, jane_street_gate=False) == ["a", "b"]
    with pytest.raises(ValueError):
        set_status(d, "c", "live", "no")


def test_kill_switch_zeroes_everything(tmp_path):
    officer = qrisk.RiskOfficer(root=tmp_path)
    officer.kill("test")
    ok, m, _ = officer.check([1.0, 1.0], {"B": 0.3}, None)
    assert approve(officer, {"A": 0.5}, {"B": 0.3}, ok, m, []) == {"A": 0.0, "B": 0.0}


def test_daily_halt_only_reduces(tmp_path):
    officer = qrisk.RiskOfficer(root=tmp_path)
    out = approve(officer, {"A": 0.6, "B": -0.2, "C": 0.3}, {"A": 0.4, "B": 0.1, "C": 0.0}, False, 1.0, [])
    assert out == {"A": 0.4, "B": 0.0, "C": 0.0}


def test_stale_market_only_reduces(tmp_path):
    officer = qrisk.RiskOfficer(root=tmp_path)
    out = approve(officer, {"A": 0.6, "C": 0.3}, {"A": 0.4}, True, 1.0, ["C"])
    assert out["A"] == pytest.approx(0.6) and out["C"] == 0.0


def test_throttle_and_gross_cap(tmp_path):
    officer = qrisk.RiskOfficer(root=tmp_path)
    out = approve(officer, {"A": 0.8, "B": 0.8}, {}, True, 0.5, [])
    assert out == {"A": pytest.approx(0.4), "B": pytest.approx(0.4)}
    out = approve(officer, {"A": 0.8, "B": -0.8}, {}, True, 1.0, [])
    assert sum(abs(v) for v in out.values()) == pytest.approx(1.0)


def test_aliases():
    assert resolve("trade") == ("portfolio", "risk", "execution")
    assert resolve("night") == ("researcher", "validator")
    assert resolve("Risk-Officer") == ("risk",)
    with pytest.raises(KeyError):
        resolve("cfo")


def test_job_schedules():
    j = supervisor.Job("brief", lambda: None, at=["07:30"], tz="America/New_York")
    t = datetime(2026, 12, 15, 12, 31, tzinfo=timezone.utc)          # 07:31 in New York
    assert j.due(t)
    j.mark(t)
    assert not j.due(t)
    assert not j.due(datetime(2026, 12, 15, 14, 0, tzinfo=timezone.utc))
    k = supervisor.Job("scout", lambda: None, every_min=60)
    assert k.due(t)
    k.mark(t)
    assert not k.due(t.replace(minute=59)) and k.due(t.replace(hour=13, minute=31))


def test_an_agent_error_is_recorded_not_raised(desk, monkeypatch):
    d, ctx = desk

    def boom(*_a, **_k):
        raise RuntimeError("data source down")

    monkeypatch.setattr(AGENTS["scout"], "tick", boom)
    out = supervisor.run_agent(d, ctx, "scout")
    assert "data source down" in out["error"]
    assert supervisor.agent_status(d)["scout"]["status"] == "error"
