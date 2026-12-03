"""Template sentences and the number checker. No language model is called."""
import pytest

from app import words
from app.words import LABEL, numbers_in, numbers_ok, template

LANGS = ("en", "el", "sl", "ro")


def soil_verdict(**kw):
    v = {"id": "F1-0", "field": "F1", "ts": "2024-07-10T06:00:00+00:00", "date": "2024-07-10", "time": "09:00",
         "year": 2024, "m3": 12.0, "verdict": "reached_roots", "reason": "root_rose", "root_depth": "30 cm",
         "evidence": [{"depth": "30 cm", "before": 22.5, "peak": 31.0, "rise": 8.5, "full": 33.0, "refill": 18.0}],
         "rain_mm": None, "ref": "row 0", "suggestion_m3": None, "rain_source": None, "rain_town": None}
    v.update(kw)
    return v


def tension_verdict(**kw):
    v = soil_verdict(root_depth="root zone", reason="tension_fell",
                     evidence=[{"depth": "root zone", "unit": "cbar", "before": 40.0, "peak": 25.0, "rise": 15.0,
                                "full": 10.0, "refill": 30.0}])
    v.update(kw)
    return v


def test_numbers_in_parses_decimals_and_commas():
    assert numbers_in("rose from 22.5% to 31 % (12,5 m³)") == [22.5, 31.0, 12.5]
    assert numbers_in("1\u00a0200 mm") == [1200.0]
    assert numbers_in("no numbers") == []


def test_numbers_ok_accepts_numbers_from_facts():
    facts = {"before": 40.0, "peak": 25.0, "m3": 12.0, "date": "2024-07-10"}
    ok, bad = numbers_ok("On 2024-07-10 the 12 m³ watering took tension from 40 to 25 cbar.", facts)
    assert ok and bad == []


def test_numbers_ok_accepts_rounded_fact():
    ok, _ = numbers_ok("tension fell to 25 cbar", {"peak": 24.6})
    assert ok


def test_numbers_ok_rejects_invented_number():
    facts = {"before": 40.0, "peak": 25.0}
    ok, bad = numbers_ok("Tension fell from 40 to 17 cbar, saving 300 m3.", facts)
    assert not ok
    assert bad == [17.0, 300.0, 3.0]


def test_numbers_ok_ignores_booleans():
    ok, bad = numbers_ok("1 field", {"flag": True})
    assert not ok and bad == [1.0]


@pytest.mark.parametrize("lang", LANGS)
def test_reached_roots_sentence_has_the_same_numbers_in_every_language(lang):
    v = soil_verdict()
    text = template(v, lang)
    assert sorted(numbers_in(text)) == sorted(numbers_in(template(v, "en")))
    for x in (22.5, 31.0, 33.0, 12.0, 30.0):
        assert x in numbers_in(text), (lang, x, text)
    assert "F1" in text and "2024-07-10" in text
    ok, bad = numbers_ok(text, v)
    assert ok, bad


def test_reached_roots_english_wording():
    assert template(soil_verdict(), "en") == (
        "Field F1, 2024-07-10: the watering of 12 m³ reached the roots. "
        "Soil at 30 cm rose from 22.5% to 31% (full point 33%).")


@pytest.mark.parametrize("lang", LANGS)
def test_tension_sentence_numbers_match_in_every_language(lang):
    v = tension_verdict()
    text = template(v, lang)
    assert sorted(numbers_in(text)) == sorted(numbers_in(template(v, "en")))
    assert 40.0 in numbers_in(text) and 25.0 in numbers_in(text) and "cbar" in text
    assert numbers_ok(text, v)[0]


def test_rain_sentence_cites_public_source():
    v = tension_verdict(verdict="not_needed", reason="rain", rain_mm=6.0,
                        rain_source="Open-Meteo archive at Larisa (prefecture capital)", rain_town="Larisa")
    en = template(v, "en")
    assert "6 mm" in en and "Open-Meteo archive at Larisa, prefecture capital" in en
    assert "Larisa" in template(v, "el")
    g = template(dict(v, rain_source="field rain gauge", rain_town=None), "en")
    assert g.endswith("(field rain gauge).")


def test_unknown_language_falls_back_to_english():
    assert template(soil_verdict(), "xx") == template(soil_verdict(), "en")


def test_suggestion_appended_only_when_clearly_over():
    over = soil_verdict(verdict="no_trace", reason="no_rise", m3=30.0, suggestion_m3=20.0)
    assert "about 20 m³" in template(over, "en")
    close = soil_verdict(verdict="no_trace", reason="no_rise", m3=22.0, suggestion_m3=20.0)
    assert "about" not in template(close, "en")


def test_labels_cover_every_verdict_and_language():
    from app.engine import VERDICTS
    for k in VERDICTS:
        assert set(LABEL[k]) == set(LANGS)


def test_fmt():
    assert words.fmt(None) == "?"
    assert words.fmt(25.0) == "25" and words.fmt(22.46) == "22.5" and words.fmt(123.4) == "123"


def test_writer_without_model_uses_template():
    w = words.Writer("", "", "")
    assert not w.enabled
    v = soil_verdict(id="writer-test")
    out = w.sentence(v, "en")
    assert out == {"text": template(v, "en"), "source": "template"}
    assert w.answer("how much?", {"x": 1}, "en")["source"] == "unavailable"


def test_writer_rejects_model_sentence_with_invented_number(monkeypatch):
    w = words.Writer("http://model.invalid", "k", "m")
    monkeypatch.setattr(w, "chat", lambda *a, **k: "The watering of 99 m³ reached the roots.")
    v = soil_verdict(id="writer-reject")
    out = w.sentence(v, "en")
    assert out["source"] == "template" and out["unsupported_numbers"] == [99.0]
    assert out["text"] == template(v, "en")
    monkeypatch.setattr(w, "chat", lambda *a, **k: "Tension went from 40 to 25 cbar.")
    assert w.answer("q", {"before": 40, "peak": 25}, "en") == {"text": "Tension went from 40 to 25 cbar.",
                                                               "source": "model"}


# ---------------------------------------------------------------- no-sign next step

HINTS = ("sensor_works", "check_sensor_first", "unknown", None)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("hint", HINTS)
@pytest.mark.parametrize("make", [
    lambda h: soil_verdict(verdict="no_trace", reason="no_rise", cause_hint=h, roots_same_season=3),
    lambda h: tension_verdict(verdict="no_trace", reason="no_drop", cause_hint=h, roots_same_season=0),
])
def test_no_sign_sentence_per_hint_passes_number_checker(lang, hint, make):
    v = make(hint)
    text = template(v, lang)
    assert "{" not in text
    ok, bad = numbers_ok(text, v)
    assert ok, bad
    if hint in ("sensor_works", "check_sensor_first"):
        assert text.endswith(words.HINT[lang][hint])


def test_no_sign_sentence_wording_in_english():
    v = tension_verdict(verdict="no_trace", reason="no_drop", cause_hint="sensor_works")
    assert "so it works. Check whether this watering happened and whether the valve opened." in template(v, "en")
    v = tension_verdict(verdict="no_trace", reason="no_drop", cause_hint="check_sensor_first")
    assert "Check the sensor first: its depth and its contact with the soil." in template(v, "en")
    v = tension_verdict(verdict="no_trace", reason="no_drop", cause_hint="unknown")
    assert template(v, "en").endswith("Check whether it happened, the valve, or the sensor.")
    v = soil_verdict(verdict="no_trace", reason="no_rise")
    assert template(v, "en").endswith("Check the valve, the pipe or the log.")


def test_hint_sentences_use_local_field_words():
    assert "χωράφι" in words.HINT["el"]["sensor_works"]
    assert "njivi" in words.HINT["sl"]["sensor_works"]
    assert "parcelă" in words.HINT["ro"]["sensor_works"]
