"""Loads the pilot data through the Connector and keeps the computed results in memory."""
from __future__ import annotations

import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta

from . import connector, engine, normalize
from .config import Settings


class State:
    def __init__(self, settings: Settings):
        self.s = settings
        self.rules = engine.Rules(
            rise_points=settings.rise_points, rain_mm=settings.rain_mm,
            window_after_h=settings.window_after_h, window_before_h=settings.window_before_h,
            stuck_hours=settings.stuck_hours)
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
            for src in (self.s.irrigation, self.s.yields, self.s.weather):
                data, rep = connector.fetch(src, self.s)
                rows[src.key] = data
                self.reports[src.key] = rep.public()
            rows["sensors"], self.reports["sensors"] = self._fetch_sensors()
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
        self.refine = {"status": "running", "done": 0, "total": len(todo), "changed": 0, "errors": 0}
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
            hourly, rain = [], 0.0
            for x in rows:
                m = x.get("measurements") or {}
                t = datetime.fromisoformat(str(x.get("timestamp")).replace("Z", "+00:00"))
                if m.get("WATERMARK") is not None and 0 <= m["WATERMARK"] <= 250:
                    hourly.append((t, float(m["WATERMARK"])))
                if m.get("RAINMM") and d0 - timedelta(days=1) <= t < d0 + timedelta(days=2):
                    rain += float(m["RAINMM"])
            nv = engine.rejudge_hourly(v, hourly, round(rain, 1) if rows else None, self.rules)
            return nv

        try:
            with ThreadPoolExecutor(max_workers=self.s.refine_workers) as ex:
                for nv in ex.map(one, todo):
                    old = self.by_id.get(nv.id)
                    if old is not None and old.verdict != nv.verdict:
                        self.refine["changed"] += 1
                    with self.lock:
                        self.by_id[nv.id] = nv
                    self.refine["done"] += 1
            with self.lock:
                self.verdicts = [self.by_id.get(v.id, v) for v in self.verdicts]
                engine._suggest(self.verdicts)
                self.seasons = engine.seasons(self.verdicts, self.yields, engine.budgets(self.irrigation_raw))
                self.fix = engine.fix_list(self.verdicts, self.checks, self.unlogged)
                ov = engine.overview(self.verdicts, self.seasons)
                ov.update({k: self.overview.get(k) for k in ("readings", "sensor_fields", "duplicates")})
                self.overview = ov
            self.refine["status"] = "done"
        except Exception as e:
            self.refine["status"] = f"error: {e}"
        finally:
            client.close()

    def _fetch_sensors(self):
        """One request range per season (all fields at once), daily means."""
        src = self.s.sensors
        all_rows: list = []
        rep_total = {"dataset": "sensors", "endpoint": src.endpoint, "ok": src.configured, "rows": 0,
                     "pages": 0, "total_reported": 0, "seconds": 0.0, "error": "" if src.configured
                     else "not configured", "truncated": False, "sample": [], "meta": {}, "seasons": []}
        if not src.configured:
            return [], rep_total
        a, b = self.s.sensor_years
        for y in range(a, b + 1):
            extra = {"start": f"{y}-{self.s.season_from}T00:00:00.000Z",
                     "end": f"{y}-{self.s.season_to}T00:00:00.000Z"}
            data, rep = connector.fetch(src, self.s, extra=extra)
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
            self.overview["sensor_fields"] = len([f for f, d in fields.items() if d.soil])
            self.overview["duplicates"] = len(self.dups)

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
