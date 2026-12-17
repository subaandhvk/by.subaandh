"""Display formats for tracker figures. Pure functions, no I/O.

Rounding is explicit and the same everywhere:
  eur()      nearest whole euro (half up)        129051.37 → "€129,051"
  eur_k()    whole thousands, rounded DOWN       129051.37 → "€129k"  (never overstates a milestone)
  pcts()     largest remainder, sums to exactly 100
"""
import datetime as dt
import math
import re

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def half_up(x):
    return int(math.floor(abs(x) + 0.5)) * (-1 if x < 0 else 1)


def eur(v, cents=False):
    sign = "-" if v < 0 else ""
    body = f"{abs(v):,.2f}" if cents else f"{abs(half_up(v)):,}"
    return f"{sign}€{body}"


def eur_k(v):
    k = math.floor(abs(v) / 1000) * (-1 if v < 0 else 1)
    return f"{'-' if k < 0 else ''}€{abs(k):,}k"


def commas(n):
    return f"{n:,}"


def month_year(d):
    return f"{MONTHS[d.month - 1]} {d.year}"


def mon_year(d):
    return f"{MONTHS[d.month - 1][:3]} {d.year}"


def day_mon_year(d):
    return f"{d.day} {MONTHS[d.month - 1][:3]} {d.year}"


def pcts(values):
    """Whole percentages that sum to exactly 100 (largest remainder). Values must be ≥ 0 with a positive total."""
    total = sum(values)
    raw = [v * 100 / total for v in values]
    out = [math.floor(r) for r in raw]
    order = sorted(range(len(values)), key=lambda i: (-(raw[i] - out[i]), i))
    for i in order[: 100 - sum(out)]:
        out[i] += 1
    return out


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_") or "x"


def iso(d):
    return d.isoformat() if isinstance(d, dt.date) else d
