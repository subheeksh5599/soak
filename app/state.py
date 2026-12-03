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
            for src in (self.s.irrigation, self.s.yields, self.s.sensors, self.s.weather):
                data, rep = connector.fetch(src, self.s)
                rows[src.key] = data
                self.reports[src.key] = rep.public()
                self.raw_samples[src.key] = rep.sample
            missing = [k for k in ("irrigation", "sensors") if not getattr(self.s, k).configured]
            if missing:
                self.status, self.error = "unconfigured", f"no Connector endpoint/token for: {', '.join(missing)}"
                return
            failed = [k for k in ("irrigation", "sensors") if not self.reports[k]["ok"]]
            if failed:
                self.status = "error"
                self.error = "; ".join(f"{k}: {self.reports[k]['error']}" for k in failed)
                return
            ws = normalize.waterings(rows.get("irrigation", []), fmap.get("irrigation"))
            ys = normalize.yields(rows.get("yields", []), fmap.get("yields"))
            rd = normalize.sensor_readings(rows.get("sensors", []), fmap.get("sensors"))
            rd += normalize.sensor_readings(rows.get("weather", []), fmap.get("weather"))
            self.compute(ws, ys, rd)
            self.loaded_at = time.time()
            self.status = "ready"
        except Exception as e:  # keep the service up and show the reason
            self.status, self.error = "error", f"{type(e).__name__}: {e}"

    def compute(self, ws, ys, readings) -> None:
        fields = engine.build_fields(readings, self.rules)
        verdicts = engine.judge_all(ws, fields, self.rules)
        checks = engine.sensor_checks(fields, self.rules)
        unlogged = engine.unlogged_rises(fields, ws, self.rules)
        seasons = engine.seasons(verdicts, ys)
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
            if fd.soil:
                agg[f]  # fields with sensors but no logged watering still show up
        out = []
        for f, a in agg.items():
            fd = self.fields.get(f)
            out.append({"field": f, "waterings": a["waterings"], "judged": a["judged"],
                        "wasted_m3": round(a["wasted_m3"]), "no_trace": a["no_trace"],
                        "years": sorted(a["years"]),
                        "depths": [engine.depth_label(d) for d in fd.depths()] if fd else [],
                        "has_rain": bool(fd and fd.rain is not None and len(fd.rain))})
        out.sort(key=lambda x: (-x["judged"], x["field"]))
        return out

    def series(self, f: str, year: int | None = None) -> dict:
        """Daily means per depth + daily rain, for the chart next to the verdicts."""
        fd = self.fields.get(f)
        if not fd:
            return {"depths": {}, "rain": [], "points": {}}
        out = {"depths": {}, "rain": [], "points": {}}
        for d in fd.depths():
            s = fd.soil[d]
            daily = defaultdict(list)
            for t, v in zip(s.t, s.v):
                lt = t.astimezone(engine.ATHENS)
                if year and lt.year != year:
                    continue
                daily[lt.date().isoformat()].append(v)
            out["depths"][engine.depth_label(d)] = [
                [k, round(sum(v) / len(v), 2)] for k, v in sorted(daily.items())]
            out["points"][engine.depth_label(d)] = {k: round(v, 1) for k, v in fd.points[d].items()}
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
        if fd:
            t0 = datetime.fromisoformat(v.ts)
            a, b = t0 - timedelta(days=2), t0 + timedelta(days=3)
            detail["window"] = {
                engine.depth_label(d): [[t.astimezone(engine.ATHENS).isoformat(timespec="minutes"), x]
                                        for t, x in zip(*fd.soil[d].window(a, b))]
                for d in fd.depths()}
            if fd.rain is not None:
                detail["window_rain"] = [[t.astimezone(engine.ATHENS).isoformat(timespec="minutes"), x]
                                         for t, x in zip(*fd.rain.window(a, b)) if x > 0]
            detail["window_start"] = t0.astimezone(engine.ATHENS).isoformat(timespec="minutes")
        return detail
