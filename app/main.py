"""Soak HTTP service: JSON API + one page."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, engine, words
from .state import State

STATIC = Path(__file__).parent / "static"
DASH = STATIC / "dashboard"
LANDING = STATIC / "landing"

settings = config.load()
state = State(settings)
writer = words.Writer(settings.llm_base_url, settings.llm_api_key, settings.llm_model)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    state.refresh_async()
    yield


app = FastAPI(title="Soak", lifespan=lifespan)


def _lang(lang: str | None) -> str:
    return lang if lang in words.LANGS else settings.default_lang


def _need_ready():
    if state.status != "ready":
        raise HTTPException(503, detail={"status": state.status, "error": state.error})


@app.get("/dashboard")
def dashboard_redirect():
    return RedirectResponse("/dashboard/", status_code=301)


@app.get("/healthz")
def healthz():
    return {"ok": True, "status": state.status}


@app.get("/api/status")
def status():
    return {
        "status": state.status,
        "error": state.error,
        "loaded_at": state.loaded_at,
        "sources": {k: {kk: vv for kk, vv in r.items() if kk != "sample"}
                    for k, r in state.reports.items()},
        "configured": {s.key: s.configured for s in
                       (settings.irrigation, settings.sensors, settings.yields, settings.weather)},
        "rules": state.rules.public(),
        "refine": state.refine,
        "writer": {"enabled": writer.enabled, "model": settings.llm_model if writer.enabled else None,
                   **writer.stats},
        "languages": words.LANGS,
    }


@app.post("/api/refresh")
def refresh():
    return {"started": state.refresh_async(), "status": state.status}


@app.get("/api/raw/{dataset}")
def raw(dataset: str):
    """First records exactly as the Connector returned them (for the 'data coming through' view)."""
    if dataset not in state.reports:
        raise HTTPException(404)
    return state.reports[dataset]


@app.get("/api/overview")
def overview(lang: str | None = None):
    _need_ready()
    ov = dict(state.overview)
    if ov.get("worst"):
        ov["worst"] = dict(ov["worst"], label=state.labels.get(ov["worst"]["field"], {}).get("label"))
    fix = [dict(f, label=state.labels.get(f["field"], {}).get("label", f["field"])) for f in state.fix[:12]]
    buds = [s["budget"] for s in state.seasons if s.get("budget") and s["budget"].get("over_pct") is not None]
    ov["budget"] = {
        "seasons": len(buds),
        "over_10": sum(1 for b in buds if b["over_pct"] > 10),
        "allocated_m3": round(sum(b["allocated_m3"] for b in buds)),
        "need_m3": round(sum(b["need_m3"] for b in buds)),
    }
    ov["refine"] = state.refine
    return {"overview": ov, "labels": {k: v[_lang(lang)] for k, v in words.LABEL.items()},
            "fix": fix, "duplicates": state.dups[:20]}


@app.get("/api/fields")
def fields():
    _need_ready()
    return state.field_list()


@app.get("/api/field/{field_id}")
def field(field_id: str, lang: str | None = None, year: int | None = None):
    _need_ready()
    lg = _lang(lang)
    vs = [v.public() for v in state.verdicts if v.field == field_id and (not year or v.year == year)]
    lab = state.labels.get(field_id, {})
    for v in vs:
        v["field_label"] = lab.get("label", field_id)
        v["label"] = words.LABEL[v["verdict"]][lg]
        v["sentence"] = words.template(v, lg)
    return {
        "field": field_id,
        "label": lab.get("label", field_id),
        "crop": lab.get("crop"),
        "crop_local": lab.get("crop_local"),
        "verdicts": vs,
        "seasons": [s for s in state.seasons if s["field"] == field_id],
        "series": state.series(field_id, year),
        "checks": [c for c in state.checks if c["field"] == field_id],
        "unlogged": [u for u in state.unlogged if u["field"] == field_id][:30],
    }


@app.get("/api/watering/{vid}")
def watering(vid: str, lang: str | None = None):
    _need_ready()
    d = state.watering_detail(vid)
    if not d:
        raise HTTPException(404)
    lg = _lang(lang)
    d["label"] = words.LABEL[d["verdict"]][lg]
    d["words"] = writer.sentence({k: d[k] for k in (
        "id", "field", "field_label", "date", "time", "m3", "verdict", "reason", "root_depth", "evidence",
        "rain_mm", "suggestion_m3")}, lg)
    d["template"] = words.template(d, lg)
    return d


@app.get("/api/seasons")
def seasons():
    _need_ready()
    return [dict(s, label=state.labels.get(s["field"], {}).get("label", s["field"])) for s in state.seasons]


class Ask(BaseModel):
    question: str
    lang: str | None = None
    field: str | None = None


@app.post("/api/ask")
def ask(q: Ask):
    _need_ready()
    lg = _lang(q.lang)
    vs = [v for v in state.verdicts if not q.field or v.field == q.field]
    facts = {
        "overview": state.overview,
        "seasons": [s for s in state.seasons if not q.field or s["field"] == q.field][:80],
        "fix_list": state.fix[:20],
        "waterings": [{k: v.public()[k] for k in ("field", "date", "m3", "verdict", "reason",
                                                   "rain_mm", "suggestion_m3")}
                      for v in vs if v.verdict != "no_sensor"][:250],
        "verdict_meaning": {k: words.LABEL[k]["en"] for k in engine.VERDICTS},
        "units": {"stremma": "1 stremma = 1,000 m2", "m3_per_mm_per_stremma": 1},
    }
    if not writer.enabled:
        return {"text": None, "source": "unavailable",
                "note": "No language model configured; verdicts and season cards still work."}
    res = writer.answer(q.question.strip()[:500], facts, lg)
    res["facts_used"] = {"waterings": len(facts["waterings"]), "seasons": len(facts["seasons"])}
    return res


# Static surfaces last, so every /api route above wins.
if DASH.is_dir():
    app.mount("/dashboard", StaticFiles(directory=DASH, html=True), name="dashboard")
if LANDING.is_dir():
    app.mount("/", StaticFiles(directory=LANDING, html=True), name="landing")
