from datetime import date

import pytest
from helpers import Builder, policy

from readmit_lab.stays import build_stays


def stays(b, **kw):
    return build_stays(b.items, policy(**kw))


def test_single_encounter_is_one_stay():
    b = Builder()
    e = b.add("P1", fac="Alder", dx="I50.9", cm=("cm_hf",))
    [s] = stays(b)
    assert s.stay_id == e.encounter_id and s.encounter_ids == (e.encounter_id,)
    assert (s.facility, s.dx, s.cm, s.age, s.sex) == ("Alder", "I509", {"cm_hf"}, 70, "M")


def test_same_day_transfer_chains_into_one_stay():
    b = Builder()
    a = b.add("P1", day=0, los=2, fac="Alder", disp="transfer_out", dx="I21.09")
    c = b.add("P1", day=2, los=4, fac="Birch", disp="home", dx="I21.4", cm=("cm_hf",))
    [s] = stays(b)
    assert s.encounter_ids == (a.encounter_id, c.encounter_id)
    assert s.stay_id == a.encounter_id
    assert (s.admit, s.discharge) == (a.admit, c.discharge)
    assert s.facility == "Birch" and s.disposition == "home" and s.dx == "I214"
    assert s.cm == {"cm_hf"}


def test_chain_unions_comorbidities():
    b = Builder()
    b.add("P1", day=0, los=2, disp="transfer_out", cm=("cm_diabetes",))
    b.add("P1", day=2, los=2, cm=("cm_hf",))
    [s] = stays(b)
    assert s.cm == {"cm_diabetes", "cm_hf"}


def test_three_encounter_chain():
    b = Builder()
    b.add("P1", day=0, los=1, disp="transfer_out")
    b.add("P1", day=1, los=1, disp="transfer_out")
    b.add("P1", day=2, los=1, disp="snf")
    [s] = stays(b)
    assert len(s.encounter_ids) == 3 and s.disposition == "snf"
    assert s.discharge == date(2026, 1, 4)


def test_next_day_admit_is_not_chained_by_default():
    b = Builder()
    b.add("P1", day=0, los=2, disp="transfer_out")
    b.add("P1", day=3, los=2)
    assert len(stays(b)) == 2


def test_transfer_gap_days_widens_the_chain():
    b = Builder()
    b.add("P1", day=0, los=2, disp="transfer_out")
    b.add("P1", day=3, los=2)
    assert len(stays(b, transfer_gap_days=1)) == 1
    assert len(stays(b, transfer_gap_days=0)) == 2


@pytest.mark.parametrize("disp", ["home", "snf", "ama", "expired", "other"])
def test_only_transfer_out_chains(disp):
    b = Builder()
    b.add("P1", day=0, los=2, disp=disp)
    b.add("P1", day=2, los=2)
    assert len(stays(b)) == 2


def test_chains_are_per_patient():
    b = Builder()
    b.add("P1", day=0, los=2, disp="transfer_out")
    b.add("P2", day=2, los=2)
    assert len(stays(b)) == 2


def test_blank_disposition_becomes_other():
    b = Builder()
    b.add("P1", disp="")
    assert stays(b)[0].disposition == "other"


def test_stays_sorted_by_admit_then_id():
    b = Builder()
    b.add("P2", day=5)
    b.add("P1", day=1)
    b.add("P3", day=1)
    assert [s.patient_id for s in stays(b)] == ["P1", "P3", "P2"]


def test_unsorted_input_is_sorted_per_patient():
    b = Builder()
    b.add("P1", day=10, los=2)
    b.add("P1", day=0, los=2, disp="transfer_out")
    b.add("P1", day=2, los=2)
    result = stays(b)
    assert [len(s.encounter_ids) for s in result] == [2, 1]
