"""The qdesk command line, offline, each test in its own folder."""

import json
from pathlib import Path

import pytest

from qdesk import cli


@pytest.fixture()
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NO_COLOR", "1")
    return tmp_path


def run(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr().out
    return code, out


def test_demo_runs_offline_and_writes_its_files(here, capsys):
    code, out = run(capsys, "demo")
    assert code == 0
    assert "SYNTHETIC DEMO" in out and "THE GATE" in out and "DONE" in out
    root = here / ".desk-demo"
    summary = json.loads((root / "demo.json").read_text())
    assert summary["label"].startswith("SYNTHETIC")
    assert summary["tested"] >= 8
    assert summary["seconds"] < 60
    assert (root / "verdicts.jsonl").exists() and (root / "demo_log.jsonl").exists()
    # the planted look-ahead control must never be approved
    assert "peek-tomorrow" not in summary["approved"]


def test_demo_refuses_a_folder_it_did_not_make(here, capsys):
    (here / "mine").mkdir()
    (here / "mine" / "keep.txt").write_text("x")
    with pytest.raises(RuntimeError):
        cli.main(["demo", "--root", "mine"])
    assert (here / "mine" / "keep.txt").exists()


def test_init_doctor_status(here, capsys):
    code, out = run(capsys, "init", "--capital", "25000")
    assert code == 0 and Path("desk.yaml").exists()
    code, out = run(capsys, "init")
    assert code == 1 and "already exists" in out
    code, out = run(capsys, "doctor", "--offline")
    assert code == 0 and "DOCTOR PASSED" in out
    code, out = run(capsys, "status", "--json")
    d = json.loads(out)
    assert d["desk_running"] is False and d["paper_only"] is True and d["killed"] is False


def test_gate_and_critic_print_their_lines(here, capsys):
    code, out = run(capsys, "gate", "aqr-tsmom")
    assert code == 0
    last = out.strip().splitlines()[-1]
    assert last.startswith("aqr-tsmom | ") and (" | SURVIVES | " in last or " | DIES | " in last)
    code, out = run(capsys, "gate", "aqr-tsmom", "--lock-months", "24", "--json")
    assert json.loads(out)["lock_months"] == 24
    code, out = run(capsys, "critic", "aqr-tsmom")
    assert code == 0 and out.strip().splitlines()[-1].startswith("CRITIC | ")
    rows = [json.loads(x) for x in (here / ".desk" / "verdicts.jsonl").read_text().splitlines()]
    assert len(rows) == 3 and rows[-1]["critic"].startswith("CRITIC | ")


def test_critic_full_reruns_a_strategy_the_gate_killed(here, capsys):
    code, out = run(capsys, "critic", "aqr-momentum-rank", "--full")
    lines = out.strip().splitlines()
    assert code == 0 and " | DIES | " in lines[1]
    assert sum(1 for ln in lines if ln.lstrip().startswith(("future data", "lag +1", "costs x2", "best market",
                                                            "params +-50%"))) == 5
    assert lines[-1].startswith("CRITIC | AGREE | ")


def test_gate_from_a_json_spec(here, capsys):
    Path("spec.json").write_text(json.dumps({"strategy": "turtle-trading", "params": {"channel_scale": 1.5}}))
    code, out = run(capsys, "gate", "spec.json", "--json")
    d = json.loads(out)
    assert code == 0 and d["strategy"] == "turtle-trading" and d["params"]["channel_scale"] == 1.5
    Path("bad.json").write_text(json.dumps({"strategy": "turtle-trading", "params": {"nope": 1}}))
    with pytest.raises(SystemExit):
        cli.main(["gate", "bad.json"])


def test_unknown_strategy_exits_with_a_hint(here):
    with pytest.raises(SystemExit) as e:
        cli.main(["gate", "tsmom"])
    assert "aqr-tsmom" in str(e.value)


def test_kill_and_resume(here, capsys):
    code, out = run(capsys, "kill", "too", "volatile")
    assert code == 0 and "KILL SWITCH ON" in out
    d = json.loads(run(capsys, "status", "--json")[1])
    assert d["killed"] and "too volatile" in str(d["kill_reason"])
    run(capsys, "tick", "risk")                     # the saved risk state now carries the kill reason
    code, out = run(capsys, "resume")
    assert code == 0
    d = json.loads(run(capsys, "status", "--json")[1])
    assert d["killed"] is False and not any("KILL" in f.upper() for f in d["flags"])
    code, out = run(capsys, "brief", "--raw")
    assert "KILL SWITCH" not in out                 # no stale kill line after a resume


def test_tick_and_brief(here, capsys):
    code, out = run(capsys, "tick", "scout")
    assert code == 0 and "markets read" in out
    code, out = run(capsys, "tick", "nonsense")
    assert code == 2
    code, out = run(capsys, "brief", "--raw")
    assert code == 0 and "## Needs your decision" in out and "SYNTHETIC" in out


def test_strategies_json_lists_files(here, capsys):
    code, out = run(capsys, "strategies", "--json")
    rows = json.loads(out)
    assert code == 0 and len(rows) >= 10
    assert all(r["paper"] and r["file"].endswith(".py") for r in rows)


def test_research_dry_run(here, capsys):
    code, out = run(capsys, "research", "SPY", "--strategy", "aqr-tsmom", "--dry-run")
    assert code == 0 and "Research SPY" in out


def test_packets_status_empty(here, capsys):
    code, out = run(capsys, "packets")
    assert code == 0 and "none yet" in out


SKILL_MAP = """Topic: aqr-tsmom                          overall: ########.. 80%
-----------------------------------------------------------------
why the edge exists   [########..]  4/5  * independent
when it loses         [##########]  5/5
sizing and stops      [########..]  4/5
costs                 [########..]  4/5
unseen-data tests     [########..]  {lv}/5
-----------------------------------------------------------------
"""


def test_skill_map_parser():
    levels = cli.parse_skill_map(SKILL_MAP.format(lv=3))
    assert [lv for _, lv in levels] == [4, 5, 4, 4, 3]


def test_clear_needs_approval_and_level_four(here, capsys):
    from qdesk.agents.ledger import set_status
    from qdesk.store import Desk
    Path("map.md").write_text(SKILL_MAP.format(lv=3))
    code, out = run(capsys, "clear", "aqr-tsmom", "--map", "map.md")
    assert code == 1 and "not 'approved'" in out
    set_status(Desk(root=".desk"), "aqr-tsmom", "approved", "test")
    code, out = run(capsys, "clear", "aqr-tsmom", "--map", "map.md")
    assert code == 1 and "Below level 4" in out
    Path("map.md").write_text(SKILL_MAP.format(lv=4))
    code, out = run(capsys, "clear", "aqr-tsmom", "--map", "map.md")
    assert code == 0 and "CLEARED FOR PAPER" in out
    assert (here / ".desk" / "gate" / "aqr-tsmom.md").exists()
    d = json.loads(run(capsys, "status", "--json")[1])
    assert d["strategies"]["cleared"] == ["aqr-tsmom"]


@pytest.mark.parametrize("command", ["demo", "doctor", "init", "run", "start", "stop", "tick", "gate", "critic",
                                     "status", "brief", "strategies", "research", "packets", "13f", "clear",
                                     "kill", "resume"])
def test_every_command_has_help(command, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main([command, "--help"])
    assert e.value.code == 0
    assert "usage: qdesk" in capsys.readouterr().out


def test_top_level_help(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    assert "Paper only" in out and "demo" in out
