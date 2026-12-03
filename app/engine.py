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
from .weather import FIELD_GAUGE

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
    # soil water tension (cbar, lower = wetter), daily means
    wet_cbar: float = 10.0        # at or below: soil already wet, watering not needed
    max_cbar: float = 199.0       # Watermark readings at/above this are pinned at the sensor's limit
    dry_cbar: float = 30.0        # usual "time to water" level for most soils
    drop_cbar: float = 3.0        # tension must fall at least this much ...
    drop_frac: float = 0.2        # ... and by this share of the reading before
    at_limit_count: int = 7       # this many root-zone days at max_cbar flags the sensor as pinned

    def public(self) -> dict:
        return {
            "rise_points": self.rise_points,
            "rain_mm": self.rain_mm,
            "window_after_h": self.window_after_h,
            "window_before_h": self.window_before_h,
            "stuck_hours": self.stuck_hours,
            "already wet at": f"{self.wet_cbar:g} cbar or less",
            "dry at": f"{self.dry_cbar:g} cbar or more",
            "watering reached the roots if tension fell by": f"{self.drop_cbar:g} cbar and {self.drop_frac:.0%}",
            "sensor": "Watermark soil water tension, daily mean (lower = wetter)",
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
    tension: Series | None = None
    public_rain: Series | None = None      # Open-Meteo archive at the prefecture capital
    public_rain_source: str | None = None  # its citation, e.g. "Open-Meteo archive at Larisa (prefecture capital)"
    public_rain_town: str | None = None

    def rain_between(self, a: datetime, b: datetime) -> tuple[float | None, str | None, str | None]:
        """(mm, source, town): the field's own gauge if it has readings in [a, b], else public rain.

        Never invents rain: no readings from either source gives (None, None, None).
        """
        if self.rain is not None and len(self.rain):
            ts, vs = self.rain.window(a, b)
            if ts:
                return _r(sum(vs)), FIELD_GAUGE, None
        if self.public_rain is not None and len(self.public_rain):
            ts, vs = self.public_rain.window(a, b)
            if ts:
                return _r(sum(vs)), self.public_rain_source, self.public_rain_town
        return None, None, None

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
    tension = defaultdict(list)
    for r in readings:
        if r.kind == "tension":
            if 0 <= r.value <= 250:
                tension[r.field].append((r.ts, r.value))
            continue
        if r.kind == "soil":
            key = r.depth_cm if r.depth_cm is not None else r.name
            soil[r.field][key].append((r.ts, r.value))
        elif r.kind == "rain":
            rain[r.field].append((r.ts, r.value))
    out: dict[str, FieldData] = {}
    for f in set(soil) | set(rain) | set(tension):
        fd = FieldData()
        if f in tension:
            fd.tension = Series(tension[f])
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
    resolution: str = "daily"     # "hourly" once re-checked against hourly readings
    rain_source: str | None = None  # "field rain gauge" | "Open-Meteo archive at <town> (prefecture capital)"
    rain_town: str | None = None    # set when the rain came from the public archive
    cause_hint: str | None = None   # no_trace only: "sensor_works" | "check_sensor_first" | "unknown"
    roots_same_season: int | None = None  # no_trace only: waterings on this field-season that reached the roots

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
    if fd is not None and fd.tension is not None and not fd.soil:
        return judge_tension(w, fd, rules, base)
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
    rain, rain_src, rain_town = fd.rain_between(t0 - timedelta(hours=24), t0 + after_span)
    root = fd.root_depth(rules)
    by = {e["key"]: e for e in ev}
    usable = [e for e in ev if e["rise"] is not None]
    for e in ev:
        e.pop("key")
    common: dict[str, Any] = dict(**base, root_depth=depth_label(root) if root is not None else None,
                  evidence=ev, rain_mm=rain, rain_source=rain_src, rain_town=rain_town)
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


def judge_tension(w: Watering, fd: FieldData, rules: Rules, base: dict) -> Verdict:
    """Daily soil water tension: the day before vs the lowest value over the watering day and next two."""
    assert fd.tension is not None
    day0 = datetime(w.ts.year, w.ts.month, w.ts.day, tzinfo=timezone.utc)
    s = fd.tension
    b = s.last_before(day0, timedelta(days=2))
    ts, vs = s.window(day0, day0 + timedelta(days=3), right_closed=False)
    rain, rain_src, rain_town = fd.rain_between(day0 - timedelta(days=1),
                                                day0 + timedelta(days=2) - timedelta(seconds=1))
    ev = [{"depth": "root zone", "unit": "cbar", "before": _r(b[1]) if b else None,
           "peak": _r(min(vs)) if vs else None, "rise": None,
           "full": rules.wet_cbar, "refill": rules.dry_cbar}]
    if b and vs:
        ev[0]["rise"] = _r(b[1] - min(vs))
    common: dict[str, Any] = dict(**base, root_depth="root zone", evidence=ev, rain_mm=rain,
                                  rain_source=rain_src, rain_town=rain_town)
    if not b or not vs:
        return Verdict(**common, verdict="no_sensor", reason="the sensor sent no readings around this watering")
    before, after = b[1], min(vs)
    if before >= rules.max_cbar and after >= rules.max_cbar:
        return Verdict(**common, verdict="no_sensor", reason="sensor_at_limit")
    if rain is not None and rain >= rules.rain_mm:
        return Verdict(**common, verdict="not_needed", reason="rain")
    if before <= rules.wet_cbar:
        return Verdict(**common, verdict="not_needed", reason="already_wet")
    if before - after >= max(rules.drop_cbar, rules.drop_frac * before):
        return Verdict(**common, verdict="reached_roots", reason="tension_fell")
    return Verdict(**common, verdict="no_trace", reason="no_drop")


def rejudge_hourly(v: Verdict, hourly: list[tuple[datetime, float]], rain_mm: float | None,
                   rules: Rules, rain_source: str | None = None) -> Verdict:
    """Re-judge one watering from hourly tension (3-hour rolling median against single-hour spikes)."""
    pts = sorted(hourly)
    if len(pts) < 6:
        return v
    vals = [x[1] for x in pts]
    smooth = [statistics.median(vals[max(0, i - 1):i + 2]) for i in range(len(vals))]
    day0 = datetime.fromisoformat(v.ts)
    before = [sv for (t, _), sv in zip(pts, smooth) if day0 - timedelta(hours=24) <= t < day0]
    after = [(t, sv) for (t, _), sv in zip(pts, smooth) if day0 <= t < day0 + timedelta(days=3)]
    if not before or not after:
        return v
    b = before[-1]
    t_min, a = min(after, key=lambda x: x[1])
    ev = [dict(v.evidence[0], before=_r(b), peak=_r(a), rise=_r(b - a))]
    base = {k: getattr(v, k) for k in ("id", "field", "ts", "date", "time", "year", "m3", "ref", "suggestion_m3")}
    if rain_mm is not None:   # hourly gauge readings for this window
        rain_kw = dict(rain_mm=rain_mm, rain_source=rain_source or FIELD_GAUGE, rain_town=None)
    else:                     # keep the daily figure and its source (gauge or public archive)
        rain_kw = dict(rain_mm=v.rain_mm, rain_source=v.rain_source, rain_town=v.rain_town)
    common: dict[str, Any] = dict(**base, root_depth="root zone", evidence=ev, **rain_kw)
    if b >= rules.max_cbar and a >= rules.max_cbar:
        out = Verdict(**common, verdict="no_sensor", reason="sensor_at_limit")
    elif common["rain_mm"] is not None and common["rain_mm"] >= rules.rain_mm:
        out = Verdict(**common, verdict="not_needed", reason="rain")
    elif b <= rules.wet_cbar:
        out = Verdict(**common, verdict="not_needed", reason="already_wet")
    elif b - a >= max(rules.drop_cbar, rules.drop_frac * b):
        out = Verdict(**common, verdict="reached_roots", reason="tension_fell")
    else:
        out = Verdict(**common, verdict="no_trace", reason="no_drop")
    out.resolution = "hourly"
    return out


def judge_all(ws: list[Watering], fields: dict[str, FieldData], rules: Rules) -> list[Verdict]:
    out = []
    for i, w in enumerate(sorted(ws, key=lambda x: (x.field, x.ts))):
        out.append(judge(w, fields.get(w.field), rules, i))
    _suggest(out)
    cause_hints(out)
    return out


NO_SIGN_HINTS = ("sensor_works", "check_sensor_first", "unknown")


def no_sign_hint(roots: int, no_trace: int) -> str:
    """Next step for a 'no sign in the soil' watering, from its field-season's other verdicts.

    roots: judged waterings on the same field and season that reached the roots;
    no_trace: no-sign waterings on the same field and season (this one included).
    """
    if roots >= 1:
        return "sensor_works"       # the sensor saw water arrive that season, so it works
    if no_trace >= 2:
        return "check_sensor_first"  # nothing reached the roots all season: suspect the sensor
    return "unknown"


def cause_hints(vs: list[Verdict]) -> None:
    """Set cause_hint and roots_same_season on every no_trace verdict (others get None)."""
    roots: dict[tuple, int] = defaultdict(int)
    nt: dict[tuple, int] = defaultdict(int)
    for v in vs:
        if v.verdict == "reached_roots":
            roots[(v.field, v.year)] += 1
        elif v.verdict == "no_trace":
            nt[(v.field, v.year)] += 1
    for v in vs:
        if v.verdict == "no_trace":
            k = (v.field, v.year)
            v.cause_hint, v.roots_same_season = no_sign_hint(roots[k], nt[k]), roots[k]
        else:
            v.cause_hint, v.roots_same_season = None, None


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
        series = dict(fd.soil)
        if fd.tension is not None:
            series["root zone"] = fd.tension
        for d, s in series.items():
            bad = [v for v in s.v if v < 0 or v > (250 if d == "root zone" else 100)]
            if bad:
                out.append({"field": f, "depth": depth_label(d), "kind": "out_of_range",
                            "count": len(bad)})
            run_start, best = 0, None
            for i in range(1, len(s.v) + 1):
                if i == len(s.v) or s.v[i] != s.v[run_start]:
                    if s.v[run_start] >= rules.max_cbar and d == "root zone":
                        run_start = i
                        continue
                    hours = (s.t[i - 1] - s.t[run_start]).total_seconds() / 3600
                    if i - run_start >= 4 and hours >= max(rules.stuck_hours, 72) and \
                            (best is None or hours > best[2]):
                        best = (run_start, i - 1, hours)
                    run_start = i
            if best:
                a, b, h = best
                out.append({"field": f, "depth": depth_label(d), "kind": "stuck",
                            "value": _r(s.v[a]), "hours": _r(h, 0),
                            "from": s.t[a].astimezone(ATHENS).isoformat(timespec="minutes"),
                            "to": s.t[b].astimezone(ATHENS).isoformat(timespec="minutes")})
            if d == "root zone":
                pinned = sum(1 for v in s.v if v >= rules.max_cbar)
                if pinned >= rules.at_limit_count:
                    out.append({"field": f, "depth": d, "kind": "at_limit", "count": pinned,
                                "share": _r(pinned / len(s.v) * 100, 0)})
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
        if root is None and fd.tension is None:
            continue
        if fd.tension is not None and not fd.soil:
            tv = fd.tension
            for i in range(1, len(tv.t)):
                a_t, b_t = tv.t[i - 1], tv.t[i]
                d_b = b_t.astimezone(ATHENS).date()
                if (b_t - a_t) > timedelta(days=1, hours=1) or d_b in logged[f]:
                    continue
                drop = tv.v[i - 1] - tv.v[i]
                if tv.v[i - 1] <= rules.wet_cbar or drop < max(rules.drop_cbar * 2, rules.drop_frac * tv.v[i - 1] * 1.5):
                    continue
                if fd.rain is not None and len(fd.rain) and \
                        fd.rain.total(a_t - timedelta(days=1), b_t + timedelta(days=1)) >= 1.0:
                    continue
                out.append({"field": f, "date": d_b.isoformat(), "rise": _r(drop), "depth": "root zone"})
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


def budgets(raw: list[dict]) -> dict[tuple[str, int], dict]:
    """Season water budget from the irrigation planning records themselves.

    Crop need = (crop evapotranspiration - effective rain) / irrigation efficiency, in mm.
    1 mm over 1 stremma (1,000 m2) = 1 m3, so need_m3 = need_mm x area.
    """
    out: dict[tuple[str, int], dict] = {}
    for x in raw:
        f, yr = x.get("fieldId") or x.get("field_id"), x.get("year")
        t = x.get("seasonalTotals") or {}
        area, eff = x.get("areaStremma"), x.get("efficiency")
        rec = {"status": x.get("status"), "reason": x.get("reason"), "season_start": x.get("seasonStart"),
               "season_end": x.get("seasonEnd"), "etc_mm": t.get("etcMm"), "eff_rain_mm": t.get("effectiveRainMm"),
               "rain_mm": t.get("rainMm"), "efficiency": eff, "allocated_m3": t.get("volumeM3"),
               "target_events": x.get("targetEventCount"), "need_m3": None, "over_pct": None,
               "area_flag": bool(x.get("areaDiscrepancy"))}
        if (x.get("status") == "complete" and area and eff and t.get("etcMm") is not None
                and t.get("effectiveRainMm") is not None and t.get("volumeM3") is not None):
            need_mm = max(0.0, (t["etcMm"] - t["effectiveRainMm"]) / eff)
            rec["need_m3"] = _r(need_mm * area, 0)
            if need_mm * area > 0:
                rec["over_pct"] = _r((t["volumeM3"] / (need_mm * area) - 1) * 100, 0)
        if f is not None and yr is not None:
            out[(str(f), int(yr))] = rec
    return out


def seasons(vs: list[Verdict], ys: list[YieldRec], bud: dict | None = None) -> list[dict]:
    bud = bud or {}
    ymap = {(y.field, y.year): y for y in ys}
    groups = defaultdict(list)
    for v in vs:
        groups[(v.field, v.year)].append(v)
    keys = set(groups) | set(ymap) | set(bud)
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
            "m3_no_sign_or_not_needed": _r(wasted, 0), "counts": counts,
            "crop": y.crop if y else None, "area_stremma": _r(y.area_stremma) if y else None,
            "yield_per_stremma_kg": _r(y.per_stremma_kg, 0) if y else None,
            "yield_kg": _r(kg, 0),
            "m3_per_stremma": _r(total / y.area_stremma) if (y and y.area_stremma and total) else None,
            "kg_per_m3": _r(kg / total, 2) if (kg and total) else None,
            "budget": bud.get((f, yr)),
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
    roots = defaultdict(int)
    for v in vs:
        if v.verdict == "reached_roots":
            roots[(v.field, v.year)] += 1
    for (f, yr), g in nt.items():
        if len(g) >= 2:
            items.append({"field": f, "kind": "repeated_no_trace", "year": yr, "count": len(g),
                          "m3": _r(sum(v.m3 or 0 for v in g), 0),
                          "dates": [v.date for v in g][:8],
                          "hint": no_sign_hint(roots[(f, yr)], len(g)),
                          "roots_same_season": roots[(f, yr)]})
    for c in checks:
        if c["kind"] in ("stuck", "out_of_range", "at_limit"):
            items.append(c)
    per_field = defaultdict(list)
    for u in unlogged:
        per_field[u["field"]].append(u)
    for f, g in per_field.items():
        items.append({"field": f, "kind": "unlogged_water", "count": len(g),
                      "dates": [u["date"] for u in g][:8]})
    order = {"repeated_no_trace": 0, "at_limit": 1, "stuck": 2, "out_of_range": 3, "unlogged_water": 4}
    items.sort(key=lambda x: (order.get(x["kind"], 9), -(x.get("count") or x.get("hours") or 0)))
    return items


def overview(vs: list[Verdict], rows: list[dict]) -> dict:
    judged = [v for v in vs if v.verdict != "no_sensor"]
    wasted = [v for v in judged if v.verdict in WASTED]
    years = sorted({v.year for v in vs})
    worst = None
    by_field = defaultdict(lambda: {"no_trace": 0, "m3_no_sign": 0.0})
    for v in judged:
        if v.verdict == "no_trace":
            by_field[(v.field, v.year)]["no_trace"] += 1
        if v.verdict in WASTED:
            by_field[(v.field, v.year)]["m3_no_sign"] += v.m3 or 0
    if by_field:
        (wf, wy), wv = max(by_field.items(), key=lambda kv: (kv[1]["no_trace"], kv[1]["m3_no_sign"]))
        worst = {"field": wf, "year": wy, "no_trace": wv["no_trace"],
                 "m3_no_sign": _r(wv["m3_no_sign"], 0)}
    return {
        "waterings_logged": len(vs),
        "waterings_judged": len(judged),
        "fields": len({v.field for v in vs}),
        "fields_judged": len({v.field for v in judged}),
        "years": [years[0], years[-1]] if years else None,
        # planned allocations, not metered water: "no sign in the soil" plus "not needed"
        "no_sign_or_not_needed_count": len(wasted),
        "m3_no_sign_or_not_needed": _r(sum(v.m3 or 0 for v in wasted), 0),
        "m3_no_sign": _r(sum(v.m3 or 0 for v in judged if v.verdict == "no_trace"), 0),
        "m3_judged": _r(sum(v.m3 or 0 for v in judged), 0),
        "counts": {k: sum(1 for v in vs if v.verdict == k) for k in VERDICTS},
        "worst": worst,
        "unjudged": unjudged(vs),
        "no_sign_hints": {h: sum(1 for v in vs if v.verdict == "no_trace" and v.cause_hint == h)
                          for h in NO_SIGN_HINTS},
    }


UNJUDGED_REASONS = {
    "no soil sensor on this field": "no_sensor_on_field",
    "the sensor sent no readings around this watering": "no_readings",
    "sensor_at_limit": "sensor_at_limit",
}


def unjudged(vs: list[Verdict]) -> dict:
    """Waterings that could not be judged, counted by why."""
    out = {"total": 0, "no_sensor_on_field": 0, "no_readings": 0, "sensor_at_limit": 0, "other": 0}
    for v in vs:
        if v.verdict == "no_sensor":
            out["total"] += 1
            out[UNJUDGED_REASONS.get(v.reason, "other")] += 1
    return out


def advice(row: dict, vs: list[Verdict], wet_cbar: float) -> dict | None:
    """Next-season plan for one field-season with a budget. Every number is computed here.

    row: a season row from seasons(); vs: verdicts (any; filtered to this field and year).
    """
    bud = row.get("budget")
    if not bud:
        return None
    f, yr = row["field"], row["year"]
    g = sorted((v for v in vs if v.field == f and v.year == yr), key=lambda v: v.ts)
    out: dict[str, Any] = {"field": f, "year": yr, "need_m3": bud.get("need_m3"),
                           "allocated_m3": bud.get("allocated_m3"), "over_pct": bud.get("over_pct"),
                           "allocation": None, "under_pct": None}
    op = bud.get("over_pct")
    if op is not None and bud.get("need_m3") is not None and bud.get("allocated_m3") is not None:
        if op > 10:
            out["allocation"] = "over"
        elif op < -10:
            out["allocation"] = "under"
            out["under_pct"] = -op
        else:
            out["allocation"] = "matched"
    no_sign = [v for v in g if v.verdict == "no_trace"]
    out["no_sign_count"] = len(no_sign)
    out["no_sign_dates"] = [v.date for v in no_sign[:3]]
    roots = sum(1 for v in g if v.verdict == "reached_roots")
    out["roots_same_season"] = roots
    out["no_sign_hint"] = no_sign_hint(roots, len(no_sign)) if no_sign else None
    wet = [v for v in g if v.verdict == "not_needed" and v.reason in ("already_wet", "already_full")]
    out["wet_count"] = len(wet)
    out["wet_cbar"] = wet_cbar
    rain = [v for v in g if v.verdict == "not_needed" and v.reason == "rain"]
    out["rain_count"] = len(rain)
    srcs: dict[tuple, int] = {}
    for v in rain:
        k = (v.rain_source, v.rain_town)
        srcs[k] = srcs.get(k, 0) + 1
    out["rain_sources"] = [{"rain_source": s, "rain_town": t, "count": n}
                           for (s, t), n in sorted(srcs.items(), key=lambda kv: -kv[1]) if s]
    return out


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
