"""Weather normalization: degree-day regression on exact fractions.

Each bill is one point: y = usage per day, x1 = heating degree days per day, x2 = cooling
degree days per day. Ordinary least squares fits y = base + heating slope * x1 + cooling
slope * x2, in the style of PRISM-type change-point models and ASHRAE Guideline 14 monthly
regression: the base temperatures for x1 and x2 are searched over the policy's lists, and
slopes must be positive. Goodness of fit is R squared and CV(RMSE), with the residual degrees
of freedom n - p. Everything is a Fraction; the one square root (CV(RMSE) for display) uses
integer math.isqrt through stats.sqrt_fraction, so results match on every platform.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from utility_audit.stats import sqrt_fraction


@dataclass(frozen=True)
class Point:
    key: str
    days: int
    usage: int
    hdd: dict[int, int]
    cdd: dict[int, int]


@dataclass(frozen=True)
class Fit:
    model: str
    heat_base: int | None
    cool_base: int | None
    b0: Fraction
    bh: Fraction
    bc: Fraction
    n: int
    p: int
    r2: Fraction
    cv2: Fraction
    mean_y: Fraction
    trusted: bool
    keys: tuple[str, ...]

    @property
    def cv(self) -> Fraction:
        """CV(RMSE) as a fraction, truncated to 4 decimals."""
        return sqrt_fraction(self.cv2, 6)

    @property
    def r2_shown(self) -> Fraction | None:
        """R squared for display: None (n/a) for the mean model, whose R squared is zero by
        construction because a model with no weather term explains none of the variation."""
        return None if self.p == 1 else self.r2

    def per_day(self, hdd_pd: Fraction, cdd_pd: Fraction) -> Fraction:
        return self.b0 + self.bh * hdd_pd + self.bc * cdd_pd

    def predict(self, days: int, hdd: dict[int, int], cdd: dict[int, int]) -> Fraction:
        """Expected usage for a period, never below zero."""
        v = self.b0 * days
        if self.heat_base is not None:
            v += self.bh * hdd[self.heat_base]
        if self.cool_base is not None:
            v += self.bc * cdd[self.cool_base]
        return max(v, Fraction(0))

    def label(self) -> str:
        parts = ["base"]
        if self.heat_base is not None:
            parts.append(f"heating {self.heat_base}F")
        if self.cool_base is not None:
            parts.append(f"cooling {self.cool_base}F")
        return " + ".join(parts)


def solve(a: list[list[Fraction]], b: list[Fraction]) -> list[Fraction] | None:
    """Gauss-Jordan elimination on fractions; None when the system is singular."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = next((r for r in range(c, n) if m[r][c] != 0), None)
        if piv is None:
            return None
        m[c], m[piv] = m[piv], m[c]
        for r in range(n):
            if r != c and m[r][c] != 0:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c], strict=True)]
    return [m[i][n] / m[i][i] for i in range(n)]


def ols(xs: Sequence[Sequence[Fraction]], ys: Sequence[Fraction]) -> list[Fraction] | None:
    """Least squares with an intercept: xs holds one row of regressors per point."""
    rows = [[Fraction(1), *x] for x in xs]
    k = len(rows[0])
    xtx = [[sum((r[i] * r[j] for r in rows), Fraction(0)) for j in range(k)] for i in range(k)]
    xty = [sum((r[i] * y for r, y in zip(rows, ys, strict=True)), Fraction(0))
           for i in range(k)]
    return solve(xtx, xty)


def _metrics(ys: list[Fraction], pred: list[Fraction], p: int) -> tuple[Fraction, Fraction,
                                                                         Fraction]:
    n = len(ys)
    mean = sum(ys, Fraction(0)) / n
    sse = sum(((y - f) ** 2 for y, f in zip(ys, pred, strict=True)), Fraction(0))
    sst = sum(((y - mean) ** 2 for y in ys), Fraction(0))
    r2 = 1 - sse / sst if sst else Fraction(0)
    cv2 = sse / (n - p) / (mean * mean) if mean and n > p else Fraction(10 ** 6)
    return r2, cv2, mean


def fit_points(points: Sequence[Point], heating: Sequence[int], cooling: Sequence[int],
               min_bills: int, max_cv_pct: int, min_r2_pct: int) -> Fit | None:
    """The best model for these points, or None with fewer than 3 points. Candidates: the
    mean model and every heating, cooling and heating-plus-cooling model over the base lists
    whose slopes are all positive and whose R squared is at least min_r2_pct. The lowest
    CV(RMSE) wins; ties go to fewer terms, then to the earlier bases."""
    if len(points) < 3:
        return None
    ys = [Fraction(pt.usage, pt.days) for pt in points]
    n = len(points)
    specs: list[tuple[int | None, int | None]] = [(None, None)]
    specs += [(h, None) for h in heating] + [(None, c) for c in cooling]
    specs += [(h, c) for h in heating for c in cooling]
    best: tuple[tuple[Fraction, int, int], Fit] | None = None
    for order, (h, c) in enumerate(specs):
        cols = []
        if h is not None:
            cols.append([Fraction(pt.hdd[h], pt.days) for pt in points])
        if c is not None:
            cols.append([Fraction(pt.cdd[c], pt.days) for pt in points])
        p = 1 + len(cols)
        if n <= p:
            continue
        xs = [[col[i] for col in cols] for i in range(n)]
        coef = ols(xs, ys) if cols else [sum(ys, Fraction(0)) / n]
        if coef is None or any(s <= 0 for s in coef[1:]):
            continue
        b0 = coef[0]
        bh = coef[1] if h is not None else Fraction(0)
        bc = coef[-1] if c is not None else Fraction(0)
        pred = [b0 + sum((s * x for s, x in zip(coef[1:], row, strict=True)), Fraction(0))
                for row in xs]
        r2, cv2, mean = _metrics(ys, pred, p)
        if cols and r2 * 100 < min_r2_pct:
            continue
        trusted = (n >= min_bills and mean > 0
                   and cv2 * 10000 <= max_cv_pct * max_cv_pct)
        model = ("mean" if not cols else "heating+cooling" if len(cols) == 2
                 else "heating" if h is not None else "cooling")
        f = Fit(model, h, c, b0, bh, bc, n, p, r2, cv2, mean, trusted,
                tuple(pt.key for pt in points))
        key = (cv2, p, order)
        if best is None or key < best[0]:
            best = (key, f)
    return best[1] if best else None


def normalized_annual(fit: Fit, normal_h: dict[int, Fraction], normal_c: dict[int, Fraction],
                      days_in_month: Sequence[int]) -> Fraction:
    """Normalized annual use: the model run over a normal year, month by month, with each
    month's average degree days per day (all years in the weather file)."""
    total = Fraction(0)
    for m in range(1, 13):
        hd = normal_h.get(m, Fraction(0)) if fit.heat_base is not None else Fraction(0)
        cd = normal_c.get(m, Fraction(0)) if fit.cool_base is not None else Fraction(0)
        total += max(fit.per_day(hd, cd), Fraction(0)) * days_in_month[m - 1]
    return total
