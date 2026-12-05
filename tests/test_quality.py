from datetime import date

import pytest
from helpers import AS_OF, D0, Builder, policy

from readmit_lab.model import ERROR_RULES
from readmit_lab.quality import RULES, check


def run(b: Builder, **kw):
    return check(b.items, policy(**kw), AS_OF)


def rules(flags):
    return [f.rule for f in flags]


def test_clean_data_has_no_flags():
    b = Builder()
    b.add("P1", day=0)
    b.add("P1", day=20, dx="J44.1")
    b.add("P2", day=0, sex="F")
    flags, excluded = run(b)
    assert flags == [] and excluded == set()


def test_rule_table_is_complete():
    assert list(RULES) == [f"RL{i:03d}" for i in range(1, 11)]
    assert set(ERROR_RULES) <= set(RULES)
    assert all(sev in ("error", "warning") for _, sev in RULES.values())
    assert {r for r, (_, sev) in RULES.items() if sev == "error"} == set(ERROR_RULES)


# RL001 --------------------------------------------------------------------------------------

def test_rl001_discharge_before_admit():
    b = Builder()
    b.add(admit=date(2026, 3, 5), discharge=date(2026, 3, 1))
    flags, excluded = run(b)
    assert rules(flags) == ["RL001"] and excluded == {2}
    assert "2026-03-01 is before admit 2026-03-05" in flags[0].message


@pytest.mark.parametrize("los", [0, 1, 30])
def test_rl001_same_day_and_forward_are_fine(los):
    b = Builder()
    b.add(los=los)
    assert run(b)[0] == []


# RL002 --------------------------------------------------------------------------------------

def test_rl002_overlap_flags_the_later_stay_only():
    b = Builder()
    first = b.add("P1", day=0, los=10)
    second = b.add("P1", day=5, los=3)
    flags, excluded = run(b)
    assert rules(flags) == ["RL002"]
    assert flags[0].encounter_id == second.encounter_id
    assert first.encounter_id in flags[0].message
    assert excluded == {second.row}


def test_rl002_discharge_day_equals_admit_day_is_not_overlap():
    b = Builder()
    b.add("P1", day=0, los=5)
    b.add("P1", day=5, los=2)
    assert run(b)[0] == []


def test_rl002_different_patients_never_overlap():
    b = Builder()
    b.add("P1", day=0, los=10)
    b.add("P2", day=2, los=3)
    assert run(b)[0] == []


def test_rl002_stay_inside_a_long_stay_with_a_gap_between():
    b = Builder()
    b.add("P1", day=0, los=30)
    b.add("P1", day=3, los=1)   # inside
    b.add("P1", day=10, los=1)  # inside, after the previous flagged one
    flags, _ = run(b)
    assert rules(flags) == ["RL002", "RL002"]


def test_rl002_skips_rows_already_in_error():
    b = Builder()
    b.add("P1", day=0, los=10)
    b.add("P1", admit=date(2026, 1, 3), discharge=date(2026, 1, 1))  # RL001 only
    flags, _ = run(b)
    assert rules(flags) == ["RL001"]


# RL003 --------------------------------------------------------------------------------------

def test_rl003_duplicate_ids_flag_later_rows():
    b = Builder()
    b.add("P1", eid="E-X", day=0)
    b.add("P2", eid="E-X", day=5)
    b.add("P3", eid="E-X", day=9)
    flags, excluded = run(b)
    assert rules(flags) == ["RL003", "RL003"]
    assert excluded == {3, 4}
    assert "already used on line 2" in flags[0].message


def test_rl003_duplicate_rows_do_not_double_flag():
    b = Builder()
    b.add("P1", eid="E-X", admit=date(2026, 3, 5), discharge=date(2026, 3, 1))
    b.add("P1", eid="E-X", admit=date(2026, 3, 5), discharge=date(2026, 3, 1))
    assert rules(run(b)[0]) == ["RL001", "RL003"]


# RL004 / RL007 ------------------------------------------------------------------------------

def test_rl004_missing_dx_is_warning_and_kept():
    b = Builder()
    b.add(dx="")
    flags, excluded = run(b)
    assert rules(flags) == ["RL004"] and flags[0].severity == "warning" and excluded == set()


@pytest.mark.parametrize("dx", ["ZZZ", "12345", "I2", "I21.0912345", "U07.1"])
def test_rl007_malformed_dx(dx):
    b = Builder()
    b.add(dx=dx)
    flags, excluded = run(b)
    assert rules(flags) == ["RL007"] and excluded == set()


@pytest.mark.parametrize("dx", ["I21.09", "i50.9", "J44.1", "S72.001A", "Z51.11", "A41.9"])
def test_valid_dx_not_flagged(dx):
    b = Builder()
    b.add(dx=dx)
    assert run(b)[0] == []


# RL005 --------------------------------------------------------------------------------------

@pytest.mark.parametrize("age,raw", [(None, ""), (None, "abc"), (-3, "-3"), (121, "121"),
                                     (150, "150")])
def test_rl005_bad_ages(age, raw):
    b = Builder()
    b.add(age=age, raw_age=raw)
    flags, excluded = run(b)
    assert rules(flags) == ["RL005"] and excluded == {2}


@pytest.mark.parametrize("age", [0, 1, 18, 65, 100, 120])
def test_rl005_good_ages(age):
    b = Builder()
    b.add(age=age)
    assert run(b)[0] == []


def test_rl005_max_age_is_configurable():
    b = Builder()
    b.add(age=105)
    assert rules(run(b, max_age=100)[0]) == ["RL005"]
    assert run(b, max_age=110)[0] == []


# RL006 --------------------------------------------------------------------------------------

def test_rl006_future_admit_and_discharge_is_one_flag():
    b = Builder()
    b.add(admit=date(2027, 7, 5), discharge=date(2027, 7, 9))
    flags, excluded = run(b)
    assert rules(flags) == ["RL006"] and excluded == {2}
    assert "admit 2027-07-05 and discharge 2027-07-09" in flags[0].message


def test_rl006_only_discharge_in_future():
    b = Builder()
    b.add(admit=date(2027, 6, 29), discharge=date(2027, 7, 2))
    flags, _ = run(b)
    assert rules(flags) == ["RL006"] and "discharge 2027-07-02" in flags[0].message


def test_rl006_as_of_day_is_allowed():
    b = Builder()
    b.add(admit=AS_OF, discharge=AS_OF)
    assert run(b)[0] == []


def test_rl006_uses_the_given_as_of():
    b = Builder()
    b.add(day=0, los=3)
    assert check(b.items, policy(), date(2026, 1, 2))[0][0].rule == "RL006"
    assert check(b.items, policy(), date(2026, 1, 4))[0] == []


# RL008 --------------------------------------------------------------------------------------

def test_rl008_blank_disposition():
    b = Builder()
    b.add(disp="", raw_disp="")
    flags, excluded = run(b)
    assert rules(flags) == ["RL008"] and excluded == set()
    assert "blank" in flags[0].message


def test_rl008_unrecognized_disposition_text():
    b = Builder()
    b.add(disp="other", raw_disp="discharged")
    flags, _ = run(b)
    assert rules(flags) == ["RL008"] and "'discharged'" in flags[0].message


def test_rl008_explicit_other_is_fine():
    b = Builder()
    b.add(disp="other", raw_disp="Other")
    assert run(b)[0] == []


# RL009 --------------------------------------------------------------------------------------

@pytest.mark.parametrize("kw,which", [({"admit": None}, "admit_date"),
                                      ({"discharge": None}, "discharge_date")])
def test_rl009_missing_dates(kw, which):
    b = Builder()
    b.add(**kw)
    flags, excluded = run(b)
    assert rules(flags) == ["RL009"] and excluded == {2} and which in flags[0].message


# RL010 --------------------------------------------------------------------------------------

def test_rl010_sex_conflict_flags_later_rows_only():
    b = Builder()
    b.add("P1", day=0, sex="M")
    b.add("P1", day=10, sex="F")
    b.add("P1", day=20, sex="M")
    flags, excluded = run(b)
    assert rules(flags) == ["RL010"] and flags[0].row == 3 and excluded == set()


def test_rl010_unknown_sex_never_conflicts():
    b = Builder()
    b.add("P1", day=0, sex="M")
    b.add("P1", day=10, sex="U")
    b.add("P1", day=20, sex="U")
    assert run(b)[0] == []


def test_rl010_per_patient():
    b = Builder()
    b.add("P1", sex="M")
    b.add("P2", sex="F")
    assert run(b)[0] == []


# ids / ordering -----------------------------------------------------------------------------

def test_flag_ids_are_sequential_per_rule_and_sorted():
    b = Builder()
    b.add("P1", dx="")
    b.add("P2", admit=date(2026, 3, 5), discharge=date(2026, 3, 1))
    b.add("P3", dx="")
    b.add("P4", admit=date(2026, 4, 5), discharge=date(2026, 4, 1))
    flags, _ = run(b)
    assert [f.id for f in flags] == ["RL001-001", "RL001-002", "RL004-001", "RL004-002"]
    assert [f.row for f in flags] == [3, 5, 2, 4]


def test_flag_carries_context():
    b = Builder()
    e = b.add("P9", fac="Cedar", dx="")
    [f] = run(b)[0]
    assert (f.encounter_id, f.patient_id, f.facility, f.row) == (e.encounter_id, "P9", "Cedar", 2)
    assert f.severity == RULES["RL004"][1]


def test_one_row_can_carry_several_flags():
    b = Builder()
    b.add(age=None, dx="", disp="", raw_disp="")
    assert sorted(rules(run(b)[0])) == ["RL004", "RL005", "RL008"]


def test_warnings_do_not_exclude():
    b = Builder()
    b.add(dx="", disp="", raw_disp="")
    b.add("P2", sex="M")
    b.add("P2", day=10, sex="F")
    assert run(b)[1] == set()


def test_check_is_pure():
    b = Builder()
    b.add(dx="")
    assert run(b) == run(b)
    assert D0.year == 2026
