"""Text, JSON and CSV renderers."""

from __future__ import annotations

import csv
import io
import json
import math

from readmit_lab.analysis import ALL, EXCLUSION_LABELS, Analysis, FacilityRow
from readmit_lab.model import Flag
from readmit_lab.quality import RULES

NOTE = ("Synthetic data only. Flags are for review; this is not a CMS-compliant or clinically "
        "validated measure.")


def pct(x: float | None, digits: int = 1) -> str:
    return "" if x is None else f"{100 * x:.{digits}f}%"


def num(x: float | None, digits: int = 2) -> str:
    return "" if x is None else f"{x:.{digits}f}"


def ci(lo: float | None, hi: float | None, digits: int = 2, as_pct: bool = False) -> str:
    if lo is None or hi is None:
        return ""
    f = pct if as_pct else num
    return f"({f(lo, digits)}-{f(hi, digits)})"


def n_display(row: FacilityRow, min_cell: int) -> str:
    return f"<{min_cell}" if row.suppressed else f"{row.n_index:,}"


def _rows(an: Analysis, group: str) -> list[FacilityRow]:
    return [r for r in an.rows if r.group == group]


def _facility_table(rows: list[FacilityRow], min_cell: int, with_group: bool = False) -> list[str]:
    head = ["Facility"] + (["Group"] if with_group else []) + [
        "Index", "Readm", "Expected", "Rate (CI)", "O/E (CI)", "ERR-style", "Signal"]
    body = []
    for r in rows:
        if r.suppressed:
            cells = [r.facility] + ([r.group] if with_group else []) + [
                n_display(r, min_cell), "", "", "", "", "", "suppressed"]
        else:
            cells = [r.facility] + ([r.group] if with_group else []) + [
                n_display(r, min_cell), str(r.observed), num(r.expected, 1),
                f"{pct(r.rate)} {ci(r.rate_lo, r.rate_hi, 1, True)}",
                f"{num(r.oe)} {ci(r.oe_lo, r.oe_hi)}", num(r.err), r.signal]
        body.append(cells)
    widths = [max(len(head[i]), *(len(b[i]) for b in body), 1) for i in range(len(head))]
    last = len(head) - 1
    lines = []
    for cells in [head, *body]:
        lines.append(("  " + "  ".join(
            c.ljust(w) if i in (0, last) else c.rjust(w)
            for i, (c, w) in enumerate(zip(cells, widths, strict=True)))).rstrip())
    return lines


def to_text(an: Analysis, limit: int | None = 12) -> str:
    p, t = an.policy, an.totals
    lines = [
        f"readmit-lab report: {an.org}",
        f"As of {an.as_of}. {p.window_days}-day window, min age {p.min_age}, "
        f"small-cell suppression n<{p.min_cell} (configurable), "
        f"{p.ci_level:.0%} Wilson intervals.",
        NOTE,
        "",
        "Summary",
        f"  Encounters read / used            {t['encounters_read']:>8,} / "
        f"{t['encounters_used']:,}",
        f"  Stays (transfer chains merged)    {t['stays']:>8,} ({t['chained_stays']} chained)",
        f"  Index stays                       {t['index_stays']:>8,}",
        f"  Unplanned readmissions            {t['readmissions']:>8,} "
        f"({pct(t['readmission_rate'])})",
        f"  Planned stays skipped             {t['planned_skipped']:>8,}",
        f"  Data-quality flags                {t['flags']:>8,}",
        "",
        "Not an index stay",
    ]
    if not an.exclusions:
        lines.append("  none")
    for key, label in EXCLUSION_LABELS.items():
        if key in an.exclusions:
            lines.append(f"  {label:<52}{an.exclusions[key]:>6,}")
    lines += ["", "All-cause, by facility"] + _facility_table(_rows(an, ALL), p.min_cell)
    for g in p.cohorts:
        rows = _rows(an, g)
        if rows:
            lines += ["", f"{g} (modeled on HRRP; illustrative code list)"]
            lines += _facility_table(rows, p.min_cell)
    lines += ["", "Flags by rule"]
    counts = {r: sum(1 for f in an.flags if f.rule == r) for r in RULES}
    for rule, (title, sev) in RULES.items():
        lines.append(f"  {rule}  {title:<58}{counts[rule]:>5}  {sev}")
    shown = an.flags if limit is None else an.flags[:limit]
    if shown:
        lines += ["", "Flags (first rows)" if limit is not None else "Flags"]
        lines += [f"  {f.id}  line {f.row:<6} {f.encounter_id:<9} {f.message}" for f in shown]
        if len(shown) < len(an.flags):
            lines.append(f"  ... {len(an.flags) - len(shown)} more (use `flags` or --format csv)")
    m = an.models[ALL]
    lines += ["", f"All-cause risk model: {m.n:,} index stays, {m.events:,} events, "
              f"{'ridge logistic' if m.fitted else 'pooled rate only'}, "
              f"{'converged' if m.converged else 'did not converge'} in {m.iterations} steps"]
    for name, c in zip(m.names, m.coefs, strict=True):
        if name != "intercept":
            lines.append(f"  {name:<24}{c:>8.3f}   odds ratio {math.exp(c):>6.2f}")
    return "\n".join(lines) + "\n"


def _r(x: float | None, d: int = 6) -> float | None:
    return None if x is None else round(x, d)


def row_dict(r: FacilityRow, min_cell: int) -> dict:
    return {
        "facility": r.facility, "group": r.group, "suppressed": r.suppressed,
        "n_index": r.n_index, "n_index_display": n_display(r, min_cell),
        "observed": r.observed, "expected": _r(r.expected), "rate": _r(r.rate),
        "rate_ci": [_r(r.rate_lo), _r(r.rate_hi)] if not r.suppressed else None,
        "expected_rate": _r(r.expected_rate), "oe": _r(r.oe),
        "oe_ci": [_r(r.oe_lo), _r(r.oe_hi)] if not r.suppressed else None,
        "err_style": _r(r.err), "excess": _r(r.excess), "adjusted_rate": _r(r.adjusted_rate),
        "signal": r.signal,
    }


def flag_dict(f: Flag) -> dict:
    return {"id": f.id, "rule": f.rule, "severity": f.severity, "title": RULES[f.rule][0],
            "line": f.row, "encounter_id": f.encounter_id, "patient_id": f.patient_id,
            "facility": f.facility, "message": f.message}


def to_json(an: Analysis) -> str:
    p = an.policy
    models = {}
    for g, m in an.models.items():
        models[g] = {
            "n": m.n, "events": m.events, "fitted": m.fitted, "converged": m.converged,
            "iterations": m.iterations,
            "coefficients": {n: _r(c) for n, c in zip(m.names, m.coefs, strict=True)},
            "odds_ratios": {n: _r(math.exp(c)) for n, c in zip(m.names, m.coefs, strict=True)
                            if n != "intercept"},
        }
    doc = {
        "org": an.org, "as_of": an.as_of.isoformat(), "note": NOTE,
        "policy": {"window_days": p.window_days, "min_age": p.min_age, "min_cell": p.min_cell,
                   "ci_level": p.ci_level, "ridge": p.ridge, "shrinkage": p.shrinkage,
                   "index_exclude": list(p.index_exclude),
                   "cohorts": {k: list(v) for k, v in p.cohorts.items()},
                   "window_end": an.window_end.isoformat() if an.window_end else None},
        "totals": {k: _r(v) if isinstance(v, float) else v for k, v in an.totals.items()},
        "not_index": an.exclusions,
        "flags_by_rule": {r: sum(1 for f in an.flags if f.rule == r) for r in RULES},
        "facilities": [row_dict(r, p.min_cell) for r in an.rows],
        "flags": [flag_dict(f) for f in an.flags],
        "models": models,
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def _csv(header: list[str], rows: list[list]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def _f(x: float | None) -> str:
    return "" if x is None else f"{x:.4f}"


def metrics_csv(an: Analysis) -> str:
    header = ["facility", "group", "suppressed", "n_index", "observed", "expected", "rate",
              "rate_lo", "rate_hi", "expected_rate", "oe", "oe_lo", "oe_hi", "err_style",
              "excess", "adjusted_rate", "signal"]
    rows = []
    for r in an.rows:
        rows.append([r.facility, r.group, str(r.suppressed).lower(),
                     "" if r.n_index is None else r.n_index,
                     "" if r.observed is None else r.observed, _f(r.expected), _f(r.rate),
                     _f(r.rate_lo), _f(r.rate_hi), _f(r.expected_rate), _f(r.oe), _f(r.oe_lo),
                     _f(r.oe_hi), _f(r.err), _f(r.excess), _f(r.adjusted_rate), r.signal])
    return _csv(header, rows)


def flags_csv(flags: list[Flag]) -> str:
    return _csv(["id", "rule", "severity", "title", "line", "encounter_id", "patient_id",
                 "facility", "message"],
                [[f.id, f.rule, f.severity, RULES[f.rule][0], f.row, f.encounter_id,
                  f.patient_id, f.facility, f.message] for f in flags])


def flags_text(flags: list[Flag]) -> str:
    if not flags:
        return "No flags.\n"
    return "".join(f"{f.id}  {f.severity:<7} line {f.row:<6} {f.encounter_id:<9} "
                   f"{f.facility}: {f.message}\n" for f in flags)


def index_csv(an: Analysis) -> str:
    header = ["stay_id", "patient_id", "facility", "cohort", "admit", "discharge",
              "disposition", "principal_dx", "age", "sex", "encounters_in_stay", "readmitted",
              "readmit_stay_id", "days_to_readmit", "planned_stays_skipped"]
    rows = []
    for r in an.index:
        s = r.stay
        rows.append([s.stay_id, s.patient_id, s.facility, r.cohort or "", s.admit, s.discharge,
                     s.disposition, s.dx, s.age, s.sex, len(s.encounter_ids),
                     "1" if r.readmit else "0", r.readmit.stay_id if r.readmit else "",
                     "" if r.days is None else r.days, r.planned_skipped])
    return _csv(header, rows)
