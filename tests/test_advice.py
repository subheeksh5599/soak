"""Next-season advice and the unjudged breakdown. No language model is called."""
import pytest

from app import engine, words
from app.engine import Rules, Verdict
from app.words import numbers_ok

LANGS = ("en", "el", "sl", "ro")
PUBLIC = "Open-Meteo archive at Larisa (prefecture capital)"


def V(verdict, reason="x", date="2023-07-10", field="F1", year=2023, n=0, src=None, town=None):
    return Verdict(id=f"{field}-{n}", field=field, ts=f"{date}T06:00:00+00:00", date=date, time=None,
                   year=year, m3=10.0, verdict=verdict, reason=reason, root_depth="root zone", evidence=[],
                   rain_mm=None, ref="row 0", rain_source=src, rain_town=town)


def row(over_pct, need=1000, alloc=None, field="F1", year=2023):
    alloc = alloc if alloc is not None else round(need * (1 + over_pct / 100))
    return {"field": field, "year": year,
            "budget": {"need_m3": need, "allocated_m3": alloc, "over_pct": over_pct}}


def season_verdicts():
    return [
        V("no_trace", "no_drop", "2023-06-20", n=4), V("no_trace", "no_drop", "2023-06-01", n=1),
        V("no_trace", "no_drop", "2023-07-02", n=2), V("no_trace", "no_drop", "2023-08-15", n=3),
        V("not_needed", "already_wet", "2023-06-05", n=5), V("not_needed", "already_wet", "2023-06-06", n=6),
        V("not_needed", "rain", "2023-05-10", n=7, src="field rain gauge"),
        V("not_needed", "rain", "2023-05-11", n=8, src=PUBLIC, town="Larisa"),
        V("not_needed", "rain", "2023-05-12", n=9, src=PUBLIC, town="Larisa"),
        V("reached_roots", "tension_fell", n=10),
        V("no_trace", "no_drop", "2023-06-02", field="OTHER", n=11),     # other field: ignored
        V("no_trace", "no_drop", "2022-06-02", year=2022, n=12),         # other year: ignored
    ]


# ---------------------------------------------------------------- engine.advice


def test_no_budget_no_advice():
    assert engine.advice({"field": "F1", "year": 2023, "budget": None}, [], 10.0) is None


@pytest.mark.parametrize("over,kind,under", [(60, "over", None), (10, "matched", None), (-10, "matched", None),
                                             (3, "matched", None), (-25, "under", 25), (11, "over", None)])
def test_allocation_kind(over, kind, under):
    a = engine.advice(row(over), [], 10.0)
    assert a["allocation"] == kind
    assert a["under_pct"] == under


def test_allocation_unknown_without_need():
    r = {"field": "F1", "year": 2023, "budget": {"need_m3": None, "allocated_m3": 900, "over_pct": None}}
    assert engine.advice(r, [], 10.0)["allocation"] is None


def test_counts_dates_and_rain_sources():
    a = engine.advice(row(60), season_verdicts(), 10.0)
    assert a["no_sign_count"] == 4
    assert a["no_sign_dates"] == ["2023-06-01", "2023-06-20", "2023-07-02"]   # first three, by date
    assert a["wet_count"] == 2
    assert a["rain_count"] == 3
    assert a["rain_sources"] == [{"rain_source": PUBLIC, "rain_town": "Larisa", "count": 2},
                                 {"rain_source": "field rain gauge", "rain_town": None, "count": 1}]


def test_wet_threshold_comes_from_rules():
    r = Rules(wet_cbar=14.0)
    a = engine.advice(row(0), [V("not_needed", "already_wet")], r.wet_cbar)
    assert a["wet_cbar"] == 14.0
    assert "at or below 14 cbar" in words.advice_template(a, "en")


# ---------------------------------------------------------------- sentences


def test_over_sentence_en():
    a = engine.advice(row(60, need=1000, alloc=1600), [], 10.0)
    assert words.advice_sentences(a, "en") == [
        "Next season, plan about 1\u202f000 m³ for this field instead of 1\u202f600 m³: that is what the crop needed after rain."]


def test_matched_and_under_sentences_en():
    m = words.advice_template(engine.advice(row(5, need=1000, alloc=1050), [], 10.0), "en")
    assert "matched the crop's need of about 1\u202f000 m³" in m
    u = words.advice_template(engine.advice(row(-30, need=1000, alloc=700), [], 10.0), "en")
    assert "700 m³ was 30% below the crop's need of about 1\u202f000 m³" in u


def test_no_sign_sentence_lists_three_dates_and_says_starting_with():
    a = engine.advice(row(60), season_verdicts(), 10.0)
    s = words.advice_sentences(a, "en")
    assert len(s) == 4
    # one watering this season reached the roots, so the sensor works: point at the waterings
    assert s[1] == ("4 planned waterings left no sign in the soil; other waterings on this field reached the roots "
                    "this season, so the sensor works: check whether these waterings happened and whether the "
                    "valve opened, starting with 2023-06-01, 2023-06-20 and 2023-07-02.")
    assert s[2].endswith("skip watering when the soil sensor reads at or below 10 cbar.")
    assert "(Open-Meteo archive at Larisa, prefecture capital; field rain gauge)" in s[3]


def test_single_no_sign_uses_singular():
    a = engine.advice(row(0), [V("no_trace", "no_drop", "2023-06-01")], 10.0)
    assert words.advice_sentences(a, "en")[1] == (
        "1 planned watering left no sign in the soil; check the valve, the pipe, the log or the sensor on 2023-06-01.")


@pytest.mark.parametrize("n,lang,form", [(1, "sl", "one"), (2, "sl", "two"), (3, "sl", "few"), (5, "sl", "other"),
                                         (102, "sl", "two"), (1, "ro", "one"), (7, "ro", "few"), (20, "ro", "other"),
                                         (1, "el", "one"), (4, "el", "other")])
def test_plural_forms(n, lang, form):
    assert words.plural(n, lang) == form


@pytest.mark.parametrize("lang", LANGS)
def test_every_language_renders_and_numbers_come_from_facts(lang):
    a = engine.advice(row(60), season_verdicts(), 10.0)
    s = words.advice_sentences(a, lang)
    assert len(s) == 4
    text = " ".join(s)
    assert "{" not in text
    ok, bad = numbers_ok(text, a)
    assert ok, bad


@pytest.mark.parametrize("lang", LANGS)
def test_nothing_to_change(lang):
    r = {"field": "F1", "year": 2023, "budget": {"need_m3": None, "allocated_m3": None, "over_pct": None}}
    assert words.advice_sentences(engine.advice(r, [], 10.0), lang) == [words.ADVICE[lang]["nothing"]]


def test_field_words_in_local_languages():
    a = engine.advice(row(60), [], 10.0)
    assert "χωράφι" in words.advice_template(a, "el")
    assert "njivo" in words.advice_template(a, "sl")
    assert "parcelă" in words.advice_template(a, "ro")


def test_writer_without_model_returns_template():
    w = words.Writer("", "", "")
    a = engine.advice(row(60), season_verdicts(), 10.0)
    out = w.advice(a, "el")
    assert out["source"] == "template"
    assert out["text"] == words.advice_template(a, "el")


# ---------------------------------------------------------------- unjudged breakdown


def test_unjudged_breakdown_by_reason():
    vs = [V("no_sensor", "no soil sensor on this field", n=0), V("no_sensor", "no soil sensor on this field", n=1),
          V("no_sensor", "the sensor sent no readings around this watering", n=2),
          V("no_sensor", "sensor_at_limit", n=3), V("no_sensor", "something new", n=4),
          V("reached_roots", "tension_fell", n=5)]
    u = engine.overview(vs, [])["unjudged"]
    assert u == {"total": 5, "no_sensor_on_field": 2, "no_readings": 1, "sensor_at_limit": 1, "other": 1}
    assert u["total"] == engine.overview(vs, [])["counts"]["no_sensor"]


def test_unjudged_empty():
    assert engine.overview([], [])["unjudged"]["total"] == 0


# ---------------------------------------------------------------- no-sign next step


def test_advice_check_sensor_first_when_nothing_reached_roots():
    vs = [V("no_trace", "no_drop", "2023-06-01", n=1), V("no_trace", "no_drop", "2023-06-09", n=2),
          V("not_needed", "rain", "2023-06-05", n=3)]
    a = engine.advice(row(0), vs, 10.0)
    assert (a["no_sign_hint"], a["roots_same_season"]) == ("check_sensor_first", 0)
    assert words.advice_sentences(a, "en")[1] == (
        "2 planned waterings left no sign in the soil; no watering on this field showed up at the roots this season, "
        "so check the sensor first (its depth and its contact with the soil), then the waterings "
        "on 2023-06-01 and 2023-06-09.")


def test_advice_sensor_works_singular():
    vs = [V("no_trace", "no_drop", "2023-06-01", n=1), V("reached_roots", "tension_fell", "2023-06-09", n=2)]
    a = engine.advice(row(0), vs, 10.0)
    assert a["no_sign_hint"] == "sensor_works"
    assert "check whether this watering happened and whether the valve opened on 2023-06-01." in \
        words.advice_sentences(a, "en")[1]


def test_advice_unknown_keeps_generic_check():
    a = engine.advice(row(0), [V("no_trace", "no_drop", "2023-06-01")], 10.0)
    assert a["no_sign_hint"] == "unknown"
    assert "check the valve, the pipe, the log or the sensor on 2023-06-01." in words.advice_sentences(a, "en")[1]


def test_advice_no_hint_without_no_sign():
    assert engine.advice(row(0), [V("reached_roots", "tension_fell")], 10.0)["no_sign_hint"] is None


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("vs", [
    [V("no_trace", "no_drop", "2023-06-01", n=1), V("reached_roots", "tension_fell", n=2)],
    [V("no_trace", "no_drop", "2023-06-01", n=1), V("no_trace", "no_drop", "2023-06-03", n=2),
     V("no_trace", "no_drop", "2023-06-07", n=3), V("no_trace", "no_drop", "2023-06-11", n=4)],
    [V("no_trace", "no_drop", "2023-06-01", n=1)],
])
def test_advice_hints_render_in_every_language(lang, vs):
    a = engine.advice(row(60), vs, 10.0)
    text = words.advice_template(a, lang)
    assert "{" not in text and ",." not in text and " ," not in text
    ok, bad = numbers_ok(text, a)
    assert ok, bad
