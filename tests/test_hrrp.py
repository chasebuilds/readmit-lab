import csv
import io
from datetime import date

import pytest
from helpers import Builder, policy

from readmit_lab.analysis import analyze
from readmit_lab.hrrp import (
    COLUMNS,
    MEASURES,
    load_hrrp,
    parse_hrrp,
    summarize,
    summary_text,
    to_hrrp_layout,
)
from readmit_lab.loader import InputError
from readmit_lab.model import DEFAULT_COHORTS

HEADER = ("Facility Name,Facility ID,State,Measure Name,Number of Discharges,Footnote,"
          "Excess Readmission Ratio,Predicted Readmission Rate,Expected Readmission Rate,"
          "Number of Readmissions,Start Date,End Date")
SAMPLE = "\n".join([
    HEADER,
    'Alpha Test Hospital,900001,ZZ,READM-30-HF-HRRP,"1,200",,1.0500,22.1,21.0,260,'
    "07/01/2021,06/30/2024",
    "Beta Test Hospital,900002,ZZ,READM-30-HF-HRRP,25,1,N/A,N/A,N/A,N/A,07/01/2021,06/30/2024",
    "Gamma Test Hospital,900003,ZZ,READM-30-HF-HRRP,300,,0.9000,19.0,21.0,Too Few to Report,"
    "07/01/2021,06/30/2024",
    "Alpha Test Hospital,900001,ZZ,READM-30-AMI-HRRP,400,,1.2000,17.0,14.0,70,2021-07-01,"
    "2024-06-30",
]) + "\n"


def test_parse_published_layout():
    rows = parse_hrrp(SAMPLE)
    assert len(rows) == 4
    a = rows[0]
    assert (a.facility_name, a.facility_id, a.state, a.measure) == (
        "Alpha Test Hospital", "900001", "ZZ", "READM-30-HF-HRRP")
    assert (a.discharges, a.err, a.predicted_rate, a.expected_rate, a.readmissions) == (
        1200, 1.05, 22.1, 21.0, 260)
    assert (a.start.isoformat(), a.end.isoformat()) == ("2021-07-01", "2024-06-30")


def test_suppressed_cells_become_none():
    b = parse_hrrp(SAMPLE)[1]
    assert (b.err, b.predicted_rate, b.readmissions, b.footnote) == (None, None, None, "1")
    assert parse_hrrp(SAMPLE)[2].readmissions is None  # "Too Few to Report"


def test_iso_dates_are_accepted():
    r = parse_hrrp(SAMPLE)[3]
    assert r.start.isoformat() == "2021-07-01"


def test_header_matching_ignores_case_and_punctuation():
    text = ("facility_id,MEASURE NAME,number-of-discharges,excess readmission ratio,"
            "Number of Readmissions\n900001,READM-30-PN-HRRP,100,1.1,20\n")
    [r] = parse_hrrp(text)
    assert (r.facility_id, r.measure, r.discharges, r.err, r.readmissions) == (
        "900001", "READM-30-PN-HRRP", 100, 1.1, 20)
    assert r.facility_name == "" and r.start is None


@pytest.mark.parametrize("col", ["Facility ID", "Measure Name", "Number of Discharges",
                                 "Excess Readmission Ratio", "Number of Readmissions"])
def test_missing_required_columns(col):
    header = SAMPLE.splitlines()[0].replace(col, "Nope")
    with pytest.raises(InputError, match="HRRP column"):
        parse_hrrp(header + "\n")


def test_bom_is_ignored():
    assert len(parse_hrrp("﻿" + SAMPLE)) == 4


def test_summarize_by_measure():
    s = {x["measure"]: x for x in summarize(parse_hrrp(SAMPLE))}
    hf = s["READM-30-HF-HRRP"]
    assert (hf["facilities"], hf["with_ratio"], hf["discharges"]) == (3, 2, 1525)
    assert hf["median_err"] == pytest.approx(0.975)
    assert hf["share_above_1"] == 0.5
    assert s["READM-30-AMI-HRRP"]["share_above_1"] == 1.0


def test_summarize_all_missing_ratio():
    rows = parse_hrrp(SAMPLE.splitlines()[0] + "\nX,1,ZZ,READM-30-HF-HRRP,5,1,N/A,,,N/A,,\n")
    [s] = summarize(rows)
    assert s["median_err"] is None and s["share_above_1"] is None


def test_summary_text():
    text = summary_text(parse_hrrp(SAMPLE))
    assert "4 rows, 3 facilities" in text
    assert "READM-30-AMI-HRRP" in text and "0.9750" in text


def test_load_hrrp_errors(tmp_path):
    with pytest.raises(InputError, match="not found"):
        load_hrrp(tmp_path / "nope.csv")
    p = tmp_path / "h.csv"
    p.write_text(SAMPLE, encoding="utf-8")
    assert len(load_hrrp(p)) == 4


def test_measure_map_covers_every_default_cohort():
    assert set(MEASURES) == set(DEFAULT_COHORTS)
    assert all(m.startswith("READM-30-") and m.endswith("-HRRP") for m in MEASURES.values())


def _layout():
    b = Builder()
    for i in range(14):
        b.add(f"H{i}", dx="I50.9", fac="Alder")
        b.add(f"C{i}", dx="J44.1", fac="Alder")
    b.add("X", dx="J44.1", fac="Tiny")
    b.add("Y", dx="I50.9", fac="Tiny")
    return analyze(b.dataset(policy(min_cell=11)), date(2027, 6, 30))


def test_layout_has_published_columns_and_round_trips():
    text = to_hrrp_layout(_layout())
    assert next(csv.reader(io.StringIO(text))) == list(COLUMNS)
    rows = parse_hrrp(text)
    assert {r.measure for r in rows} == {"READM-30-HF-HRRP", "READM-30-COPD-HRRP"}
    assert all(r.facility_id.startswith("SYN") and r.state == "XX" for r in rows)


def test_layout_marks_suppressed_rows_like_cms():
    rows = parse_hrrp(to_hrrp_layout(_layout()))
    tiny = [r for r in rows if r.facility_name == "Tiny"]
    assert tiny and all(r.err is None and r.discharges is None and r.footnote == "1"
                        for r in tiny)
    alder = [r for r in rows if r.facility_name == "Alder"]
    assert all(r.err is not None and r.discharges == 14 for r in alder)
