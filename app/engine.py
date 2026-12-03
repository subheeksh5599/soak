"""Plain rules that judge every logged watering. No language model in here."""
from __future__ import annotations

import bisect
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from .normalize import Reading, Watering, YieldRec

ATHENS = ZoneInfo("Europe/Athens")

VERDICTS = ("reached_roots", "not_needed", "shallow", "too_deep", "no_trace", "no_sensor")
WASTED = ("not_needed", "no_trace")


@dataclass
class Rules:
    rise_points: float = 2.0      # % points the soil must rise to count as "reached"
    rain_mm: float = 5.0          # rain around the watering that makes it unnecessary
    window_after_h: float = 48.0
    window_before_h: float = 24.0
    stuck_hours: float = 12.0
    full_pct: float = 85.0        # percentile of a depth's readings used as its full point
    refill_pct: float = 15.0      # percentile used as its refill point
    root_depth_cm: float | None = None

    def public(self) -> dict:
        return {
            "rise_points": self.rise_points,
            "rain_mm": self.rain_mm,
            "window_after_h": self.window_after_h,
            "window_before_h": self.window_before_h,
            "stuck_hours": self.stuck_hours,
            "full_point": f"{self.full_pct:g}th percentile of the depth's own readings",
            "refill_point": f"{self.refill_pct:g}th percentile of the depth's own readings",
        }


# ---------------------------------------------------------------- series


class Series:
    """Sorted (time, value) pairs with window lookups."""

    def __init__(self, pts: Iterable[tuple[datetime, float]]):
        pts = sorted(pts)
        self.t = [p[0] for p in pts]
        self.v = [p[1] for p in pts]

    def __len__(self):
        return len(self.t)

    def window(self, a: datetime, b: datetime, left_closed=True, right_closed=True):
        i = bisect.bisect_left(self.t, a) if left_closed else bisect.bisect_right(self.t, a)
        j = bisect.bisect_right(self.t, b) if right_closed else bisect.bisect_left(self.t, b)
        return self.t[i:j], self.v[i:j]

    def last_before(self, t0: datetime, span: timedelta):
        ts, vs = self.window(t0 - span, t0, right_closed=False)
        return (ts[-1], vs[-1]) if ts else None

    def peak_after(self, t0: datetime, span: timedelta):
        ts, vs = self.window(t0, t0 + span, left_closed=False)
        if not vs:
            return None
        k = max(range(len(vs)), key=vs.__getitem__)
        return ts[k], vs[k]

    def total(self, a: datetime, b: datetime) -> float:
        return sum(self.window(a, b)[1])


def percentile(vals: list[float], p: float) -> float:
    s = sorted(vals)
    if not s:
        return float("nan")
    k = (len(s) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def depth_label(d) -> str:
    return f"{d:g} cm" if isinstance(d, (int, float)) else str(d)


# ---------------------------------------------------------------- model


@dataclass
class FieldData:
    soil: dict = field(default_factory=dict)      # depth key -> Series
    points: dict = field(default_factory=dict)    # depth key -> {"full", "refill"}
    rain: Series | None = None

    def depths(self) -> list:
        num = sorted([d for d in self.soil if isinstance(d, (int, float))])
        other = sorted([d for d in self.soil if not isinstance(d, (int, float))], key=str)
        return num + other

    def root_depth(self, rules: Rules):
        ds = self.depths()
        if not ds:
            return None
        if rules.root_depth_cm is not None:
            num = [d for d in ds if isinstance(d, (int, float))]
            if num:
                return min(num, key=lambda d: abs(d - rules.root_depth_cm))
        if len(ds) >= 3:
            return ds[-2]
        return ds[-1]


def build_fields(readings: list[Reading], rules: Rules) -> dict[str, FieldData]:
    soil = defaultdict(lambda: defaultdict(list))
    rain = defaultdict(list)
    for r in readings:
        if r.kind == "soil":
            key = r.depth_cm if r.depth_cm is not None else r.name
            soil[r.field][key].append((r.ts, r.value))
        elif r.kind == "rain":
            rain[r.field].append((r.ts, r.value))
    out: dict[str, FieldData] = {}
    for f in set(soil) | set(rain):
        fd = FieldData()
        for d, pts in soil.get(f, {}).items():
            s = Series(pts)
            fd.soil[d] = s
            ok = [v for v in s.v if 0 <= v <= 100]
            fd.points[d] = {"full": percentile(ok, rules.full_pct),
                            "refill": percentile(ok, rules.refill_pct)}
        if f in rain:
            fd.rain = Series(rain[f])
        out[f] = fd
    shared = out.get("*")
    if shared and shared.rain:
        for fd in out.values():
            fd.rain = fd.rain or shared.rain
    return out


# ---------------------------------------------------------------- verdicts


@dataclass
class Verdict:
    id: str
    field: str
    ts: str              # UTC ISO time used as the watering start
    date: str            # Athens local date
    time: str | None
    year: int
    m3: float | None
    verdict: str
    reason: str
    root_depth: str | None
    evidence: list       # per depth: before / peak / rise / full / refill
    rain_mm: float | None
    ref: str
    suggestion_m3: float | None = None

    def public(self) -> dict:
        return self.__dict__.copy()


def _r(x, n=1):
    return None if x is None else round(float(x), n)


def judge(w: Watering, fd: FieldData | None, rules: Rules, idx: int) -> Verdict:
    t0 = w.ts
    local = t0.astimezone(ATHENS)
    base: dict[str, Any] = dict(id=f"{w.field}-{idx}", field=w.field, ts=t0.isoformat(), date=local.date().isoformat(),
                time=local.strftime("%H:%M") if w.has_time else None, year=w.year, m3=w.m3,
                ref=w.ref)
    if fd is None or not fd.soil:
        return Verdict(**base, verdict="no_sensor", reason="no soil sensor on this field",
                       root_depth=None, evidence=[], rain_mm=None)
    before_span = timedelta(hours=rules.window_before_h)
    after_span = timedelta(hours=rules.window_after_h + (0 if w.has_time else 24))
    ev = []
    for d in fd.depths():
        s = fd.soil[d]
        b = s.last_before(t0, before_span)
        p = s.peak_after(t0, after_span)
        pts = fd.points[d]
        ev.append({"depth": depth_label(d), "key": d,
                   "before": _r(b[1]) if b else None, "peak": _r(p[1]) if p else None,
                   "rise": _r(p[1] - b[1]) if (b and p) else None,
                   "full": _r(pts["full"]), "refill": _r(pts["refill"])})
    rain = None
    if fd.rain is not None and len(fd.rain):
        rain = _r(fd.rain.total(t0 - timedelta(hours=24), t0 + after_span))
    root = fd.root_depth(rules)
    by = {e["key"]: e for e in ev}
    usable = [e for e in ev if e["rise"] is not None]
    for e in ev:
        e.pop("key")
    common: dict[str, Any] = dict(**base, root_depth=depth_label(root) if root is not None else None,
                  evidence=ev, rain_mm=rain)
    if not usable:
        return Verdict(**common, verdict="no_sensor",
                       reason="the sensor sent no readings around this watering")
    re_ = by.get(root) if by.get(root, {}).get("rise") is not None else usable[-1]
    if re_["before"] is not None and re_["full"] is not None and re_["before"] >= re_["full"]:
        return Verdict(**common, verdict="not_needed", reason="already_full")
    if rain is not None and rain >= rules.rain_mm:
        return Verdict(**common, verdict="not_needed", reason="rain")
    depths = fd.depths()
    if len(depths) >= 3:
        deep = by[depths[-1]] if depths[-1] in by else None
        if deep and deep["rise"] is not None and deep["rise"] >= rules.rise_points \
                and deep["peak"] is not None and deep["full"] is not None \
                and deep["peak"] > deep["full"]:
            return Verdict(**common, verdict="too_deep", reason="deepest_above_full")
    if re_["rise"] >= rules.rise_points:
        return Verdict(**common, verdict="reached_roots", reason="root_rose")
    top = usable[0]
    if len(usable) > 1 and top is not re_ and top["rise"] >= rules.rise_points:
        return Verdict(**common, verdict="shallow", reason="only_top_rose")
    return Verdict(**common, verdict="no_trace", reason="no_rise")


def judge_all(ws: list[Watering], fields: dict[str, FieldData], rules: Rules) -> list[Verdict]:
    out = []
    for i, w in enumerate(sorted(ws, key=lambda x: (x.field, x.ts))):
        out.append(judge(w, fields.get(w.field), rules, i))
    _suggest(out)
    return out


def _suggest(vs: list[Verdict]) -> None:
    """Right amount next time: median m3 of this field's waterings that reached the roots."""
    good = defaultdict(list)
    for v in vs:
        if v.verdict == "reached_roots" and v.m3:
            good[v.field].append(v.m3)
    for v in vs:
        g = good.get(v.field, [])
        if len(g) >= 2:
            v.suggestion_m3 = _r(statistics.median(g), 0)


# ---------------------------------------------------------------- data checks


def sensor_checks(fields: dict[str, FieldData], rules: Rules) -> list[dict]:
    out = []
    for f, fd in fields.items():
        for d, s in fd.soil.items():
            bad = [v for v in s.v if v < 0 or v > 100]
            if bad:
                out.append({"field": f, "depth": depth_label(d), "kind": "out_of_range",
                            "count": len(bad)})
            run_start, best = 0, None
            for i in range(1, len(s.v) + 1):
                if i == len(s.v) or s.v[i] != s.v[run_start]:
                    hours = (s.t[i - 1] - s.t[run_start]).total_seconds() / 3600
                    if i - run_start >= 4 and hours >= rules.stuck_hours and \
                            (best is None or hours > best[2]):
                        best = (run_start, i - 1, hours)
                    run_start = i
            if best:
                a, b, h = best
                out.append({"field": f, "depth": depth_label(d), "kind": "stuck",
                            "value": _r(s.v[a]), "hours": _r(h, 0),
                            "from": s.t[a].astimezone(ATHENS).isoformat(timespec="minutes"),
                            "to": s.t[b].astimezone(ATHENS).isoformat(timespec="minutes")})
            gaps = [(s.t[i] - s.t[i - 1]).total_seconds() / 3600 for i in range(1, len(s.t))]
            if gaps and max(gaps) >= 24:
                k = max(range(len(gaps)), key=gaps.__getitem__)
                out.append({"field": f, "depth": depth_label(d), "kind": "gap",
                            "hours": _r(max(gaps), 0),
                            "from": s.t[k].astimezone(ATHENS).isoformat(timespec="minutes")})
    return out


def unlogged_rises(fields: dict[str, FieldData], ws: list[Watering], rules: Rules) -> list[dict]:
    """Days the root-zone soil got wetter with no logged watering and no rain."""
    logged = defaultdict(set)
    for w in ws:
        d = w.ts.astimezone(ATHENS).date()
        for k in (-1, 0, 1):
            logged[w.field].add(d + timedelta(days=k))
    out = []
    for f, fd in fields.items():
        root = fd.root_depth(rules)
        if root is None:
            continue
        s = fd.soil[root]
        daily = defaultdict(list)
        for t, v in zip(s.t, s.v):
            daily[t.astimezone(ATHENS).date()].append(v)
        days = sorted(daily)
        for a, b in zip(days, days[1:]):
            if (b - a).days != 1 or b in logged[f]:
                continue
            rise = max(daily[b]) - min(daily[a])
            if rise < rules.rise_points:
                continue
            if fd.rain is not None and len(fd.rain):
                t_b = datetime(b.year, b.month, b.day, tzinfo=ATHENS)
                if fd.rain.total(t_b - timedelta(hours=24), t_b + timedelta(hours=24)) >= 1.0:
                    continue
            out.append({"field": f, "date": b.isoformat(), "rise": _r(rise),
                        "depth": depth_label(root)})
    return out


def duplicate_waterings(ws: list[Watering]) -> list[dict]:
    seen, dup = set(), []
    for w in ws:
        k = (w.field, w.ts, w.m3)
        if k in seen:
            dup.append({"field": w.field, "date": w.ts.date().isoformat(), "m3": w.m3})
        seen.add(k)
    return dup


# ---------------------------------------------------------------- season & overview


def seasons(vs: list[Verdict], ys: list[YieldRec]) -> list[dict]:
    ymap = {(y.field, y.year): y for y in ys}
    groups = defaultdict(list)
    for v in vs:
        groups[(v.field, v.year)].append(v)
    keys = set(groups) | set(ymap)
    rows = []
    for f, yr in sorted(keys):
        g = groups.get((f, yr), [])
        y = ymap.get((f, yr))
        total = sum(v.m3 or 0 for v in g)
        wasted = sum(v.m3 or 0 for v in g if v.verdict in WASTED)
        counts = {k: sum(1 for v in g if v.verdict == k) for k in VERDICTS}
        kg = None
        if y:
            kg = y.total_kg
            if kg is None and y.per_stremma_kg is not None and y.area_stremma:
                kg = y.per_stremma_kg * y.area_stremma
        rows.append({
            "field": f, "year": yr, "waterings": len(g), "m3_total": _r(total, 0),
            "m3_wasted": _r(wasted, 0), "counts": counts,
            "crop": y.crop if y else None, "area_stremma": _r(y.area_stremma) if y else None,
            "yield_per_stremma_kg": _r(y.per_stremma_kg, 0) if y else None,
            "yield_kg": _r(kg, 0),
            "m3_per_stremma": _r(total / y.area_stremma) if (y and y.area_stremma and total) else None,
            "kg_per_m3": _r(kg / total, 2) if (kg and total) else None,
        })
    # peer comparison inside the same crop and year
    peers = defaultdict(list)
    for r in rows:
        if r["kg_per_m3"] is not None and r["crop"]:
            peers[(r["crop"].lower(), r["year"])].append(r)
    for grp in peers.values():
        grp.sort(key=lambda r: -r["kg_per_m3"])
        for i, r in enumerate(grp):
            r["peer_rank"] = i + 1
            r["peer_count"] = len(grp)
            r["peer_median_kg_per_m3"] = _r(statistics.median(x["kg_per_m3"] for x in grp), 2)
    return rows


def fix_list(vs: list[Verdict], checks: list[dict], unlogged: list[dict]) -> list[dict]:
    items = []
    nt = defaultdict(list)
    for v in vs:
        if v.verdict == "no_trace":
            nt[(v.field, v.year)].append(v)
    for (f, yr), g in nt.items():
        if len(g) >= 2:
            items.append({"field": f, "kind": "repeated_no_trace", "year": yr, "count": len(g),
                          "m3": _r(sum(v.m3 or 0 for v in g), 0),
                          "dates": [v.date for v in g][:8]})
    for c in checks:
        if c["kind"] in ("stuck", "out_of_range"):
            items.append(c)
    per_field = defaultdict(list)
    for u in unlogged:
        per_field[u["field"]].append(u)
    for f, g in per_field.items():
        items.append({"field": f, "kind": "unlogged_water", "count": len(g),
                      "dates": [u["date"] for u in g][:8]})
    order = {"repeated_no_trace": 0, "stuck": 1, "out_of_range": 2, "unlogged_water": 3}
    items.sort(key=lambda x: (order.get(x["kind"], 9), -(x.get("count") or x.get("hours") or 0)))
    return items


def overview(vs: list[Verdict], rows: list[dict]) -> dict:
    judged = [v for v in vs if v.verdict != "no_sensor"]
    wasted = [v for v in judged if v.verdict in WASTED]
    years = sorted({v.year for v in vs})
    worst = None
    by_field = defaultdict(lambda: {"no_trace": 0, "m3_wasted": 0.0})
    for v in judged:
        if v.verdict == "no_trace":
            by_field[(v.field, v.year)]["no_trace"] += 1
        if v.verdict in WASTED:
            by_field[(v.field, v.year)]["m3_wasted"] += v.m3 or 0
    if by_field:
        (wf, wy), wv = max(by_field.items(), key=lambda kv: (kv[1]["no_trace"], kv[1]["m3_wasted"]))
        worst = {"field": wf, "year": wy, "no_trace": wv["no_trace"],
                 "m3_wasted": _r(wv["m3_wasted"], 0)}
    return {
        "waterings_logged": len(vs),
        "waterings_judged": len(judged),
        "fields": len({v.field for v in vs}),
        "fields_judged": len({v.field for v in judged}),
        "years": [years[0], years[-1]] if years else None,
        "wasted_count": len(wasted),
        "m3_wasted": _r(sum(v.m3 or 0 for v in wasted), 0),
        "m3_judged": _r(sum(v.m3 or 0 for v in judged), 0),
        "counts": {k: sum(1 for v in vs if v.verdict == k) for k in VERDICTS},
        "worst": worst,
    }


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
