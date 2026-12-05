import csv
import io
import json
import math

import pytest
from helpers import Builder, policy

from readmit_lab.analysis import ALL
from readmit_lab.reports import (
    flags_csv,
    flags_text,
    index_csv,
    metrics_csv,
    pct,
    to_json,
    to_text,
)

EM_DASH = chr(0x2014)


@pytest.fixture(scope="module")
def an():
    b = Builder()
    for i in range(30):
        b.add(f"H{i}", dx="I50.9", fac="Alder", age=60 + i)
        if i % 4 == 0:
            b.add(f"H{i}", dx="J18.9", fac="Alder", day=9, los=2, disp="expired")
    for i in range(12):
        b.add(f"C{i}", dx="J44.1", fac="Birch", age=70 + i, cm=("cm_hf",) if i % 3 == 0 else ())
    for i in range(4):
        b.add(f"T{i}", dx="I21.09", fac="Birch")
    b.add("Z1", dx="")
    b.add("Z2", admit=None)
    return b.run(policy(min_cell=11))


def rows_of(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_pct():
    assert pct(None) == "" and pct(0.1234) == "12.3%" and pct(0.1234, 0) == "12%"


def test_text_header_and_sections(an):
    text = to_text(an)
    lines = text.splitlines()
    assert lines[0] == "readmit-lab report: Synthetic Health Network (fictional)"
    assert "Synthetic data only" in lines[2]
    for s in ("Summary", "Not an index stay", "All-cause, by facility", "Flags by rule",
              "All-cause risk model"):
        assert f"\n{s}" in text
    assert "HF (modeled on HRRP; illustrative code list)" in text


def test_text_shows_suppression_without_numbers(an):
    text = to_text(an)
    line = next(line for line in text.splitlines() if line.startswith("  Birch") and "<11" in line)
    assert line.split()[-1] == "suppressed"
    assert "%" not in line


def test_text_lists_every_rule_even_with_zero(an):
    text = to_text(an)
    for n in range(1, 11):
        assert f"RL{n:03d}" in text


def test_text_flag_limit(an):
    assert "more (use `flags`" not in to_text(an, limit=None)
    assert "... 1 more" in to_text(an, limit=1)
    assert "Flags (first rows)" in to_text(an, limit=1)


def test_text_has_no_em_dash(an):
    assert EM_DASH not in to_text(an) and EM_DASH not in to_json(an)


def test_json_shape(an):
    doc = json.loads(to_json(an))
    assert list(doc) == ["org", "as_of", "note", "policy", "totals", "not_index",
                         "flags_by_rule", "facilities", "flags", "models"]
    assert doc["org"] == "Synthetic Health Network (fictional)"
    assert doc["as_of"] == "2027-06-30" and "not a CMS-compliant" in doc["note"]
    assert doc["policy"]["min_cell"] == 11
    assert doc["policy"]["cohorts"]["AMI"] == ["I21", "I22"]
    assert doc["totals"]["flags"] == len(doc["flags"]) == 2
    assert list(doc["flags_by_rule"]) == [f"RL{n:03d}" for n in range(1, 11)]
    assert set(doc["models"]) == {ALL, "AMI", "HF", "PNEUMONIA", "COPD", "CABG", "THA_TKA"}


def test_json_suppressed_row_has_no_numbers(an):
    doc = json.loads(to_json(an))
    [r] = [r for r in doc["facilities"] if r["facility"] == "Birch" and r["group"] == "AMI"]
    assert r["suppressed"] is True and r["n_index"] is None and r["n_index_display"] == "<11"
    assert r["observed"] is None and r["oe"] is None and r["oe_ci"] is None
    assert r["signal"] == "suppressed"


def test_json_visible_row_numbers_match_analysis(an):
    doc = json.loads(to_json(an))
    [r] = [r for r in doc["facilities"] if r["facility"] == "Alder" and r["group"] == ALL]
    [src] = [x for x in an.rows if x.facility == "Alder" and x.group == ALL]
    assert r["n_index"] == src.n_index and r["observed"] == src.observed
    assert r["expected"] == pytest.approx(src.expected, abs=1e-6)
    assert r["oe_ci"][0] < r["oe"] < r["oe_ci"][1]


def test_json_models_odds_ratios(an):
    m = json.loads(to_json(an))["models"][ALL]
    assert "intercept" not in m["odds_ratios"]
    for k, v in m["odds_ratios"].items():
        assert v == pytest.approx(math.exp(m["coefficients"][k]), abs=1e-5)


def test_json_is_deterministic(an):
    assert to_json(an) == to_json(an)


def test_metrics_csv(an):
    text = metrics_csv(an)
    assert text.splitlines()[0] == (
        "facility,group,suppressed,n_index,observed,expected,rate,rate_lo,rate_hi,"
        "expected_rate,oe,oe_lo,oe_hi,err_style,excess,adjusted_rate,signal")
    rows = rows_of(text)
    assert len(rows) == len(an.rows)
    sup = [r for r in rows if r["suppressed"] == "true"]
    assert sup and all(r["n_index"] == "" and r["oe"] == "" for r in sup)
    shown = next(r for r in rows if r["suppressed"] == "false")
    assert float(shown["rate_lo"]) < float(shown["rate"]) < float(shown["rate_hi"])


def test_flags_csv_and_text(an):
    rows = rows_of(flags_csv(an.flags))
    assert [r["rule"] for r in rows] == ["RL004", "RL009"]
    assert rows[0]["title"] == "Principal diagnosis missing"
    assert rows[0]["id"] == "RL004-001" and rows[1]["severity"] == "error"
    text = flags_text(an.flags)
    assert text.count("\n") == 2 and "RL009-001" in text
    assert flags_text([]) == "No flags.\n"


def test_index_csv(an):
    rows = rows_of(index_csv(an))
    assert len(rows) == an.totals["index_stays"]
    assert sum(r["readmitted"] == "1" for r in rows) == an.totals["readmissions"]
    hit = next(r for r in rows if r["readmitted"] == "1")
    assert hit["readmit_stay_id"] and 0 <= int(hit["days_to_readmit"]) <= 30
    miss = next(r for r in rows if r["readmitted"] == "0")
    assert miss["readmit_stay_id"] == "" and miss["days_to_readmit"] == ""
    assert {r["cohort"] for r in rows} >= {"HF", "COPD", "AMI", ""}
