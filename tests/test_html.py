import re
from datetime import date

import pytest
from helpers import Builder, policy

from readmit_lab.html_report import to_html
from readmit_lab.quality import RULES


@pytest.fixture(scope="module")
def html():
    b = Builder()
    for i in range(30):
        b.add(f"H{i}", dx="I50.9", fac="Alder <b>&Co", age=60 + i)
        if i % 5 == 0:
            b.add(f"H{i}", dx="I50.9", fac="Alder <b>&Co", day=9, los=2, disp="expired")
    for i in range(5):
        b.add(f"T{i}", dx="I21.09", fac="Tiny")
    b.add("Z", dx="", fac="Alder <b>&Co")
    return to_html(b.run(policy(min_cell=11), as_of=date(2027, 6, 30)))


def test_document_shell(html):
    assert html.startswith("<!doctype html>")
    assert '<html lang="en">' in html and "<title>Readmissions: " in html
    assert 'name="viewport"' in html


def test_self_contained_no_external_references(html):
    assert not re.search(r"<script[^>]+src=", html)
    assert "<link" not in html and "@import" not in html
    assert not re.search(r"""(src|href)\s*=\s*["']https?:""", html)
    assert "url(http" not in html
    urls = set(re.findall(r"https?://[^\s\"'<>)]+", html))
    assert urls <= {"http://www.w3.org/2000/svg"}


def test_text_is_escaped(html):
    assert "Alder &lt;b&gt;&amp;Co" in html
    assert "<b>&Co" not in html


@pytest.mark.parametrize("section", ["overview", "facilities", "flags", "model"])
def test_sections_and_nav(html, section):
    assert f'<section id="{section}"' in html
    assert f'href="#{section}"' in html


def test_forest_plot_and_suppression(html):
    assert "<svg" in html and "Observed over expected" in html
    assert "suppressed (n&lt;11)" in html


def test_flag_table_lists_each_flag_and_filter(html):
    assert "RL004-001" in html and 'data-k="RL004"' in html
    for rule in RULES:
        assert rule in html


def test_filters_wired(html):
    assert "wire('#gfilter'" in html and "wire('#rfilter'" in html


def test_dark_mode_and_theme_toggle(html):
    assert "prefers-color-scheme:dark" in html and 'id="theme"' in html


def test_glass_look(html):
    assert "backdrop-filter:blur" in html


def test_synthetic_notice_in_page(html):
    assert "Synthetic data only" in html and "not a CMS-compliant" in html


def test_model_table_has_odds_ratios(html):
    assert "age_per_10y_from_65" in html and "Odds ratios" in html


def test_accessibility_basics(html):
    assert "<th>" not in html and "<th " not in html.replace('<th scope="col"', "")
    assert 'role="img" aria-label=' in html
    assert '<div class="scroll"><svg class="chart"' in html
    assert "above expected, " in html  # the legend names the shape marks, not only colours


def test_html_is_deterministic():
    b = Builder()
    b.add("P1")
    an = b.run()
    assert to_html(an) == to_html(an)
