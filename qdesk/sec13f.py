"""What the big funds bought, added, cut and sold last quarter, from their SEC 13F-HR filings.

Ported from Carm1ne6/quant-strategies ``bots/sec-13f-tracker`` (MIT) to the standard library: urllib for
HTTP, xml.etree for the information tables, pandas for the comparison.

Source: SEC EDGAR, free and without a key. SEC asks every client to send a contact in the User-Agent, so
this module needs ``SEC_USER_AGENT`` set (for example ``"Your Name you@example.com"``) and stops if it
is missing. It stays under SEC's 10 requests per second.

    export SEC_USER_AGENT="Your Name you@example.com"
    qdesk 13f                                  # all funds, consensus tables
    qdesk 13f --funds "Citadel Advisors,Jane Street" --top 15

A 13F only shows long US-listed positions, filed up to 45 days after the quarter ends. It is context for
the desk, never a trade signal on its own.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

# CIKs from quant-strategies' tracker; the registered name is re-checked against EDGAR on every run.
FUNDS: dict[str, tuple[int, str]] = {
    "Citadel Advisors": (1423053, "CITADEL ADVISORS"),
    "Jane Street": (1595888, "JANE STREET GROUP"),
    "Renaissance": (1037389, "RENAISSANCE TECHNOLOGIES"),
    "Bridgewater": (1350694, "BRIDGEWATER ASSOCIATES"),
    "Two Sigma": (1179392, "TWO SIGMA INVESTMENTS"),
    "D. E. Shaw": (1009207, "D. E. SHAW"),
    "Millennium": (1273087, "MILLENNIUM MANAGEMENT"),
    "AQR": (1167557, "AQR CAPITAL MANAGEMENT"),
    "Point72": (1603466, "POINT72 ASSET MANAGEMENT"),
}
DOLLAR_RULE_DATE = "2023-01-03"  # filings on/after this date report value in dollars, before it in thousands
PAUSE_S = 0.15
CACHE_DIR = Path(".cache") / "sec"


class MissingUserAgent(RuntimeError):
    pass


def user_agent() -> str:
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if not ua or "@" not in ua:
        raise MissingUserAgent('SEC asks for a contact. Set SEC_USER_AGENT="Your Name you@example.com" and run again.')
    return ua


def http_get(url: str, ttl_hours: float = 12.0, retries: int = 3) -> bytes:
    """GET with a disk cache under .cache/sec/ and a pause between requests."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f = CACHE_DIR / hashlib.sha1(url.encode()).hexdigest()[:24]
    if f.exists() and time.time() - f.stat().st_mtime < ttl_hours * 3600:
        return f.read_bytes()
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept-Encoding": "identity"})
    last: Exception | None = None
    for i in range(retries):
        time.sleep(PAUSE_S)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
            f.write_bytes(body)
            return body
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            last = e
        except OSError as e:
            last = e
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"GET failed after {retries} tries: {url}: {last}")


def latest_filings(cik: int, expect: str, n: int = 2) -> list[dict[str, str]]:
    j = json.loads(http_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
    if expect.upper() not in str(j.get("name", "")).upper():
        raise RuntimeError(f"CIK {cik} is registered as {j.get('name')!r}, expected {expect!r}")
    rec = j["filings"]["recent"]
    out: list[dict[str, str]] = []
    for i, form in enumerate(rec["form"]):
        if form == "13F-HR":
            out.append({"acc": rec["accessionNumber"][i], "filed": rec["filingDate"][i], "period": rec["reportDate"][i],
                        "name": j["name"]})
            if len(out) == n:
                break
    return out


def parse_info_table(raw: bytes, multiplier: float = 1.0) -> pd.DataFrame:
    """Parse a 13F information table XML into cusip, name, value (dollars), shares. Options and bonds are left out."""
    rows: list[tuple[str, str, float, float]] = []
    for _, el in ET.iterparse(io.BytesIO(raw), events=("end",)):
        if not el.tag.endswith("infoTable"):
            continue
        d: dict[str, str] = {}
        for c in el.iter():
            d[c.tag.rsplit("}", 1)[-1]] = (c.text or "").strip()
        el.clear()
        if d.get("putCall"):
            continue  # options rows are not share holdings
        if d.get("sshPrnamtType", "SH") != "SH":
            continue  # principal amounts (bonds)
        try:
            rows.append((d["cusip"], d["nameOfIssuer"], float(d["value"]) * multiplier, float(d["sshPrnamt"])))
        except (KeyError, ValueError):
            continue
    df = pd.DataFrame(rows, columns=["cusip", "name", "value", "shares"])
    if df.empty:
        return df
    return df.groupby("cusip", as_index=False).agg(name=("name", "first"), value=("value", "sum"), shares=("shares", "sum"))


def holdings(cik: int, filing: dict[str, str]) -> pd.DataFrame:
    acc = filing["acc"].replace("-", "")
    idx = json.loads(http_get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/index.json"))
    items = idx["directory"]["item"]
    xmls = [i["name"] for i in items if i["name"].lower().endswith(".xml") and "primary_doc" not in i["name"].lower()]
    if not xmls:
        raise RuntimeError("no information table in " + filing["acc"])
    sizes = {i["name"]: int(i.get("size") or 0) for i in items}
    xmls.sort(key=lambda name: -sizes.get(name, 0))  # the information table is the largest non-primary XML
    raw = http_get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{xmls[0]}")
    mult = 1.0 if filing["filed"] >= DOLLAR_RULE_DATE else 1000.0
    return parse_info_table(raw, mult)


def compare(cur: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:
    """Join two quarters: kind NEW / EXIT / hold, est. dollars traded and the share change in percent."""
    m = cur.merge(prev, on="cusip", how="outer", suffixes=("", "_p"))
    m["name"] = m["name"].fillna(m["name_p"])
    for c in ("value", "shares", "value_p", "shares_p"):
        m[c] = m[c].fillna(0.0)
    px = (m["value"] / m["shares"].where(m["shares"] > 0)).fillna(m["value_p"] / m["shares_p"].where(m["shares_p"] > 0))
    m["trade"] = (m["shares"] - m["shares_p"]) * px.fillna(0.0)
    m["chg_pct"] = (m["shares"] / m["shares_p"].where(m["shares_p"] > 0) - 1) * 100
    m["kind"] = "hold"
    m.loc[(m.shares_p == 0) & (m.shares > 0), "kind"] = "NEW"
    m.loc[(m.shares == 0) & (m.shares_p > 0), "kind"] = "EXIT"
    return m


def consensus(flat: pd.DataFrame, top: int = 15, min_trade: float = 1e6) -> dict[str, pd.DataFrame]:
    """How many funds added (or cut) the same stock by more than ``min_trade`` dollars."""
    out: dict[str, pd.DataFrame] = {}
    for title, mask, asc in (("added", flat.trade > min_trade, False), ("cut", flat.trade < -min_trade, True)):
        g = flat[mask].groupby("cusip").agg(name=("name", "first"), funds=("fund", "nunique"), traded=("trade", "sum"),
                                            who=("fund", lambda s: ", ".join(sorted(set(s))[:4])))
        out[title] = g.sort_values(["funds", "traded"], ascending=[False, asc]).head(top).reset_index()
    return out


def money(v: float) -> str:
    a, s = abs(v), "-" if v < 0 else ""
    if a >= 1e9:
        return f"{s}${a / 1e9:,.2f}B"
    if a >= 1e6:
        return f"{s}${a / 1e6:,.1f}M"
    if a >= 1e3:
        return f"{s}${a / 1e3:,.0f}K"
    return f"{s}${a:,.0f}"


def run(funds: list[str] | None = None, top: int = 10, out_dir: str | Path = ".desk/13f", echo=print) -> dict[str, Any]:
    """Fetch, compare and report. Writes <out_dir>/<date>.csv and <date>.json; returns the summary."""
    user_agent()  # fail fast, before any request
    labels = funds or list(FUNDS)
    unknown = [x for x in labels if x not in FUNDS]
    if unknown:
        raise ValueError(f"unknown fund(s): {unknown}; known: {', '.join(FUNDS)}")
    flat: list[pd.DataFrame] = []
    report: dict[str, Any] = {"funds": {}, "failed": {}}
    for lab in labels:
        cik, expect = FUNDS[lab]
        try:
            fl = latest_filings(cik, expect)
            if len(fl) < 2:
                raise RuntimeError("fewer than two 13F-HR filings")
            m = compare(holdings(cik, fl[0]), holdings(cik, fl[1]))
        except Exception as e:  # one fund failing never stops the others
            report["failed"][lab] = f"{type(e).__name__}: {e}"
            echo(f"  FAIL {lab:<18} {e}")
            continue
        m.insert(0, "fund", lab)
        m.insert(1, "period", fl[0]["period"])
        flat.append(m)
        new = m[m.kind == "NEW"].sort_values("value", ascending=False).head(top)
        adds = m[(m.kind == "hold") & (m.trade > 0)].sort_values("trade", ascending=False).head(top)
        cuts = m[(m.kind == "hold") & (m.trade < 0)].sort_values("trade").head(top)
        exits = m[m.kind == "EXIT"].sort_values("value_p", ascending=False).head(top)
        report["funds"][lab] = {
            "period": fl[0]["period"], "prior_period": fl[1]["period"], "filed": fl[0]["filed"],
            "value": float(m["value"].sum()), "positions": int((m.shares > 0).sum()),
            "new": new["name"].tolist(), "added": adds["name"].tolist(), "cut": cuts["name"].tolist(), "sold": exits["name"].tolist(),
        }
        echo(f"  OK   {lab:<18} {fl[0]['period']} vs {fl[1]['period']}  {money(m['value'].sum())}  "
             f"new {len(m[m.kind == 'NEW'])}  exits {len(m[m.kind == 'EXIT'])}")
    if not flat:
        raise RuntimeError("no fund could be processed")
    allm = pd.concat(flat, ignore_index=True)
    cons = consensus(allm, top=top)
    report["consensus"] = {k: [{"name": r["name"], "funds": int(r["funds"]), "traded": money(float(r["traded"])), "who": r["who"]}
                               for _, r in v.iterrows()] for k, v in cons.items()}
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    allm.to_csv(folder / f"{day}.csv", index=False)
    (folder / f"{day}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    report["files"] = [str(folder / f"{day}.csv"), str(folder / f"{day}.json")]
    return report
