"""The figures a reel can show, each calculated from the tracker on demand.

A metric has an id (used in reel.json as [[id]] or [[id.variant]]), a label, a privacy level and the keywords
that `suggest` matches against a video title. Public/private mirrors live/status.md: Public figures can go
straight into a reel; private ones need the owner's approval per post (`npm run numbers -- approve`).

Families: crossed_<N>k takes any threshold (crossed_100k, crossed_250k);
total_<group>, last12m_<group>, by_year_<group> take any group defined in layout.transactions.groups.

Nothing here estimates or fills gaps: a missing column, an unparseable cell or an unmapped account is an error.
"""
import datetime as dt
import re
from dataclasses import dataclass, field

import fmt
from source import Table, TrackerError, blank, to_date, to_number


class MetricError(Exception):
    pass


@dataclass
class Result:
    value: object                 # number, ISO date string, or list for tables
    display: str                  # how it reads on screen by default
    variants: dict = field(default_factory=dict)
    as_of: dt.date = None         # the tracker date the figure describes
    csv: tuple = None             # (header, rows) for chart metrics → reels/<id>/data/<metric>.csv


@dataclass
class Metric:
    pattern: str                  # regex on the metric id
    label: object                 # str or fn(match) → str
    public: bool
    keywords: tuple
    needs: tuple                  # layout sections
    compute: object               # fn(ctx, match) → Result
    example: str = ""             # concrete id shown in catalog / suggest
    note: str = ""

    def label_for(self, m):
        return self.label(m) if callable(self.label) else self.label


# ---------------------------------------------------------------- context: tables read through the layout
class Ctx:
    def __init__(self, cfg, source):
        self.cfg = cfg
        self.source = source
        self.layout = cfg.get("layout") or {}
        self._cache = {}

    def section(self, name, required):
        sec = self.layout.get(name) or {}
        missing = [k for k in required if blank(sec.get(k))]
        if missing:
            raise MetricError(f"live/tracker.json layout.{name}: set {', '.join(missing)}. "
                              "Run `npm run numbers -- inspect` to see the sheet's tabs and columns.")
        return sec

    def table(self, name, sec):
        if name not in self._cache:
            rows = self.source.read([sec["tab"]])[sec["tab"]]
            self._cache[name] = Table(sec["tab"], rows, int(sec.get("header_row") or 1))
        return self._cache[name]

    def _records(self, name, required, optional=()):
        sec = self.section(name, ("tab",) + tuple(required))
        t = self.table(name, sec)
        cols = {k: t.index(sec[k], name, k) for k in required}
        cols.update({k: t.index(sec[k], name, k) for k in optional if not blank(sec.get(k))})
        return sec, t, t.cells(cols)

    def nw(self):
        """[(date, total, mine|None)] sorted by date. Rows without a total are skipped, as in the sheet."""
        if "nw" not in self._cache:
            sec, t, cells = self._records("nw_history", ("date", "total"), ("mine",))
            order = self.layout.get("date_order", "dmy")
            out = []
            for n, c in cells:
                if blank(c["date"]) or blank(c["total"]):
                    continue
                where = f"'{t.name}' row {n}"
                d = to_date(c["date"], order, where)
                mine = None if blank(c.get("mine")) else to_number(c["mine"], where)
                out.append((d, to_number(c["total"], where), mine))
            if not out:
                raise MetricError(f"tab '{t.name}' has no rows with a date and a total")
            out.sort(key=lambda r: r[0])
            self._cache["nw"] = out
        return self._cache["nw"]

    def accounts(self):
        sec, t, cells = self._records("accounts", ("account", "balance"), ("class",))
        mapping = sec.get("classes") or {}
        out, unmapped = [], []
        for n, c in cells:
            if blank(c["account"]) or blank(c["balance"]):
                continue
            name = str(c["account"]).strip()
            bal = to_number(c["balance"], f"'{t.name}' row {n}")
            if bal == 0:
                continue
            cls = str(c["class"]).strip() if not blank(c.get("class")) else mapping.get(name)
            if not cls:
                unmapped.append(name)
                continue
            out.append((name, cls, bal))
        if unmapped:
            raise MetricError(f"accounts without a class: {', '.join(unmapped)}. Add them to "
                              "live/tracker.json layout.accounts.classes (account → class label).")
        return out

    def transactions(self, group):
        sec, t, cells = self._records("transactions", ("date", "amount", "category"))
        cats = (sec.get("groups") or {}).get(group)
        if not cats:
            raise MetricError(f'live/tracker.json layout.transactions.groups.{group} is not set '
                              "(list of category values that count as this group).")
        order = self.layout.get("date_order", "dmy")
        out, latest = [], None
        for n, c in cells:
            if blank(c["date"]) or blank(c["amount"]):
                continue
            where = f"'{t.name}' row {n}"
            d = to_date(c["date"], order, where)
            latest = d if latest is None or d > latest else latest
            if str(c["category"]).strip() in cats:
                out.append((d, to_number(c["amount"], where)))
        if latest is None:
            raise MetricError(f"tab '{t.name}' has no dated transactions")
        return out, latest


# ---------------------------------------------------------------- calculations
def _net_worth(ctx, m, mine=False):
    rows = [r for r in ctx.nw() if not mine or r[2] is not None]
    if not rows:
        raise MetricError("no rows with a 'mine' value in the net worth history")
    d, total, own = rows[-1]
    v = own if mine else total
    return Result(round(v, 2), fmt.eur(v), {"k": fmt.eur_k(v), "exact": fmt.eur(v, cents=True), "as_of": fmt.day_mon_year(d)}, d)


def _history(ctx, m, mine=False):
    """Last value of each month (the month-end row, or the latest snapshot for the current month)."""
    by_month = {}
    for d, total, own in ctx.nw():
        v = own if mine else total
        if v is not None:
            by_month[(d.year, d.month)] = (d, v)
    pts = [by_month[k] for k in sorted(by_month)]
    if len(pts) < 2:
        raise MetricError("net worth history needs at least two months")
    rows = [(fmt.mon_year(d), f"{round(v, 2):.2f}".rstrip("0").rstrip(".")) for d, v in pts]
    first, last = pts[0], pts[-1]
    return Result([{"date": fmt.iso(d), "value": round(v, 2)} for d, v in pts], "", {
        "first": fmt.eur(first[1]), "first_date": fmt.mon_year(first[0]),
        "last": fmt.eur(last[1]), "last_date": fmt.mon_year(last[0]), "months": len(pts)},
        last[0], (["date", "value"], rows))


def _crossing(ctx, threshold):
    rows = ctx.nw()
    below = [i for i, r in enumerate(rows) if r[1] < threshold]
    if below and below[-1] == len(rows) - 1:
        d, v, _ = rows[-1]
        raise MetricError(f"net worth has not stayed above {fmt.eur_k(threshold)} yet (latest {fmt.eur(v)} on {fmt.day_mon_year(d)})")
    i = below[-1] + 1 if below else 0
    return rows[i], (rows[i - 1] if i > 0 else None)


def _crossed(ctx, m):
    threshold = int(m.group(1)) * 1000
    (d, v, _), prev = _crossing(ctx, threshold)
    var = {"month": fmt.MONTHS[d.month - 1], "year": d.year, "date": fmt.day_mon_year(d), "value": fmt.eur(v),
           "threshold": fmt.eur_k(threshold)}
    if prev:
        var.update({"before": fmt.eur(prev[1]), "before_date": fmt.day_mon_year(prev[0])})
    return Result(fmt.iso(d), fmt.month_year(d), var, d)


def _allocation(ctx, m):
    by_cls = {}
    for _, cls, bal in ctx.accounts():
        by_cls[cls] = by_cls.get(cls, 0.0) + bal
    neg = [c for c, v in by_cls.items() if v < 0]
    if neg:
        raise MetricError(f"classes with a negative total: {', '.join(neg)}; an allocation needs positive amounts")
    items = sorted(((c, v) for c, v in by_cls.items() if v > 0), key=lambda x: -x[1])
    if not items:
        raise MetricError("no account balances found")
    pct = fmt.pcts([v for _, v in items])
    total = sum(v for _, v in items)
    var = {"total": fmt.eur(total), "total_k": fmt.eur_k(total), "count": len(items)}
    for (c, v), p in zip(items, pct):
        s = fmt.slug(c)
        var.update({f"{s}.pct": p, f"{s}.value": fmt.eur(v), f"{s}.label": c})
    value = [{"label": c, "value": round(v, 2), "pct": p} for (c, v), p in zip(items, pct)]
    return Result(value, " · ".join(f"{c} {p}%" for (c, _), p in zip(items, pct)), var)


def _sum_group(ctx, m, window=None):
    group = m.group(1)
    rows, latest = ctx.transactions(group)
    if window:
        start = latest - dt.timedelta(days=365)
        rows = [r for r in rows if start < r[0] <= latest]
    total = sum(v for _, v in rows)
    var = {"exact": fmt.eur(total, cents=True), "k": fmt.eur_k(total), "from": fmt.day_mon_year(min((r[0] for r in rows), default=latest)),
           "to": fmt.day_mon_year(latest), "count": len(rows)}
    if window:
        var["per_month"] = fmt.eur(total / 12)
    return Result(round(total, 2), fmt.eur(total), var, latest)


def _by_year(ctx, m):
    group = m.group(1)
    rows, latest = ctx.transactions(group)
    years = {}
    for d, v in rows:
        years[d.year] = years.get(d.year, 0.0) + v
    if not years:
        raise MetricError(f"no transactions in group '{group}'")
    ys = sorted(years)
    var = {str(y): fmt.eur(years[y]) for y in ys}
    csv_rows = [(str(y), f"{round(years[y], 2):.2f}".rstrip("0").rstrip(".")) for y in ys]
    return Result([{"year": y, "value": round(years[y], 2)} for y in ys], " · ".join(f"{y} {fmt.eur(years[y])}" for y in ys),
                  var, latest, (["label", "value"], csv_rows))


MONEY_WORDS = ("€", "money", "wealth", "net worth", "worth")
REGISTRY = [
    Metric(r"net_worth", "Net worth (incl. family-held money)", True,
           ("net worth", "worth", "wealth", "how much", "today", "now", "portfolio") + MONEY_WORDS, ("nw_history",),
           _net_worth, "net_worth", "Latest row of the net worth history."),
    Metric(r"net_worth_mine", "Net worth, mine alone (excl. family-held)", True,
           ("mine", "my own", "family"), ("nw_history.mine",), lambda c, m: _net_worth(c, m, mine=True), "net_worth_mine"),
    Metric(r"nw_history", "Net worth, month by month", True,
           ("history", "journey", "grew", "growth", "chart", "evolution", "over time", "how i made", "month by month", "climb"),
           ("nw_history",), _history, "nw_history", 'Writes data/nw_history.csv; use "data": "[[nw_history]]" on a line_chart.'),
    Metric(r"nw_history_mine", "Net worth, mine alone, month by month", True, ("mine", "my own"), ("nw_history.mine",),
           lambda c, m: _history(c, m, mine=True), "nw_history_mine"),
    Metric(r"crossed_(\d+)k", lambda m: f"Month net worth crossed €{m.group(1)}k (and stayed above)", True,
           ("100k", "first", "crossed", "reached", "hit", "milestone", "by 27", "at 27", "how i made", "when"),
           ("nw_history",), _crossed, "crossed_100k"),
    Metric(r"allocation", "Where it is invested (share per class)", False,
           ("invested", "allocation", "where", "split", "portfolio", "what i own", "assets", "breakdown"),
           ("accounts",), _allocation, "allocation", "Use [[allocation.<class>.pct]] per bar_allocation slice."),
    Metric(r"total_([a-z0-9]+)", lambda m: f"Total {m.group(1)}, all time", False,
           ("total", "invested", "put in", "deposits", "saved", "saving"), ("transactions",), _sum_group, "total_invested"),
    Metric(r"last12m_([a-z0-9]+)", lambda m: f"{m.group(1).capitalize()}, last 12 months", False,
           ("income", "salary", "earn", "spend", "spent", "budget", "cost", "travel", "last year", "12 months", "a year"),
           ("transactions",), lambda c, m: _sum_group(c, m, window=True), "last12m_income"),
    Metric(r"by_year_([a-z0-9]+)", lambda m: f"{m.group(1).capitalize()} per year", False,
           ("per year", "each year", "every year", "yearly", "year by year"), ("transactions",), _by_year, "by_year_invested",
           'Writes data/by_year_<group>.csv; use "data": "[[by_year_invested]]" on a bar_chart.'),
]


def lookup(metric_id):
    for mdef in REGISTRY:
        m = re.fullmatch(mdef.pattern, metric_id)
        if m:
            return mdef, m
    raise MetricError(f"unknown metric '{metric_id}'. See: npm run numbers -- catalog")


def compute(ctx, metric_id):
    mdef, m = lookup(metric_id)
    try:
        return mdef, m, mdef.compute(ctx, m)
    except TrackerError as e:
        raise MetricError(str(e))


def concrete_ids(cfg):
    """Every metric id the current config can produce, for catalog and suggest."""
    groups = sorted(((cfg.get("layout") or {}).get("transactions") or {}).get("groups") or {})
    ids = ["net_worth", "net_worth_mine", "nw_history", "nw_history_mine", "crossed_100k", "allocation"]
    for g in groups:
        ids += [f"total_{g}", f"last12m_{g}", f"by_year_{g}"]
    return ids


def suggest(title, cfg):
    """Metrics whose keywords appear in the title, best first. Deterministic: keyword hits, then catalog order."""
    t = " " + re.sub(r"[^\w€%]+", " ", title.lower()) + " "
    scored = []
    for pos, mid in enumerate(concrete_ids(cfg)):
        mdef, m = lookup(mid)
        words = set(mdef.keywords)
        if mid.startswith(("total_", "last12m_", "by_year_")):
            words.add(m.group(1))
        hits = sorted(w for w in words if f" {w} " in t or (w == "€" and "€" in t) or (w.endswith("k") and w in t))
        if hits:
            scored.append((-len(hits), pos, mid, mdef, m, hits))
    return [(mid, mdef, m, hits) for _, _, mid, mdef, m, hits in sorted(scored)]
