"""Index stays, 30-day unplanned readmissions, risk adjustment and facility metrics."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from readmit_lab.icd import first_match, matches_any
from readmit_lab.logistic import LogitModel, fit
from readmit_lab.model import Dataset, Flag, Policy, Stay
from readmit_lab.quality import check
from readmit_lab.stats import wilson
from readmit_lab.stays import build_stays

ALL = "ALL"
EXCLUSION_LABELS = {
    "expired": "Died in hospital",
    "ama": "Left against medical advice",
    "transfer_out": "Transferred out (to a facility outside the data)",
    "other_disposition": "Other excluded discharge disposition",
    "below_min_age": "Younger than the minimum age",
    "censored": "Discharged too late for a full follow-up window",
}


@dataclass(frozen=True)
class IndexStay:
    stay: Stay
    cohort: str | None
    readmit: Stay | None
    days: int | None
    planned_skipped: int


@dataclass(frozen=True)
class FacilityRow:
    facility: str
    group: str
    suppressed: bool
    n_index: int | None
    observed: int | None = None
    expected: float | None = None
    rate: float | None = None
    rate_lo: float | None = None
    rate_hi: float | None = None
    expected_rate: float | None = None
    oe: float | None = None
    oe_lo: float | None = None
    oe_hi: float | None = None
    err: float | None = None
    excess: float | None = None
    adjusted_rate: float | None = None
    signal: str = "suppressed"


@dataclass
class Analysis:
    org: str
    as_of: date
    policy: Policy
    window_end: date | None
    flags: list[Flag]
    excluded_rows: set[int]
    stays: list[Stay]
    index: list[IndexStay]
    exclusions: dict[str, int]
    models: dict[str, LogitModel]
    rows: list[FacilityRow]
    cm_names: tuple[str, ...]
    totals: dict = field(default_factory=dict)


def is_planned(stay: Stay, prefixes: tuple[str, ...]) -> bool:
    return matches_any(stay.dx, prefixes)


def find_index_stays(stays: list[Stay], ds: Dataset, window_end: date | None,
                     exclusions: Counter) -> list[IndexStay]:
    policy = ds.policy
    prefixes = ds.planned_prefixes
    by_patient: dict[str, list[Stay]] = defaultdict(list)
    for s in stays:
        by_patient[s.patient_id].append(s)
    out: list[IndexStay] = []
    for items in by_patient.values():
        for i, s in enumerate(items):
            if s.disposition in policy.index_exclude:
                key = s.disposition if s.disposition in EXCLUSION_LABELS else "other_disposition"
                exclusions[key] += 1
                continue
            if s.age < policy.min_age:
                exclusions["below_min_age"] += 1
                continue
            if window_end is not None and (window_end - s.discharge).days < policy.window_days:
                exclusions["censored"] += 1
                continue
            readmit, days, skipped = None, None, 0
            for nxt in items[i + 1:]:
                gap = (nxt.admit - s.discharge).days
                if gap > policy.window_days:
                    break
                if gap < 0:
                    continue
                if is_planned(nxt, prefixes):
                    skipped += 1
                    continue
                readmit, days = nxt, gap
                break
            out.append(IndexStay(s, first_match(s.dx, policy.cohorts), readmit, days, skipped))
    out.sort(key=lambda r: (r.stay.discharge, r.stay.stay_id))
    return out


def design_row(s: Stay, cm_names: tuple[str, ...]) -> list[float]:
    return [1.0, (s.age - 65) / 10.0, 1.0 if s.sex == "M" else 0.0] + [
        1.0 if c in s.cm else 0.0 for c in cm_names]


def design_names(cm_names: tuple[str, ...]) -> tuple[str, ...]:
    return ("intercept", "age_per_10y_from_65", "sex_male") + cm_names


def _row(facility: str, group: str, items: list[tuple[IndexStay, float]],
         policy: Policy, overall_rate: float) -> FacilityRow:
    n = len(items)
    if n < policy.min_cell:
        return FacilityRow(facility, group, True, None)
    obs = sum(1 for r, _ in items if r.readmit is not None)
    exp = sum(p for _, p in items)
    lo, hi = wilson(obs, n, policy.ci_level)
    oe = obs / exp if exp > 0 else None
    denom = exp + policy.shrinkage
    err = (obs + policy.shrinkage) / denom if denom > 0 else None
    signal = "no clear difference"
    oe_lo = n * lo / exp if exp > 0 else None
    oe_hi = n * hi / exp if exp > 0 else None
    if oe_lo is not None and oe_lo > 1:
        signal = "above expected"
    elif oe_hi is not None and oe_hi < 1:
        signal = "below expected"
    return FacilityRow(
        facility, group, False, n, obs, exp, obs / n, lo, hi, exp / n, oe, oe_lo, oe_hi, err,
        obs - exp, oe * overall_rate if oe is not None else None, signal)


def analyze(ds: Dataset, as_of: date | None = None) -> Analysis:
    policy = ds.policy
    as_of = as_of or policy.as_of or date.today()
    flags, excluded = check(ds.encounters, policy, as_of)
    clean = [e for e in ds.encounters if e.row not in excluded]
    stays = build_stays(clean, policy)
    window_end = policy.window_end or max((s.discharge for s in stays), default=None)
    exclusions: Counter = Counter()
    index = find_index_stays(stays, ds, window_end, exclusions)

    names = design_names(ds.cm_names)
    groups: dict[str, list[IndexStay]] = {ALL: index}
    for cohort in policy.cohorts:
        groups[cohort] = [r for r in index if r.cohort == cohort]
    models: dict[str, LogitModel] = {}
    probs: dict[str, list[float]] = {}
    for g, items in groups.items():
        xs = [design_row(r.stay, ds.cm_names) for r in items]
        ys = [1 if r.readmit else 0 for r in items]
        m = fit(xs, ys, names, policy.ridge, policy.min_model_n)
        models[g] = m
        probs[g] = [m.predict(x) for x in xs]

    rows: list[FacilityRow] = []
    facilities = sorted({r.stay.facility for r in index})
    for g, items in groups.items():
        overall = sum(1 for r in items if r.readmit) / len(items) if items else 0.0
        paired = list(zip(items, probs[g], strict=True))
        for fac in facilities:
            mine = [(r, p) for r, p in paired if r.stay.facility == fac]
            if mine or g == ALL:
                rows.append(_row(fac, g, mine, policy, overall))
    n_re = sum(1 for r in index if r.readmit)
    totals = {
        "encounters_read": len(ds.encounters),
        "encounters_excluded": len(excluded),
        "encounters_used": len(clean),
        "flags": len(flags),
        "stays": len(stays),
        "chained_stays": sum(1 for s in stays if len(s.encounter_ids) > 1),
        "index_stays": len(index),
        "readmissions": n_re,
        "readmission_rate": n_re / len(index) if index else 0.0,
        "planned_skipped": sum(r.planned_skipped for r in index),
        "excluded_as_index": sum(exclusions.values()),
        "facilities": len(facilities),
    }
    return Analysis(policy.org_name, as_of, policy, window_end, flags, excluded, stays, index,
                    dict(exclusions), models, rows, ds.cm_names, totals)
