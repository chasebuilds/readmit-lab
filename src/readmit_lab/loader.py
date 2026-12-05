"""Read the input folder: encounters.csv, policy.toml and planned_exclusions.csv."""

from __future__ import annotations

import csv
import io
import tomllib
from dataclasses import replace
from datetime import date
from pathlib import Path

from readmit_lab.icd import normalize_dx
from readmit_lab.model import (
    DEFAULT_COHORTS,
    DEFAULT_PLANNED,
    DISPOSITIONS,
    Dataset,
    Encounter,
    Policy,
)

FILES = {
    "encounters": "encounters.csv",
    "policy": "policy.toml",
    "planned": "planned_exclusions.csv",
}

REQUIRED = ("patient_id", "encounter_id", "admit_date", "discharge_date", "facility",
            "discharge_disposition", "principal_dx", "age", "sex", "payer")
CM_PREFIX = "cm_"
TRUE_WORDS = {"1", "true", "yes", "y", "t"}
FALSE_WORDS = {"", "0", "false", "no", "n", "f"}

POLICY_KEYS = {
    "": {"org_name", "as_of", "window_end"},
    "index": {"window_days", "transfer_gap_days", "min_age", "max_age", "exclude_dispositions"},
    "model": {"ridge", "min_n"},
    "reporting": {"min_cell", "ci_level", "shrinkage"},
}
POLICY_TABLES = {"index", "model", "reporting", "cohorts", "planned"}


class InputError(ValueError):
    """Bad or inconsistent input; the message names the file and row."""


def parse_date(raw: str | None) -> date | None:
    """ISO YYYY-MM-DD only. Returns None when blank or malformed."""
    text = (raw or "").strip()
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def parse_date_strict(raw: object, what: str) -> date:
    if isinstance(raw, date):
        return raw
    parsed = parse_date(str(raw))
    if parsed is None:
        raise InputError(f"{what}: expected YYYY-MM-DD, got {raw!r}")
    return parsed


def norm_disposition(raw: str) -> str:
    text = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    return text if text in DISPOSITIONS else ("other" if text else "")


def norm_sex(raw: str) -> str:
    text = (raw or "").strip().lower()
    if text in {"m", "male"}:
        return "M"
    if text in {"f", "female"}:
        return "F"
    return "U"


def parse_age(raw: str) -> int | None:
    text = (raw or "").strip()
    try:
        value = float(text)
    except ValueError:
        return None
    if value != value or value in (float("inf"), float("-inf")) or value != int(value):
        return None
    return int(value)


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    if not path.is_file():
        raise InputError(f"{path.name}: file not found in {path.parent}")
    text = path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    return [h.strip() for h in (reader.fieldnames or [])], [
        {(k or "").strip(): (v or "") for k, v in row.items()} for row in reader
    ]


def parse_encounters(header: list[str], rows: list[dict[str, str]],
                     name: str = "encounters.csv") -> tuple[list[Encounter], tuple[str, ...]]:
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise InputError(f"{name}: missing column(s): {', '.join(missing)}")
    cm_names = tuple(sorted(h for h in header if h.startswith(CM_PREFIX) and len(h) > 3))
    out: list[Encounter] = []
    for i, row in enumerate(rows, start=2):  # line 1 is the header
        for col in ("patient_id", "encounter_id", "facility"):
            if not row[col].strip():
                raise InputError(f"{name} line {i}: blank {col}")
        flags = set()
        for c in cm_names:
            word = row.get(c, "").strip().lower()
            if word in TRUE_WORDS:
                flags.add(c)
            elif word not in FALSE_WORDS:
                raise InputError(f"{name} line {i}: {c} must be 0/1 or yes/no, got {word!r}")
        raw_dx = row["principal_dx"].strip()
        out.append(Encounter(
            row=i,
            patient_id=row["patient_id"].strip(),
            encounter_id=row["encounter_id"].strip(),
            admit=parse_date(row["admit_date"]),
            discharge=parse_date(row["discharge_date"]),
            facility=row["facility"].strip(),
            disposition=norm_disposition(row["discharge_disposition"]),
            dx=normalize_dx(raw_dx),
            age=parse_age(row["age"]),
            sex=norm_sex(row["sex"]),
            payer=row["payer"].strip(),
            cm=frozenset(flags),
            raw_disposition=row["discharge_disposition"].strip(),
            raw_age=row["age"].strip(),
            raw_dx=raw_dx,
        ))
    return out, cm_names


def _num(table: dict, key: str, kind: type, lo: float, hi: float, default):
    if key not in table:
        return default
    v = table[key]
    if isinstance(v, bool) or not isinstance(v, int | float) or (kind is int and v != int(v)):
        raise InputError(f"policy.toml: {key} must be a number, got {v!r}")
    v = kind(v)
    if not lo <= v <= hi:
        raise InputError(f"policy.toml: {key} must be between {lo} and {hi}, got {v}")
    return v


def _prefix_list(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise InputError(f"policy.toml: {where} must be a list of strings")
    return tuple(normalize_dx(x) for x in value if normalize_dx(x))


def parse_policy(text: str) -> Policy:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise InputError(f"policy.toml: {exc}") from exc
    for key in data:
        if key not in POLICY_KEYS[""] and key not in POLICY_TABLES:
            raise InputError(f"policy.toml: unknown key {key!r}")
    for table in ("index", "model", "reporting"):
        for key in data.get(table, {}):
            if key not in POLICY_KEYS[table]:
                raise InputError(f"policy.toml: unknown key '{table}.{key}'")
    idx, mod, rep = data.get("index", {}), data.get("model", {}), data.get("reporting", {})
    base = Policy()
    excl = base.index_exclude
    if "exclude_dispositions" in idx:
        excl = tuple(str(x).strip().lower() for x in idx["exclude_dispositions"])
        bad = [x for x in excl if x not in DISPOSITIONS]
        if bad:
            raise InputError(f"policy.toml: unknown disposition(s) in index.exclude_dispositions:"
                             f" {', '.join(bad)}")
    cohorts = dict(DEFAULT_COHORTS)
    for name, prefixes in data.get("cohorts", {}).items():
        codes = _prefix_list(prefixes, f"cohorts.{name}")
        if codes:
            cohorts[name] = codes
        else:
            cohorts.pop(name, None)  # an empty list removes a default cohort
    planned = None
    if "prefixes" in data.get("planned", {}):
        planned = _prefix_list(data["planned"]["prefixes"], "planned.prefixes")
    for key in data.get("planned", {}):
        if key != "prefixes":
            raise InputError(f"policy.toml: unknown key 'planned.{key}'")
    pol = Policy(
        org_name=str(data.get("org_name", base.org_name)),
        as_of=parse_date_strict(data["as_of"], "policy.toml as_of") if "as_of" in data else None,
        window_end=(parse_date_strict(data["window_end"], "policy.toml window_end")
                    if "window_end" in data else None),
        window_days=_num(idx, "window_days", int, 1, 365, base.window_days),
        transfer_gap_days=_num(idx, "transfer_gap_days", int, 0, 7, base.transfer_gap_days),
        min_age=_num(idx, "min_age", int, 0, 120, base.min_age),
        max_age=_num(idx, "max_age", int, 1, 150, base.max_age),
        index_exclude=excl,
        ridge=_num(mod, "ridge", float, 0.0, 1000.0, base.ridge),
        min_model_n=_num(mod, "min_n", int, 2, 10**9, base.min_model_n),
        min_cell=_num(rep, "min_cell", int, 0, 10**6, base.min_cell),
        ci_level=_num(rep, "ci_level", float, 0.5, 0.999, base.ci_level),
        shrinkage=_num(rep, "shrinkage", float, 0.0, 1000.0, base.shrinkage),
        cohorts=cohorts,
        planned=planned,
    )
    if pol.min_age > pol.max_age:
        raise InputError("policy.toml: index.min_age is above index.max_age")
    return pol


def load_planned(path: Path) -> tuple[tuple[str, str], ...]:
    header, rows = _read_csv(path)
    if "prefix" not in header:
        raise InputError(f"{path.name}: missing column(s): prefix")
    out = []
    for i, row in enumerate(rows, start=2):
        code = normalize_dx(row["prefix"])
        if not code:
            raise InputError(f"{path.name} line {i}: blank prefix")
        out.append((code, row.get("description", "").strip()))
    return tuple(out)


def load_dataset(data_dir: str | Path, policy_path: str | Path | None = None) -> Dataset:
    root = Path(data_dir)
    if not root.is_dir():
        raise InputError(f"{root}: not a folder")
    header, rows = _read_csv(root / FILES["encounters"])
    encounters, cm_names = parse_encounters(header, rows)
    pp = Path(policy_path) if policy_path else root / FILES["policy"]
    if policy_path and not pp.is_file():
        raise InputError(f"{pp.name}: file not found")
    policy = parse_policy(pp.read_text(encoding="utf-8-sig")) if pp.is_file() else Policy()
    planned_file = root / FILES["planned"]
    planned = load_planned(planned_file) if planned_file.is_file() else DEFAULT_PLANNED
    return Dataset(encounters, cm_names, replace(policy), planned)
