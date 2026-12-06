"""Weather regression: exact recovery of a known model, the base search, the thresholds,
the metrics and normalized annual use."""

from fractions import Fraction

import pytest

from utility_audit.fit import Point, fit_points, normalized_annual, ols, solve
from utility_audit.stats import show
from utility_audit.weather import DAYS_IN_MONTH

HB, CB = (50, 55, 60, 65), (60, 65, 70, 75)


def pts(f, n=12, days=30):
    """One point per temperature from 30F up in 5F steps, every day of the period at that
    temperature, with usage from f(hdd at 60F, cdd at 70F, days)."""
    out = []
    for i in range(n):
        t = 30 + 5 * (i % 12)
        hdd = {b: max(0, b - t) * days for b in HB}
        cdd = {b: max(0, t - b) * days for b in CB}
        out.append(Point(f"B{i}", days, f(hdd[60], cdd[70], days), hdd, cdd))
    return out


def best(points, min_r2=50, max_cv=20, min_bills=9):
    return fit_points(points, HB, CB, min_bills, max_cv, min_r2)


def test_solve_simple_system():
    a = [[Fraction(2), Fraction(1)], [Fraction(1), Fraction(3)]]
    assert solve(a, [Fraction(5), Fraction(10)]) == [Fraction(1), Fraction(3)]


def test_solve_singular_is_none():
    a = [[Fraction(1), Fraction(2)], [Fraction(2), Fraction(4)]]
    assert solve(a, [Fraction(1), Fraction(2)]) is None


def test_ols_recovers_a_line_exactly():
    xs = [[Fraction(x)] for x in range(6)]
    ys = [Fraction(3) + Fraction(2) * x[0] for x in xs]
    assert ols(xs, ys) == [3, 2]


def test_ols_with_two_regressors():
    xs = [[Fraction(a), Fraction(b)] for a, b in ((0, 1), (1, 0), (2, 3), (3, 1), (4, 4))]
    ys = [1 + 2 * a + 5 * b for a, b in xs]
    assert ols(xs, ys) == [1, 2, 5]


def test_heating_model_recovered_with_its_base():
    f = best(pts(lambda h, c, d: 5 * d + 2 * h))
    assert f.model == "heating" and f.heat_base == 60 and f.cool_base is None
    assert f.b0 == 5 and f.bh == 2 and f.r2 == 1 and f.cv2 == 0 and f.trusted


def test_cooling_model_recovered():
    f = best(pts(lambda h, c, d: 7 * d + 3 * c))
    assert f.model == "cooling" and f.cool_base == 70 and f.bc == 3 and f.b0 == 7


def test_heating_and_cooling_recovered():
    f = best(pts(lambda h, c, d: 4 * d + h + 2 * c))
    assert f.model == "heating+cooling" and (f.heat_base, f.cool_base) == (60, 70)
    assert (f.b0, f.bh, f.bc) == (4, 1, 2)


def test_flat_load_gets_the_mean_model():
    f = best(pts(lambda h, c, d: 9 * d))
    assert f.model == "mean" and f.b0 == 9 and f.r2 == 0 and f.trusted
    assert f.r2_shown is None
    assert best(pts(lambda h, c, d: 5 * d + 2 * h)).r2_shown == 1


def test_negative_slope_rejected():
    f = best(pts(lambda h, c, d: 500 * d - 2 * h))
    assert f.model in ("mean", "cooling") and f.bh == 0


def test_low_r2_weather_model_falls_back_to_mean():
    base = pts(lambda h, c, d: 100 * d + h // 30)
    noisy = [Point(p.key, p.days, p.usage + (300, -300, 0)[i % 3], p.hdd, p.cdd)
             for i, p in enumerate(base)]
    f = best(noisy, min_r2=50)
    assert f.model == "mean"


def test_cv_threshold_decides_trust():
    points = [Point(f"B{i}", 30, 300 + (60 if i % 2 else -60), {b: 0 for b in HB},
                    {b: 0 for b in CB}) for i in range(12)]
    f = best(points)
    assert f.model == "mean" and not f.trusted
    assert show(f.cv * 100, 1) == "20.9"
    assert best(points, max_cv=21).trusted


def test_min_bills():
    p = pts(lambda h, c, d: 5 * d + 2 * h, n=8)
    assert not best(p).trusted and best(p, min_bills=8).trusted


def test_too_few_points():
    assert best(pts(lambda h, c, d: d, n=2)) is None


def test_cv_uses_n_minus_p():
    points = [Point(f"B{i}", 1, u, {b: 0 for b in HB}, {b: 0 for b in CB})
              for i, u in enumerate((9, 11, 9, 11))]
    f = best(points, min_bills=4)
    # SSE 4, n - p = 3, mean 10: CV^2 = (4 / 3) / 100.
    assert f.cv2 == Fraction(4, 300)


def test_predict_never_negative_and_uses_bases():
    f = best(pts(lambda h, c, d: 5 * d + 2 * h))
    assert f.predict(30, {b: 10 for b in HB}, {b: 0 for b in CB}) == 170
    assert f.per_day(Fraction(1), Fraction(0)) == 7


def test_label():
    f = best(pts(lambda h, c, d: 4 * d + h + 2 * c))
    assert f.label() == "base + heating 60F + cooling 70F"


def test_keys_are_kept():
    p = pts(lambda h, c, d: 5 * d)
    assert best(p).keys == tuple(x.key for x in p)


def test_normalized_annual_mean_model():
    f = best(pts(lambda h, c, d: 9 * d))
    assert normalized_annual(f, {}, {}, DAYS_IN_MONTH) == 9 * 365


def test_normalized_annual_with_heating():
    f = best(pts(lambda h, c, d: 5 * d + 2 * h))
    normal = {m: Fraction(10 if m in (1, 2, 12) else 0) for m in range(1, 13)}
    assert normalized_annual(f, normal, {}, DAYS_IN_MONTH) == 5 * 365 + 2 * 10 * (31 + 28 + 31)


@pytest.mark.parametrize("n", [3, 5, 12, 24])
def test_deterministic_and_exact(n):
    a = best(pts(lambda h, c, d: 5 * d + 2 * h + (h % 7), n=n), min_bills=3)
    b = best(pts(lambda h, c, d: 5 * d + 2 * h + (h % 7), n=n), min_bills=3)
    assert a == b and isinstance(a.b0, Fraction)
