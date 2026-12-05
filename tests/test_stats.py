import pytest

from readmit_lab.stats import wilson, z_for


@pytest.mark.parametrize("level,z", [(0.95, 1.959964), (0.90, 1.644854), (0.99, 2.575829)])
def test_z_for(level, z):
    assert z_for(level) == pytest.approx(z, abs=1e-5)


def test_wilson_half():
    lo, hi = wilson(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-3)
    assert hi == pytest.approx(0.7634, abs=1e-3)


def test_wilson_zero_events_hand_check():
    # k=0, n=10: lower 0, upper z^2 / (n + z^2) = 3.8415 / 13.8415
    lo, hi = wilson(0, 10)
    assert lo == 0.0
    assert hi == pytest.approx(3.841459 / 13.841459, abs=1e-6)


def test_wilson_all_events_mirrors_zero():
    lo0, hi0 = wilson(0, 10)
    lo1, hi1 = wilson(10, 10)
    assert hi1 == 1.0
    assert lo1 == pytest.approx(1 - hi0, abs=1e-9)


@pytest.mark.parametrize("k,n", [(0, 1), (1, 1), (3, 20), (7, 100), (50, 100), (999, 1000)])
def test_wilson_contains_rate_and_stays_in_unit_interval(k, n):
    lo, hi = wilson(k, n)
    assert 0.0 <= lo <= k / n <= hi <= 1.0


@pytest.mark.parametrize("k,n", [(2, 10), (20, 100), (200, 1000)])
def test_wilson_narrows_with_n(k, n):
    lo, hi = wilson(k, n)
    assert hi - lo < 0.5


def test_wilson_width_shrinks_at_fixed_rate():
    widths = [wilson(n // 5, n)[1] - wilson(n // 5, n)[0] for n in (10, 100, 1000)]
    assert widths[0] > widths[1] > widths[2]


def test_wilson_wider_at_higher_level():
    a, b = wilson(10, 50, 0.90), wilson(10, 50, 0.99)
    assert b[1] - b[0] > a[1] - a[0]


def test_wilson_empty_sample():
    assert wilson(0, 0) == (0.0, 1.0)


@pytest.mark.parametrize("k,n", [(-1, 5), (6, 5)])
def test_wilson_rejects_bad_counts(k, n):
    with pytest.raises(ValueError):
        wilson(k, n)
