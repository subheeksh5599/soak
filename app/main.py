"""Soak HTTP service: JSON API + one page."""
from __future__ import annotations

import re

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
writer = words.Writer(settings.llm_base_url, settings.llm_api_key, settings.llm_model,
                      fallback_models=settings.llm_fallback_models,
                      fallback_key=settings.llm_fallback_api_key,
                      fallback_base_url=settings.llm_fallback_base_url,
                      fallback_key_models=settings.llm_fallback_key_models,
                      extra=[(settings.llm3_base_url, settings.llm3_api_key, settings.llm3_models)])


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
        "configured": {**{s.key: s.configured for s in
                          (settings.irrigation, settings.sensors, settings.yields, settings.weather)},
                       "weather": settings.weather.configured or settings.public_rain},
        "rules": {**state.rules.public(), "tension": {
            "SOAK_WET_CBAR": state.rules.wet_cbar, "SOAK_DRY_CBAR": state.rules.dry_cbar,
            "SOAK_DROP_CBAR": state.rules.drop_cbar, "SOAK_DROP_FRAC": state.rules.drop_frac,
            "SOAK_MAX_CBAR": state.rules.max_cbar, "SOAK_AT_LIMIT_COUNT": state.rules.at_limit_count}},
        "refine": state.refine,
        "writer": {"enabled": writer.enabled, "model": settings.llm_model if writer.enabled else None,
                   "fallbacks": [r[2] for r in writer.routes[1:]],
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


@app.get("/api/field/{field_id}/advice")
def field_advice(field_id: str, year: int | None = None, lang: str | None = None, reword: bool = False):
    """Next-season plan for one field-season: computed facts plus 2-4 plain sentences."""
    _need_ready()
    lg = _lang(lang)
    rows = [s for s in state.seasons if s["field"] == field_id and s.get("budget")
            and (year is None or s["year"] == year)]
    if not rows:
        raise HTTPException(404, detail="no season budget for this field and year")
    row = max(rows, key=lambda s: s["year"])
    a = engine.advice(row, state.verdicts, state.rules.wet_cbar)
    assert a is not None
    words_ = writer.advice(a, lg) if reword else {"text": words.advice_template(a, lg), "source": "template",
                                                  "sentences": words.advice_sentences(a, lg)}
    return {"field": field_id, "label": state.labels.get(field_id, {}).get("label", field_id),
            "year": row["year"], "facts": a, **words_}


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
        "rain_mm", "rain_source", "rain_town", "suggestion_m3", "cause_hint", "roots_same_season")}, lg)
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


def _ask_facts(question: str, field: str | None) -> dict:
    """Small, question-shaped facts: the free model tier allows ~8k tokens a minute."""
    lab = state.labels
    by_label = {v.get("label", k).lower(): k for k, v in lab.items()}
    named = {by_label[t] for t in re.findall(r"[a-z]{1,3}\d+(?:\.\d+)?[a-z]?", question.lower()) if t in by_label}
    if field:
        named.add(field)
    years = {int(y) for y in re.findall(r"\b(20[2-3]\d)\b", question)}
    per: dict[tuple[str, int], dict] = {}
    for v in state.verdicts:
        if v.verdict == "no_sensor" or (years and v.year not in years):
            continue
        a = per.setdefault((v.field, v.year), {"field": lab.get(v.field, {}).get("label", v.field),
                                               "crop": lab.get(v.field, {}).get("crop"), "year": v.year,
                                               "judged": 0, "m3_no_sign": 0.0})
        a["judged"] += 1
        a[v.verdict] = a.get(v.verdict, 0) + 1
        if v.verdict == "no_trace" and v.m3:
            a["m3_no_sign"] = round(a["m3_no_sign"] + v.m3)
    rows = sorted(per.values(), key=lambda r: (-r.get("no_trace", 0), -r["judged"]))
    agg: dict[str, dict] = {}
    for r in per.values():
        g = agg.setdefault(r["field"], {"field": r["field"], "crop": r["crop"], "no_sign_in_soil": 0,
                                        "judged": 0, "years": []})
        g["no_sign_in_soil"] += r.get("no_trace", 0)
        g["judged"] += r["judged"]
        g["years"].append(r["year"])
    fields_ns = sorted((g for g in agg.values() if g["no_sign_in_soil"]),
                       key=lambda g: (-g["no_sign_in_soil"], -g["judged"]))
    for g in fields_ns:
        g["years"] = sorted(g["years"])
    ov = {k: state.overview.get(k) for k in ("waterings_logged", "waterings_judged", "fields_judged",
                                              "years", "counts", "m3_no_sign_or_not_needed", "m3_no_sign", "worst")}
    buds = [dict(field=lab.get(x["field"], {}).get("label", x["field"]), year=x.get("year"),
                 over_pct=x["budget"]["over_pct"], allocated_m3=x["budget"]["allocated_m3"],
                 need_m3=x["budget"]["need_m3"])
            for x in state.seasons if x.get("budget") and x["budget"].get("over_pct") is not None
            and (not years or x.get("year") in years)]
    buds.sort(key=lambda b: -b["over_pct"])
    crops: dict[str, dict] = {}
    for r in per.values():
        c = crops.setdefault(r["crop"] or "unknown", {"judged": 0, "reached_roots": 0, "no_trace": 0, "not_needed": 0})
        for k in c:
            c[k] += r.get(k, 0)
    by_year: dict[int, dict] = {}
    for v in state.verdicts:
        if v.verdict == "no_sensor":
            continue
        y = by_year.setdefault(v.year, {"judged": 0, "not_needed_because_of_rain": 0,
                                        "not_needed_soil_already_wet": 0})
        y["judged"] += 1
        y[v.verdict] = y.get(v.verdict, 0) + 1
        if v.verdict == "not_needed":
            y["not_needed_because_of_rain" if v.reason == "rain" else "not_needed_soil_already_wet"] += 1
    facts = {
        "overview": ov,
        "by_year": dict(sorted(by_year.items())),
        "verdict_meaning": {k: words.LABEL[k]["en"] for k in engine.VERDICTS},
        "by_crop": crops,
        "field_years_most_no_sign": [{("no_sign_in_soil" if k == "no_trace" else k): v for k, v in r.items()}
                                     for r in rows[:25]],
        "fields_most_no_sign_all_years": fields_ns[:10],
        "seasons_most_over_need": buds[:12],
        "units": {"stremma": "1,000 m2", "m3_per_mm_per_stremma": 1},
    }
    if named:
        facts["waterings_of_named_fields"] = [
            {k: v.public().get(k) for k in ("date", "m3", "verdict", "reason", "rain_mm", "rain_source")}
            | {"field": lab.get(v.field, {}).get("label", v.field)}
            for v in state.verdicts if v.field in named and v.verdict != "no_sensor"
            and (not years or v.year in years)][:60]
        facts["next_season_advice_of_named_fields"] = [
            {"field": lab.get(s["field"], {}).get("label", s["field"]), "year": s["year"],
             "advice": words.advice_template(a, "en")}
            for s in state.seasons if s["field"] in named and s.get("budget")
            and (not years or s["year"] in years)
            for a in [engine.advice(s, state.verdicts, state.rules.wet_cbar)] if a][:6]
    return facts


@app.post("/api/ask")
def ask(q: Ask):
    _need_ready()
    lg = _lang(q.lang)
    if not writer.enabled:
        return {"text": None, "source": "unavailable",
                "note": "No language model configured; verdicts and season cards still work."}
    facts = _ask_facts(q.question, q.field)
    res = writer.answer(q.question.strip()[:500], facts, lg)
    res["facts_used"] = {k: len(v) for k, v in facts.items() if isinstance(v, (list, dict))}
    return res


# Static surfaces last, so every /api route above wins.
if DASH.is_dir():
    app.mount("/dashboard", StaticFiles(directory=DASH, html=True), name="dashboard")
if LANDING.is_dir():
    app.mount("/", StaticFiles(directory=LANDING, html=True), name="landing")
