"""End-to-end CLI runs against a demo folder written to tmp_path."""

import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from readmit_lab import __version__
from readmit_lab.cli import build_parser, main

ROOT = Path(__file__).resolve().parents[1]
SRC = str(ROOT / "src")


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("cli") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


def test_demo_writes_inputs_and_outputs(demo_dir):
    for name in ("encounters.csv", "planned_exclusions.csv", "policy.toml"):
        assert (demo_dir / name).is_file()
    for name in ("report.txt", "report.json", "facility_metrics.csv", "flags.csv",
                 "index_admissions.csv", "hrrp_layout_sample.csv", "report.html"):
        assert (demo_dir / "out" / name).is_file()


def test_demo_message(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "d")]) == 0
    out = capsys.readouterr().out
    assert "3 input files and 7 reports" in out and "no real patients" in out


def test_demo_refuses_non_empty_dir(demo_dir, capsys):
    assert main(["demo", str(demo_dir)]) == 2
    assert "not empty" in capsys.readouterr().err


def test_demo_force(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    assert main(["demo", str(tmp_path), "--force"]) == 0
    assert (tmp_path / "encounters.csv").exists()


def test_demo_seed_changes_data(tmp_path):
    main(["demo", str(tmp_path / "a")])
    main(["demo", str(tmp_path / "b"), "--seed", "1"])
    assert (tmp_path / "a" / "encounters.csv").read_bytes() != (
        tmp_path / "b" / "encounters.csv").read_bytes()


def test_report_text_stdout(demo_dir, capsys):
    assert main(["report", str(demo_dir)]) == 0
    assert capsys.readouterr().out.startswith("readmit-lab report: Synthetic Health Network")


@pytest.mark.parametrize("fmt", ["text", "json", "csv", "html"])
def test_report_formats_to_file(demo_dir, tmp_path, fmt):
    out = tmp_path / f"r.{fmt}"
    assert main(["report", str(demo_dir), "--format", fmt, "-o", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    if fmt == "json":
        assert json.loads(text)["org"] == "Synthetic Health Network (fictional)"
    elif fmt == "csv":
        assert text.startswith("facility,group,suppressed")
    elif fmt == "html":
        assert text.startswith("<!doctype html>")
    else:
        assert "All-cause, by facility" in text


def test_report_output_matches_committed_text(demo_dir, tmp_path):
    out = tmp_path / "r.txt"
    main(["report", str(demo_dir), "-o", str(out)])
    assert out.read_bytes() == (demo_dir / "out" / "report.txt").read_bytes()


def test_report_limit(demo_dir, capsys):
    main(["report", str(demo_dir), "--limit", "3"])
    assert "... 43 more" in capsys.readouterr().out


def test_report_limit_zero_lists_everything(demo_dir, capsys):
    main(["report", str(demo_dir), "--limit", "0"])
    out = capsys.readouterr().out
    assert "more (use" not in out and "\nFlags\n" in out


def test_flags_text_csv_json(demo_dir, capsys):
    main(["flags", str(demo_dir)])
    assert capsys.readouterr().out.count("\n") == 46
    main(["flags", str(demo_dir), "--format", "csv"])
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 46 and rows[0]["rule"] == "RL001"
    main(["flags", str(demo_dir), "--format", "json"])
    assert len(json.loads(capsys.readouterr().out)) == 46


@pytest.mark.parametrize("rule,n", [("RL001", 6), ("rl004", 8), ("RL010", 3)])
def test_flags_rule_filter(demo_dir, capsys, rule, n):
    main(["flags", str(demo_dir), "--rule", rule])
    out = capsys.readouterr().out
    assert out.count("\n") == n and rule.upper() in out


def test_flags_unknown_rule_is_empty(demo_dir, capsys):
    main(["flags", str(demo_dir), "--rule", "RL999"])
    assert capsys.readouterr().out == "No flags.\n"


def test_index_command(demo_dir, capsys):
    assert main(["index", str(demo_dir)]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 3418 and sum(r["readmitted"] == "1" for r in rows) == 644


def test_hrrp_command(demo_dir, capsys, tmp_path):
    f = demo_dir / "out" / "hrrp_layout_sample.csv"
    assert main(["hrrp", str(f)]) == 0
    out = capsys.readouterr().out
    assert "42 rows, 7 facilities" in out and "READM-30-HF-HRRP" in out
    assert main(["hrrp", str(f), "--format", "json"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 6
    o = tmp_path / "s.txt"
    main(["hrrp", str(f), "-o", str(o)])
    assert o.read_text(encoding="utf-8").startswith("HRRP file")


def test_hrrp_bad_file(tmp_path, capsys):
    assert main(["hrrp", str(tmp_path / "missing.csv")]) == 2
    assert "not found" in capsys.readouterr().err


def test_as_of_override_changes_future_date_flags(demo_dir, capsys):
    main(["flags", str(demo_dir), "--as-of", "2026-01-01", "--rule", "RL006"])
    assert capsys.readouterr().out.count("\n") > 1000


def test_bad_as_of(demo_dir, capsys):
    assert main(["report", str(demo_dir), "--as-of", "soon"]) == 2
    assert "--as-of" in capsys.readouterr().err


def test_policy_override(demo_dir, tmp_path, capsys):
    pol = tmp_path / "p.toml"
    pol.write_text("[reporting]\nmin_cell = 0\n", encoding="utf-8")
    main(["report", str(demo_dir), "--policy", str(pol), "--format", "json"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["policy"]["min_cell"] == 0
    assert not any(r["suppressed"] for r in doc["facilities"])


def test_missing_folder_exit_code(tmp_path, capsys):
    assert main(["report", str(tmp_path / "nope")]) == 2
    assert "not a folder" in capsys.readouterr().err


def test_bad_input_message_names_file_and_line(tmp_path, capsys):
    (tmp_path / "encounters.csv").write_text(
        "patient_id,encounter_id,admit_date,discharge_date,facility,discharge_disposition,"
        "principal_dx,age,sex,payer\n,E1,2026-01-01,2026-01-02,A,home,I50.9,70,M,x\n",
        encoding="utf-8")
    assert main(["report", str(tmp_path)]) == 2
    assert "encounters.csv line 2: blank patient_id" in capsys.readouterr().err


def test_bad_policy_message(tmp_path, capsys):
    main(["demo", str(tmp_path / "d")])
    (tmp_path / "d" / "policy.toml").write_text("oops = 1\n", encoding="utf-8")
    assert main(["report", str(tmp_path / "d")]) == 2
    assert "policy.toml: unknown key 'oops'" in capsys.readouterr().err


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"readmit-lab {__version__}"


def test_requires_a_command():
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


@pytest.mark.parametrize("cmd", ["report", "flags", "index", "hrrp", "demo"])
def test_every_command_has_help(cmd, capsys):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args([cmd, "--help"])
    assert exc.value.code == 0
    assert "usage: readmit-lab" in capsys.readouterr().out


def test_python_dash_m_runs(demo_dir):
    env = {**os.environ, "PYTHONPATH": SRC, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-m", "readmit_lab", "flags", str(demo_dir), "--rule",
                        "RL003"], capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 0 and r.stdout.count("RL003-") == 4


def test_python_dash_m_error_exit_code(tmp_path):
    env = {**os.environ, "PYTHONPATH": SRC}
    r = subprocess.run([sys.executable, "-m", "readmit_lab", "report", str(tmp_path)],
                       capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 2 and "encounters.csv" in r.stderr
