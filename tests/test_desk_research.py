"""The TradingAgents bridge, with a fake `tradingagents` binary (no network, no key)."""

import os
import stat
import sys
from pathlib import Path

import pytest

from qdesk import research
from qdesk.strategies import REGISTRY


def fake_binary(tmp_path: Path, body: str, code: int = 0) -> str:
    p = tmp_path / "tradingagents"
    p.write_text(f"#!{sys.executable}\nimport sys\nprint({body!r})\nsys.exit({code})\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def test_question_carries_the_strategy_rule():
    st = REGISTRY["aqr-tsmom"]
    q = research.build_question("spy", st)
    assert "SPY" in q and st.quote in q and "Cite every figure" in q
    assert "No price targets" in q


def test_bad_ticker_is_refused():
    with pytest.raises(ValueError):
        research.build_question("rm -rf /")


def test_missing_binary_explains_how_to_install(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    res = research.research("SPY", out_dir=tmp_path / "out")
    assert not res.ok and "npm i -g @tauric/tradingagents" in res.message
    assert not (tmp_path / "out").exists()


def test_dry_run_sends_nothing(tmp_path):
    res = research.research("QQQ", REGISTRY["turtle-trading"], out_dir=tmp_path, dry_run=True)
    assert res.ok and res.path is None and res.command[1] == "-p"


@pytest.mark.skipif(os.name == "nt", reason="shebang script")
def test_answer_is_saved_with_question_and_sources(tmp_path):
    exe = fake_binary(tmp_path, "SPY rose 12% [1]\n\nSources:\n[1] price_history SPY 1y daily (Tauric, as of 2026-12-14)")
    res = research.research("SPY", REGISTRY["aqr-tsmom"], out_dir=tmp_path / "r", binary=exe)
    assert res.ok and res.exit_code == 0 and res.path is not None
    text = res.path.read_text()
    assert "## Question" in text and "## Answer" in text and "[1] price_history" in text
    assert "WARNING" not in res.message


@pytest.mark.skipif(os.name == "nt", reason="shebang script")
def test_answer_without_sources_is_flagged(tmp_path):
    exe = fake_binary(tmp_path, "SPY looks fine")
    res = research.research("SPY", out_dir=tmp_path / "r", binary=exe)
    assert res.ok and "no numbered sources" in res.message


@pytest.mark.skipif(os.name == "nt", reason="shebang script")
def test_failed_run_is_not_ok(tmp_path):
    exe = fake_binary(tmp_path, "", code=2)
    res = research.research("SPY", out_dir=tmp_path / "r", binary=exe)
    assert not res.ok and res.exit_code == 2 and "no model set" in res.message
