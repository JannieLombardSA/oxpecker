"""MODEL: recalculate p-values from the test results in a paper."""

import math
import re
from dataclasses import dataclass


def _beta_cf(a, b, x):
    """Work out the continued fraction inside the incomplete beta function.

    Arguments:
    a, b -- the shape of the function
    x -- where to work it out, between 0 and 1

    Returns:
    The value of the fraction (Lentz's method).
    """
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 1000):
        for num in (
            m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            d = 1 + num * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + num / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-12:
            break
    return h


def beta_inc(a, b, x):
    """Work out the regularised incomplete beta function.

    Arguments:
    a, b -- the shape of the function
    x -- where to work it out

    Returns:
    A value from 0 to 1. The t and F distributions follow from it.
    """
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log1p(-x)
    )
    if x < (a + 1) / (a + b + 2):
        return front * _beta_cf(a, b, x) / a
    return 1 - front * _beta_cf(b, a, 1 - x) / b


def gamma_q(a, x):
    """Work out the upper regularised incomplete gamma function.

    Arguments:
    a -- the shape of the function
    x -- where to work it out

    Returns:
    A value from 0 to 1. The chi-square distribution follows from it.
    """
    if x <= 0:
        return 1.0
    front = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:
        term = total = 1 / a
        n = a
        for _ in range(5000):
            n += 1
            term *= x / n
            total += term
            if term < total * 1e-14:
                break
        return max(0.0, 1 - total * front)
    b = x + 1 - a
    c, d = 1e300, 1 / b
    h = d
    for i in range(1, 5000):
        an = -i * (i - a)
        b += 2
        d = 1 / (an * d + b)
        c = b + an / c
        h *= d * c
        if abs(d * c - 1) < 1e-13:
            break
    return front * h


def p_value(kind, stat, df1=None, df2=None):
    """Work out the two-sided p-value of a test.

    Arguments:
    kind -- "t", "F", "chi2" or "z"
    stat -- the test statistic
    df1 -- degrees of freedom, or None for z
    df2 -- the second degrees of freedom, only for F

    Returns:
    The p-value.
    """
    stat = abs(stat)
    if kind == "t":
        return beta_inc(df1 / 2, 0.5, df1 / (df1 + stat * stat))
    if kind == "F":
        return beta_inc(df2 / 2, df1 / 2, df2 / (df2 + df1 * stat))
    if kind == "chi2":
        return gamma_q(df1 / 2, stat / 2)
    if kind == "z":
        return math.erfc(stat / math.sqrt(2))
    raise ValueError(kind)


@dataclass
class StatResult:
    """One test result from a paper, with our own p-value beside it."""

    text: str
    computed: float
    ok: bool
    flips: (
        bool  # the mistake changes "significant" to "not significant" or back
    )
    one_tailed: bool  # would be right if the test was one-tailed


_NUM = r"([-\u2212\u2013]?\s?\d*\.?\d+)"
_INT = r"(\d{1,6}(?:\.\d+)?)"
_P = r"\s*[,;:]?\s*\(?\s*[Pp](?:[- ]?value)?\s*([=<>\u2264])\s*(0?\.\d+)"
_CHI = r"(?:\u03c7|\u03a7|\u1d6d8|[Cc]hi)[- ]?(?:2|\u00b2|squared?)?"
# Each test: its kind, how it is printed, and which bracket holds the
# statistic and the degrees of freedom. "F(2, 40) = 4.1, p = 0.02"
_PATTERNS = [
    (
        "F",
        rf"\bF\s*[\(\[_]?\s*{_INT}\s*[,;]\s*{_INT}\s*[\)\]]?\s*=\s*{_NUM}{_P}",
        (3, 1, 2),
    ),
    (
        "F",
        rf"\bF\s*=\s*{_NUM}\s*[,;]\s*d\.?f\.?\s*=\s*{_INT}"
        rf"\s*[,;]\s*{_INT}{_P}",
        (1, 2, 3),
    ),
    (
        "t",
        rf"\bt\s*[\(\[_]?\s*{_INT}\s*[\)\]]?\s*=\s*{_NUM}{_P}",
        (2, 1, None),
    ),
    (
        "t",
        rf"\bt\s*=\s*{_NUM}\s*[,;]\s*d\.?f\.?\s*=\s*{_INT}{_P}",
        (1, 2, None),
    ),
    (
        "chi2",
        rf"{_CHI}\s*[\(\[]\s*{_INT}\s*(?:,\s*[Nn]\s*=\s*\d+\s*)?[\)\]]"
        rf"\s*=\s*{_NUM}{_P}",
        (2, 1, None),
    ),
    (
        "chi2",
        rf"{_CHI}\s*=\s*{_NUM}\s*[,;]\s*d\.?f\.?\s*=\s*{_INT}{_P}",
        (1, 2, None),
    ),
    ("z", rf"\b[zZ]\s*=\s*{_NUM}{_P}", (1, None, None)),
]


def _half_unit(s):
    """Return how far a rounded number can be from the real one.

    Arguments:
    s -- the number as printed, e.g. "2.20"

    Returns:
    Half of its last digit, e.g. 0.005.
    """
    return 0.5 * 10 ** -(len(s.split(".")[1]) if "." in s else 0)


def _fits(op, reported, slack, low, high):
    """Return True if a printed p-value can be right.

    Arguments:
    op -- the sign in front of it: "=", "<" or ">"
    reported -- the printed p-value
    slack -- how far rounding can move it
    low, high -- the smallest and largest p-value the test can give
    """
    if op == "=":
        return low <= reported + slack and high >= reported - slack
    if op == ">":
        return high > reported
    return low <= reported


def check_text(text):
    """Recalculate every test result that can be read.

    Arguments:
    text -- the text of a paper

    Returns:
    A list of StatResult objects.
    """
    results, spans = [], []
    for kind, pattern, (gs, g1, g2) in _PATTERNS:
        for m in re.finditer(pattern, text):
            if any(m.start() < e and m.end() > s for s, e in spans):
                continue
            # Papers print a long dash for minus
            raw = re.sub(r"[\u2212\u2013]", "-", m.group(gs)).replace(" ", "")
            df1 = float(m.group(g1)) if g1 else None
            df2 = float(m.group(g2)) if g2 else None
            if df1 == 0 or df2 == 0:
                continue
            spans.append(m.span())
            op, p_raw = m.group(m.lastindex - 1), m.group(m.lastindex)
            stat, slack = abs(float(raw)), _half_unit(raw)
            # The printed number is rounded, so allow for the whole range it
            # could stand for.
            low = p_value(kind, stat + slack, df1, df2)
            high = p_value(kind, max(0.0, stat - slack), df1, df2)
            p, ps = float(p_raw), _half_unit(p_raw)
            ok = _fits(op, p, ps, low, high)
            one = (
                not ok and kind in "tz" and _fits(op, p, ps, low / 2, high / 2)
            )
            claimed = (
                p <= 0.05 if op != ">" else (False if p >= 0.05 else None)
            )
            flips = (
                not ok
                and not one
                and claimed is not None
                and ((claimed and low > 0.05) or (not claimed and high < 0.05))
            )
            results.append(
                StatResult(
                    " ".join(m.group(0).split()),
                    p_value(kind, stat, df1, df2),
                    ok,
                    flips,
                    one,
                )
            )
    return results
