"""Turns raw records of unknown shape into three plain record types.

The Greek pilot shares each dataset "in its own format". This module finds the field ID,
time, volume and measurement columns by name, and can be overridden with SOAK_FIELD_MAP.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Iterable

# ---------------------------------------------------------------- records


@dataclass(frozen=True)
class Reading:
    field: str
    ts: datetime
    kind: str            # "soil" (% water) | "tension" (cbar, lower = wetter) | "rain" (mm)
    depth_cm: float | None
    value: float         # soil: % volumetric; rain: mm
    name: str            # original measurement name


@dataclass(frozen=True)
class Watering:
    field: str
    ts: datetime         # start of the day when only a date is logged
    has_time: bool
    m3: float | None
    year: int
    ref: str             # short pointer to the source row


@dataclass(frozen=True)
class YieldRec:
    field: str
    year: int
    crop: str
    area_stremma: float | None
    per_stremma_kg: float | None
    total_kg: float | None


# ---------------------------------------------------------------- helpers

FIELD_KEYS = ("field_id", "fieldid", "field", "field_code", "fieldcode", "parcel_id", "parcel",
              "plot_id", "plot", "entity_id", "entityid", "station_id", "device_field")
TIME_KEYS = ("timestamp", "time", "datetime", "date_time", "ts", "observed_at", "date",
             "measured_at", "event_date", "irrigation_date", "start", "start_time")
VALUE_KEYS = ("value", "measurement_value", "val", "reading", "measured_value")
NAME_KEYS = ("measurement_type", "measurementtype", "measurement", "type", "variable",
             "parameter", "sensor_type", "metric", "name")
UNIT_KEYS = ("unit", "units", "uom")
SKIP_NUMERIC = re.compile(r"(^|_)(id|lat|lon|lng|latitude|longitude|year|page|x|y|code|alt|altitude)$")


def norm_key(k: str) -> str:
    k = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(k).strip())  # fieldId -> field_Id
    return re.sub(r"[^a-z0-9]+", "_", k.lower()).strip("_")


def flatten(rec: dict, prefix: str = "") -> dict:
    out: dict[str, Any] = {}
    for k, v in rec.items():
        nk = norm_key(f"{prefix}_{k}" if prefix else k)
        if isinstance(v, dict):
            out.update(flatten(v, nk))
        else:
            out[nk] = v
    return out


def pick(rec: dict, keys: Iterable[str], override: str | None = None):
    if override:
        o = norm_key(override)
        if o in rec:
            return rec[o]
    for k in keys:
        if k in rec and rec[k] not in (None, ""):
            return rec[k]
    return None


def to_float(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    s = str(v).strip().replace("\u202f", "").replace(" ", "")
    if s.count(",") == 1 and "." not in s:
        s = s.replace(",", ".")
    try:
        x = float(s)
    except ValueError:
        return None
    return x if math.isfinite(x) else None   # "nan" / "inf" strings are not readings


def to_time(v) -> tuple[datetime | None, bool]:
    """Return (UTC datetime, has_time)."""
    if v is None or v == "":
        return None, False
    if isinstance(v, (int, float)):
        x = float(v)
        if x > 1e11:
            x /= 1000.0
        return datetime.fromtimestamp(x, tz=timezone.utc), True
    s = str(v).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        d = date.fromisoformat(s)
        return datetime(d.year, d.month, d.day, tzinfo=timezone.utc), False
    m = re.fullmatch(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", s)
    if m:
        d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        return datetime(d.year, d.month, d.day, tzinfo=timezone.utc), False
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None, False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc), True


def field_id(v) -> str | None:
    if v is None or v == "":
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


DEPTH_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(cm|mm|m)?(?![a-z])")


def classify(name: str) -> tuple[str | None, float | None]:
    """Map a measurement name to ("soil"|"rain"|None, depth_cm)."""
    n = norm_key(name)
    kind = None
    if "watermark" in n or "tension" in n or "matric" in n:
        return "tension", None
    if any(t in n for t in ("rain", "precip")):
        kind = "rain"
    elif ("soil" in n and any(t in n for t in ("moist", "water", "vwc", "humid"))) or \
            re.search(r"(^|_)(vwc|swc|sm)(_|\d|$)", n) or "soil_moisture" in n:
        kind = "soil"
    if kind != "soil":
        return kind, None
    depth = None
    # depth from the raw name: norm_key turns "0.3 m" into "0_3_m", which would read as 3 m
    for num, unit in DEPTH_RE.findall(re.sub(r"[_\s]+", " ", str(name).lower())):
        val = float(num)
        if unit == "mm":
            val /= 10.0
        elif unit == "m":
            val *= 100.0
        depth = val
    return kind, depth


# ---------------------------------------------------------------- sensors


def sensor_readings(rows: list[dict], fmap: dict | None = None) -> list[Reading]:
    fmap = fmap or {}
    out: list[Reading] = []
    for raw in rows:
        r = flatten(raw)
        fid = field_id(pick(r, FIELD_KEYS, fmap.get("field")))
        ts, _ = to_time(pick(r, TIME_KEYS, fmap.get("time")))
        if fid is None or ts is None:
            continue
        name = pick(r, NAME_KEYS, fmap.get("measurement"))
        val = to_float(pick(r, VALUE_KEYS, fmap.get("value")))
        if name is not None and val is not None:
            unit = str(pick(r, UNIT_KEYS) or "")
            kind, depth = classify(f"{name} {unit}")
            if kind:
                out.append(Reading(fid, ts, kind, depth, val, str(name)))
            continue
        for k, v in r.items():           # wide layout: one column per measurement
            if SKIP_NUMERIC.search(k) or k in TIME_KEYS or k in FIELD_KEYS:
                continue
            fv = to_float(v) if not isinstance(v, str) or re.fullmatch(r"-?[\d.,]+", v.strip()) else None
            if fv is None:
                continue
            kind, depth = classify(k)
            if kind:
                out.append(Reading(fid, ts, kind, depth, fv, k))
    return _soil_to_percent(out)


def _soil_to_percent(rs: list[Reading]) -> list[Reading]:
    """Fractions (0-1) become percent, per measurement name."""
    by_name: dict[str, float] = {}
    for x in rs:
        if x.kind == "soil":
            by_name[x.name] = max(by_name.get(x.name, 0.0), x.value)
    frac = {n for n, mx in by_name.items() if 0 < mx <= 1.0}
    if not frac:
        return rs
    return [Reading(x.field, x.ts, x.kind, x.depth_cm, x.value * 100.0, x.name)
            if x.kind == "soil" and x.name in frac else x for x in rs]


# ---------------------------------------------------------------- irrigation

VOLUME_KEYS = ("allocated_water_m3", "water_m3", "volume_m3", "m3", "allocated_volume",
               "allocated_water", "water_volume", "volume", "water", "quantity", "amount")
EVENT_LIST_KEYS = ("irrigation_events", "events", "irrigations", "irrigation_dates", "dates")


def _volume(r: dict, fmap: dict) -> float | None:
    if fmap.get("volume"):
        return to_float(r.get(norm_key(fmap["volume"])))
    for k in VOLUME_KEYS:
        if k in r and to_float(r[k]) is not None:
            return to_float(r[k])
    for k, v in r.items():
        if ("m3" in k or "volume" in k or "water" in k) and to_float(v) is not None \
                and not isinstance(v, bool):
            return to_float(v)
    return None


def waterings(rows: list[dict], fmap: dict | None = None) -> list[Watering]:
    fmap = fmap or {}
    out: list[Watering] = []
    for i, raw in enumerate(rows):
        events = None
        for k in EVENT_LIST_KEYS:
            if isinstance(raw.get(k), list):
                events = raw[k]
                break
        top = flatten({k: v for k, v in raw.items() if not isinstance(v, list)})
        fid = field_id(pick(top, FIELD_KEYS, fmap.get("field")))
        if events is not None:
            for j, ev in enumerate(events):
                evr = flatten(ev) if isinstance(ev, dict) else {"date": ev}
                f2 = field_id(pick(evr, FIELD_KEYS, fmap.get("field"))) or fid
                ts, has_t = to_time(pick(evr, TIME_KEYS, fmap.get("time")))
                if f2 is None or ts is None:
                    continue
                vol = _volume(evr, fmap)
                out.append(Watering(f2, ts, has_t, vol, ts.year, f"row {i}, event {j}"))
            continue
        ts, has_t = to_time(pick(top, TIME_KEYS, fmap.get("time")))
        if fid is None or ts is None:
            continue
        out.append(Watering(fid, ts, has_t, _volume(top, fmap), ts.year, f"row {i}"))
    return out


# ---------------------------------------------------------------- yield

def yields(rows: list[dict], fmap: dict | None = None) -> list[YieldRec]:
    fmap = fmap or {}
    out: list[YieldRec] = []
    for raw in rows:
        r = flatten(raw)
        fid = field_id(pick(r, FIELD_KEYS, fmap.get("field")))
        yr = to_float(pick(r, ("year", "season", "harvest_year", "crop_year")))
        if yr is None:
            ts, _ = to_time(pick(r, TIME_KEYS))
            yr = ts.year if ts else None
        if fid is None or yr is None:
            continue
        crop = str(pick(r, ("normalized_crop", "crop_type", "crop", "cultivation", "crop_name", "species")) or "")
        area = to_float(pick(r, ("field_area", "area_stremma", "area_stremmata", "area", "stremma",
                                 "stremmata")))
        per = to_float(pick(r, ("yield_per_stremma", "yield_kg_per_stremma", "yield_per_stremma_kg",
                                "kg_per_stremma", "yield_stremma")))
        tot = to_float(pick(r, ("total_yield", "total_yield_kg", "yield_kg", "total_kg", "yield")))
        out.append(YieldRec(fid, int(yr), crop, area, per, tot))
    return out
