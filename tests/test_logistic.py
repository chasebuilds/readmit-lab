import math
import random

import pytest

from readmit_lab.logistic import fit, sigmoid, solve


def test_sigmoid_values():
    assert sigmoid(0) == 0.5
    assert sigmoid(math.log(3)) == pytest.approx(0.75)


@pytest.mark.parametrize("z", [-800, -50, -1, 1, 50, 800])
def test_sigmoid_stable(z):
    p = sigmoid(z)
    assert 0.0 <= p <= 1.0
    assert sigmoid(-z) == pytest.approx(1 - p, abs=1e-12)


def test_solve_hand_system():
    # 2x + y = 5 ; x + 3y = 10 -> x = 1, y = 3
    assert solve([[2.0, 1.0], [1.0, 3.0]], [5.0, 10.0]) == pytest.approx([1.0, 3.0])


def test_solve_needs_pivoting():
    assert solve([[0.0, 1.0], [1.0, 0.0]], [2.0, 3.0]) == pytest.approx([3.0, 2.0])


def test_solve_singular():
    with pytest.raises(ValueError):
        solve([[1.0, 2.0], [2.0, 4.0]], [1.0, 2.0])


def _sample(n=4000, seed=7, b0=-1.5, b1=0.8, b2=-0.6):
    rng = random.Random(seed)
    xs, ys = [], []
    for _ in range(n):
        a, b = rng.gauss(0, 1), 1.0 if rng.random() < 0.4 else 0.0
        xs.append([1.0, a, b])
        ys.append(1 if rng.random() < sigmoid(b0 + b1 * a + b2 * b) else 0)
    return xs, ys


NAMES = ("intercept", "a", "b")


def test_fit_recovers_known_coefficients():
    xs, ys = _sample()
    m = fit(xs, ys, NAMES, ridge=0.0)
    assert m.fitted and m.converged
    assert m.coefs == pytest.approx((-1.5, 0.8, -0.6), abs=0.15)


def test_fit_is_deterministic():
    xs, ys = _sample(500)
    assert fit(xs, ys, NAMES).coefs == fit(xs, ys, NAMES).coefs


def test_ridge_shrinks_toward_zero():
    xs, ys = _sample(300)
    free = fit(xs, ys, NAMES, ridge=0.0)
    pen = fit(xs, ys, NAMES, ridge=50.0)
    assert abs(pen.coefs[1]) < abs(free.coefs[1])
    assert abs(pen.coefs[2]) < abs(free.coefs[2])


def test_ridge_does_not_touch_intercept_fit():
    xs = [[1.0, 0.0]] * 100
    ys = [1] * 25 + [0] * 75
    m = fit(xs, ys, ("intercept", "z"), ridge=100.0)
    assert sigmoid(m.coefs[0]) == pytest.approx(0.25, abs=1e-6)


def test_perfect_separation_stays_finite_with_ridge():
    xs = [[1.0, float(i % 2)] for i in range(100)]
    ys = [i % 2 for i in range(100)]
    m = fit(xs, ys, ("intercept", "x"), ridge=1.0)
    assert m.fitted and all(math.isfinite(c) for c in m.coefs)
    assert m.predict([1.0, 1.0]) > 0.9 > 0.1 > m.predict([1.0, 0.0])


def test_mean_of_predictions_matches_event_rate():
    xs, ys = _sample(1000)
    m = fit(xs, ys, NAMES, ridge=0.0)
    mean_p = sum(m.predict(x) for x in xs) / len(xs)
    assert mean_p == pytest.approx(sum(ys) / len(ys), abs=1e-6)


def test_small_sample_falls_back_to_pooled_rate():
    xs, ys = _sample(40)
    m = fit(xs, ys, NAMES, min_n=50)
    assert not m.fitted
    assert m.coefs[1:] == (0.0, 0.0)
    expect = (sum(ys) + 0.5) / (len(ys) + 1)
    assert m.predict(xs[0]) == pytest.approx(expect)


@pytest.mark.parametrize("y", [0, 1])
def test_single_class_falls_back_and_stays_finite(y):
    m = fit([[1.0, 0.0]] * 80, [y] * 80, ("intercept", "z"))
    assert not m.fitted
    assert 0.0 < m.predict([1.0, 0.0]) < 1.0


def test_empty_fit():
    m = fit([], [], NAMES)
    assert (m.n, m.events, m.fitted) == (0, 0, False)
    assert m.coefs == (0.0, 0.0, 0.0)


def test_predict_checks_length():
    xs, ys = _sample(100)
    m = fit(xs, ys, NAMES)
    with pytest.raises(ValueError):
        m.predict([1.0, 2.0])
