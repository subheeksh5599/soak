"""Public rain from the Open-Meteo Historical Weather API, one point per prefecture.

The Greek sensor dataset gives each field a prefecture (meta.sources[].prefecture) but no
coordinates, so Soak takes the rain at the prefecture's capital town. Open-Meteo's archive
(ERA5-Land / ERA5 reanalysis, roughly a 10 km grid at best) is free and needs no key:
https://open-meteo.com/en/docs/historical-weather-api

Results are cached in <project>/.cache/ so a restart does not refetch. Nothing is invented:
if a request fails the prefecture simply has no public rain and the error is reported.
"""
from __future__ import annotations

import json
import os
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
ATHENS = ZoneInfo("Europe/Athens")
CACHE_DIR = Path(os.environ.get("SOAK_CACHE_DIR") or Path(__file__).resolve().parent.parent / ".cache")
CACHE_FILE = CACHE_DIR / "open-meteo-rain.json"
START, END = "2020-01-01", "2025-12-31"
FIELD_GAUGE = "field rain gauge"

# Prefecture -> capital town (lat, lon, WGS84, town centre). Keys are the names as the sensor
# API returns them ("N. LARISAS" = Nomos Larisas), plus Greek spellings for safety.
# Coordinates: Wikipedia / GeoNames entries for each town (rounded to 4 decimals).
CAPITALS: dict[str, tuple[str, float, float]] = {
    "LARISAS": ("Larisa", 39.6390, 22.4191),          # GeoNames 258576
    "PELLAS": ("Edessa", 40.8020, 22.0475),           # GeoNames 736928
    "LAKONIAS": ("Sparti", 37.0745, 22.4303),         # GeoNames 253394
    "IMATHIAS": ("Veroia", 40.5234, 22.2028),         # GeoNames 732651 (Veria)
    "DRAMAS": ("Drama", 41.1500, 24.1467),            # GeoNames 736083
    "AGIO OROS": ("Karyes", 40.2550, 24.2445),        # Mount Athos administrative centre
    "MAGNISIAS": ("Volos", 39.3622, 22.9425),         # GeoNames 251833
    "FLORINAS": ("Florina", 40.7820, 21.4098),        # GeoNames 736229
    "THESSALONIKIS": ("Thessaloniki", 40.6401, 22.9444),  # GeoNames 734077
    "EVVIAS": ("Chalkida", 38.4636, 23.5994),         # GeoNames 264371 (Chalkis)
    "FTHIOTIDAS": ("Lamia", 38.8990, 22.4340),        # GeoNames 258620
    "PIERIAS": ("Katerini", 40.2719, 22.5025),        # GeoNames 735861
    "KOZANIS": ("Kozani", 40.3007, 21.7887),          # GeoNames 735563
    "KARDITSAS": ("Karditsa", 39.3653, 21.9214),      # GeoNames 261779
}
GREEK_ALIASES = {
    "ΛΑΡΙΣΑΣ": "LARISAS", "ΛΑΡΙΣΗΣ": "LARISAS", "ΠΕΛΛΑΣ": "PELLAS", "ΛΑΚΩΝΙΑΣ": "LAKONIAS",
    "ΗΜΑΘΙΑΣ": "IMATHIAS", "ΔΡΑΜΑΣ": "DRAMAS", "ΑΓΙΟ ΟΡΟΣ": "AGIO OROS", "ΑΓΙΟΝ ΟΡΟΣ": "AGIO OROS",
    "ΜΑΓΝΗΣΙΑΣ": "MAGNISIAS", "ΦΛΩΡΙΝΑΣ": "FLORINAS", "ΘΕΣΣΑΛΟΝΙΚΗΣ": "THESSALONIKIS",
    "ΕΥΒΟΙΑΣ": "EVVIAS", "ΦΘΙΩΤΙΔΑΣ": "FTHIOTIDAS", "ΠΙΕΡΙΑΣ": "PIERIAS", "ΚΟΖΑΝΗΣ": "KOZANIS",
    "ΚΑΡΔΙΤΣΑΣ": "KARDITSAS",
}


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").upper().strip()


def capital_for(name: str | None) -> tuple[str, str, float, float] | None:
    """('LARISAS', 'Larisa', lat, lon) for 'N. LARISAS', 'n-larisas', 'Ν. Λαρίσης' ...; else None."""
    if not name:
        return None
    s = _plain(name).replace("-", " ").replace("_", " ")
    for pre in ("N. ", "N ", "Ν. ", "Ν ", "NOMOS ", "ΝΟΜΟΣ "):
        if s.startswith(pre):
            s = s[len(pre):]
    s = " ".join(s.split())
    s = GREEK_ALIASES.get(s, s)
    if s in CAPITALS:
        return (s, *CAPITALS[s])
    return None


def source_label(key: str) -> str:
    """The citation attached to every rain figure taken from the archive."""
    return f"Open-Meteo archive at {CAPITALS[key][0]} (prefecture capital)"


def town(key: str) -> str:
    return CAPITALS[key][0]


def _load_cache() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _save_cache(c: dict) -> None:
    """Best effort: a read-only disk only means the next start fetches again."""
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(c))
        tmp.replace(CACHE_FILE)
    except OSError:
        pass


def _fetch_one(client: httpx.Client, lat: float, lon: float) -> tuple[list[str], list]:
    """Hourly precipitation (mm in the preceding hour), local Athens time; chunked by year."""
    times, vals = [], []
    for y in range(int(START[:4]), int(END[:4]) + 1):
        r = client.get(ARCHIVE_URL, params={
            "latitude": lat, "longitude": lon, "start_date": f"{y}-01-01", "end_date": f"{y}-12-31",
            "hourly": "precipitation", "timezone": "Europe/Athens"})
        r.raise_for_status()
        h = r.json().get("hourly") or {}
        times += h.get("time") or []
        vals += h.get("precipitation") or []
    return times, vals


def load_rain(prefectures: set[str], timeout: float = 60.0) -> tuple[dict, dict]:
    """Return ({prefecture key: [(utc datetime, mm), ...]}, report). Uses and fills the cache."""
    t0 = time.monotonic()
    wanted, unknown = {}, sorted({p for p in prefectures if p and not capital_for(p)})
    for p in prefectures:
        c = capital_for(p)
        if c:
            wanted[c[0]] = c
    cache, errors, fetched, rows = _load_cache(), {}, 0, 0
    out: dict[str, list] = {}
    client = httpx.Client(timeout=timeout)
    try:
        for key, (_, town, lat, lon) in sorted(wanted.items()):
            ent = cache.get(key)
            if not (ent and ent.get("lat") == lat and ent.get("lon") == lon
                    and ent.get("start") == START and ent.get("end") == END and ent.get("time")):
                for attempt in range(3):
                    try:
                        tm, vs = _fetch_one(client, lat, lon)
                        ent = {"town": town, "lat": lat, "lon": lon, "start": START, "end": END,
                               "time": tm, "precipitation": vs, "fetched_at": time.time()}
                        cache[key] = ent
                        fetched += 1
                        errors.pop(key, None)
                        break
                    except (httpx.HTTPError, ValueError) as e:
                        msg = getattr(getattr(e, "response", None), "text", "") or str(e)
                        errors[key] = f"{type(e).__name__}: {msg[:160]}"
                        ent = None
                        if attempt < 2:
                            time.sleep(2 * (attempt + 1))
            if not ent:
                continue
            pts = []
            for t, v in zip(ent["time"], ent["precipitation"]):
                if v is None:
                    continue
                lt = datetime.fromisoformat(t).replace(tzinfo=ATHENS)
                pts.append((lt.astimezone(timezone.utc), float(v)))
            out[key] = pts
            rows += len(pts)
        if fetched:
            _save_cache(cache)
    finally:
        client.close()
    rep = {
        "dataset": "weather", "endpoint": ARCHIVE_URL, "ok": bool(out), "rows": rows,
        "pages": fetched * (int(END[:4]) - int(START[:4]) + 1), "total_reported": rows,
        "seconds": round(time.monotonic() - t0, 2),
        "error": "; ".join(f"{k}: {v}" for k, v in errors.items()) if errors else
                 ("" if out else "no prefecture could be mapped to coordinates"),
        "truncated": False, "sample": [],
        "meta": {
            "source": "Open-Meteo Historical Weather API (ERA5 reanalysis), hourly precipitation, "
                      "at each prefecture's capital town; ~10 km grid, not a field measurement",
            "range": f"{START}..{END}", "timezone": "Europe/Athens",
            "prefectures_covered": sorted(out), "prefectures_failed": sorted(errors),
            "prefectures_unmapped": unknown,
            "points": {k: {"town": wanted[k][1], "lat": wanted[k][2], "lon": wanted[k][3]} for k in sorted(out)},
            "from_cache": len(out) - fetched, "fetched_now": fetched,
            "used_when": "a watering has no RAINMM reading from the field's own gauge in its window",
            "citation": 'every rain figure carries rain_source: "field rain gauge" or '
                        '"Open-Meteo archive at <town> (prefecture capital)"',
        },
    }
    return out, rep
