"""Guards for the quantum safety page (website/data/quantumSafety.json).

The page is a list of claims about standards, deadlines and platform support, so it is
held to the repository's rule that every number traces to a source, and to the way PQC
deadlines are most often misquoted: without the systems they apply to.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATA = json.loads((REPO / "website" / "data" / "quantumSafety.json").read_text(encoding="utf-8"))
PAGE = (REPO / "website" / "pages" / "quantum-safety.tsx").read_text(encoding="utf-8")
SOURCES = DATA["sources"]

CLAIM_SECTIONS = ("bottom_line", "threats", "standards", "timelines", "platform")


def _claims():
    for section in CLAIM_SECTIONS:
        for item in DATA[section]:
            yield section, item
    yield "first_steps", DATA["first_steps"]


def test_sources_are_https_and_dated():
    today = dt.date.today()
    reviewed = dt.date.fromisoformat(DATA["reviewed"])
    assert reviewed <= today
    for sid, source in SOURCES.items():
        assert source["url"].startswith("https://"), sid
        assert source["title"].strip(), sid
        accessed = dt.date.fromisoformat(source["accessed"])
        assert accessed <= today, f"{sid} was read in the future: {accessed}"


def test_every_claim_with_a_number_cites_a_source():
    for section, item in _claims():
        for sid in item["sources"]:
            assert sid in SOURCES, f"{section}: unknown source {sid!r}"
        text = json.dumps({k: v for k, v in item.items() if k != "sources"})
        if re.search(r"\d", text):
            assert item["sources"], f"{section}: a claim with a number has no source: {text[:120]}"


def test_every_source_is_cited():
    cited = {sid for _, item in _claims() for sid in item["sources"]}
    assert set(SOURCES) == cited, f"listed but never cited: {sorted(set(SOURCES) - cited)}"


def test_executive_order_deadlines_keep_their_scope():
    eo_rows = [t for t in DATA["timelines"] if "eo-14412" in t["sources"]]
    assert eo_rows, "the EO 14412 deadlines are missing"
    for row in eo_rows:
        scope = row["scope"].lower()
        assert "hvas" in scope and "high impact" in scope and "national security systems" in scope, (
            f"{row['date']}: EO 14412 covers HVAs and high impact systems and excludes "
            f"National Security Systems; the scope says {row['scope']!r}")


def test_page_says_deadlines_are_not_forecasts():
    assert any("not a forecast" in item["text"].lower() or "none is a forecast" in item["text"].lower()
               for item in DATA["bottom_line"])


def test_deadlines_are_listed_in_date_order():
    years = [int(re.search(r"20\d\d", t["date"]).group()) for t in DATA["timelines"]]
    assert years == sorted(years), f"timelines are out of order: {years}"


def test_page_renders_dates_from_the_data_not_the_source():
    assert "../data/quantumSafety.json" in PAGE
    typed = re.findall(r"\b20\d\d\b", PAGE)
    assert not typed, f"quantum-safety.tsx types years {typed}; put the claim in the data file"
