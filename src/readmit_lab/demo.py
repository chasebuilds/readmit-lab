"""Seeded synthetic encounter generator. Nothing here is, or is derived from, real patients."""

from __future__ import annotations

import csv
import io
import math
import random
from datetime import date, timedelta
from pathlib import Path

from readmit_lab.model import DEFAULT_COHORTS, DEFAULT_PLANNED

SEED = 20261130
N_PATIENTS = 2600
START = date(2025, 1, 1)
LAST_FIRST_ADMIT = date(2026, 9, 30)
LAST_DISCHARGE = date(2026, 11, 15)
CM_NAMES = ("cm_cancer", "cm_ckd", "cm_copd", "cm_dementia", "cm_diabetes", "cm_hf", "cm_htn")

# name, relative patient volume, log-odds shift, extra weight on cohorts. All fictional.
FACILITIES = (
    ("Alder Valley Regional", 30, 0.00, {}),
    ("Birchwood General", 24, 0.55, {}),
    ("Cedar Point Medical", 18, -0.30, {}),
    ("Dunmore Community", 14, 0.00, {}),
    ("Eastgate Heart Institute", 10, 0.00, {"AMI": 3.0, "CABG": 5.0, "HF": 1.5}),
    ("Fernhill Memorial", 4, 0.20, {}),
    ("Granite Ridge Clinic", 1.4, 0.00, {}),
)

COHORT_WEIGHT = {"AMI": 7, "HF": 14, "PNEUMONIA": 13, "COPD": 10, "CABG": 3, "THA_TKA": 6,
                 "OTHER": 47}
COHORT_CODES = {
    "AMI": ("I21.09", "I21.4", "I21.3", "I22.0"),
    "HF": ("I50.9", "I50.22", "I50.23", "I11.0"),
    "PNEUMONIA": ("J18.9", "J15.9", "J13", "J18.1"),
    "COPD": ("J44.1", "J44.0", "J44.9"),
    "CABG": ("I25.10", "I25.110"),
    "THA_TKA": ("M17.11", "M16.11", "M17.12"),
    "OTHER": ("N39.0", "A41.9", "I63.9", "K35.80", "K92.2", "E11.65", "J20.9", "R07.9",
              "N17.9", "K57.32", "G40.909", "L03.115"),
}
COHORT_EFFECT = {"AMI": 0.15, "HF": 0.6, "PNEUMONIA": 0.35, "COPD": 0.5, "CABG": -0.3,
                 "THA_TKA": -0.9, "OTHER": 0.0}
COHORT_AGE = {"AMI": 70, "HF": 76, "PNEUMONIA": 74, "COPD": 71, "CABG": 68, "THA_TKA": 67,
              "OTHER": 58}
PLANNED_CODES = ("Z51.11", "Z51.0", "Z48.812", "Z47.1")
CM_EFFECT = {"cm_cancer": 0.4, "cm_ckd": 0.5, "cm_copd": 0.35, "cm_dementia": 0.3,
             "cm_diabetes": 0.3, "cm_hf": 0.45, "cm_htn": 0.0}
CM_BASE = {"cm_cancer": 0.08, "cm_ckd": 0.12, "cm_copd": 0.14, "cm_dementia": 0.06,
           "cm_diabetes": 0.25, "cm_hf": 0.12, "cm_htn": 0.45}
DISPOSITIONS = (("home", 55), ("home_health", 15), ("snf", 14), ("rehab", 4), ("hospice", 2),
                ("ltch", 1), ("transfer_out", 4), ("ama", 2), ("expired", 3))
PAYERS = (("medicare", 62), ("medicaid", 14), ("commercial", 20), ("self_pay", 4))
COLUMNS = ("patient_id", "encounter_id", "admit_date", "discharge_date", "facility",
           "discharge_disposition", "principal_dx", "age", "sex", "payer") + CM_NAMES

POLICY_TOML = f"""org_name = "Synthetic Health Network (fictional)"
as_of = 2026-11-30             # future-date check (RL006) uses this; omit to use today

[index]
window_days = 30               # readmission window after the index discharge date
transfer_gap_days = 0          # chain a transfer_out stay to a stay admitted this many days later
min_age = 18                   # a real HRRP-style cohort would use 65
max_age = 120                  # RL005 above this
exclude_dispositions = ["expired", "ama", "transfer_out"]

[model]
ridge = 1.0                    # L2 penalty on every coefficient except the intercept
min_n = 50                     # fewer index stays than this: pooled-rate model only

[reporting]
min_cell = 11                  # suppress any facility row with fewer index stays (0 = never)
ci_level = 0.95
shrinkage = 5                  # pseudo-count for the ERR-style ratio: (O + k) / (E + k)

[cohorts]
# Illustrative ICD-10 prefix lists, modeled on HRRP condition groups. Not the CMS specs.
{chr(10).join(f"{name} = [{', '.join(chr(34) + p + chr(34) for p in prefixes)}]"
              for name, prefixes in DEFAULT_COHORTS.items())}
"""


def _logit_p(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z))


def _patient(rng: random.Random) -> dict:
    fac_weights = [f[1] for f in FACILITIES]
    home = rng.choices(range(len(FACILITIES)), fac_weights)[0]
    weights = dict(COHORT_WEIGHT)
    for k, v in FACILITIES[home][3].items():
        weights[k] *= v
    cohort = rng.choices(list(weights), list(weights.values()))[0]
    age = int(min(99, max(18, rng.gauss(COHORT_AGE[cohort], 11))))
    cm = {c for c, base in CM_BASE.items() if rng.random() < min(0.9, base * (0.4 + age / 60))}
    return {"id": "", "home": home, "cohort": cohort, "age": age,
            "sex": "M" if rng.random() < 0.48 else "F",
            "payer": rng.choices([p for p, _ in PAYERS], [w for _, w in PAYERS])[0], "cm": cm}


def _readmit_prob(p: dict, fac: int, cohort: str) -> float:
    z = (-2.35 + 0.025 * (p["age"] - 65) + (0.25 if p["sex"] == "M" else 0.0)
         + sum(CM_EFFECT[c] for c in p["cm"]) + COHORT_EFFECT[cohort] + FACILITIES[fac][2])
    return _logit_p(z)


def _row(p: dict, fac: int, admit: date, los: int, code: str, disp: str) -> dict:
    return {"patient_id": p["id"], "facility": FACILITIES[fac][0], "admit": admit,
            "discharge": admit + timedelta(days=los), "dx": code, "disp": disp, "p": p}


def _stay(rng: random.Random, p: dict, fac: int, admit: date, cohort: str,
          code: str | None = None) -> list[dict]:
    code = code or rng.choice(COHORT_CODES[cohort])
    los = 1 + min(25, int(rng.expovariate(1 / 4.0)))
    if cohort == "THA_TKA":
        los = rng.randint(2, 4)
    disp = rng.choices([d for d, _ in DISPOSITIONS], [w for _, w in DISPOSITIONS])[0]
    first = _row(p, fac, admit, los, code, disp)
    if disp == "transfer_out" and rng.random() < 0.8:  # a chained same-day transfer
        other = rng.choice([i for i in range(len(FACILITIES)) if i != fac])
        disp2 = rng.choices([d for d, _ in DISPOSITIONS if d != "transfer_out"],
                            [w for d, w in DISPOSITIONS if d != "transfer_out"])[0]
        second = _row(p, other, first["discharge"], 1 + min(20, int(rng.expovariate(1 / 4.0))),
                      code if rng.random() < 0.7 else rng.choice(COHORT_CODES[cohort]), disp2)
        return [first, second]
    return [first]


def _patient_rows(rng: random.Random, p: dict) -> list[dict]:
    rows: list[dict] = []
    span = (LAST_FIRST_ADMIT - START).days
    admit = START + timedelta(days=rng.randint(0, span))
    fac, cohort = p["home"], p["cohort"]
    for _ in range(4):
        stay = _stay(rng, p, fac, admit, cohort)
        rows += stay
        last = stay[-1]
        fac = [f[0] for f in FACILITIES].index(last["facility"])
        if last["disp"] in ("expired", "transfer_out"):
            break
        if rng.random() < 0.05:  # a planned stay (chemo, aftercare) in the window
            gap = rng.randint(3, 20)
            planned = _row(p, fac, last["discharge"] + timedelta(days=gap), rng.randint(1, 2),
                           rng.choice(PLANNED_CODES), "home")
            rows.append(planned)
        if rng.random() < _readmit_prob(p, fac, cohort):
            gap = rng.randint(1, 30)
            if rng.random() > 0.7:
                fac = rng.choice([i for i in range(len(FACILITIES)) if i != fac])
            if rng.random() > 0.55:
                cohort = rng.choices(list(COHORT_WEIGHT), list(COHORT_WEIGHT.values()))[0]
            admit = last["discharge"] + timedelta(days=gap)
        elif rng.random() < 0.10:  # a later, unrelated stay outside the window
            admit = last["discharge"] + timedelta(days=rng.randint(35, 120))
            cohort = rng.choices(list(COHORT_WEIGHT), list(COHORT_WEIGHT.values()))[0]
        else:
            break
    return rows


def _inject(rng: random.Random, rows: list[dict]) -> list[dict]:
    """Add a known number of data-quality defects so the RL flags have something to find."""
    pool = list(range(len(rows)))
    rng.shuffle(pool)

    def take(n: int) -> list[int]:
        return [pool.pop() for _ in range(n)]

    for i in take(6):  # RL001
        r = rows[i]
        r["admit"], r["discharge"] = r["discharge"] + timedelta(days=1), r["admit"]
    for i in take(8):  # RL004
        rows[i]["dx"] = ""
    for i, bad in zip(take(5), ("ZZZ", "12345", "I2", "I21.0912345", "U07.1"), strict=True):
        rows[i]["dx"] = bad  # RL007
    for i, bad in zip(take(5), ("150", "-3", "", "unknown", "141"), strict=True):
        rows[i]["age_raw"] = bad  # RL005
    for i in take(3):  # RL006
        rows[i]["admit"] = date(2027, 1, 5)
        rows[i]["discharge"] = date(2027, 1, 9)
    for i, bad in zip(take(4), ("", "unknown", "", "discharged"), strict=True):
        rows[i]["disp_raw"] = bad  # RL008 (blank twice, unrecognized twice)
    for i, bad in zip(take(3), ("", "11/03/2026", "2026-13-40"), strict=True):
        rows[i]["discharge_raw"] = bad  # RL009
    extra: list[dict] = []
    for i in take(5):  # RL002: a second stay starting inside the first
        r = rows[i]
        if (r["discharge"] - r["admit"]).days >= 2:
            extra.append({**r, "admit": r["admit"] + timedelta(days=1),
                          "discharge": r["discharge"] + timedelta(days=2), "disp": "home",
                          "new_id": True})
    for i in take(4):  # RL003: same encounter id twice
        extra.append({**rows[i], "dup_of": i})
    by_pat: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        by_pat.setdefault(r["patient_id"], []).append(i)
    multi = [ix for ix in by_pat.values() if len(ix) > 1]
    for ix in rng.sample(multi, 3):  # RL010
        r = rows[ix[-1]]
        r["sex_raw"] = "F" if r["p"]["sex"] == "M" else "M"
    return rows + extra


def generate(seed: int = SEED) -> list[dict[str, str]]:
    """Return encounter rows (CSV-ready dicts) for the synthetic Example network."""
    rng = random.Random(seed)
    rows: list[dict] = []
    for n in range(1, N_PATIENTS + 1):
        p = _patient(rng)
        p["id"] = f"P{n:05d}"
        rows += _patient_rows(rng, p)
    rows = [r for r in rows if r["discharge"] <= LAST_DISCHARGE]  # still-admitted: not exported
    rows.sort(key=lambda r: (r["admit"], r["patient_id"], r["discharge"]))
    for i, r in enumerate(rows, start=1):
        r["eid"] = f"E{i:06d}"
    rows = _inject(rng, rows)
    next_id = len(rows) + 1000
    out: list[dict[str, str]] = []
    for r in rows:
        p = r["p"]
        eid = r["eid"]
        if "new_id" in r:
            next_id += 1
            eid = f"E{next_id:06d}"
        discharge = r.get("discharge_raw", r["discharge"].isoformat())
        rec = {
            "patient_id": r["patient_id"], "encounter_id": eid,
            "admit_date": r["admit"].isoformat(), "discharge_date": discharge,
            "facility": r["facility"], "discharge_disposition": r.get("disp_raw", r["disp"]),
            "principal_dx": r["dx"], "age": r.get("age_raw", str(p["age"])),
            "sex": r.get("sex_raw", p["sex"]), "payer": p["payer"],
        }
        rec.update({c: "1" if c in p["cm"] else "0" for c in CM_NAMES})
        out.append(rec)
    out.sort(key=lambda d: (d["encounter_id"], d["admit_date"]))
    return out


def encounters_csv(rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def planned_csv() -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(("prefix", "description"))
    w.writerows(DEFAULT_PLANNED)
    return buf.getvalue()


def write_demo(out_dir: str | Path, seed: int = SEED) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "encounters.csv": encounters_csv(generate(seed)),
        "planned_exclusions.csv": planned_csv(),
        "policy.toml": POLICY_TOML,
    }
    paths = []
    for name, text in files.items():
        p = out / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths
