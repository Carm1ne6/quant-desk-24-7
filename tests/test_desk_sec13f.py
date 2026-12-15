"""The 13F port, offline: XML parsing, quarter comparison, consensus, and the User-Agent rule."""

import pandas as pd
import pytest

from qdesk import sec13f

XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">
  <infoTable><nameOfIssuer>APPLE INC</nameOfIssuer><cusip>037833100</cusip><value>1000000</value>
    <shrsOrPrnAmt><sshPrnamt>5000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt></infoTable>
  <infoTable><nameOfIssuer>APPLE INC</nameOfIssuer><cusip>037833100</cusip><value>200000</value>
    <shrsOrPrnAmt><sshPrnamt>1000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt></infoTable>
  <infoTable><nameOfIssuer>APPLE INC</nameOfIssuer><cusip>037833100</cusip><value>50000</value>
    <shrsOrPrnAmt><sshPrnamt>300</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt><putCall>Put</putCall></infoTable>
  <infoTable><nameOfIssuer>US TREASURY</nameOfIssuer><cusip>912828XX0</cusip><value>900000</value>
    <shrsOrPrnAmt><sshPrnamt>900000</sshPrnamt><sshPrnamtType>PRN</sshPrnamtType></shrsOrPrnAmt></infoTable>
  <infoTable><nameOfIssuer>NVIDIA CORP</nameOfIssuer><cusip>67066G104</cusip><value>3000000</value>
    <shrsOrPrnAmt><sshPrnamt>20000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt></infoTable>
</informationTable>"""


def test_parse_skips_options_and_bonds_and_sums_lines():
    df = sec13f.parse_info_table(XML).set_index("cusip")
    assert list(df.index) == ["037833100", "67066G104"]
    assert df.loc["037833100", "shares"] == 6000 and df.loc["037833100", "value"] == 1_200_000


def test_old_filings_are_in_thousands():
    df = sec13f.parse_info_table(XML, multiplier=1000.0).set_index("cusip")
    assert df.loc["67066G104", "value"] == 3_000_000_000


def test_compare_new_exit_add():
    cur = pd.DataFrame({"cusip": ["A", "B"], "name": ["AAA", "BBB"], "value": [200.0, 50.0], "shares": [20.0, 5.0]})
    prev = pd.DataFrame({"cusip": ["A", "C"], "name": ["AAA", "CCC"], "value": [100.0, 70.0], "shares": [10.0, 7.0]})
    m = sec13f.compare(cur, prev).set_index("cusip")
    assert m.loc["B", "kind"] == "NEW" and m.loc["C", "kind"] == "EXIT" and m.loc["A", "kind"] == "hold"
    assert m.loc["A", "trade"] == pytest.approx(100.0)       # 10 more shares at 10
    assert m.loc["A", "chg_pct"] == pytest.approx(100.0)


def test_consensus_counts_funds():
    flat = pd.DataFrame({"fund": ["F1", "F2", "F3"], "cusip": ["A", "A", "B"], "name": ["AAA", "AAA", "BBB"],
                         "trade": [2e6, 3e6, -5e6]})
    c = sec13f.consensus(flat)
    assert c["added"].iloc[0]["funds"] == 2 and c["cut"].iloc[0]["name"] == "BBB"


def test_user_agent_is_required(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(sec13f.MissingUserAgent):
        sec13f.run()
    monkeypatch.setenv("SEC_USER_AGENT", "no email here")
    with pytest.raises(sec13f.MissingUserAgent):
        sec13f.user_agent()


def test_the_nine_funds():
    assert set(sec13f.FUNDS) == {"Citadel Advisors", "Jane Street", "Renaissance", "Bridgewater", "Two Sigma",
                                 "D. E. Shaw", "Millennium", "AQR", "Point72"}
