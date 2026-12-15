"""desk.yaml: the YAML subset, the defaults, and limits that can only get stricter."""

from pathlib import Path

import pytest

from qdesk import config

ROOT = Path(__file__).resolve().parents[1]


def test_example_file_parses_to_the_defaults():
    s = config.from_dict(config.parse_yaml((ROOT / "desk.example.yaml").read_text()))
    d = config.Settings()
    assert s.warnings == []
    assert s.to_dict() == {**d.to_dict(), "capital": 10000.0}


def test_round_trip_through_dump():
    s = config.Settings(source="binance", symbols=["BTCUSDT", "ETHUSDT"], capital=25_000)
    back = config.from_dict(config.parse_yaml(config.dump_yaml(s.to_yaml_dict())))
    assert back.to_dict() == s.to_dict()


def test_scalars_lists_comments_and_quotes():
    d = config.parse_yaml('a:\n  b: 1  # one\n  c: [x, "y, z", 2.5]\n  d: "07:30"\n  e: true\n  f: null\n')
    assert d == {"a": {"b": 1, "c": ["x", "y, z", 2.5], "d": "07:30", "e": True, "f": None}}


def test_block_lists_and_tabs_are_refused():
    with pytest.raises(ValueError):
        config.parse_yaml("a:\n  - x\n")
    with pytest.raises(ValueError):
        config.parse_yaml("a:\n\tb: 1\n")


def test_risk_can_only_get_stricter():
    s = config.from_dict({"risk": {"max_dd": 0.40, "daily_loss": 0.01, "max_gross": 3, "nonsense": 1}})
    assert s.risk["max_dd"] == config.RISK_DEFAULTS["max_dd"]
    assert s.risk["daily_loss"] == 0.01
    assert s.risk["max_gross"] == config.RISK_DEFAULTS["max_gross"]
    assert any("looser" in w for w in s.warnings)
    assert any("nonsense" in w for w in s.warnings)


def test_risk_defaults_match_the_code_limits():
    from qdesk.risk import Limits
    lim = Limits()
    for k, v in config.RISK_DEFAULTS.items():
        assert float(getattr(lim, k)) == pytest.approx(v)


def test_no_live_broker_and_bad_values_raise():
    with pytest.raises(ValueError):
        config.from_dict({"paper": {"broker": "live"}})
    with pytest.raises(ValueError):
        config.from_dict({"market": {"source": "bloomberg"}})
    with pytest.raises(ValueError):
        config.from_dict({"schedule": {"researcher_at_utc": "25:00"}})


def test_schedules_never_below_five_minutes():
    s = config.from_dict({"schedule": {"trade_every_min": 1}})
    assert s.trade_every_min == 5
    assert s.warnings


def test_missing_file_means_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert config.load().source == "synthetic"
    with pytest.raises(FileNotFoundError):
        config.load(tmp_path / "nope.yaml")
