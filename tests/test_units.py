"""Small pieces: exact rounding, money, square roots, dates, fiscal years and degree days."""

from datetime import date
from fractions import Fraction

import pytest

from utility_audit.dates import (
    ParseError,
    fiscal_year,
    fy_label,
    month_index,
    month_label,
    parse_date,
)
from utility_audit.stats import money, pct, round_half_up, show, sqrt_fraction
from utility_audit.weather import (
    cdd,
    degree_days,
    hdd,
    normal_month_dd,
    period_days,
    period_temps,
)


@pytest.mark.parametrize("f,n", [(Fraction(1, 2), 1), (Fraction(-1, 2), -1), (Fraction(3, 2), 2),
                                 (Fraction(49, 100), 0), (Fraction(-51, 100), -1), (7, 7),
                                 (Fraction(0), 0)])
def test_round_half_up(f, n):
    assert round_half_up(f) == n


@pytest.mark.parametrize("cents,text", [(0, "$0"), (5, "$0.05"), (100, "$1"), (123456, "$1,234.56"),
                                        (-2500, "-$25"), (Fraction(1, 2), "$0.01"),
                                        (Fraction(-1, 2), "-$0.01"), (100000000, "$1,000,000")])
def test_money(cents, text):
    assert money(cents) == text


@pytest.mark.parametrize("f,places,text", [(Fraction(1, 3), 2, "0.33"), (Fraction(2, 3), 1, "0.7"),
                                           (Fraction(5, 2), 0, "3"), (Fraction(-5, 2), 0, "-3"),
                                           (Fraction(1, 10), 2, "0.1"), (12345, 1, "12,345"),
                                           (Fraction(-1, 1000), 2, "0"), (2, 2, "2")])
def test_show(f, places, text):
    assert show(f, places) == text


def test_pct():
    assert pct(1, 4) == 25 and pct(3, 0) == 0


@pytest.mark.parametrize("f,root", [(Fraction(4), Fraction(2)), (Fraction(1, 4), Fraction(1, 2)),
                                    (Fraction(2), Fraction(14142, 10000)),
                                    (Fraction(0), Fraction(0))])
def test_sqrt_fraction(f, root):
    assert sqrt_fraction(f) == root


def test_sqrt_truncates_and_rejects_negative():
    r = sqrt_fraction(Fraction(1, 3), 6)
    assert r * r <= Fraction(1, 3) < (r + Fraction(1, 10 ** 6)) ** 2
    with pytest.raises(ValueError):
        sqrt_fraction(Fraction(-1))


@pytest.mark.parametrize("text", ["2025-02-30", "2025-1-01", "x", "", "20250101"])
def test_bad_dates(text):
    with pytest.raises(ParseError):
        parse_date(text)


def test_parse_date():
    assert parse_date(" 2024-02-29 ") == date(2024, 2, 29)


@pytest.mark.parametrize("day,start,fy", [(date(2025, 6, 30), 7, 2025), (date(2025, 7, 1), 7, 2026),
                                          (date(2025, 1, 1), 1, 2025),
                                          (date(2025, 12, 31), 1, 2025),
                                          (date(2025, 10, 1), 10, 2026)])
def test_fiscal_year(day, start, fy):
    assert fiscal_year(day, start) == fy


def test_labels_and_months():
    assert fy_label(2026) == "FY2026" and month_label(date(2025, 3, 9)) == "Mar 2025"
    assert month_index(date(2025, 1, 1)) - month_index(date(2024, 12, 31)) == 1


@pytest.mark.parametrize("t,base,h,c", [(50, 65, 15, 0), (65, 65, 0, 0), (80, 65, 0, 15),
                                        (-5, 60, 65, 0)])
def test_degree_day(t, base, h, c):
    assert hdd(t, base) == h and cdd(t, base) == c


def test_period_temps_and_degree_days():
    w = {date(2025, 1, d): 40 + d for d in range(1, 4)}
    temps = period_temps(w, date(2025, 1, 1), date(2025, 1, 3))
    assert temps == [41, 42, 43]
    assert degree_days(temps, 65, True) == 24 + 23 + 22
    assert degree_days(temps, 42, False) == 1
    assert period_temps(w, date(2025, 1, 1), date(2025, 1, 4)) is None
    assert len(period_days(date(2024, 2, 1), date(2024, 2, 29))) == 29


def test_normal_month_dd_averages_all_years():
    w = {date(2024, 1, 1): 60, date(2025, 1, 1): 50, date(2025, 2, 1): 70}
    n = normal_month_dd(w, 65, True)
    assert n == {1: Fraction(10), 2: Fraction(0)}
    assert normal_month_dd(w, 65, False)[2] == 5
