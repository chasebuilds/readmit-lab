"""Plain dataclasses shared by every module."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

DISPOSITIONS = ("home", "home_health", "snf", "rehab", "hospice", "ltch", "transfer_out",
                "ama", "expired", "other")
SEXES = ("M", "F", "U")

# Illustrative prefixes, modeled on the HRRP condition groups. NOT the official CMS
# specifications: CABG and hip/knee arthroplasty are procedure-defined in the real program.
DEFAULT_COHORTS: dict[str, tuple[str, ...]] = {
    "AMI": ("I21", "I22"),
    "HF": ("I50", "I110", "I130", "I132"),
    "PNEUMONIA": ("J12", "J13", "J14", "J15", "J16", "J17", "J18"),
    "COPD": ("J41", "J42", "J43", "J44"),
    "CABG": ("I25",),
    "THA_TKA": ("M16", "M17", "Z966"),
}

# Illustrative planned-readmission principal diagnoses (chemotherapy, radiotherapy, aftercare).
DEFAULT_PLANNED: tuple[tuple[str, str], ...] = (
    ("Z511", "Encounter for antineoplastic chemotherapy or immunotherapy"),
    ("Z510", "Encounter for antineoplastic radiation therapy"),
    ("Z48", "Encounter for other surgical aftercare"),
    ("Z47", "Orthopedic aftercare"),
    ("Z491", "Encounter for dialysis"),
    ("Z51", "Other aftercare encounters"),
)

ERROR_RULES = ("RL001", "RL002", "RL003", "RL005", "RL006", "RL009")


@dataclass(frozen=True)
class Encounter:
    row: int
    patient_id: str
    encounter_id: str
    admit: date | None
    discharge: date | None
    facility: str
    disposition: str
    dx: str
    age: int | None
    sex: str
    payer: str
    cm: frozenset[str] = frozenset()
    raw_disposition: str = ""
    raw_age: str = ""
    raw_dx: str = ""


@dataclass(frozen=True)
class Flag:
    id: str
    rule: str
    severity: str
    row: int
    encounter_id: str
    patient_id: str
    facility: str
    message: str


@dataclass(frozen=True)
class Stay:
    """One or more chained encounters that make up a single hospital stay."""

    patient_id: str
    stay_id: str
    encounter_ids: tuple[str, ...]
    facility: str
    admit: date
    discharge: date
    disposition: str
    dx: str
    age: int
    sex: str
    payer: str
    cm: frozenset[str]


@dataclass(frozen=True)
class Policy:
    org_name: str = "Synthetic Health Network (fictional)"
    as_of: date | None = None
    window_days: int = 30
    transfer_gap_days: int = 0
    min_age: int = 18
    max_age: int = 120
    index_exclude: tuple[str, ...] = ("expired", "ama", "transfer_out")
    window_end: date | None = None
    ridge: float = 1.0
    min_model_n: int = 50
    min_cell: int = 11
    ci_level: float = 0.95
    shrinkage: float = 5.0
    cohorts: dict[str, tuple[str, ...]] = field(default_factory=lambda: dict(DEFAULT_COHORTS))
    planned: tuple[str, ...] | None = None  # policy override; None = use the planned list file


@dataclass
class Dataset:
    encounters: list[Encounter]
    cm_names: tuple[str, ...]
    policy: Policy
    planned: tuple[tuple[str, str], ...] = DEFAULT_PLANNED

    @property
    def planned_prefixes(self) -> tuple[str, ...]:
        if self.policy.planned is not None:
            return self.policy.planned
        return tuple(p for p, _ in self.planned)
