import math
from datetime import date

import pytest
from helpers import Builder, policy

from readmit_lab.analysis import ALL, analyze
from readmit_lab.stats import wilson

BIG = 10_000  # min_model_n so large that every model is the pooled-rate fallback


def facility(b, name, n, readmitted, *, age=70, start=0):
    """n index stays at `name`; the first `readmitted` of them are followed by an expired stay
    (a readmission that is not itself an index stay)."""
    for i in range(n):
        pid = f"{name}-{start + i}"
        b.add(pid, fac=name, age=age, day=0, los=3)
        if i < readmitted:
            b.add(pid, fac=name, age=age, day=10, los=2, disp="expired")


def row(an, fac, group=ALL):
    [r] = [r for r in an.rows if r.facility == fac and r.group == group]
    return r


def two_facilities(**kw):
    b = Builder()
    facility(b, "A", 20, 4)
    facility(b, "B", 20, 6)
    return b.run(policy(min_model_n=BIG, **kw))


def test_hand_worked_pooled_model():
    an = two_facilities()
    p = (10 + 0.5) / (40 + 1)                    # pooled, smoothed readmission rate
    a = row(an, "A")
    assert (a.n_index, a.observed) == (20, 4)
    assert a.expected == pytest.approx(20 * p)
    assert a.oe == pytest.approx(4 / (20 * p))
    assert a.rate == pytest.approx(0.2)
    assert a.expected_rate == pytest.approx(p)
    assert a.excess == pytest.approx(4 - 20 * p)


def test_wilson_interval_and_oe_interval():
    a = row(two_facilities(), "A")
    lo, hi = wilson(4, 20, 0.95)
    assert (a.rate_lo, a.rate_hi) == pytest.approx((lo, hi))
    assert a.oe_lo == pytest.approx(20 * lo / a.expected)
    assert a.oe_hi == pytest.approx(20 * hi / a.expected)
    assert a.oe_lo < a.oe < a.oe_hi


def test_ci_level_widens_the_interval():
    narrow = row(two_facilities(ci_level=0.8), "A")
    wide = row(two_facilities(ci_level=0.99), "A")
    assert wide.rate_hi - wide.rate_lo > narrow.rate_hi - narrow.rate_lo


def test_err_style_shrinks_toward_one():
    an = two_facilities(shrinkage=5.0)
    a = row(an, "A")
    assert a.err == pytest.approx((4 + 5) / (a.expected + 5))
    assert abs(a.err - 1) < abs(a.oe - 1)


def test_zero_shrinkage_equals_oe():
    a = row(two_facilities(shrinkage=0.0), "A")
    assert a.err == pytest.approx(a.oe)


def test_adjusted_rate_is_oe_times_overall_rate():
    an = two_facilities()
    assert row(an, "A").adjusted_rate == pytest.approx(row(an, "A").oe * 10 / 40)


def test_observed_and_expected_sum_to_totals():
    an = two_facilities()
    rows = [r for r in an.rows if r.group == ALL]
    assert sum(r.observed for r in rows) == an.totals["readmissions"] == 10
    assert sum(r.expected for r in rows) == pytest.approx(10.5 / 41 * 40)


def test_signals_above_and_below():
    b = Builder()
    facility(b, "Low", 100, 5)
    facility(b, "High", 100, 40)
    an = b.run(policy(min_model_n=BIG))
    assert row(an, "Low").signal == "below expected"
    assert row(an, "High").signal == "above expected"


def test_signal_no_clear_difference():
    assert row(two_facilities(), "A").signal == "no clear difference"
    assert row(two_facilities(), "B").signal == "no clear difference"


# suppression --------------------------------------------------------------------------------

@pytest.mark.parametrize("n,suppressed", [(1, True), (10, True), (11, False), (12, False)])
def test_small_cell_suppression_default_threshold(n, suppressed):
    b = Builder()
    facility(b, "Big", 30, 5)
    facility(b, "Tiny", n, 1)
    an = b.run(policy(min_cell=11, min_model_n=BIG))
    r = row(an, "Tiny")
    assert r.suppressed is suppressed
    if suppressed:
        assert r.n_index is None and r.observed is None and r.oe is None
        assert r.rate_lo is None and r.err is None and r.signal == "suppressed"
    else:
        assert r.n_index == n and r.observed == 1


def test_min_cell_is_configurable():
    b = Builder()
    facility(b, "Tiny", 8, 1)
    assert row(b.run(policy(min_cell=11)), "Tiny").suppressed
    assert not row(b.run(policy(min_cell=8)), "Tiny").suppressed
    assert not row(b.run(policy(min_cell=0)), "Tiny").suppressed


def test_suppression_applies_per_group():
    b = Builder()
    for i in range(15):
        b.add(f"H{i}", fac="A", dx="I50.9")
    for i in range(5):
        b.add(f"C{i}", fac="A", dx="J44.1")
    an = b.run(policy(min_cell=11))
    assert not row(an, "A", ALL).suppressed
    assert not row(an, "A", "HF").suppressed
    assert row(an, "A", "COPD").suppressed


def test_suppressed_rows_still_feed_the_model_and_totals():
    b = Builder()
    facility(b, "Tiny", 5, 2)
    an = b.run(policy(min_cell=11))
    assert an.totals["index_stays"] == 5 and an.models[ALL].n == 5


# groups and models --------------------------------------------------------------------------

def test_all_group_includes_non_cohort_stays_and_cohorts_split():
    b = Builder()
    for i in range(12):
        b.add(f"H{i}", dx="I50.9")
    for i in range(12):
        b.add(f"O{i}", dx="N39.0")
    an = b.run()
    assert row(an, "Alder", ALL).n_index == 24
    assert row(an, "Alder", "HF").n_index == 12
    assert not [r for r in an.rows if r.group == "AMI"]


def test_models_exist_for_all_and_each_cohort():
    an = Builder().run()
    assert list(an.models) == [ALL, "AMI", "HF", "PNEUMONIA", "COPD", "CABG", "THA_TKA"]
    assert an.models[ALL].names[:3] == ("intercept", "age_per_10y_from_65", "sex_male")
    assert an.models[ALL].names[3:] == ("cm_diabetes", "cm_hf")


def test_risk_adjustment_removes_case_mix():
    b = Builder()
    # X: 100 young + 300 old; Y: 300 young + 100 old. Same readmission rate within each age.
    for name, young, old in (("X", 100, 300), ("Y", 300, 100)):
        for age, n, rate in ((40, young, 0.10), (85, old, 0.30)):
            readmitted = round(n * rate)
            for i in range(n):
                pid = f"{name}-{age}-{i}"
                b.add(pid, fac=name, age=age, day=0, los=3)
                if i < readmitted:
                    b.add(pid, fac=name, age=age, day=10, los=2, disp="expired")
    an = b.run(policy(ridge=0.001))
    x, y = row(an, "X"), row(an, "Y")
    assert x.rate == pytest.approx(0.25) and y.rate == pytest.approx(0.15)  # crude gap
    assert x.oe == pytest.approx(1.0, abs=0.05) and y.oe == pytest.approx(1.0, abs=0.05)
    assert x.expected > y.expected


def test_comorbidity_flag_raises_expected():
    b = Builder()
    for i in range(200):
        flagged = i % 2 == 0
        pid = f"P{i}"
        b.add(pid, fac="A", cm=("cm_hf",) if flagged else ())
        if (flagged and i % 10 < 6) or (not flagged and i % 10 == 1):
            b.add(pid, fac="A", day=10, los=2, disp="expired")
    an = b.run(policy(ridge=0.01))
    m = an.models[ALL]
    assert m.coefs[m.names.index("cm_hf")] > 0.5
    assert math.exp(m.coefs[m.names.index("cm_hf")]) > 1.5


def test_model_falls_back_below_min_n():
    b = Builder()
    facility(b, "A", 30, 6)
    assert b.run(policy(min_model_n=50)).models[ALL].fitted is False
    assert b.run(policy(min_model_n=20)).models[ALL].fitted is True


def test_expected_equals_model_probabilities():
    b = Builder()
    facility(b, "A", 60, 12)
    an = b.run()
    m = an.models[ALL]
    from readmit_lab.analysis import design_row

    total = sum(m.predict(design_row(r.stay, an.cm_names)) for r in an.index)
    assert row(an, "A").expected == pytest.approx(total)


def test_totals_reconcile():
    b = Builder()
    b.add("P1", dx="")  # warning only
    b.add("P2", age=None)  # excluded
    b.add("P3", disp="expired")
    an = b.run()
    t = an.totals
    assert t["encounters_read"] == 3 and t["encounters_excluded"] == 1
    assert t["encounters_used"] == 2 and t["stays"] == 2
    assert t["excluded_as_index"] == 1 and t["index_stays"] == 1


def test_default_as_of_is_policy_or_today():
    b = Builder()
    b.add("P1")
    ds = b.dataset(policy(as_of=date(2027, 1, 1)))
    assert analyze(ds).as_of == date(2027, 1, 1)
    assert analyze(b.dataset(), date(2028, 2, 2)).as_of == date(2028, 2, 2)
    assert analyze(b.dataset()).as_of == date.today()


def test_rows_ordered_all_first_then_cohorts_by_facility():
    b = Builder()
    for i in range(3):
        b.add(f"A{i}", fac="Zed", dx="I50.9")
        b.add(f"B{i}", fac="Alder", dx="I50.9")
    an = b.run()
    assert [(r.group, r.facility) for r in an.rows] == [
        (ALL, "Alder"), (ALL, "Zed"), ("HF", "Alder"), ("HF", "Zed")]
