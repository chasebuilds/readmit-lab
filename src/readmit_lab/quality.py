"""Data-quality flags (RL001 to RL010). Flags say "review this row", nothing more."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from readmit_lab.icd import is_valid_shape
from readmit_lab.model import DISPOSITIONS, ERROR_RULES, Encounter, Flag, Policy

RULES: dict[str, tuple[str, str]] = {
    "RL001": ("Discharge date before admit date", "error"),
    "RL002": ("Stay overlaps an earlier stay for the same patient", "error"),
    "RL003": ("Duplicate encounter id", "error"),
    "RL004": ("Principal diagnosis missing", "warning"),
    "RL005": ("Age missing or out of range", "error"),
    "RL006": ("Admit or discharge date after the as-of date", "error"),
    "RL007": ("Principal diagnosis is not shaped like an ICD-10-CM code", "warning"),
    "RL008": ("Unknown or missing discharge disposition", "warning"),
    "RL009": ("Admit or discharge date missing or unparseable", "error"),
    "RL010": ("Sex differs from the patient's earlier rows", "warning"),
}


def check(encounters: list[Encounter], policy: Policy,
          as_of: date) -> tuple[list[Flag], set[int]]:
    """Return (flags, excluded row numbers). Rows with an error-severity flag are excluded."""
    raw: list[tuple[str, Encounter, str]] = []

    def add(rule: str, e: Encounter, msg: str) -> None:
        raw.append((rule, e, msg))

    first_row: dict[str, int] = {}
    live: list[Encounter] = []
    for e in encounters:
        if e.encounter_id in first_row:
            add("RL003", e, f"encounter id {e.encounter_id} already used on line "
                f"{first_row[e.encounter_id]}")
        else:
            first_row[e.encounter_id] = e.row
            live.append(e)

    for e in live:
        if e.admit is None or e.discharge is None:
            which = "admit_date" if e.admit is None else "discharge_date"
            add("RL009", e, f"{which} is blank or not YYYY-MM-DD")
        elif e.discharge < e.admit:
            add("RL001", e, f"discharge {e.discharge} is before admit {e.admit}")
        late = [f"{label} {d}" for label, d in (("admit", e.admit), ("discharge", e.discharge))
                if d is not None and d > as_of]
        if late:
            add("RL006", e, f"{' and '.join(late)} after as-of {as_of}")
        if e.age is None:
            add("RL005", e, f"age {e.raw_age!r} is missing or not a whole number")
        elif not 0 <= e.age <= policy.max_age:
            add("RL005", e, f"age {e.age} is outside 0 to {policy.max_age}")
        if not e.dx:
            add("RL004", e, "principal_dx is blank")
        elif not is_valid_shape(e.dx):
            add("RL007", e, f"principal_dx {e.raw_dx!r} is not ICD-10-CM shaped")
        if e.disposition not in DISPOSITIONS:
            add("RL008", e, "discharge_disposition is blank")
        elif e.disposition == "other" and e.raw_disposition.strip().lower() != "other":
            add("RL008", e, f"discharge_disposition {e.raw_disposition!r} is not recognized")

    bad_rows = {e.row for rule, e, _ in raw if rule in ERROR_RULES}
    _overlaps(live, bad_rows, add)

    seen_sex: dict[str, str] = {}
    for e in live:
        if e.sex == "U":
            continue
        ref = seen_sex.setdefault(e.patient_id, e.sex)
        if ref != e.sex:
            add("RL010", e, f"sex {e.sex} but {ref} on this patient's first row with a sex")

    raw.sort(key=lambda t: (t[0], t[1].row))
    counters: dict[str, int] = defaultdict(int)
    flags = []
    for rule, e, msg in raw:
        counters[rule] += 1
        flags.append(Flag(f"{rule}-{counters[rule]:03d}", rule, RULES[rule][1], e.row,
                          e.encounter_id, e.patient_id, e.facility, msg))
    excluded = {f.row for f in flags if f.rule in ERROR_RULES}
    return flags, excluded


def _overlaps(live: list[Encounter], bad_rows: set[int], add) -> None:
    by_patient: dict[str, list[Encounter]] = defaultdict(list)
    for e in live:
        if e.row not in bad_rows and e.admit and e.discharge:
            by_patient[e.patient_id].append(e)
    for items in by_patient.values():
        items.sort(key=lambda e: (e.admit, e.discharge, e.row))
        latest: Encounter | None = None
        for e in items:
            if latest is not None and e.admit < latest.discharge:
                add("RL002", e, f"admit {e.admit} is before discharge {latest.discharge} of "
                    f"encounter {latest.encounter_id}")
                continue
            if latest is None or e.discharge >= latest.discharge:
                latest = e
