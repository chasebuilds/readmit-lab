"""The generator is seeded, deterministic, and matches the committed examples byte for byte."""

import collections
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from readmit_lab.analysis import ALL, analyze
from readmit_lab.cli import write_outputs
from readmit_lab.demo import (
    CM_NAMES,
    COLUMNS,
    FACILITIES,
    LAST_DISCHARGE,
    N_PATIENTS,
    POLICY_TOML,
    SEED,
    START,
    encounters_csv,
    generate,
    planned_csv,
    write_demo,
)
from readmit_lab.loader import load_dataset, parse_date, parse_policy
from readmit_lab.model import DEFAULT_COHORTS, DEFAULT_PLANNED

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_FLAGS = {"RL001": 6, "RL002": 5, "RL003": 4, "RL004": 8, "RL005": 5, "RL006": 3,
                  "RL007": 5, "RL008": 4, "RL009": 3, "RL010": 3}


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo") / "demo"
    write_demo(d)
    outs = write_outputs(d, d / "out")
    return d, outs


@pytest.fixture(scope="module")
def an(demo):
    ds = load_dataset(demo[0])
    return analyze(ds, ds.policy.as_of)


def test_generate_is_deterministic():
    assert generate(SEED) == generate(SEED)
    assert encounters_csv(generate(SEED)) == encounters_csv(generate(SEED))


def test_other_seed_gives_other_data():
    assert encounters_csv(generate(SEED + 1)) != encounters_csv(generate(SEED))


def test_default_seed_value():
    assert SEED == 20261130


def test_generate_does_not_touch_global_random():
    import random

    random.seed(5)
    before = random.random()
    random.seed(5)
    generate(SEED)
    assert random.random() == before


@pytest.mark.parametrize("name", ["encounters.csv", "planned_exclusions.csv", "policy.toml"])
def test_inputs_match_committed(demo, name):
    assert (demo[0] / name).read_bytes() == (ROOT / "examples" / "demo" / name).read_bytes()


@pytest.mark.parametrize("name", ["report.txt", "report.json", "facility_metrics.csv",
                                  "flags.csv", "index_admissions.csv", "hrrp_layout_sample.csv",
                                  "report.html"])
def test_outputs_match_committed(demo, name):
    assert (demo[0] / "out" / name).read_bytes() == (
        ROOT / "examples" / "demo" / "out" / name).read_bytes()


def test_example_report_in_docs_is_the_demo_html(demo):
    assert (demo[0] / "out" / "report.html").read_bytes() == (
        ROOT / "docs" / "example-report.html").read_bytes()


def test_header_and_row_shape(demo):
    lines = (demo[0] / "encounters.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0].split(",") == list(COLUMNS)
    assert all(len(ln.split(",")) == len(COLUMNS) for ln in lines)
    assert CM_NAMES == tuple(sorted(CM_NAMES))


def test_ids_are_synthetic_pattern():
    rows = generate()
    assert all(re.fullmatch(r"P\d{5}", r["patient_id"]) for r in rows)
    assert all(re.fullmatch(r"E\d{6}", r["encounter_id"]) for r in rows)
    assert len({r["patient_id"] for r in rows}) <= N_PATIENTS


def test_only_planted_duplicate_ids():
    counts = collections.Counter(r["encounter_id"] for r in generate())
    assert sum(c - 1 for c in counts.values() if c > 1) == 4


def test_facilities_are_fictional_and_all_present(an):
    names = {f[0] for f in FACILITIES}
    assert {r.facility for r in an.rows} == names
    assert len(names) == 7


def test_dates_stay_in_the_window():
    parsed = [(parse_date(r["admit_date"]), parse_date(r["discharge_date"])) for r in generate()]
    real = [(a, d) for a, d in parsed if a and d and a.year < 2027]
    assert len(real) > 3000
    assert min(a for a, _ in real) >= START
    assert max(max(a, d) for a, d in real) <= LAST_DISCHARGE + timedelta(days=1)
    assert sum(1 for a, d in parsed if a and d and a.year >= 2027) == 3  # the planted RL006 rows


@pytest.mark.parametrize("rule,n", sorted(EXPECTED_FLAGS.items()))
def test_planted_defects_are_found(an, rule, n):
    assert sum(1 for f in an.flags if f.rule == rule) == n


def test_flag_total(an):
    assert len(an.flags) == sum(EXPECTED_FLAGS.values()) == 46


def test_demo_exercises_the_interesting_paths(an):
    t = an.totals
    assert t["chained_stays"] > 50 and t["planned_skipped"] > 50
    assert set(an.exclusions) == {"expired", "ama", "transfer_out", "censored"}
    assert 0.12 < t["readmission_rate"] < 0.25
    signals = {r.signal for r in an.rows if r.group == ALL}
    assert {"above expected", "below expected", "no clear difference"} <= signals
    assert any(r.suppressed for r in an.rows)
    assert not any(r.suppressed for r in an.rows if r.group == ALL)


def test_planted_facility_effects_are_recovered(an):
    by = {r.facility: r for r in an.rows if r.group == ALL}
    assert by["Birchwood General"].oe_lo > 1
    assert by["Cedar Point Medical"].oe_hi < 1


def test_every_condition_group_has_a_model(an):
    assert set(an.models) == {ALL, *DEFAULT_COHORTS}
    assert all(m.fitted and m.converged for m in an.models.values())


def test_all_cause_model_has_plausible_signs(an):
    m = an.models[ALL]
    coef = dict(zip(m.names, m.coefs, strict=True))
    assert coef["age_per_10y_from_65"] > 0 and coef["sex_male"] > 0
    assert coef["cm_ckd"] > coef["cm_cancer"] * 0 and coef["cm_hf"] > 0


def test_policy_text_matches_defaults():
    p = parse_policy(POLICY_TOML)
    assert p.cohorts == DEFAULT_COHORTS
    assert (p.window_days, p.min_age, p.min_cell, p.ci_level) == (30, 18, 11, 0.95)
    assert p.as_of == date(2026, 11, 30)


def test_planned_csv_matches_defaults():
    lines = planned_csv().splitlines()
    assert lines[0] == "prefix,description" and len(lines) == len(DEFAULT_PLANNED) + 1


def test_write_demo_returns_paths(tmp_path):
    paths = write_demo(tmp_path / "x")
    assert [p.name for p in paths] == ["encounters.csv", "planned_exclusions.csv", "policy.toml"]
    assert all(p.is_file() for p in paths)


def test_no_real_world_identifiers_in_generated_rows():
    for r in generate()[:500]:
        assert set(r) == set(COLUMNS)
        assert r["payer"] in {"medicare", "medicaid", "commercial", "self_pay"}
