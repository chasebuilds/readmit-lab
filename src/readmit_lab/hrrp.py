"""Loader for the public CMS HRRP facility-level CSV layout, plus a synthetic writer.

The Hospital Readmissions Reduction Program file published on data.cms.gov has one row per
hospital and measure. Column names as published (check them against the file you download,
CMS revises the layout from time to time):

    Facility Name, Facility ID, State, Measure Name, Number of Discharges, Footnote,
    Excess Readmission Ratio, Predicted Readmission Rate, Expected Readmission Rate,
    Number of Readmissions, Start Date, End Date

Measure names look like READM-30-HF-HRRP. Suppressed cells hold "N/A" (or "Too Few to Report")
plus a footnote number. Nothing here downloads anything; you supply the file.
"""

from __future__ import annotations

import csv
import io
import re
import statistics
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from readmit_lab.analysis import Analysis
from readmit_lab.loader import InputError

COLUMNS = ("Facility Name", "Facility ID", "State", "Measure Name", "Number of Discharges",
           "Footnote", "Excess Readmission Ratio", "Predicted Readmission Rate",
           "Expected Readmission Rate", "Number of Readmissions", "Start Date", "End Date")
MEASURES = {
    "AMI": "READM-30-AMI-HRRP",
    "HF": "READM-30-HF-HRRP",
    "PNEUMONIA": "READM-30-PN-HRRP",
    "COPD": "READM-30-COPD-HRRP",
    "CABG": "READM-30-CABG-HRRP",
    "THA_TKA": "READM-30-HIP-KNEE-HRRP",
}
REQUIRED = ("facility_id", "measure_name", "number_of_discharges",
            "excess_readmission_ratio", "number_of_readmissions")
MISSING_WORDS = {"", "n/a", "na", "too few to report", "not available", "-"}


@dataclass(frozen=True)
class HrrpRow:
    facility_name: str
    facility_id: str
    state: str
    measure: str
    discharges: int | None
    footnote: str
    err: float | None
    predicted_rate: float | None
    expected_rate: float | None
    readmissions: int | None
    start: date | None
    end: date | None


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _number(raw: str) -> float | None:
    text = raw.strip().replace(",", "")
    if text.lower() in MISSING_WORDS:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _int(raw: str) -> int | None:
    v = _number(raw)
    return None if v is None else int(v)


def _date(raw: str) -> date | None:
    text = raw.strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    try:
        if m:
            return date(int(m[3]), int(m[1]), int(m[2]))
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def parse_hrrp(text: str, name: str = "hrrp.csv") -> list[HrrpRow]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    header = {_key(h): h for h in (reader.fieldnames or [])}
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise InputError(f"{name}: missing HRRP column(s): {', '.join(missing)}")

    def get(row: dict, key: str) -> str:
        return (row.get(header[key], "") or "") if key in header else ""

    return [HrrpRow(
        get(r, "facility_name").strip(), get(r, "facility_id").strip(), get(r, "state").strip(),
        get(r, "measure_name").strip(), _int(get(r, "number_of_discharges")),
        get(r, "footnote").strip(), _number(get(r, "excess_readmission_ratio")),
        _number(get(r, "predicted_readmission_rate")),
        _number(get(r, "expected_readmission_rate")), _int(get(r, "number_of_readmissions")),
        _date(get(r, "start_date")), _date(get(r, "end_date")),
    ) for r in reader]


def load_hrrp(path: str | Path) -> list[HrrpRow]:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"{p.name}: file not found")
    return parse_hrrp(p.read_text(encoding="utf-8-sig"), p.name)


def summarize(rows: list[HrrpRow]) -> list[dict]:
    """Per measure: facilities, facilities with a ratio, median ratio, share above 1."""
    out = []
    for measure in sorted({r.measure for r in rows}):
        mine = [r for r in rows if r.measure == measure]
        errs = [r.err for r in mine if r.err is not None]
        out.append({
            "measure": measure,
            "facilities": len(mine),
            "with_ratio": len(errs),
            "median_err": round(statistics.median(errs), 4) if errs else None,
            "share_above_1": round(sum(1 for e in errs if e > 1) / len(errs), 4) if errs else None,
            "discharges": sum(r.discharges or 0 for r in mine),
        })
    return out


def summary_text(rows: list[HrrpRow]) -> str:
    lines = [f"HRRP file: {len(rows):,} rows, {len({r.facility_id for r in rows}):,} facilities",
             f"  {'Measure':<26}{'Facilities':>11}{'With ratio':>11}{'Median ERR':>12}"
             f"{'Share >1':>10}"]
    for s in summarize(rows):
        med = "" if s["median_err"] is None else f"{s['median_err']:.4f}"
        sh = "" if s["share_above_1"] is None else f"{100 * s['share_above_1']:.1f}%"
        lines.append(f"  {s['measure']:<26}{s['facilities']:>11}{s['with_ratio']:>11}"
                     f"{med:>12}{sh:>10}")
    return "\n".join(lines) + "\n"


def to_hrrp_layout(an: Analysis) -> str:
    """Write our facility x condition results in the CMS column layout (synthetic ids)."""
    facilities = sorted({r.facility for r in an.rows})
    ids = {f: f"SYN{i:03d}" for i, f in enumerate(facilities, start=1)}
    start = min((s.discharge for s in an.stays), default=an.as_of)
    end = an.window_end or an.as_of
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    for r in an.rows:
        if r.group not in MEASURES:
            continue
        sd, ed = start.strftime("%m/%d/%Y"), end.strftime("%m/%d/%Y")
        if r.suppressed:
            w.writerow([r.facility, ids[r.facility], "XX", MEASURES[r.group], "N/A", "1",
                        "N/A", "N/A", "N/A", "N/A", sd, ed])
        else:
            w.writerow([r.facility, ids[r.facility], "XX", MEASURES[r.group], r.n_index, "",
                        f"{r.err:.4f}" if r.err is not None else "N/A",
                        f"{100 * (r.adjusted_rate or 0):.4f}",
                        f"{100 * (r.expected_rate or 0):.4f}", r.observed, sd, ed])
    return buf.getvalue()
