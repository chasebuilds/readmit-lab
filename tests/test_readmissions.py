from dataclasses import replace
from datetime import date, timedelta

import pytest
from helpers import D0, Builder, policy, stay_by

from readmit_lab.analysis import ALL


def pair(b, gap, *, pid="P1", disp2="home", dx2="I50.9", fac2="Alder", los1=3, **kw):
    """An index stay on day 0 and a second stay `gap` days after its discharge."""
    first = b.add(pid, day=0, los=los1, **kw)
    second = b.add(pid, day=los1 + gap, los=2, disp=disp2, dx=dx2, fac=fac2)
    return first, second


@pytest.mark.parametrize("gap,counts", [(0, True), (1, True), (15, True), (29, True),
                                        (30, True), (31, False), (60, False)])
def test_thirty_day_boundary(gap, counts):
    b = Builder()
    first, second = pair(b, gap)
    r = stay_by(b.run(), first.encounter_id)
    assert (r.readmit is not None) is counts
    if counts:
        assert r.readmit.stay_id == second.encounter_id and r.days == gap


@pytest.mark.parametrize("window,gap,counts", [(7, 7, True), (7, 8, False), (45, 45, True),
                                               (45, 46, False)])
def test_window_days_is_configurable(window, gap, counts):
    b = Builder()
    first, _ = pair(b, gap)
    r = stay_by(b.run(policy(window_days=window)), first.encounter_id)
    assert (r.readmit is not None) is counts


def test_readmission_to_another_facility_counts_for_the_index_facility():
    b = Builder()
    first, _ = pair(b, 5, fac="Alder", fac2="Birch")
    r = stay_by(b.run(), first.encounter_id)
    assert r.stay.facility == "Alder" and r.readmit.facility == "Birch"


def test_first_readmission_only():
    b = Builder()
    first = b.add("P1", day=0, los=3)
    second = b.add("P1", day=8, los=2)
    b.add("P1", day=15, los=2)
    r = stay_by(b.run(), first.encounter_id)
    assert r.readmit.stay_id == second.encounter_id and r.days == 5


def test_a_readmission_is_also_an_index_for_its_own_window():
    b = Builder()
    a = b.add("P1", day=0, los=3)
    c = b.add("P1", day=10, los=3)       # 7 days after A
    d = b.add("P1", day=20, los=3)       # 7 days after C
    e = b.add("P1", day=40, los=3)       # 17 days after D
    an = b.run()
    flags = {i: stay_by(an, i.encounter_id).readmit is not None for i in (a, c, d, e)}
    assert list(flags.values()) == [True, True, True, False]
    assert an.totals["index_stays"] == 4 and an.totals["readmissions"] == 3


@pytest.mark.parametrize("disp,reason", [("expired", "expired"), ("ama", "ama"),
                                         ("transfer_out", "transfer_out")])
def test_excluded_dispositions_are_not_index(disp, reason):
    b = Builder()
    b.add("P1", disp=disp)
    an = b.run()
    assert an.index == [] and an.exclusions == {reason: 1}


def test_excluded_index_can_still_be_a_readmission():
    b = Builder()
    first, _ = pair(b, 4, disp2="expired")
    an = b.run()
    assert stay_by(an, first.encounter_id).readmit is not None
    assert an.totals["index_stays"] == 1


def test_exclude_list_is_configurable():
    b = Builder()
    b.add("P1", disp="hospice")
    assert len(b.run().index) == 1
    assert len(b.run(policy(index_exclude=("hospice",))).index) == 0
    assert len(b.run(policy(index_exclude=())).index) == 1


def test_other_disposition_exclusion_gets_its_own_reason():
    b = Builder()
    b.add("P1", disp="hospice")
    assert b.run(policy(index_exclude=("hospice",))).exclusions == {"other_disposition": 1}


def test_chained_transfer_is_measured_from_the_final_discharge():
    b = Builder()
    b.add("P1", day=0, los=2, disp="transfer_out", fac="Alder")
    b.add("P1", day=2, los=3, disp="home", fac="Birch")         # discharged day 5
    follow = b.add("P1", day=10, los=2)                         # 5 days after the chain
    an = b.run()
    [idx] = [r for r in an.index if len(r.stay.encounter_ids) == 2]
    assert idx.stay.facility == "Birch" and idx.days == 5
    assert idx.readmit.stay_id == follow.encounter_id
    assert an.totals["chained_stays"] == 1


def test_unchained_transfer_out_is_not_an_index():
    b = Builder()
    b.add("P1", day=0, los=2, disp="transfer_out")
    b.add("P1", day=5, los=2, disp="home")
    an = b.run()
    assert an.exclusions == {"transfer_out": 1}
    assert len(an.index) == 1


# planned readmissions -----------------------------------------------------------------------

def test_planned_stay_is_not_a_readmission():
    b = Builder()
    first, _ = pair(b, 5, dx2="Z51.11")
    r = stay_by(b.run(), first.encounter_id)
    assert r.readmit is None and r.planned_skipped == 1


def test_unplanned_stay_after_a_planned_one_still_counts():
    b = Builder()
    first = b.add("P1", day=0, los=3)
    b.add("P1", day=8, los=1, dx="Z51.11")
    later = b.add("P1", day=14, los=2, dx="J18.9")
    r = stay_by(b.run(), first.encounter_id)
    assert r.readmit.stay_id == later.encounter_id and r.planned_skipped == 1


@pytest.mark.parametrize("dx,planned", [("Z51.11", True), ("Z48.812", True), ("Z47.1", True),
                                        ("Z51.0", True), ("Z49.1", True), ("I50.9", False),
                                        ("J18.9", False), ("Z99.2", False)])
def test_default_planned_prefixes(dx, planned):
    b = Builder()
    first, _ = pair(b, 5, dx2=dx)
    assert (stay_by(b.run(), first.encounter_id).readmit is None) is planned


def test_planned_list_is_configurable_via_policy_and_file():
    b = Builder()
    first, _ = pair(b, 5, dx2="I50.9")
    ds = b.dataset(policy(planned=("I50",)))
    from readmit_lab.analysis import analyze

    an = analyze(ds, date(2027, 6, 30))
    assert stay_by(an, first.encounter_id).readmit is None
    ds2 = b.dataset()
    ds2.planned = (("I509", "test"),)
    assert stay_by(analyze(ds2, date(2027, 6, 30)), first.encounter_id).readmit is None


def test_planned_stay_is_still_an_index_for_its_own_window():
    b = Builder()
    b.add("P1", day=0, los=3)
    planned = b.add("P1", day=8, los=1, dx="Z51.11")
    b.add("P1", day=12, los=1, dx="J18.9")
    r = stay_by(b.run(), planned.encounter_id)
    assert r.readmit is not None


# age, censoring, cohorts --------------------------------------------------------------------

@pytest.mark.parametrize("age,kept", [(17, False), (18, True), (19, True), (90, True)])
def test_min_age(age, kept):
    b = Builder()
    b.add("P1", age=age)
    an = b.run()
    assert (len(an.index) == 1) is kept
    assert an.exclusions == ({} if kept else {"below_min_age": 1})


def test_min_age_65_policy():
    b = Builder()
    b.add("P1", age=64)
    b.add("P2", age=65)
    an = b.run(policy(min_age=65))
    assert [r.stay.patient_id for r in an.index] == ["P2"]


@pytest.mark.parametrize("end_offset,kept", [(29, False), (30, True), (31, True)])
def test_censoring_at_window_end(end_offset, kept):
    b = Builder()
    b.add("P1", day=0, los=3)
    end = D0 + timedelta(days=3 + end_offset)
    an = b.run(policy(window_end=end))
    assert (len(an.index) == 1) is kept
    assert an.exclusions == ({} if kept else {"censored": 1})


def test_window_end_defaults_to_latest_discharge():
    b = Builder()
    b.add("P1", day=0, los=3)
    b.add("P2", day=100, los=3)
    an = b.run(policy(window_end=None))
    assert an.window_end == D0 + timedelta(days=103)
    assert [r.stay.patient_id for r in an.index] == ["P1"]
    assert an.exclusions == {"censored": 1}


@pytest.mark.parametrize("dx,cohort", [
    ("I21.09", "AMI"), ("I22.0", "AMI"), ("I50.9", "HF"), ("I11.0", "HF"), ("J18.9", "PNEUMONIA"),
    ("J44.1", "COPD"), ("I25.10", "CABG"), ("M17.11", "THA_TKA"), ("Z96.651", "THA_TKA"),
    ("N39.0", None), ("", None), ("I10", None),
])
def test_cohort_assignment(dx, cohort):
    b = Builder()
    b.add("P1", dx=dx)
    assert b.run().index[0].cohort == cohort


def test_custom_cohorts_replace_and_add():
    b = Builder()
    b.add("P1", dx="I63.9")
    b.add("P2", dx="I50.9")
    cohorts = {"STROKE": ("I63",)}
    an = b.run(policy(cohorts=cohorts))
    assert {r.stay.patient_id: r.cohort for r in an.index} == {"P1": "STROKE", "P2": None}
    assert set(an.models) == {ALL, "STROKE"}


def test_overlapping_row_is_excluded_from_the_analysis():
    b = Builder()
    b.add("P1", day=0, los=10)
    b.add("P1", day=5, los=3)  # RL002, excluded
    an = b.run()
    assert len(an.stays) == 1 and an.totals["encounters_excluded"] == 1


def test_error_rows_are_dropped_and_warning_rows_kept():
    b = Builder()
    b.add("P1", age=None)             # RL005: excluded
    b.add("P2", dx="")                # RL004: kept
    b.add("P3", disp="", raw_disp="")  # RL008: kept, treated as other
    an = b.run()
    assert sorted(r.stay.patient_id for r in an.index) == ["P2", "P3"]
    assert an.totals["encounters_used"] == 2 and an.totals["flags"] == 3


def test_patients_do_not_mix():
    b = Builder()
    b.add("P1", day=0, los=3)
    b.add("P2", day=5, los=3)
    assert all(r.readmit is None for r in b.run().index)


def test_empty_dataset():
    an = Builder().run(policy(window_end=None))
    assert an.index == [] and an.rows == [] and an.totals["index_stays"] == 0
    assert an.totals["readmission_rate"] == 0.0 and an.window_end is None


def test_index_is_sorted_by_discharge():
    b = Builder()
    b.add("P2", day=9)
    b.add("P1", day=1)
    assert [r.stay.patient_id for r in b.run().index] == ["P1", "P2"]


def test_policy_object_is_not_mutated():
    b = Builder()
    b.add("P1")
    p = policy()
    snapshot = replace(p)
    b.run(p)
    assert p == snapshot
