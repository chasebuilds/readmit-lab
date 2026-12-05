"""Command line: readmit-lab report | flags | index | hrrp | demo."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from readmit_lab import __version__
from readmit_lab.analysis import Analysis, analyze
from readmit_lab.demo import SEED, write_demo
from readmit_lab.hrrp import load_hrrp, summarize, summary_text, to_hrrp_layout
from readmit_lab.html_report import to_html
from readmit_lab.loader import InputError, load_dataset, parse_date_strict
from readmit_lab.quality import RULES
from readmit_lab.reports import (
    flag_dict,
    flags_csv,
    flags_text,
    index_csv,
    metrics_csv,
    to_json,
    to_text,
)


def _write(text: str, out: str | None) -> None:
    if out:
        Path(out).write_bytes(text.encode("utf-8"))
    else:
        sys.stdout.write(text)


def _analysis(args: argparse.Namespace) -> Analysis:
    ds = load_dataset(args.data_dir, args.policy)
    as_of = parse_date_strict(args.as_of, "--as-of") if args.as_of else None
    return analyze(ds, as_of or ds.policy.as_of or date.today())


def cmd_report(args: argparse.Namespace) -> int:
    an = _analysis(args)
    fmt = args.format
    text = {
        "json": lambda: to_json(an),
        "csv": lambda: metrics_csv(an),
        "html": lambda: to_html(an),
        "text": lambda: to_text(an, args.limit or None),
    }[fmt]()
    _write(text, args.out)
    return 0


def cmd_flags(args: argparse.Namespace) -> int:
    an = _analysis(args)
    flags = [f for f in an.flags if not args.rule or f.rule == args.rule.upper()]
    if args.format == "csv":
        text = flags_csv(flags)
    elif args.format == "json":
        text = json.dumps([flag_dict(f) for f in flags], indent=2) + "\n"
    else:
        text = flags_text(flags)
    _write(text, args.out)
    return 0


def cmd_index(args: argparse.Namespace) -> int:
    _write(index_csv(_analysis(args)), args.out)
    return 0


def cmd_hrrp(args: argparse.Namespace) -> int:
    rows = load_hrrp(args.file)
    if args.format == "json":
        _write(json.dumps(summarize(rows), indent=2) + "\n", args.out)
    else:
        _write(summary_text(rows), args.out)
    return 0


def write_outputs(data_dir: Path, out_dir: Path) -> list[Path]:
    """Analyze data_dir and write every report format into out_dir."""
    ds = load_dataset(data_dir)
    an = analyze(ds, ds.policy.as_of or date.today())
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "report.txt": to_text(an),
        "report.json": to_json(an),
        "facility_metrics.csv": metrics_csv(an),
        "flags.csv": flags_csv(an.flags),
        "index_admissions.csv": index_csv(an),
        "hrrp_layout_sample.csv": to_hrrp_layout(an),
        "report.html": to_html(an),
    }
    paths = []
    for name, text in files.items():
        p = out_dir / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths


def cmd_demo(args: argparse.Namespace) -> int:
    out = Path(args.out_dir)
    if out.exists() and any(out.iterdir()) and not args.force:
        print(f"error: {out.name} is not empty (use --force to overwrite)", file=sys.stderr)
        return 2
    inputs = write_demo(out, args.seed)
    outputs = write_outputs(out, out / "out")
    print(f"Wrote {len(inputs)} input files and {len(outputs)} reports of synthetic data "
          f"(no real patients). Try: readmit-lab report {args.out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="readmit-lab",
        description="30-day readmission analysis on synthetic encounter data: index stays, "
                    "risk-adjusted observed/expected, data-quality flags.",
    )
    p.add_argument("--version", action="version", version=f"readmit-lab {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def data_args(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("data_dir", help="folder with encounters.csv (policy.toml and "
                        "planned_exclusions.csv optional)")
        sp.add_argument("--policy", help="policy TOML (default: DATA_DIR/policy.toml)")
        sp.add_argument("--as-of", help="as-of date YYYY-MM-DD for the future-date check "
                        "(default: policy as_of, else today)")
        sp.add_argument("-o", "--out", help="write to this file instead of stdout")

    r = sub.add_parser("report", help="facility and condition results plus flags")
    data_args(r)
    r.add_argument("--format", choices=("text", "json", "csv", "html"), default="text")
    r.add_argument("--limit", type=int, default=12,
                   help="text format: list at most N flags (default 12, 0 = all)")
    r.set_defaults(func=cmd_report)

    f = sub.add_parser("flags", help="data-quality flags only")
    data_args(f)
    f.add_argument("--format", choices=("text", "csv", "json"), default="text")
    f.add_argument("--rule", help=f"only this rule ({', '.join(RULES)})")
    f.set_defaults(func=cmd_flags)

    i = sub.add_parser("index", help="one CSV row per index stay with its readmission, if any")
    data_args(i)
    i.set_defaults(func=cmd_index)

    h = sub.add_parser("hrrp", help="summarize a CMS HRRP facility-level CSV you downloaded")
    h.add_argument("file")
    h.add_argument("--format", choices=("text", "json"), default="text")
    h.add_argument("-o", "--out")
    h.set_defaults(func=cmd_hrrp)

    d = sub.add_parser("demo", help="write the synthetic dataset and every report")
    d.add_argument("out_dir")
    d.add_argument("--seed", type=int, default=SEED)
    d.add_argument("--force", action="store_true", help="write into a non-empty folder")
    d.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
