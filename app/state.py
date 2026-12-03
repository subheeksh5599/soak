"""Loads the pilot data through the Connector and keeps the computed results in memory."""
from __future__ import annotations

import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from . import connector, engine, normalize, weather
from .config import Settings


class State:
    def __init__(self, settings: Settings):
        self.s = settings
        self.rules = engine.Rules(
            rise_points=settings.rise_points, rain_mm=settings.rain_mm,
            window_after_h=settings.window_after_h, window_before_h=settings.window_before_h,
            stuck_hours=settings.stuck_hours,
            wet_cbar=settings.wet_cbar, dry_cbar=settings.dry_cbar, drop_cbar=settings.drop_cbar,
            drop_frac=settings.drop_frac, max_cbar=settings.max_cbar,
            at_limit_count=settings.at_limit_count)
        self.lock = threading.Lock()
        self.status = "idle"
        self.error = ""
        self.loaded_at: float | None = None
        self.reports: dict[str, dict] = {}
        self.raw_samples: dict[str, list] = {}
        self.fields: dict[str, engine.FieldData] = {}
        self.waterings: list = []
        self.yields: list = []
        self.verdicts: list[engine.Verdict] = []
        self.by_id: dict[str, engine.Verdict] = {}
        self.seasons: list[dict] = []
        self.checks: list[dict] = []
        self.unlogged: list[dict] = []
        self.dups: list[dict] = []
        self.fix: list[dict] = []
        self.overview: dict = {}
        self.refine = {"status": "idle", "done": 0, "total": 0, "changed": 0, "errors": 0}
        self.irrigation_raw: list = []
        self.labels: dict[str, dict] = {}
        self._readings: list = []
        self.prefecture: dict[str, str] = {}   # field id -> prefecture name from the sensor API
        self.no_prefecture: set[str] = set()   # fields the sensor API could not place in a prefecture
        self.public_rain: dict[str, list] = {}  # prefecture key -> [(utc, mm), ...] (Open-Meteo)

    # ------------------------------------------------------------ loading

    def refresh_async(self) -> bool:
        if self.status == "loading":
            return False
        threading.Thread(target=self.refresh, daemon=True).start()
        return True

    def refresh(self) -> None:
        self.status, self.error = "loading", ""
        fmap = self.s.field_map
        try:
            rows = {}
            for src in (self.s.irrigation, self.s.yields):
                data, rep = connector.fetch(src, self.s)
                rows[src.key] = data
                self.reports[src.key] = rep.public()
            rows["sensors"], self.reports["sensors"] = self._fetch_sensors()
            if self.s.weather.configured:   # a weather dataset through the Connector, if one is ever given
                rows["weather"], rep = connector.fetch(self.s.weather, self.s)
                self.reports["weather"] = rep.public()
            else:
                self.public_rain, self.reports["weather"] = self._fetch_public_rain()
            missing = [k for k in ("irrigation", "sensors") if not getattr(self.s, k).configured]
            if missing:
                self.status, self.error = "unconfigured", f"no Connector endpoint/token for: {', '.join(missing)}"
                return
            failed = [k for k in ("irrigation", "sensors") if not self.reports[k]["ok"]]
            if failed:
                self.status = "error"
                self.error = "; ".join(f"{k}: {self.reports[k]['error']}" for k in failed)
                return
            self.irrigation_raw = rows.get("irrigation", [])
            self.labels = {}
            for x in self.irrigation_raw + rows.get("yields", []):
                fid = x.get("fieldId")
                if fid and fid not in self.labels:
                    self.labels[str(fid)] = {"label": x.get("fieldUuid") or str(fid), "crop": x.get("normalizedCrop"),
                                             "crop_local": x.get("crop"), "project": x.get("dbProject")}
            ws = normalize.waterings(rows.get("irrigation", []), fmap.get("irrigation"))
            ys = normalize.yields(rows.get("yields", []), fmap.get("yields"))
            rd = normalize.sensor_readings(rows.get("sensors", []), fmap.get("sensors"))
            rd += normalize.sensor_readings(rows.get("weather", []), fmap.get("weather"))
            if self.s.rain_daily_mean and self.s.sensors.params.get("interval") == "1d":
                # daily buckets hold the mean of hourly rain, so the day's total is 24x
                rd = [normalize.Reading(r.field, r.ts, r.kind, r.depth_cm, r.value * 24.0, r.name)
                      if r.kind == "rain" else r for r in rd]
            self._readings = rd
            self.compute(ws, ys, rd)
            self._count_rain_sources()
            self.loaded_at = time.time()
            self.status = "ready"
            if self.s.hourly_refine:
                threading.Thread(target=self.refine_hourly, daemon=True).start()
        except Exception as e:  # keep the service up and show the reason
            self.status, self.error = "error", f"{type(e).__name__}: {e}"

    def refine_hourly(self) -> None:
        """Re-check every judged watering against hourly tension for its own 4-day window."""
        from concurrent.futures import ThreadPoolExecutor

        import httpx

        src = self.s.sensors
        todo = [v for v in self.verdicts if v.evidence and v.evidence[0].get("unit") == "cbar"
                and v.evidence[0].get("before") is not None]
        self.refine = {"status": "running", "done": 0, "total": len(todo), "changed": 0, "errors": 0,
                       # every watering that had a soil tension reading before it, judged or not:
                       # the daily pass may already have set some aside (sensor at its limit)
                       "note": "re-checks every watering with a soil tension reading before it, "
                               "including ones the daily pass could not judge",
                       "daily_verdicts": dict(Counter(v.verdict for v in todo)),
                       "hourly_verdicts": {}, "transitions": {}}
        client = httpx.Client(timeout=self.s.timeout_s)

        def one(v):
            d0 = datetime.fromisoformat(v.ts)
            params = {"field_id": v.field, "measurements": "WATERMARK,RAINMM",
                      "start": (d0 - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                      "end": (d0 + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z")}
            try:
                r = client.get(src.endpoint, params=params, headers={"Authorization": src.token})
                r.raise_for_status()
                rows = r.json().get("data") or []
            except Exception:
                self.refine["errors"] += 1
                return v
            hourly, rain, gauge = [], 0.0, False
            for x in rows:
                m = x.get("measurements") or {}
                t = datetime.fromisoformat(str(x.get("timestamp")).replace("Z", "+00:00"))
                if m.get("WATERMARK") is not None and 0 <= m["WATERMARK"] <= 250:
                    hourly.append((t, float(m["WATERMARK"])))
                if m.get("RAINMM") is not None and d0 - timedelta(days=1) <= t < d0 + timedelta(days=2):
                    gauge = True
                    rain += float(m["RAINMM"])
            # the field's own gauge wins when it reported in this window; otherwise the daily
            # verdict's rain (gauge or Open-Meteo, with its source) is kept
            nv = engine.rejudge_hourly(v, hourly, round(rain, 1) if gauge else None, self.rules,
                                       weather.FIELD_GAUGE if gauge else None)
            return nv

        try:
            with ThreadPoolExecutor(max_workers=self.s.refine_workers) as ex:
                for nv in ex.map(one, todo):
                    old = self.by_id.get(nv.id)
                    hv = self.refine["hourly_verdicts"]
                    hv[nv.verdict] = hv.get(nv.verdict, 0) + 1
                    if old is not None and old.verdict != nv.verdict:
                        self.refine["changed"] += 1
                        k = f"{old.verdict}->{nv.verdict}"
                        self.refine["transitions"][k] = self.refine["transitions"].get(k, 0) + 1
                    with self.lock:
                        self.by_id[nv.id] = nv
                    self.refine["done"] += 1
            with self.lock:
                self.verdicts = [self.by_id.get(v.id, v) for v in self.verdicts]
                engine._suggest(self.verdicts)
                engine.cause_hints(self.verdicts)   # the hourly re-check can move waterings in or out of no_trace
                self.seasons = engine.seasons(self.verdicts, self.yields, engine.budgets(self.irrigation_raw))
                self.fix = engine.fix_list(self.verdicts, self.checks, self.unlogged)
                ov = engine.overview(self.verdicts, self.seasons)
                ov.update({k: self.overview.get(k) for k in ("readings", "sensor_fields", "duplicates")})
                self.overview = ov
            self._count_rain_sources()
            self.refine["status"] = "done"
        except Exception as e:
            self.refine["status"] = f"error: {e}"
        finally:
            client.close()

    def _fetch_public_rain(self) -> tuple[dict, dict]:
        """Open-Meteo archive rain at each prefecture's capital (cached on disk). Never invents rain."""
        base = {"dataset": "weather", "endpoint": weather.ARCHIVE_URL, "ok": False, "rows": 0, "pages": 0,
                "total_reported": None, "seconds": 0.0, "truncated": False, "sample": [],
                "source": "Open-Meteo Historical Weather API (ERA5 reanalysis), hourly precipitation at "
                          "each prefecture's capital town; used only when the field's own rain gauge "
                          "has no reading around a watering"}
        if not self.s.public_rain:
            return {}, dict(base, error="disabled (SOAK_PUBLIC_RAIN=0)", prefectures_covered=[],
                            prefectures_missing=[], meta={})
        names = set(self.prefecture.values())
        try:
            data, rep = weather.load_rain(names, timeout=self.s.timeout_s)
        except Exception as e:  # report it; verdicts just fall back to the field gauge only
            return {}, dict(base, error=f"{type(e).__name__}: {e}", prefectures_covered=[],
                            prefectures_missing=sorted(names), meta={})
        meta = rep.get("meta") or {}
        covered = {k: weather.town(k) for k in data}
        no_pref = len(self.no_prefecture - set(self.prefecture))
        missing = sorted(set(meta.get("prefectures_failed", [])) | set(meta.get("prefectures_unmapped", [])))
        if no_pref:
            missing.append(f"{no_pref} fields with no prefecture from the sensor API")
        rep.update(source=base["source"], prefectures_covered=[f"{k} ({t})" for k, t in sorted(covered.items())],
                   prefectures_missing=missing,
                   fields_with_prefecture=len(self.prefecture),
                   fields_covered=sum(1 for p in self.prefecture.values()
                                      if (c := weather.capital_for(p)) and c[0] in data))
        return data, rep

    def _count_rain_sources(self) -> None:
        """How many judged waterings cite each rain source (shown in /api/status under weather)."""
        rep = self.reports.get("weather")
        if rep is None:
            return
        gauge = public = none = public_rain_verdicts = 0
        for v in self.verdicts:
            if v.verdict == "no_sensor":
                continue
            if v.rain_source == weather.FIELD_GAUGE:
                gauge += 1
            elif v.rain_source:
                public += 1
                if v.verdict == "not_needed" and v.reason == "rain":
                    public_rain_verdicts += 1
            else:
                none += 1
        rep["citations"] = {"field_rain_gauge": gauge, "open_meteo": public, "no_rain_data": none,
                            "not_needed_because_of_public_rain": public_rain_verdicts}

    def _fetch_sensors(self):
        """One request range per season (all fields at once), daily means."""
        src = self.s.sensors
        all_rows: list = []
        self.prefecture, self.no_prefecture = {}, set()

        def grab(meta: dict) -> None:  # meta.sources[] = {field_id, prefecture: {slug, name}, ...}
            for x in meta.get("sources") or []:
                p = x.get("prefecture") if isinstance(x, dict) else None
                name = (p.get("name") or p.get("slug")) if isinstance(p, dict) else p
                if x.get("field_id") and name:
                    self.prefecture[str(x["field_id"])] = str(name)
                elif x.get("field_id"):
                    self.no_prefecture.add(str(x["field_id"]))

        rep_total = {"dataset": "sensors", "endpoint": src.endpoint, "ok": src.configured, "rows": 0,
                     "pages": 0, "total_reported": 0, "seconds": 0.0, "error": "" if src.configured
                     else "not configured", "truncated": False, "sample": [], "meta": {}, "seasons": []}
        if not src.configured:
            return [], rep_total
        a, b = self.s.sensor_years
        for y in range(a, b + 1):
            extra = {"start": f"{y}-{self.s.season_from}T00:00:00.000Z",
                     "end": f"{y}-{self.s.season_to}T00:00:00.000Z"}
            data, rep = connector.fetch(src, self.s, extra=extra, on_meta=grab)
            r = rep.public()
            rep_total["pages"] += r["pages"]
            rep_total["seconds"] += r["seconds"]
            rep_total["rows"] += r["rows"]
            rep_total["total_reported"] += r["total_reported"] or 0
            rep_total["seasons"].append({"year": y, "rows": r["rows"], "ok": r["ok"], "error": r["error"],
                                         "fields": (r["meta"] or {}).get("fieldsWithDataInRange")})
            if not rep_total["sample"] and r["sample"]:
                rep_total["sample"], rep_total["meta"] = r["sample"], r["meta"]
            if not r["ok"]:
                rep_total["error"] = f"{y}: {r['error']}"
            all_rows.extend(data)
        rep_total["ok"] = any(x["ok"] for x in rep_total["seasons"])
        rep_total["seconds"] = round(rep_total["seconds"], 2)
        return all_rows, rep_total

    def compute(self, ws, ys, readings) -> None:
        fields = engine.build_fields(readings, self.rules)
        self._attach_public_rain(fields)
        verdicts = engine.judge_all(ws, fields, self.rules)
        checks = engine.sensor_checks(fields, self.rules)
        unlogged = engine.unlogged_rises(fields, ws, self.rules)
        seasons = engine.seasons(verdicts, ys, engine.budgets(getattr(self, "irrigation_raw", [])))
        with self.lock:
            self.fields, self.waterings, self.yields = fields, ws, ys
            self.verdicts = verdicts
            self.by_id = {v.id: v for v in verdicts}
            self.checks, self.unlogged = checks, unlogged
            self.dups = engine.duplicate_waterings(ws)
            self.seasons = seasons
            self.fix = engine.fix_list(verdicts, checks, unlogged)
            self.overview = engine.overview(verdicts, seasons)
            self.overview["readings"] = len(readings)
            self.overview["sensor_fields"] = len([f for f, d in fields.items() if d.soil or d.tension is not None])
            self.overview["duplicates"] = len(self.dups)

    def _attach_public_rain(self, fields: dict) -> None:
        """Give every field its prefecture capital's Open-Meteo rain as the fallback source."""
        if not self.public_rain:
            return
        series: dict[str, engine.Series] = {}
        for f, fd in fields.items():
            c = weather.capital_for(self.prefecture.get(f))
            if not c or c[0] not in self.public_rain:
                continue
            if c[0] not in series:
                series[c[0]] = engine.Series(self.public_rain[c[0]])
            fd.public_rain = series[c[0]]
            fd.public_rain_source = weather.source_label(c[0])
            fd.public_rain_town = weather.town(c[0])

    # ------------------------------------------------------------ views

    def field_list(self) -> list[dict]:
        agg = defaultdict(lambda: {"waterings": 0, "judged": 0, "wasted_m3": 0.0,
                                   "no_trace": 0, "years": set()})
        for v in self.verdicts:
            a = agg[v.field]
            a["waterings"] += 1
            a["years"].add(v.year)
            if v.verdict != "no_sensor":
                a["judged"] += 1
            if v.verdict in engine.WASTED:
                a["wasted_m3"] += v.m3 or 0
            if v.verdict == "no_trace":
                a["no_trace"] += 1
        for f, fd in self.fields.items():
            if fd.soil or fd.tension is not None:
                agg[f]  # fields with sensors but no logged watering still show up
        out = []
        for f, a in agg.items():
            fd = self.fields.get(f)
            lab = self.labels.get(f, {})
            out.append({"field": f, "label": lab.get("label", f), "crop": lab.get("crop"),
                        "has_sensor": bool(fd and (fd.soil or fd.tension is not None)),
                        "waterings": a["waterings"], "judged": a["judged"],
                        "wasted_m3": round(a["wasted_m3"]), "no_trace": a["no_trace"],
                        "years": sorted(a["years"]),
                        "depths": ([engine.depth_label(d) for d in fd.depths()] or
                                   (["root zone (cbar)"] if fd.tension is not None else [])) if fd else [],
                        "has_rain": bool(fd and fd.rain is not None and len(fd.rain))})
        out.sort(key=lambda x: (-x["judged"], x["field"]))
        return out

    def series(self, f: str, year: int | None = None) -> dict:
        """Daily means per depth + daily rain, for the chart next to the verdicts."""
        fd = self.fields.get(f)
        if not fd:
            return {"depths": {}, "rain": [], "points": {}}
        out = {"depths": {}, "rain": [], "points": {}}
        series = [(engine.depth_label(d), fd.soil[d], d) for d in fd.depths()]
        if fd.tension is not None:
            series.append(("tension", fd.tension, None))
            out["unit"] = "cbar"
            out["points"]["tension"] = {"wet": self.rules.wet_cbar, "dry": self.rules.dry_cbar}
        for label, s, key in series:
            daily = defaultdict(list)
            for t, v in zip(s.t, s.v):
                lt = t.astimezone(engine.ATHENS)
                if year and lt.year != year:
                    continue
                daily[lt.date().isoformat()].append(v)
            out["depths"][label] = [[k, round(sum(v) / len(v), 2)] for k, v in sorted(daily.items())]
            if key is not None:
                out["points"][label] = {k: round(v, 1) for k, v in fd.points[key].items()}
        if fd.rain is not None:
            daily = defaultdict(float)
            for t, v in zip(fd.rain.t, fd.rain.v):
                lt = t.astimezone(engine.ATHENS)
                if year and lt.year != year:
                    continue
                daily[lt.date().isoformat()] += v
            out["rain"] = [[k, round(v, 1)] for k, v in sorted(daily.items()) if v > 0]
        return out

    def watering_detail(self, vid: str) -> dict | None:
        v = self.by_id.get(vid)
        if not v:
            return None
        fd = self.fields.get(v.field)
        detail = v.public()
        detail["field_label"] = self.labels.get(v.field, {}).get("label", v.field)
        detail["crop"] = self.labels.get(v.field, {}).get("crop")
        if fd:
            t0 = datetime.fromisoformat(v.ts)
            a, b = t0 - timedelta(days=2), t0 + timedelta(days=3)
            detail["window"] = {
                engine.depth_label(d): [[t.astimezone(engine.ATHENS).isoformat(timespec="minutes"), x]
                                        for t, x in zip(*fd.soil[d].window(a, b))]
                for d in fd.depths()}
            if fd.tension is not None:
                detail["window"]["tension"] = [[t.astimezone(engine.ATHENS).isoformat(timespec="minutes"), x]
                                               for t, x in zip(*fd.tension.window(a, b))]
            if fd.rain is not None:
                detail["window_rain"] = [[t.astimezone(engine.ATHENS).isoformat(timespec="minutes"), x]
                                         for t, x in zip(*fd.rain.window(a, b)) if x > 0]
            detail["window_start"] = t0.astimezone(engine.ATHENS).isoformat(timespec="minutes")
        return detail
