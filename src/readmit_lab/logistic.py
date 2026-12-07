"""Ridge-penalized logistic regression by Newton-Raphson (stdlib only)."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class LogitModel:
    names: tuple[str, ...]  # first is "intercept"
    coefs: tuple[float, ...]
    n: int
    events: int
    iterations: int
    converged: bool
    fitted: bool  # False means intercept-only fallback (too few rows or one outcome class)

    def predict(self, x: list[float]) -> float:
        return sigmoid(sum(c * v for c, v in zip(self.coefs, x, strict=True)))


def sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Solve a x = b by Gaussian elimination with partial pivoting."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise ValueError("singular matrix")
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            if f:
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


def fit(xs: list[list[float]], ys: list[int], names: tuple[str, ...], ridge: float = 1.0,
        min_n: int = 50, max_iter: int = 50, tol: float = 1e-8) -> LogitModel:
    """Fit P(y=1) = sigmoid(x . beta). Each row of xs starts with 1.0 (the intercept).

    The ridge penalty (lambda * beta^2 / 2) skips the intercept. It keeps the fit finite when
    a flag is always 0 or always 1. With fewer than `min_n` rows, or only one outcome class,
    the model falls back to the pooled rate (intercept only).
    """
    n, k = len(ys), len(names)
    events = sum(ys)
    if n and (n < min_n or events in (0, n)):
        # The plain rate makes expected sum to observed, as the fitted model does; smooth only
        # when events is 0 or n, to keep the logit finite.
        rate = events / n if 0 < events < n else (events + 0.5) / (n + 1.0)
        coefs = (math.log(rate / (1 - rate)),) + (0.0,) * (k - 1)
        return LogitModel(names, coefs, n, events, 0, True, False)
    if not n:
        return LogitModel(names, (0.0,) * k, 0, 0, 0, True, False)
    beta = [0.0] * k
    pen = [0.0] + [ridge] * (k - 1)
    converged = False
    iterations = 0
    for it in range(1, max_iter + 1):
        iterations = it
        grad = [-pen[j] * beta[j] for j in range(k)]
        hess = [[0.0] * k for _ in range(k)]
        for x, y in zip(xs, ys, strict=True):
            p = sigmoid(sum(b * v for b, v in zip(beta, x, strict=True)))
            w = p * (1 - p)
            for j in range(k):
                grad[j] += (y - p) * x[j]
                if x[j]:
                    for c in range(j, k):
                        hess[j][c] += w * x[j] * x[c]
        for j in range(k):
            hess[j][j] += pen[j]
            for c in range(j):
                hess[j][c] = hess[c][j]
        step = solve(hess, grad)
        beta = [b + s for b, s in zip(beta, step, strict=True)]
        if max(abs(s) for s in step) < tol:
            converged = True
            break
    return LogitModel(names, tuple(beta), n, events, iterations, converged, True)
