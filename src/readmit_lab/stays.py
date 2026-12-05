"""Chain same-day transfers into one stay."""

from __future__ import annotations

from collections import defaultdict

from readmit_lab.model import Encounter, Policy, Stay


def _merge(chain: list[Encounter]) -> Stay:
    first, last = chain[0], chain[-1]
    assert first.admit and last.discharge and last.age is not None
    return Stay(
        patient_id=first.patient_id,
        stay_id=first.encounter_id,
        encounter_ids=tuple(e.encounter_id for e in chain),
        facility=last.facility,  # the discharging hospital owns the stay
        admit=first.admit,
        discharge=last.discharge,
        disposition=last.disposition or "other",
        dx=last.dx,
        age=last.age,
        sex=last.sex,
        payer=last.payer,
        cm=frozenset().union(*(e.cm for e in chain)),
    )


def build_stays(encounters: list[Encounter], policy: Policy) -> list[Stay]:
    """Group clean encounters per patient and chain transfers.

    Encounter B joins the stay of A when A was discharged as `transfer_out` and B is admitted
    0 to `transfer_gap_days` days after A's discharge date.
    """
    by_patient: dict[str, list[Encounter]] = defaultdict(list)
    for e in encounters:
        by_patient[e.patient_id].append(e)
    stays: list[Stay] = []
    for items in by_patient.values():
        items.sort(key=lambda e: (e.admit, e.discharge, e.row))
        chain = [items[0]]
        for e in items[1:]:
            prev = chain[-1]
            gap = (e.admit - prev.discharge).days
            if prev.disposition == "transfer_out" and 0 <= gap <= policy.transfer_gap_days:
                chain.append(e)
            else:
                stays.append(_merge(chain))
                chain = [e]
        stays.append(_merge(chain))
    stays.sort(key=lambda s: (s.admit, s.stay_id))
    return stays
