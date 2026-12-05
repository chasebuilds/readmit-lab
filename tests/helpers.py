"""Small hand-built encounter sets for tests. Everything is synthetic."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from readmit_lab.analysis import analyze
from readmit_lab.icd import normalize_dx
from readmit_lab.model import Dataset, Encounter, Policy

AS_OF = date(2027, 6, 30)
D0 = date(2026, 1, 1)
CM = ("cm_diabetes", "cm_hf")


def policy(**kw) -> Policy:
    """Test policy: no censoring, suppression off unless a test asks for it."""
    base = Policy(window_end=date(2027, 12, 31), min_cell=0)
    return replace(base, **kw)


class Builder:
    """Collect encounters with auto-incrementing row numbers and ids."""

    def __init__(self) -> None:
        self.items: list[Encounter] = []

    def add(self, pid: str = "P1", *, day: int = 0, los: int = 3, fac: str = "Alder",
            disp: str = "home", dx: str = "I50.9", age: int | None = 70, sex: str = "M",
            payer: str = "medicare", cm: tuple[str, ...] = (), eid: str | None = None,
            admit: date | None | str = "auto", discharge: date | None | str = "auto",
            raw_age: str | None = None, raw_disp: str | None = None) -> Encounter:
        row = len(self.items) + 2
        a = D0 + timedelta(days=day) if admit == "auto" else admit
        d = (a + timedelta(days=los) if a else None) if discharge == "auto" else discharge
        e = Encounter(
            row=row, patient_id=pid, encounter_id=eid or f"E{row:04d}", admit=a, discharge=d,
            facility=fac, disposition=disp, dx=normalize_dx(dx), age=age, sex=sex, payer=payer,
            cm=frozenset(cm), raw_disposition=disp if raw_disp is None else raw_disp,
            raw_age="" if raw_age is None else raw_age, raw_dx=dx)
        self.items.append(e)
        return e

    def dataset(self, pol: Policy | None = None) -> Dataset:
        return Dataset(list(self.items), CM, pol or policy())

    def run(self, pol: Policy | None = None, as_of: date = AS_OF):
        return analyze(self.dataset(pol), as_of)


def stay_by(an, stay_id: str):
    [r] = [r for r in an.index if r.stay.stay_id == stay_id]
    return r
