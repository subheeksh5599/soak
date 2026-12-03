"""Plain sentences in Greek, Slovenian, Romanian and English.

Ready-written templates always work. When a language model is configured it rewrites the
template in a more natural way; a checker rejects any sentence that contains a number which is
not in the computed facts, and the template is used instead.
"""
from __future__ import annotations

import json
import time
import re

import httpx

LANGS = {"el": "Greek", "sl": "Slovenian", "ro": "Romanian", "en": "English"}

LABEL = {
    "reached_roots": {"en": "Reached the roots", "el": "Έφτασε στις ρίζες",
                      "sl": "Doseglo korenine", "ro": "A ajuns la rădăcini"},
    "not_needed": {"en": "Not needed", "el": "Δεν χρειαζόταν",
                   "sl": "Ni bilo potrebno", "ro": "Nu era necesară"},
    "shallow": {"en": "Stayed shallow", "el": "Έμεινε στην επιφάνεια",
                "sl": "Ostalo plitvo", "ro": "A rămas la suprafață"},
    "too_deep": {"en": "Went too deep", "el": "Πήγε πολύ βαθιά",
                 "sl": "Odteklo pregloboko", "ro": "A trecut prea adânc"},
    "no_trace": {"en": "No trace", "el": "Κανένα ίχνος",
                 "sl": "Brez sledi", "ro": "Nicio urmă"},
    "no_sensor": {"en": "Can't judge", "el": "Δεν μπορεί να κριθεί",
                  "sl": "Ni mogoče presoditi", "ro": "Nu se poate evalua"},
}

FIELD_WORD = {"en": "Field", "el": "Χωράφι", "sl": "Njiva", "ro": "Parcela"}

T = {
    "en": {
        "reached_roots": "{F} {f}, {date}: the watering{vol} reached the roots. Soil at {depth} rose from {before}% to {peak}% (full point {full}%).",
        "already_full": "{F} {f}, {date}: the watering{vol} was not needed. Soil at {depth} was already at {before}%, above its full point of {full}%.",
        "rain": "{F} {f}, {date}: the watering{vol} was not needed. {rain} mm of rain fell around that day{src}.",
        "shallow": "{F} {f}, {date}: the watering{vol} stayed shallow. Only the top layer got wetter; soil at {depth} stayed near {before}%. Try watering longer and less often.",
        "too_deep": "{F} {f}, {date}: the watering{vol} went too deep. The deepest sensor rose to {deep_peak}%, above its full point of {deep_full}%, so some water drained past the roots.",
        "no_trace": "{F} {f}, {date}: the watering{vol} left no trace. Soil at {depth} stayed at {before}% to {peak}%. {check}",
        "no_sensor": "{F} {f}, {date}: no soil readings around this watering, so it can't be judged.",
        "vol": " of {m3} m³",
        "suggest": " On this field, about {s} m³ has usually been enough to reach the roots.",
        "rain_gauge": " (field rain gauge)",
        "rain_public": " (Open-Meteo archive at {town}, prefecture capital)",
    },
    "el": {
        "reached_roots": "{F} {f}, {date}: το πότισμα{vol} έφτασε στις ρίζες. Η υγρασία στα {depth} ανέβηκε από {before}% σε {peak}% (σημείο κορεσμού {full}%).",
        "already_full": "{F} {f}, {date}: το πότισμα{vol} δεν χρειαζόταν. Το έδαφος στα {depth} ήταν ήδη στο {before}%, πάνω από το σημείο κορεσμού {full}%.",
        "rain": "{F} {f}, {date}: το πότισμα{vol} δεν χρειαζόταν. Έπεσαν {rain} mm βροχής γύρω από εκείνη τη μέρα{src}.",
        "shallow": "{F} {f}, {date}: το πότισμα{vol} έμεινε στην επιφάνεια. Βράχηκε μόνο το πάνω στρώμα· στα {depth} η υγρασία έμεινε κοντά στο {before}%. Δοκιμάστε μεγαλύτερη διάρκεια, πιο αραιά.",
        "too_deep": "{F} {f}, {date}: το πότισμα{vol} πήγε πολύ βαθιά. Ο βαθύτερος αισθητήρας ανέβηκε στο {deep_peak}%, πάνω από το σημείο κορεσμού {deep_full}%, άρα νερό χάθηκε κάτω από τις ρίζες.",
        "no_trace": "{F} {f}, {date}: το πότισμα{vol} δεν άφησε ίχνος. Η υγρασία στα {depth} έμεινε από {before}% έως {peak}%. {check}",
        "no_sensor": "{F} {f}, {date}: δεν υπάρχουν μετρήσεις εδάφους γύρω από αυτό το πότισμα, οπότε δεν μπορεί να κριθεί.",
        "vol": " των {m3} m³",
        "suggest": " Σε αυτό το χωράφι, περίπου {s} m³ συνήθως αρκούν για να φτάσει το νερό στις ρίζες.",
        "rain_gauge": " (βροχόμετρο του χωραφιού)",
        "rain_public": " (αρχείο Open-Meteo, {town}, πρωτεύουσα νομού)",
    },
    "sl": {
        "reached_roots": "{F} {f}, {date}: zalivanje{vol} je doseglo korenine. Vlaga tal na {depth} se je dvignila s {before} % na {peak} % (polna točka {full} %).",
        "already_full": "{F} {f}, {date}: zalivanje{vol} ni bilo potrebno. Tla na {depth} so bila že pri {before} %, nad polno točko {full} %.",
        "rain": "{F} {f}, {date}: zalivanje{vol} ni bilo potrebno. Okoli tistega dne je padlo {rain} mm dežja{src}.",
        "shallow": "{F} {f}, {date}: zalivanje{vol} je ostalo plitvo. Navlažila se je le zgornja plast; na {depth} je vlaga ostala okoli {before} %. Zalivajte dlje in redkeje.",
        "too_deep": "{F} {f}, {date}: zalivanje{vol} je odteklo pregloboko. Najgloblji senzor se je dvignil na {deep_peak} %, nad polno točko {deep_full} %, zato je del vode odtekel pod korenine.",
        "no_trace": "{F} {f}, {date}: zalivanje{vol} ni pustilo sledi. Vlaga na {depth} je ostala med {before} % in {peak} %. {check}",
        "no_sensor": "{F} {f}, {date}: okoli tega zalivanja ni meritev tal, zato ga ni mogoče presoditi.",
        "vol": " ({m3} m³)",
        "suggest": " Na tej njivi je običajno zadostovalo približno {s} m³, da je voda dosegla korenine.",
        "rain_gauge": " (dežemer na njivi)",
        "rain_public": " (arhiv Open-Meteo, {town}, glavno mesto prefekture)",
    },
    "ro": {
        "reached_roots": "{F} {f}, {date}: udarea{vol} a ajuns la rădăcini. Umiditatea solului la {depth} a crescut de la {before}% la {peak}% (punct de saturație {full}%).",
        "already_full": "{F} {f}, {date}: udarea{vol} nu era necesară. Solul la {depth} era deja la {before}%, peste punctul de saturație de {full}%.",
        "rain": "{F} {f}, {date}: udarea{vol} nu era necesară. În jurul acelei zile au căzut {rain} mm de ploaie{src}.",
        "shallow": "{F} {f}, {date}: udarea{vol} a rămas la suprafață. S-a umezit doar stratul de sus; la {depth} umiditatea a rămas în jur de {before}%. Udați mai mult timp și mai rar.",
        "too_deep": "{F} {f}, {date}: udarea{vol} a trecut prea adânc. Senzorul cel mai adânc a urcat la {deep_peak}%, peste punctul de saturație de {deep_full}%, deci o parte din apă s-a pierdut sub rădăcini.",
        "no_trace": "{F} {f}, {date}: udarea{vol} nu a lăsat nicio urmă. Umiditatea la {depth} a rămas între {before}% și {peak}%. {check}",
        "no_sensor": "{F} {f}, {date}: nu există măsurători ale solului în jurul acestei udări, deci nu poate fi evaluată.",
        "vol": " de {m3} m³",
        "suggest": " Pe această parcelă, aproximativ {s} m³ au ajuns de obicei la rădăcini.",
        "rain_gauge": " (pluviometrul parcelei)",
        "rain_public": " (arhiva Open-Meteo, {town}, capitala prefecturii)",
    },
}



# Soil water tension (Watermark, cbar): lower = wetter. Used by the Greek pilot sensors.
TT = {
    "en": {
        "tension_fell": "{F} {f}, {date}: the planned watering{vol} reached the roots. Soil tension fell from {before} to {peak} cbar (lower means wetter).",
        "already_wet": "{F} {f}, {date}: the planned watering{vol} was not needed. The soil was already wet: {before} cbar, at or below {full}.",
        "rain": "{F} {f}, {date}: the planned watering{vol} was not needed. {rain} mm of rain fell around that day{src}.",
        "no_drop": "{F} {f}, {date}: the planned watering{vol} left no sign in the soil. Tension stayed at {before} to {peak} cbar. {check}",
        "sensor_at_limit": "{F} {f}, {date}: can't judge this watering{vol}. The soil sensor was stuck at its limit ({before} cbar), so it may have lost contact with the soil.",
        "none": "{F} {f}, {date}: no soil readings around this watering{vol}, so it can't be judged.",
    },
    "el": {
        "tension_fell": "{F} {f}, {date}: το προγραμματισμένο πότισμα{vol} έφτασε στις ρίζες. Η τάση του εδάφους έπεσε από {before} σε {peak} cbar (χαμηλότερη σημαίνει πιο υγρό).",
        "already_wet": "{F} {f}, {date}: το προγραμματισμένο πότισμα{vol} δεν χρειαζόταν. Το έδαφος ήταν ήδη υγρό: {before} cbar, κάτω από {full}.",
        "rain": "{F} {f}, {date}: το προγραμματισμένο πότισμα{vol} δεν χρειαζόταν. Έπεσαν {rain} mm βροχής γύρω από εκείνη τη μέρα{src}.",
        "no_drop": "{F} {f}, {date}: το προγραμματισμένο πότισμα{vol} δεν άφησε ίχνος στο έδαφος. Η τάση έμεινε από {before} έως {peak} cbar. {check}",
        "sensor_at_limit": "{F} {f}, {date}: το πότισμα{vol} δεν μπορεί να κριθεί. Ο αισθητήρας ήταν κολλημένος στο όριό του ({before} cbar), ίσως έχασε επαφή με το έδαφος.",
        "none": "{F} {f}, {date}: δεν υπάρχουν μετρήσεις εδάφους γύρω από αυτό το πότισμα{vol}, οπότε δεν μπορεί να κριθεί.",
    },
    "sl": {
        "tension_fell": "{F} {f}, {date}: načrtovano zalivanje{vol} je doseglo korenine. Napetost tal je padla s {before} na {peak} cbar (nižje pomeni bolj vlažno).",
        "already_wet": "{F} {f}, {date}: načrtovano zalivanje{vol} ni bilo potrebno. Tla so bila že vlažna: {before} cbar, pod {full}.",
        "rain": "{F} {f}, {date}: načrtovano zalivanje{vol} ni bilo potrebno. Okoli tistega dne je padlo {rain} mm dežja{src}.",
        "no_drop": "{F} {f}, {date}: načrtovano zalivanje{vol} v tleh ni pustilo sledi. Napetost je ostala med {before} in {peak} cbar. {check}",
        "sensor_at_limit": "{F} {f}, {date}: zalivanja{vol} ni mogoče presoditi. Senzor je obstal na svoji meji ({before} cbar), morda je izgubil stik s tlemi.",
        "none": "{F} {f}, {date}: okoli tega zalivanja{vol} ni meritev tal, zato ga ni mogoče presoditi.",
    },
    "ro": {
        "tension_fell": "{F} {f}, {date}: udarea planificată{vol} a ajuns la rădăcini. Tensiunea solului a scăzut de la {before} la {peak} cbar (mai mic înseamnă mai umed).",
        "already_wet": "{F} {f}, {date}: udarea planificată{vol} nu era necesară. Solul era deja umed: {before} cbar, sub {full}.",
        "rain": "{F} {f}, {date}: udarea planificată{vol} nu era necesară. În jurul acelei zile au căzut {rain} mm de ploaie{src}.",
        "no_drop": "{F} {f}, {date}: udarea planificată{vol} nu a lăsat nicio urmă în sol. Tensiunea a rămas între {before} și {peak} cbar. {check}",
        "sensor_at_limit": "{F} {f}, {date}: udarea{vol} nu poate fi evaluată. Senzorul era blocat la limita sa ({before} cbar), poate și-a pierdut contactul cu solul.",
        "none": "{F} {f}, {date}: nu există măsurători ale solului în jurul acestei udări{vol}, deci nu poate fi evaluată.",
    },
}


# Next step for "no sign in the soil", from the field-season's other verdicts (engine.no_sign_hint).
# "unknown" keeps the generic check; the soil-moisture (%) and tension (cbar) sentences differ there.
HINT = {
    "en": {
        "sensor_works": "The sensor on this field showed other waterings reaching the roots this season, so it works. Check whether this watering happened and whether the valve opened.",
        "check_sensor_first": "No watering on this field showed up at the roots this season. Check the sensor first: its depth and its contact with the soil.",
        "unknown_soil": "Check the valve, the pipe or the log.",
        "unknown": "Check whether it happened, the valve, or the sensor.",
    },
    "el": {
        "sensor_works": "Ο αισθητήρας σε αυτό το χωράφι έδειξε άλλα ποτίσματα να φτάνουν στις ρίζες αυτή τη σεζόν, άρα λειτουργεί. Ελέγξτε αν έγινε αυτό το πότισμα και αν άνοιξε η βάνα.",
        "check_sensor_first": "Κανένα πότισμα σε αυτό το χωράφι δεν έφτασε στις ρίζες αυτή τη σεζόν. Ελέγξτε πρώτα τον αισθητήρα: το βάθος του και την επαφή του με το έδαφος.",
        "unknown_soil": "Ελέγξτε τη βάνα, τον σωλήνα ή την καταγραφή.",
        "unknown": "Ελέγξτε αν έγινε, τη βάνα ή τον αισθητήρα.",
    },
    "sl": {
        "sensor_works": "Senzor na tej njivi je to sezono pokazal, da so druga zalivanja dosegla korenine, zato deluje. Preverite, ali je bilo to zalivanje izvedeno in ali se je ventil odprl.",
        "check_sensor_first": "Na tej njivi to sezono nobeno zalivanje ni doseglo korenin. Najprej preverite senzor: njegovo globino in stik s tlemi.",
        "unknown_soil": "Preverite ventil, cev ali zapis.",
        "unknown": "Preverite, ali je bilo izvedeno, ventil ali senzor.",
    },
    "ro": {
        "sensor_works": "Senzorul de pe această parcelă a arătat în acest sezon alte udări ajungând la rădăcini, deci funcționează. Verificați dacă această udare a avut loc și dacă robinetul s-a deschis.",
        "check_sensor_first": "Nicio udare pe această parcelă nu a ajuns la rădăcini în acest sezon. Verificați mai întâi senzorul: adâncimea lui și contactul cu solul.",
        "unknown_soil": "Verificați robinetul, conducta sau registrul.",
        "unknown": "Verificați dacă a avut loc, robinetul sau senzorul.",
    },
}


def check_text(v: dict, lang: str, soil: bool = False) -> str:
    """The next-step sentence for a no-sign watering, chosen by its cause_hint."""
    h = HINT.get(lang, HINT["en"])
    hint = v.get("cause_hint")
    if hint in ("sensor_works", "check_sensor_first"):
        return h[hint]
    return h["unknown_soil" if soil else "unknown"]


def fmt(x) -> str:
    if x is None:
        return "?"
    x = float(x)
    return f"{x:.0f}" if abs(x - round(x)) < 1e-9 or abs(x) >= 100 else f"{x:.1f}"


def rain_src(v: dict, lang: str) -> str:
    """Where the rain figure came from, in the reader's language ('' when unknown)."""
    t = T.get(lang, T["en"])
    src = v.get("rain_source")
    if not src:
        return ""
    if v.get("rain_town"):
        return t["rain_public"].format(town=v["rain_town"])
    if src == "field rain gauge":
        return t["rain_gauge"]
    return f" ({src})"


def _facts(v: dict) -> dict:
    ev = v.get("evidence") or []
    root = next((e for e in ev if e["depth"] == v.get("root_depth")), ev[-1] if ev else {})
    deep = ev[-1] if ev else {}
    return {
        "f": v.get("field_label") or v["field"], "date": v["date"], "m3": v.get("m3"),
        "depth": root.get("depth", "?"), "before": root.get("before"), "peak": root.get("peak"),
        "full": root.get("full"), "deep_peak": deep.get("peak"), "deep_full": deep.get("full"),
        "rain": v.get("rain_mm"), "s": v.get("suggestion_m3"),
    }


def template(v: dict, lang: str) -> str:
    lang = lang if lang in T else "en"
    ev = v.get("evidence") or []
    if ev and ev[0].get("unit") == "cbar" or v.get("reason") in ("sensor_at_limit",):
        return _tension(v, lang)
    t = T[lang]
    key = "rain" if (v["verdict"] == "not_needed" and v.get("reason") == "rain") else \
        ("already_full" if v["verdict"] == "not_needed" else v["verdict"])
    f = _facts(v)
    vol = t["vol"].format(m3=fmt(f["m3"])) if f["m3"] else ""
    text = t[key].format(
        F=FIELD_WORD[lang], f=f["f"], date=f["date"], vol=vol, depth=f["depth"],
        before=fmt(f["before"]), peak=fmt(f["peak"]), full=fmt(f["full"]),
        deep_peak=fmt(f["deep_peak"]), deep_full=fmt(f["deep_full"]), rain=fmt(f["rain"]),
        src=rain_src(v, lang), check=check_text(v, lang, soil=True))
    s, m3 = f["s"], f["m3"]
    if s and m3 and v["verdict"] in ("not_needed", "too_deep", "no_trace") and m3 > s * 1.15:
        text += t["suggest"].format(s=fmt(s))
    return text


def _tension(v: dict, lang: str) -> str:
    tt, t = TT[lang], T[lang]
    f = _facts(v)
    reason = v.get("reason") or ""
    key = reason if reason in tt else ("none" if v["verdict"] == "no_sensor" else "no_drop")
    vol = t["vol"].format(m3=fmt(f["m3"])) if f["m3"] else ""
    text = tt[key].format(F=FIELD_WORD[lang], f=f["f"], date=f["date"], vol=vol, before=fmt(f["before"]),
                          peak=fmt(f["peak"]), full=fmt(f["full"]), rain=fmt(f["rain"]),
                          src=rain_src(v, lang), check=check_text(v, lang))
    s, m3 = f["s"], f["m3"]
    if s and m3 and v["verdict"] in ("not_needed", "no_trace") and m3 > s * 1.15:
        text += t["suggest"].format(s=fmt(s))
    return text


# ---------------------------------------------------------------- next-season advice

def plural(n: int, lang: str) -> str:
    """Plural category for a count: one / two / few / other (Slovenian has a dual, Romanian 'de')."""
    if lang == "sl":
        m = n % 100
        return "one" if m == 1 else "two" if m == 2 else "few" if m in (3, 4) else "other"
    if lang == "ro":
        if n == 1:
            return "one"
        return "few" if n == 0 or 1 <= n % 100 <= 19 else "other"
    return "one" if n == 1 else "other"


ADVICE = {
    "en": {
        "over": "Next season, plan about {need} m³ for this field instead of {alloc} m³: that is what the crop needed after rain.",
        "matched": "The allocation of {alloc} m³ matched the crop's need of about {need} m³; keep it next season.",
        "under": "The allocation of {alloc} m³ was {pct}% below the crop's need of about {need} m³; check that the crop did not go short.",
        "no_sign": {"one": "{n} planned watering left no sign in the soil; {check} {when}.",
                    "other": "{n} planned waterings left no sign in the soil; {check} {when}."},
        "check": {"unknown": "check the valve, the pipe, the log or the sensor",
                  "sensor_works": {"one": "other waterings on this field reached the roots this season, so the sensor works: check whether this watering happened and whether the valve opened",
                                   "other": "other waterings on this field reached the roots this season, so the sensor works: check whether these waterings happened and whether the valve opened"},
                  "check_sensor_first": "no watering on this field showed up at the roots this season, so check the sensor first (its depth and its contact with the soil), then the waterings"},
        "when": {"one": "on {dates}", "all": "on {dates}", "some": ", starting with {dates}"},
        "and": "and",
        "wet": {"one": "{n} planned watering was not needed because the soil was already wet: skip watering when the soil sensor reads at or below {wet} cbar.",
                "other": "{n} planned waterings were not needed because the soil was already wet: skip watering when the soil sensor reads at or below {wet} cbar."},
        "rain": {"one": "{n} planned watering was not needed because enough rain had fallen{src}.",
                 "other": "{n} planned waterings were not needed because enough rain had fallen{src}."},
        "nothing": "Nothing to change for next season from this season's records.",
    },
    "el": {
        "over": "Την επόμενη σεζόν, προγραμματίστε περίπου {need} m³ για αυτό το χωράφι αντί για {alloc} m³: τόσο χρειάστηκε η καλλιέργεια μετά τη βροχή.",
        "matched": "Η κατανομή των {alloc} m³ ταίριαξε με την ανάγκη της καλλιέργειας (περίπου {need} m³)· κρατήστε την και την επόμενη σεζόν.",
        "under": "Η κατανομή των {alloc} m³ ήταν {pct}% κάτω από την ανάγκη της καλλιέργειας (περίπου {need} m³)· ελέγξτε μήπως η καλλιέργεια έμεινε χωρίς αρκετό νερό.",
        "no_sign": {"one": "{n} προγραμματισμένο πότισμα δεν άφησε ίχνος στο έδαφος· {check} {when}.",
                    "other": "{n} προγραμματισμένα ποτίσματα δεν άφησαν ίχνος στο έδαφος· {check} {when}."},
        "check": {"unknown": "ελέγξτε τη βάνα, τον σωλήνα, την καταγραφή ή τον αισθητήρα",
                  "sensor_works": {"one": "άλλα ποτίσματα σε αυτό το χωράφι έφτασαν στις ρίζες αυτή τη σεζόν, άρα ο αισθητήρας λειτουργεί: ελέγξτε αν έγινε αυτό το πότισμα και αν άνοιξε η βάνα",
                                   "other": "άλλα ποτίσματα σε αυτό το χωράφι έφτασαν στις ρίζες αυτή τη σεζόν, άρα ο αισθητήρας λειτουργεί: ελέγξτε αν έγιναν αυτά τα ποτίσματα και αν άνοιξε η βάνα"},
                  "check_sensor_first": "κανένα πότισμα σε αυτό το χωράφι δεν έφτασε στις ρίζες αυτή τη σεζόν, οπότε ελέγξτε πρώτα τον αισθητήρα (το βάθος του και την επαφή του με το έδαφος) και μετά τα ποτίσματα"},
        "when": {"one": "στις {dates}", "all": "στις {dates}", "some": "ξεκινώντας από τις {dates}"},
        "and": "και",
        "wet": {"one": "{n} προγραμματισμένο πότισμα δεν χρειαζόταν, γιατί το έδαφος ήταν ήδη υγρό: μην ποτίζετε όταν ο αισθητήρας εδάφους δείχνει {wet} cbar ή λιγότερο.",
                "other": "{n} προγραμματισμένα ποτίσματα δεν χρειάζονταν, γιατί το έδαφος ήταν ήδη υγρό: μην ποτίζετε όταν ο αισθητήρας εδάφους δείχνει {wet} cbar ή λιγότερο."},
        "rain": {"one": "{n} προγραμματισμένο πότισμα δεν χρειαζόταν, γιατί είχε βρέξει αρκετά{src}.",
                 "other": "{n} προγραμματισμένα ποτίσματα δεν χρειάζονταν, γιατί είχε βρέξει αρκετά{src}."},
        "nothing": "Από τα στοιχεία αυτής της σεζόν δεν προκύπτει κάτι να αλλάξει την επόμενη.",
    },
    "sl": {
        "over": "Naslednjo sezono za to njivo načrtujte približno {need} m³ namesto {alloc} m³: toliko je pridelek potreboval po dežju.",
        "matched": "Dodelitev {alloc} m³ je ustrezala potrebi pridelka (približno {need} m³); ohranite jo tudi naslednjo sezono.",
        "under": "Dodelitev {alloc} m³ je bila za {pct} % nižja od potrebe pridelka (približno {need} m³); preverite, ali je pridelku primanjkovalo vode.",
        "no_sign": {"one": "{n} načrtovano namakanje ni pustilo sledi v tleh; {check} {when}.",
                    "two": "{n} načrtovani namakanji nista pustili sledi v tleh; {check} {when}.",
                    "few": "{n} načrtovana namakanja niso pustila sledi v tleh; {check} {when}.",
                    "other": "{n} načrtovanih namakanj ni pustilo sledi v tleh; {check} {when}."},
        "check": {"unknown": "preverite ventil, cev, zapis ali senzor",
                  "sensor_works": {"one": "druga namakanja na tej njivi so to sezono dosegla korenine, zato senzor deluje: preverite, ali je bilo to namakanje izvedeno in ali se je ventil odprl,",
                                   "other": "druga namakanja na tej njivi so to sezono dosegla korenine, zato senzor deluje: preverite, ali so bila ta namakanja izvedena in ali se je ventil odprl,"},
                  "check_sensor_first": "nobeno namakanje na tej njivi to sezono ni doseglo korenin, zato najprej preverite senzor (globino in stik s tlemi), nato namakanja"},
        "when": {"one": "za dan {dates}", "all": "za dneve {dates}", "some": "najprej za dneve {dates}"},
        "and": "in",
        "wet": {"one": "{n} načrtovano namakanje ni bilo potrebno, ker so bila tla že vlažna: ne namakajte, ko senzor v tleh kaže {wet} cbar ali manj.",
                "two": "{n} načrtovani namakanji nista bili potrebni, ker so bila tla že vlažna: ne namakajte, ko senzor v tleh kaže {wet} cbar ali manj.",
                "few": "{n} načrtovana namakanja niso bila potrebna, ker so bila tla že vlažna: ne namakajte, ko senzor v tleh kaže {wet} cbar ali manj.",
                "other": "{n} načrtovanih namakanj ni bilo potrebnih, ker so bila tla že vlažna: ne namakajte, ko senzor v tleh kaže {wet} cbar ali manj."},
        "rain": {"one": "{n} načrtovano namakanje ni bilo potrebno, ker je padlo dovolj dežja{src}.",
                 "two": "{n} načrtovani namakanji nista bili potrebni, ker je padlo dovolj dežja{src}.",
                 "few": "{n} načrtovana namakanja niso bila potrebna, ker je padlo dovolj dežja{src}.",
                 "other": "{n} načrtovanih namakanj ni bilo potrebnih, ker je padlo dovolj dežja{src}."},
        "nothing": "Glede na zapise te sezone za naslednjo ni treba ničesar spremeniti.",
    },
    "ro": {
        "over": "Sezonul viitor, planificați aproximativ {need} m³ pentru această parcelă în loc de {alloc} m³: atât a avut nevoie cultura după ploaie.",
        "matched": "Alocarea de {alloc} m³ s-a potrivit cu nevoia culturii (aproximativ {need} m³); păstrați-o și sezonul viitor.",
        "under": "Alocarea de {alloc} m³ a fost cu {pct}% sub nevoia culturii (aproximativ {need} m³); verificați dacă cultura a dus lipsă de apă.",
        "no_sign": {"one": "{n} irigare planificată nu a lăsat nicio urmă în sol; {check} {when}.",
                    "few": "{n} irigări planificate nu au lăsat nicio urmă în sol; {check} {when}.",
                    "other": "{n} de irigări planificate nu au lăsat nicio urmă în sol; {check} {when}."},
        "check": {"unknown": "verificați robinetul, conducta, registrul sau senzorul",
                  "sensor_works": {"one": "alte irigări pe această parcelă au ajuns la rădăcini în acest sezon, deci senzorul funcționează: verificați dacă această irigare a avut loc și dacă robinetul s-a deschis",
                                   "other": "alte irigări pe această parcelă au ajuns la rădăcini în acest sezon, deci senzorul funcționează: verificați dacă aceste irigări au avut loc și dacă robinetul s-a deschis"},
                  "check_sensor_first": "nicio irigare pe această parcelă nu a ajuns la rădăcini în acest sezon, deci verificați mai întâi senzorul (adâncimea și contactul cu solul), apoi irigările"},
        "when": {"one": "pentru data de {dates}", "all": "pentru datele {dates}", "some": "începând cu datele {dates}"},
        "and": "și",
        "wet": {"one": "{n} irigare planificată nu era necesară, deoarece solul era deja umed: nu irigați când senzorul de sol arată {wet} cbar sau mai puțin.",
                "few": "{n} irigări planificate nu erau necesare, deoarece solul era deja umed: nu irigați când senzorul de sol arată {wet} cbar sau mai puțin.",
                "other": "{n} de irigări planificate nu erau necesare, deoarece solul era deja umed: nu irigați când senzorul de sol arată {wet} cbar sau mai puțin."},
        "rain": {"one": "{n} irigare planificată nu era necesară, deoarece plouase suficient{src}.",
                 "few": "{n} irigări planificate nu erau necesare, deoarece plouase suficient{src}.",
                 "other": "{n} de irigări planificate nu erau necesare, deoarece plouase suficient{src}."},
        "nothing": "Din datele acestui sezon nu reiese nimic de schimbat pentru sezonul viitor.",
    },
}


def _join(items: list[str], word: str) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def _big(x) -> str:
    """Whole m³ with a narrow no-break space between thousands (the number checker ignores it)."""
    return "?" if x is None else f"{round(float(x)):,}".replace(",", "\u202f")


def advice_sentences(a: dict, lang: str) -> list[str]:
    """2-4 plain sentences from engine.advice() facts. Numbers come only from those facts."""
    lang = lang if lang in ADVICE else "en"
    t = ADVICE[lang]
    out: list[str] = []
    kw = dict(need=_big(a.get("need_m3")), alloc=_big(a.get("allocated_m3")), pct=fmt(a.get("under_pct")))
    if a.get("allocation") in ("over", "matched", "under"):
        out.append(t[a["allocation"]].format(**kw))
    n = a.get("no_sign_count") or 0
    if n:
        dates = a.get("no_sign_dates") or []
        w = "one" if len(dates) == 1 and n == 1 else ("all" if n <= len(dates) else "some")
        when = t["when"][w].format(dates=_join(dates, t["and"])) if dates else ""
        c = t["check"].get(a.get("no_sign_hint") or "unknown", t["check"]["unknown"])
        if isinstance(c, dict):
            c = c["one" if n == 1 else "other"]
        out.append(t["no_sign"][plural(n, lang)].format(n=n, check=c, when=when)
                   .replace(" .", ".").replace(" ;", ";").replace(" ,", ",").replace(",.", "."))
    n = a.get("wet_count") or 0
    if n:
        out.append(t["wet"][plural(n, lang)].format(n=n, wet=fmt(a.get("wet_cbar"))))
    n = a.get("rain_count") or 0
    if n:
        parts = [rain_src(s, lang).strip()[1:-1] for s in a.get("rain_sources") or [] if s.get("rain_source")]
        src = f" ({'; '.join(parts)})" if parts else ""
        out.append(t["rain"][plural(n, lang)].format(n=n, src=src))
    if not out:
        out.append(t["nothing"])
    return out


def advice_template(a: dict, lang: str) -> str:
    return " ".join(advice_sentences(a, lang))


ADVICE_SYSTEM = (
    "You write for farmers. Rewrite the given next-season advice in {lang} so it sounds natural and "
    "plain, in two to four short sentences. Keep the meaning, every date and every number exactly; use "
    "only numbers that appear in the facts. Soil tension in cbar: lower means wetter. Rain already fell; "
    "never call it a forecast. Keep where the rain was measured. A farm field is 'Χωράφι' in Greek, "
    "'njiva' in Slovenian, 'parcelă' in Romanian; irrigation is 'πότισμα', 'namakanje', 'irigare'. No markdown."
)


# ---------------------------------------------------------------- number checker

NUM = re.compile(r"\d+(?:[.,]\d+)?")


def numbers_in(text: str) -> list[float]:
    text = text.replace("\u202f", "").replace("\u00a0", "")
    out = []
    for m in NUM.findall(text):
        try:
            out.append(float(m.replace(",", ".")))
        except ValueError:
            pass
    return out


def allowed_numbers(obj) -> set[float]:
    found: set[float] = set()

    def walk(x):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            found.add(round(float(x), 1))
            found.add(float(round(float(x))))
        elif isinstance(x, str):
            for n in numbers_in(x):
                found.add(round(n, 1))
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(k)
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)

    walk(obj)
    return found


def numbers_ok(text: str, facts) -> tuple[bool, list[float]]:
    allowed = allowed_numbers(facts)
    bad = [n for n in numbers_in(text)
           if round(n, 1) not in allowed and float(round(n)) not in allowed]
    return (not bad), bad


# ---------------------------------------------------------------- language model

SYSTEM = (
    "You write for farmers and agronomists. Rewrite the given sentence in {lang} so it sounds "
    "natural and plain. Keep the meaning exactly. Use only numbers that appear in the facts. "
    "Rain in the facts already fell; never call it a forecast. Soil tension in cbar: lower means "
    "wetter. The watering dates come from the irrigation plan. A farm field is 'Χωράφι' in Greek, "
    "'njiva' in Slovenian, 'parcelă' in Romanian. One or two short sentences. No markdown. "
    "If the sentence says where the rain was measured (field rain gauge or Open-Meteo archive), keep that source."
)


class Writer:
    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 20.0,
                 fallback_models: list[str] | None = None, fallback_key: str = "",
                 fallback_base_url: str = "", fallback_key_models: list[str] | None = None,
                 extra: list[tuple[str, str, list[str]]] | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        # tried in order when the main one is rate limited or fails: other models on the same key
        # (Groq limits are per model), then the same models on a second key
        base = self.base_url
        routes = [(base, api_key, model)] + [(base, api_key, m) for m in (fallback_models or []) if m and m != model]
        if fallback_key:
            fb = (fallback_base_url or base).rstrip("/")
            fms = fallback_key_models or [m for _, _, m in routes]
            routes += [(fb, fallback_key, m) for m in fms]
        for xurl, xkey, xmodels in extra or []:
            if xurl and xkey:
                routes += [(xurl.rstrip("/"), xkey, m) for m in xmodels]
        self.routes = routes
        self.used_model = ""
        self.timeout = timeout
        self.stats = {"calls": 0, "accepted": 0, "rejected": 0, "errors": 0}
        self.last_error = ""

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    def chat(self, system: str, user: str, max_tokens: int = 300) -> str | None:
        if not self.enabled:
            return None
        self.stats["calls"] += 1
        body = {"model": self.model, "temperature": 0.2, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}]}
        if "gpt-oss" in self.model:
            # reasoning models spend max_tokens on thinking first; keep it short so text comes back
            body["reasoning_effort"] = "low"
            body["max_tokens"] = max_tokens + 600
        errs: list[str] = []
        for url, key, model in self.routes:
            b = dict(body, model=model)
            if url != self.base_url:
                b.pop("reasoning_effort", None)
                b.pop("reasoning_format", None)
                b["max_tokens"] = max_tokens + 600
            elif "gpt-oss" not in model and "qwen3" not in model:
                b.pop("reasoning_effort", None)
                b["max_tokens"] = max_tokens
            elif "qwen3" in model:
                b.pop("reasoning_effort", None)
                b["reasoning_format"] = "hidden"
                b["max_tokens"] = max_tokens + 600
            elif "reasoning_effort" not in b:
                b["reasoning_effort"] = "low"
                b["max_tokens"] = max_tokens + 600
            try:
                r = httpx.post(f"{url}/chat/completions",
                               headers={"Authorization": f"Bearer {key}"},
                               json=b, timeout=max(self.timeout, 45.0))
                if r.status_code in (400, 404, 413, 429, 500, 502, 503):
                    errs.append(f"{model}: HTTP {r.status_code}")
                    self.last_error = "; ".join(errs)
                    continue
                r.raise_for_status()
                out = (r.json()["choices"][0]["message"].get("content") or "")
                out = re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()
                if not out:
                    self.last_error = f"{model}: empty reply"
                    continue
                self.last_error = ""
                self.used_model = model
                return out
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
                errs.append(f"{model}: {type(e).__name__}")
                self.last_error = "; ".join(errs)
                continue
        self.stats["errors"] += 1
        return None

    def sentence(self, v: dict, lang: str) -> dict:
        base = template(v, lang)
        return _cached(self, json.dumps(v, sort_keys=True, default=str), lang, base)

    def advice(self, a: dict, lang: str) -> dict:
        """Next-season advice: template, optionally reworded by the model behind the number checker."""
        base = advice_template(a, lang)
        res = _cached(self, json.dumps(a, sort_keys=True, default=str), lang, base, system=ADVICE_SYSTEM)
        return dict(res, sentences=advice_sentences(a, lang))

    def answer(self, question: str, facts: dict, lang: str) -> dict:
        system = (
            "You answer questions about irrigation on the Greek pilot farms, ONLY from the JSON "
            f"facts provided. Answer in {LANGS.get(lang, 'English')}, in at most three plain "
            "sentences. Use only numbers that appear in the facts. If the facts do not answer "
            "the question, say so plainly. Rain in the facts already fell. No markdown."
        )
        user = f"Facts: {json.dumps(facts, default=str, separators=(',', ':'))}\n\nQuestion: {question}"
        out = self.chat(system, user, max_tokens=400)
        if not out:
            return {"text": None, "source": "unavailable", "note": self.last_error or None}
        ok, bad = numbers_ok(out, facts)
        if not ok:
            self.stats["rejected"] += 1
            return {"text": None, "source": "rejected", "unsupported_numbers": bad}
        self.stats["accepted"] += 1
        return {"text": out, "source": "model"}


_cache: dict[tuple[str, ...], dict] = {}


def _cached(w: Writer, vkey: str, lang: str, base: str, system: str = SYSTEM) -> dict:
    k = (vkey, lang, system[:40])
    if k in _cache:
        return _cache[k]
    res = {"text": base, "source": "template"}
    if w.enabled:
        v = json.loads(vkey)
        out = w.chat(system.format(lang=LANGS.get(lang, "English")),
                     f"Facts: {vkey}\nSentence: {base}")
        if out:
            ok, bad = numbers_ok(out, {"facts": v, "base": base})
            if ok:
                w.stats["accepted"] += 1
                res = {"text": out, "source": "model", "template": base}
            else:
                w.stats["rejected"] += 1
                res = {"text": base, "source": "template", "rejected": out,
                       "unsupported_numbers": bad}
    _cache[k] = res
    return res
