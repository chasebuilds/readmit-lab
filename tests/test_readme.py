"""README claims are backed by real output: hand-worked numbers, sample block, links."""

import re
from datetime import date
from pathlib import Path

import pytest
from helpers import Builder, policy, stay_by

from readmit_lab.analysis import ALL, analyze
from readmit_lab.cli import build_parser
from readmit_lab.loader import load_dataset
from readmit_lab.model import DEFAULT_COHORTS
from readmit_lab.quality import RULES
from readmit_lab.reports import to_text
from readmit_lab.stats import wilson

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")

ALLOWED_URLS: set[str] = set()
ALLOWED_PREFIXES = ("https://github.com/chasebuilds/", "https://img.shields.io/",
                    "https://chasebuilds.github.io/")


@pytest.fixture(scope="module")
def demo():
    ds = load_dataset(ROOT / "examples" / "demo")
    return ds, analyze(ds, ds.policy.as_of)


def row(an, fac, group=ALL):
    [r] = [r for r in an.rows if r.facility == fac and r.group == group]
    return r


def test_first_line():
    assert README.splitlines()[0] == "# readmit-lab"


@pytest.mark.parametrize("heading", [
    "## Quickstart", "## Input schema", "## Policy file", "## How stays and readmissions are built",
    "## Flags", "## Risk adjustment and metrics", "## Hand-worked examples", "## Sample output",
    "## CMS HRRP file loader", "## Development", "## Honest limits", "## License"])
def test_sections_present(heading):
    assert f"\n{heading}\n" in README


def test_hand_check_birchwood_all_cause(demo):
    _ds, an = demo
    r = row(an, "Birchwood General")
    assert (r.n_index, r.observed) == (764, 178)
    assert round(100 * r.rate, 1) == 23.3
    assert (round(100 * r.rate_lo, 1), round(100 * r.rate_hi, 1)) == (20.4, 26.4)
    assert round(r.expected, 2) == 137.07
    assert round(r.oe, 2) == 1.30
    assert (round(r.oe_lo, 2), round(r.oe_hi, 2)) == (1.14, 1.47)
    assert r.signal == "above expected"
    assert round(r.err, 2) == 1.29 == round((178 + 5) / (137.07 + 5), 2)
    assert round(r.excess, 2) == 40.93
    lo, hi = wilson(178, 764)
    assert round(764 * lo / r.expected, 2) == 1.14 and round(764 * hi / r.expected, 2) == 1.47
    assert round(100 * r.adjusted_rate, 1) == 24.5
    assert an.totals["readmissions"] == 644 and an.totals["index_stays"] == 3418
    assert round(100 * 644 / 3418, 1) == 18.8
    for s in ("764 index stays, 178 readmitted", "**23.3%**", "**20.4% to 26.4%**", "137.07",
              "**1.30**", "**1.30 (1.14-1.47)**", "**1.29**", "**40.93**", "**24.5%**",
              "644 / 3,418", "`above expected`"):
        assert s in README, s


def test_hand_check_suppression_example(demo):
    _ds, an = demo
    r = row(an, "Fernhill Memorial", "AMI")
    assert r.suppressed and r.n_index is None
    assert "Fernhill Memorial has fewer than 11 index AMI stays" in README


def test_hand_check_thirty_day_boundary():
    b = Builder()
    first = b.add("P1", admit=date(2026, 2, 26), discharge=date(2026, 3, 1))
    b.add("P1", admit=date(2026, 3, 31), discharge=date(2026, 4, 3))
    second = b.add("P2", admit=date(2026, 2, 26), discharge=date(2026, 3, 1))
    b.add("P2", admit=date(2026, 4, 1), discharge=date(2026, 4, 3))
    an = b.run()
    assert stay_by(an, first.encounter_id).days == 30
    assert stay_by(an, second.encounter_id).readmit is None
    for s in ("2026-03-01", "2026-03-31", "(30 days)", "2026-04-01", "day 31"):
        assert s in README


def test_hand_check_transfer_chain():
    b = Builder()
    b.add("P1", fac="A", admit=date(2026, 4, 28), discharge=date(2026, 5, 3), disp="transfer_out")
    b.add("P1", fac="B", admit=date(2026, 5, 3), discharge=date(2026, 5, 8), disp="home")
    an = b.run()
    [s] = an.stays
    assert (s.discharge, s.facility, len(s.encounter_ids)) == (date(2026, 5, 8), "B", 2)
    assert "2026-05-03" in README and "2026-05-08" in README


def test_sample_output_matches_real_report(demo):
    _ds, an = demo
    m = re.search(r"<!-- sample-start -->\n```text\n(.*?)```\n<!-- sample-end -->", README, re.S)
    assert m, "sample block missing"
    assert to_text(an).startswith(m.group(1))


def test_policy_block_matches_demo_policy():
    text = (ROOT / "examples" / "demo" / "policy.toml").read_text(encoding="utf-8")
    block = re.search(r"## Policy file\n\n```toml\n(.*?)```", README, re.S).group(1)
    assert block == text


def test_cohort_lists_in_readme_match_defaults():
    for name, prefixes in DEFAULT_COHORTS.items():
        line = f"{name} = [" + ", ".join(f'"{p}"' for p in prefixes) + "]"
        assert line in README


def test_flag_table_lists_every_rule_with_the_right_severity():
    for rule, (title, sev) in RULES.items():
        m = re.search(rf"\| {rule} \| (.*?) \| (error|warning) \|", README)
        assert m, rule
        assert m.group(2) == sev
        assert title


def test_urls_are_allowlisted():
    urls = re.findall(r"https?://[^\s)\]>\"'`]+", README)
    assert urls
    for url in urls:
        assert url in ALLOWED_URLS or url.startswith(ALLOWED_PREFIXES), url


def test_quickstart_commands_exist():
    parser = build_parser()
    cmds = set(parser._subparsers._group_actions[0].choices)
    used = set(re.findall(r"^readmit-lab (\w+)", README, re.M))
    assert used and used <= cmds


def test_honest_limits_content():
    limits = " ".join(README.split("## Honest limits")[1].split("## License")[0].lower().split())
    for phrase in ("synthetic data only", "not cms", "illustrative", "not clinically validated",
                   "complementary suppression", "not affiliated", "not medical, legal or "
                   "compliance advice", "modeled on hrrp"):
        assert phrase in limits, phrase


def test_wording_never_claims_compliance_or_validity():
    lower = README.lower()
    for bad in ("cms-compliant", "cms compliant"):
        for m in re.finditer(bad, lower):
            window = lower[max(0, m.start() - 40):m.end()]
            assert "not" in window or "nothing" in window, window
    for m in re.finditer("clinically validated", lower):
        assert "not" in lower[max(0, m.start() - 50):m.start()], lower[m.start() - 40:m.end()]


def test_no_personal_context_in_readme():
    lower = README.lower()
    for word in ("hometown", "my school", "university", "college", "my family", "athlet",
                 "varsity"):
        assert word not in lower


def test_relative_links_resolve():
    for target in re.findall(r"\]\(([^)#:]+)\)", README):
        assert (ROOT / target).exists(), target


def test_modeled_on_wording():
    assert "modeled on" in README.lower()
    assert "Not the CMS specs" in README or "not the official CMS specifications" in README


def test_readme_defaults_match_policy_defaults():
    p = policy()
    assert p.min_cell == 0  # the test policy turns suppression off; the real default is 11
    from readmit_lab.model import Policy

    d = Policy()
    assert (d.window_days, d.min_cell, d.ci_level, d.min_age) == (30, 11, 0.95, 18)
    assert "min_cell = 11" in README
