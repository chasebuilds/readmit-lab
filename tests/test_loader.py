from datetime import date

import pytest

from readmit_lab.loader import (
    InputError,
    load_dataset,
    norm_disposition,
    norm_sex,
    parse_age,
    parse_date,
    parse_encounters,
    parse_policy,
)
from readmit_lab.model import DEFAULT_COHORTS

HEADER = ("patient_id,encounter_id,admit_date,discharge_date,facility,discharge_disposition,"
          "principal_dx,age,sex,payer")


def write(tmp_path, body, header=HEADER, name="encounters.csv"):
    (tmp_path / name).write_text(header + "\n" + body, encoding="utf-8")
    return tmp_path


ROW = "P1,E1,2026-01-01,2026-01-04,Alder,home,I50.9,70,M,medicare"


@pytest.mark.parametrize("raw,want", [
    ("2026-01-01", date(2026, 1, 1)), (" 2026-02-28 ", date(2026, 2, 28)),
    ("2028-02-29", date(2028, 2, 29)), ("2026-02-29", None), ("2026-13-01", None),
    ("01/02/2026", None), ("2026-1-1", None), ("", None), (None, None), ("tomorrow", None),
])
def test_parse_date(raw, want):
    assert parse_date(raw) == want


@pytest.mark.parametrize("raw,want", [
    ("home", "home"), ("Home Health", "home_health"), ("SNF", "snf"), ("transfer-out",
     "transfer_out"), (" AMA ", "ama"), ("expired", "expired"), ("other", "other"),
    ("", ""), ("   ", ""), ("discharged", "other"), ("morgue", "other"),
])
def test_norm_disposition(raw, want):
    assert norm_disposition(raw) == want


@pytest.mark.parametrize("raw,want", [("M", "M"), ("male", "M"), ("f", "F"), ("Female", "F"),
                                      ("", "U"), ("x", "U"), ("unknown", "U")])
def test_norm_sex(raw, want):
    assert norm_sex(raw) == want


@pytest.mark.parametrize("raw,want", [("70", 70), (" 5 ", 5), ("72.0", 72), ("0", 0),
                                      ("-3", -3), ("150", 150), ("", None), ("abc", None),
                                      ("70.5", None), ("nan", None), ("inf", None)])
def test_parse_age(raw, want):
    assert parse_age(raw) == want


def test_load_minimal_folder(tmp_path):
    ds = load_dataset(write(tmp_path, ROW))
    [e] = ds.encounters
    assert (e.patient_id, e.encounter_id, e.facility, e.disposition) == (
        "P1", "E1", "Alder", "home")
    assert (e.admit, e.discharge, e.dx, e.age, e.sex) == (
        date(2026, 1, 1), date(2026, 1, 4), "I509", 70, "M")
    assert e.row == 2
    assert ds.cm_names == ()
    assert ds.policy.min_cell == 11  # defaults apply with no policy.toml
    assert ds.policy.cohorts == DEFAULT_COHORTS


def test_cm_columns_are_detected_and_parsed(tmp_path):
    body = ROW + ",1,0,yes\n" + ROW.replace("E1", "E2") + ",0,1,no"
    ds = load_dataset(write(tmp_path, body, HEADER + ",cm_ckd,cm_diabetes,cm_hf"))
    assert ds.cm_names == ("cm_ckd", "cm_diabetes", "cm_hf")
    assert ds.encounters[0].cm == {"cm_ckd", "cm_hf"}
    assert ds.encounters[1].cm == {"cm_diabetes"}


def test_bad_cm_value_names_the_line(tmp_path):
    with pytest.raises(InputError, match=r"line 2.*cm_ckd"):
        load_dataset(write(tmp_path, ROW + ",maybe", HEADER + ",cm_ckd"))


@pytest.mark.parametrize("col", ["patient_id", "encounter_id", "admit_date", "discharge_date",
                                 "facility", "discharge_disposition", "principal_dx", "age",
                                 "sex", "payer"])
def test_missing_required_column(tmp_path, col):
    cols = [c for c in HEADER.split(",") if c != col]
    idx = HEADER.split(",").index(col)
    row = [v for i, v in enumerate(ROW.split(",")) if i != idx]
    with pytest.raises(InputError, match=col):
        load_dataset(write(tmp_path, ",".join(row), ",".join(cols)))


@pytest.mark.parametrize("blank", ["patient_id", "encounter_id", "facility"])
def test_blank_key_fields_raise(tmp_path, blank):
    cols = HEADER.split(",")
    vals = ROW.split(",")
    vals[cols.index(blank)] = ""
    with pytest.raises(InputError, match=rf"line 2: blank {blank}"):
        load_dataset(write(tmp_path, ",".join(vals)))


def test_missing_file_and_folder(tmp_path):
    with pytest.raises(InputError, match="encounters.csv"):
        load_dataset(tmp_path)
    with pytest.raises(InputError, match="not a folder"):
        load_dataset(tmp_path / "nope")


def test_bad_row_values_do_not_raise(tmp_path):
    body = "P1,E1,nope,,Alder,,,abc,?,\n"
    ds = load_dataset(write(tmp_path, body))
    [e] = ds.encounters
    assert (e.admit, e.discharge, e.dx, e.age, e.sex, e.disposition) == (
        None, None, "", None, "U", "")


def test_bom_and_header_spaces(tmp_path):
    (tmp_path / "encounters.csv").write_text(
        "﻿" + HEADER.replace(",", " , ") + "\n" + ROW, encoding="utf-8")
    assert load_dataset(tmp_path).encounters[0].patient_id == "P1"


def test_parse_encounters_line_numbers():
    rows = [dict(zip(HEADER.split(","), ROW.split(","), strict=True))] * 3
    encs, _ = parse_encounters(HEADER.split(","), rows)
    assert [e.row for e in encs] == [2, 3, 4]


def test_policy_file_is_read(tmp_path):
    write(tmp_path, ROW)
    (tmp_path / "policy.toml").write_text('org_name = "Test (fictional)"\n[index]\nmin_age = 65\n',
                                          encoding="utf-8")
    ds = load_dataset(tmp_path)
    assert (ds.policy.org_name, ds.policy.min_age) == ("Test (fictional)", 65)


def test_explicit_policy_path(tmp_path):
    write(tmp_path, ROW)
    other = tmp_path / "other.toml"
    other.write_text("[reporting]\nmin_cell = 5\n", encoding="utf-8")
    assert load_dataset(tmp_path, other).policy.min_cell == 5
    with pytest.raises(InputError, match="missing.toml"):
        load_dataset(tmp_path, tmp_path / "missing.toml")


def test_planned_file_overrides_defaults(tmp_path):
    write(tmp_path, ROW)
    (tmp_path / "planned_exclusions.csv").write_text("prefix,description\nz51.11,chemo\n",
                                                     encoding="utf-8")
    ds = load_dataset(tmp_path)
    assert ds.planned == (("Z5111", "chemo"),)
    assert ds.planned_prefixes == ("Z5111",)


def test_planned_file_needs_prefix_column(tmp_path):
    write(tmp_path, ROW)
    (tmp_path / "planned_exclusions.csv").write_text("code\nZ51\n", encoding="utf-8")
    with pytest.raises(InputError, match="prefix"):
        load_dataset(tmp_path)


def test_planned_file_blank_prefix(tmp_path):
    write(tmp_path, ROW)
    (tmp_path / "planned_exclusions.csv").write_text("prefix\n \n", encoding="utf-8")
    with pytest.raises(InputError, match="line 2: blank prefix"):
        load_dataset(tmp_path)


def test_policy_planned_prefixes_win_over_file(tmp_path):
    write(tmp_path, ROW)
    (tmp_path / "planned_exclusions.csv").write_text("prefix\nZ51\n", encoding="utf-8")
    (tmp_path / "policy.toml").write_text('[planned]\nprefixes = ["Z48"]\n', encoding="utf-8")
    assert load_dataset(tmp_path).planned_prefixes == ("Z48",)


# policy parsing ----------------------------------------------------------------------------

def test_policy_defaults():
    p = parse_policy("")
    assert (p.window_days, p.min_age, p.min_cell, p.ci_level, p.ridge) == (30, 18, 11, 0.95, 1.0)
    assert p.index_exclude == ("expired", "ama", "transfer_out")
    assert p.as_of is None and p.planned is None


def test_policy_full_example():
    p = parse_policy("""
org_name = "X (fictional)"
as_of = 2026-11-30
window_end = 2026-10-31
[index]
window_days = 45
transfer_gap_days = 1
min_age = 65
max_age = 110
exclude_dispositions = ["expired", "hospice"]
[model]
ridge = 2.5
min_n = 80
[reporting]
min_cell = 20
ci_level = 0.9
shrinkage = 3
""")
    assert p.as_of == date(2026, 11, 30) and p.window_end == date(2026, 10, 31)
    assert (p.window_days, p.transfer_gap_days, p.min_age, p.max_age) == (45, 1, 65, 110)
    assert p.index_exclude == ("expired", "hospice")
    assert (p.ridge, p.min_model_n, p.min_cell, p.ci_level, p.shrinkage) == (2.5, 80, 20, 0.9, 3)


def test_policy_cohorts_merge_and_remove():
    p = parse_policy('[cohorts]\nAMI = ["i21.0"]\nSTROKE = ["I63", "I61"]\nCABG = []\n')
    assert p.cohorts["AMI"] == ("I210",)
    assert p.cohorts["STROKE"] == ("I63", "I61")
    assert "CABG" not in p.cohorts
    assert p.cohorts["HF"] == DEFAULT_COHORTS["HF"]


@pytest.mark.parametrize("text,match", [
    ("bogus = 1", "unknown key 'bogus'"),
    ("[index]\nwindow = 30", "index.window"),
    ("[model]\nlambda = 1", "model.lambda"),
    ("[reporting]\nmin_cells = 1", "reporting.min_cells"),
    ("[planned]\nlist = []", "planned.list"),
    ("[index]\nwindow_days = 0", "window_days"),
    ("[index]\nwindow_days = 400", "window_days"),
    ("[index]\nwindow_days = 30.5", "window_days"),
    ('[index]\nwindow_days = "30"', "window_days"),
    ("[index]\nmin_age = -1", "min_age"),
    ("[index]\nmin_age = 90\nmax_age = 80", "min_age is above"),
    ('[index]\nexclude_dispositions = ["moon"]', "moon"),
    ("[reporting]\nci_level = 1.5", "ci_level"),
    ("[reporting]\nci_level = 0.2", "ci_level"),
    ("[reporting]\nmin_cell = -2", "min_cell"),
    ("[model]\nridge = -1", "ridge"),
    ("[model]\nmin_n = 1", "min_n"),
    ('as_of = "yesterday"', "as_of"),
    ("[cohorts]\nAMI = 5", "cohorts.AMI"),
    ("[cohorts]\nAMI = [1, 2]", "cohorts.AMI"),
    ("[planned]\nprefixes = 'Z51'", "planned.prefixes"),
    ("this is = = not toml", "policy.toml"),
    ("[reporting]\nmin_cell = true", "min_cell"),
])
def test_policy_errors(text, match):
    with pytest.raises(InputError, match=match):
        parse_policy(text)


def test_policy_min_cell_zero_is_allowed():
    assert parse_policy("[reporting]\nmin_cell = 0").min_cell == 0
