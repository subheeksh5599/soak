"""Verdict rules, hourly re-check, season budget and overview, on small hand-built inputs."""
from datetime import datetime, timedelta, timezone

import pytest

from app import engine
from app.engine import FieldData, Rules, Series, Verdict
from app.normalize import Reading, Watering, YieldRec
from app.weather import FIELD_GAUGE

UTC = timezone.utc
DAY0 = datetime(2024, 7, 10, tzinfo=UTC)          # watering day (UTC midnight)
WTS = DAY0 + timedelta(hours=6)                    # watering logged at 06:00 UTC
PUBLIC = "Open-Meteo archive at Larisa (prefecture capital)"


def watering(field="F1", ts=WTS, m3=10.0, has_time=True):
    return Watering(field, ts, has_time, m3, ts.year, "row 0")


def tension_field(before, after, rain=None, public_rain=None):
    """Daily tension: one reading the day before, then one per day for the watering day and the next two."""
    pts = [(DAY0 - timedelta(days=1), before)]
    pts += [(DAY0 + timedelta(days=i), v) for i, v in enumerate(after)]
    fd = FieldData(tension=Series(pts))
    if rain is not None:
        fd.rain = Series(rain)
    if public_rain is not None:
        fd.public_rain = Series(public_rain)
        fd.public_rain_source = PUBLIC
        fd.public_rain_town = "Larisa"
    return fd


def judge_t(fd, rules=None):
    return engine.judge(watering(), fd, rules or Rules(), 0)


# ---------------------------------------------------------------- tension verdicts


def test_already_wet_is_not_needed():
    v = judge_t(tension_field(8, [7, 7, 8]))
    assert (v.verdict, v.reason) == ("not_needed", "already_wet")
    assert v.evidence[0]["before"] == 8 and v.evidence[0]["unit"] == "cbar"


def test_wet_threshold_is_inclusive():
    v = judge_t(tension_field(10, [10, 10, 10]))
    assert (v.verdict, v.reason) == ("not_needed", "already_wet")


def test_tension_fall_reaches_roots():
    v = judge_t(tension_field(40, [38, 25, 30]))
    assert (v.verdict, v.reason) == ("reached_roots", "tension_fell")
    ev = v.evidence[0]
    assert ev["before"] == 40 and ev["peak"] == 25 and ev["rise"] == 15
    assert v.root_depth == "root zone"


def test_small_fall_is_no_trace():
    # 40 -> 38: falls 2 cbar, below both 3 cbar and 20% of 40 (= 8)
    v = judge_t(tension_field(40, [39, 38, 39]))
    assert (v.verdict, v.reason) == ("no_trace", "no_drop")


def test_fall_must_pass_both_absolute_and_relative_threshold():
    # 100 -> 85: 15 cbar is >= 3 but < 20% of 100, so no trace
    assert judge_t(tension_field(100, [90, 85, 88])).verdict == "no_trace"
    # 100 -> 80: exactly 20%, reaches the roots
    assert judge_t(tension_field(100, [90, 80, 88])).verdict == "reached_roots"
    # 12 -> 10: 2 cbar >= 20% of 12 but < 3 cbar, so no trace
    assert judge_t(tension_field(12, [11, 10, 11])).verdict == "no_trace"


def test_sensor_pinned_at_limit_cannot_judge():
    v = judge_t(tension_field(199, [199, 200, 199]))
    assert (v.verdict, v.reason) == ("no_sensor", "sensor_at_limit")


def test_sensor_leaving_the_limit_is_judged():
    # pinned before, real reading after: the drop is real
    v = judge_t(tension_field(199, [199, 60, 70]))
    assert v.verdict == "reached_roots"


def test_no_readings_around_watering_is_no_sensor():
    far = FieldData(tension=Series([(DAY0 - timedelta(days=20), 40), (DAY0 + timedelta(days=20), 20)]))
    v = judge_t(far)
    assert v.verdict == "no_sensor"
    assert v.evidence[0]["before"] is None and v.evidence[0]["peak"] is None


def test_no_readings_after_watering_is_no_sensor():
    fd = FieldData(tension=Series([(DAY0 - timedelta(days=1), 40)]))
    assert judge_t(fd).verdict == "no_sensor"


def test_field_without_any_sensor_is_no_sensor():
    v = engine.judge(watering(), None, Rules(), 3)
    assert v.verdict == "no_sensor" and v.id == "F1-3" and v.rain_mm is None


def test_rain_from_field_gauge_makes_watering_not_needed():
    rain = [(DAY0 - timedelta(hours=12), 3.0), (DAY0 + timedelta(hours=10), 2.5)]
    v = judge_t(tension_field(40, [38, 25, 30], rain=rain))
    assert (v.verdict, v.reason) == ("not_needed", "rain")
    assert v.rain_mm == 5.5
    assert v.rain_source == FIELD_GAUGE and v.rain_town is None


def test_rain_below_threshold_does_not_override():
    rain = [(DAY0 + timedelta(hours=10), 4.9)]
    v = judge_t(tension_field(40, [38, 25, 30], rain=rain))
    assert v.verdict == "reached_roots"
    assert v.rain_mm == 4.9 and v.rain_source == FIELD_GAUGE


def test_public_rain_carries_its_source_and_town():
    pub = [(DAY0 + timedelta(hours=h), 1.0) for h in range(6)]   # 6 mm at the prefecture capital
    v = judge_t(tension_field(40, [38, 25, 30], public_rain=pub))
    assert (v.verdict, v.reason) == ("not_needed", "rain")
    assert v.rain_mm == 6.0
    assert v.rain_source == PUBLIC and v.rain_town == "Larisa"


def test_rain_threshold_follows_rules():
    rain = [(DAY0 + timedelta(hours=10), 6.0)]
    v = judge_t(tension_field(40, [38, 25, 30], rain=rain), Rules(rain_mm=10.0))
    assert v.verdict == "reached_roots"


# ---------------------------------------------------------------- soil-moisture (%) verdicts


def soil_field(before, peak, depth=30.0, history=(10, 20, 30, 35, 40)):
    s = [(DAY0 - timedelta(days=30 + i), float(x)) for i, x in enumerate(history)]
    s += [(DAY0, float(before)), (WTS + timedelta(hours=6), float(peak))]
    fd = FieldData()
    fd.soil[depth] = Series(s)
    vals = [v for _, v in s]
    fd.points[depth] = {"full": engine.percentile(vals, 85), "refill": engine.percentile(vals, 15)}
    return fd


def test_soil_rise_reaches_roots():
    v = judge_t(soil_field(20, 26))
    assert (v.verdict, v.reason) == ("reached_roots", "root_rose")
    assert v.evidence[0]["rise"] == 6 and v.root_depth == "30 cm"


def test_soil_no_rise_is_no_trace():
    assert judge_t(soil_field(20, 21)).verdict == "no_trace"


def test_soil_already_full_is_not_needed():
    fd = soil_field(45, 46)
    fd.points[30.0]["full"] = 40.0          # field's full point well below the reading before
    v = judge_t(fd)
    assert (v.verdict, v.reason) == ("not_needed", "already_full")


# ---------------------------------------------------------------- hourly re-check


def hourly(before_val, after_vals):
    """24 hourly points before the watering at before_val, then after_vals hour by hour."""
    pts = [(WTS - timedelta(hours=24 - i), before_val) for i in range(24)]
    pts += [(WTS + timedelta(hours=i), v) for i, v in enumerate(after_vals)]
    return pts


def test_hourly_dip_flips_no_trace_to_reached_roots():
    daily = judge_t(tension_field(40, [39, 38, 39]))
    assert daily.verdict == "no_trace" and daily.resolution == "daily"
    # a 4-hour dip to 25 cbar that the daily means smoothed away
    after = [40, 40, 25, 25, 25, 25, 40, 40, 40, 40]
    out = engine.rejudge_hourly(daily, hourly(40, after), None, Rules())
    assert (out.verdict, out.reason) == ("reached_roots", "tension_fell")
    assert out.resolution == "hourly"
    assert out.evidence[0]["before"] == 40 and out.evidence[0]["peak"] == 25
    assert out.evidence[0]["unit"] == "cbar"
    assert (out.id, out.m3, out.date) == (daily.id, daily.m3, daily.date)


def test_hourly_single_hour_spike_is_smoothed_out():
    daily = judge_t(tension_field(40, [39, 38, 39]))
    after = [40, 40, 5, 40, 40, 40]          # one bad hour: 3-hour median stays at 40
    out = engine.rejudge_hourly(daily, hourly(40, after), None, Rules())
    assert out.verdict == "no_trace" and out.resolution == "hourly"
    assert out.evidence[0]["peak"] == 40


def test_hourly_needs_enough_points():
    daily = judge_t(tension_field(40, [39, 38, 39]))
    few = [(WTS - timedelta(hours=1), 40), (WTS + timedelta(hours=1), 20)]
    assert engine.rejudge_hourly(daily, few, None, Rules()) is daily


def test_hourly_gauge_rain_overrides_and_is_cited():
    daily = judge_t(tension_field(40, [38, 25, 30]))
    out = engine.rejudge_hourly(daily, hourly(40, [40, 30, 25, 25, 30, 35]), 7.0, Rules())
    assert (out.verdict, out.reason) == ("not_needed", "rain")
    assert out.rain_mm == 7.0 and out.rain_source == FIELD_GAUGE and out.rain_town is None


def test_hourly_keeps_daily_public_rain_when_no_gauge():
    pub = [(DAY0 + timedelta(hours=2), 2.0)]
    daily = judge_t(tension_field(40, [39, 38, 39], public_rain=pub))
    out = engine.rejudge_hourly(daily, hourly(40, [40, 25, 25, 25, 40, 40]), None, Rules())
    assert out.verdict == "reached_roots"
    assert out.rain_mm == 2.0 and out.rain_source == PUBLIC and out.rain_town == "Larisa"


# ---------------------------------------------------------------- budgets


def irrigation_record(**kw):
    rec = {
        "fieldId": "F1", "year": 2024, "status": "complete", "reason": None,
        "seasonStart": "2024-04-01", "seasonEnd": "2024-09-30",
        "areaStremma": 10.0, "efficiency": 0.8, "targetEventCount": 12,
        "areaDiscrepancy": False,
        "seasonalTotals": {"etcMm": 500.0, "effectiveRainMm": 100.0, "rainMm": 140.0, "volumeM3": 6000.0},
        "events": [{"date": "2024-07-10", "allocatedWaterM3": 500.0}],
    }
    rec.update(kw)
    return rec


def test_budget_need_and_overuse():
    b = engine.budgets([irrigation_record()])[("F1", 2024)]
    # need_mm = (500 - 100) / 0.8 = 500 mm; x 10 stremma = 5000 m3; 6000 allocated = 20% over
    assert b["need_m3"] == 5000
    assert b["over_pct"] == 20
    assert b["etc_mm"] == 500 and b["eff_rain_mm"] == 100 and b["rain_mm"] == 140
    assert b["allocated_m3"] == 6000 and b["target_events"] == 12
    assert b["efficiency"] == 0.8 and b["area_flag"] is False
    assert b["season_start"] == "2024-04-01"


def test_budget_under_allocation_is_negative():
    rec = irrigation_record(seasonalTotals={"etcMm": 500.0, "effectiveRainMm": 100.0,
                                            "rainMm": 140.0, "volumeM3": 4000.0})
    assert engine.budgets([rec])[("F1", 2024)]["over_pct"] == -20


def test_budget_rain_covers_need():
    rec = irrigation_record(seasonalTotals={"etcMm": 80.0, "effectiveRainMm": 100.0,
                                            "rainMm": 120.0, "volumeM3": 300.0})
    b = engine.budgets([rec])[("F1", 2024)]
    assert b["need_m3"] == 0 and b["over_pct"] is None


@pytest.mark.parametrize("change", [
    {"status": "incomplete"}, {"areaStremma": None}, {"efficiency": 0},
    {"seasonalTotals": {"etcMm": 500.0, "rainMm": 1.0, "volumeM3": 10.0}},
])
def test_budget_needs_complete_inputs(change):
    b = engine.budgets([irrigation_record(**change)])[("F1", 2024)]
    assert b["need_m3"] is None and b["over_pct"] is None


def test_budget_keys_are_string_field_and_int_year():
    out = engine.budgets([irrigation_record(fieldId=77, year="2023"), {"year": 2024}])
    assert list(out) == [("77", 2023)]


def test_budget_attached_to_season_row():
    bud = engine.budgets([irrigation_record()])
    rows = engine.seasons([], [], bud)
    assert len(rows) == 1 and rows[0]["budget"]["need_m3"] == 5000 and rows[0]["waterings"] == 0


# ---------------------------------------------------------------- seasons & overview


def V(field, verdict, m3, year=2024, n=0, date="2024-07-10"):
    return Verdict(id=f"{field}-{n}", field=field, ts=f"{date}T06:00:00+00:00", date=date, time="09:00",
                   year=year, m3=m3, verdict=verdict, reason="x", root_depth="root zone", evidence=[],
                   rain_mm=None, ref="row 0")


def sample_verdicts():
    return [
        V("A", "reached_roots", 10, n=0), V("A", "no_trace", 20, n=1), V("A", "no_trace", 5, n=2),
        V("A", "not_needed", 7, n=3), V("B", "not_needed", 30, n=4), V("B", "no_sensor", 100, n=5),
        V("C", "no_sensor", 50, n=6, year=2023), V("B", "no_trace", None, n=7),
    ]


def test_overview_counts_and_m3_add_up():
    vs = sample_verdicts()
    o = engine.overview(vs, [])
    assert o["waterings_logged"] == 8
    assert o["waterings_judged"] == 6
    assert o["fields"] == 3 and o["fields_judged"] == 2
    assert o["years"] == [2023, 2024]
    assert o["counts"] == {"reached_roots": 1, "not_needed": 2, "shallow": 0, "too_deep": 0,
                           "no_trace": 3, "no_sensor": 2}
    assert sum(o["counts"].values()) == o["waterings_logged"]
    assert o["no_sign_or_not_needed_count"] == 5
    assert o["m3_no_sign"] == 25                     # no_trace only: 20 + 5 (+ None)
    assert o["m3_no_sign_or_not_needed"] == 62       # + not_needed 7 + 30
    not_needed_m3 = sum(v.m3 or 0 for v in vs if v.verdict == "not_needed")
    assert o["m3_no_sign_or_not_needed"] == o["m3_no_sign"] + not_needed_m3
    assert o["m3_judged"] == 72                      # no_sensor waterings excluded
    assert "m3_wasted" not in o
    assert o["worst"] == {"field": "A", "year": 2024, "no_trace": 2, "m3_no_sign": 32}


def test_overview_empty():
    o = engine.overview([], [])
    assert o["waterings_logged"] == 0 and o["years"] is None and o["worst"] is None
    assert o["m3_no_sign"] == 0 and o["m3_no_sign_or_not_needed"] == 0


def test_seasons_rows_and_peer_rank():
    vs = sample_verdicts()
    ys = [YieldRec("A", 2024, "Cotton", 10.0, 400.0, None), YieldRec("B", 2024, "cotton", 5.0, None, 3000.0)]
    rows = {(r["field"], r["year"]): r for r in engine.seasons(vs, ys)}
    a, b = rows[("A", 2024)], rows[("B", 2024)]
    assert a["waterings"] == 4 and a["m3_total"] == 42 and a["m3_no_sign_or_not_needed"] == 32
    assert a["yield_kg"] == 4000 and a["kg_per_m3"] == round(4000 / 42, 2)
    assert a["m3_per_stremma"] == 4.2
    assert b["kg_per_m3"] == 23.08                   # 3000 / 130 (no_sensor m3 still counts as used)
    assert (a["peer_rank"], b["peer_rank"]) == (1, 2) and a["peer_count"] == 2
    assert ("C", 2023) in rows and rows[("C", 2023)]["crop"] is None


def test_suggestion_is_median_of_reached_roots():
    rules = Rules()
    fd = tension_field(40, [38, 25, 30])
    ws = [Watering("F1", WTS, True, m, 2024, f"row {i}") for i, m in enumerate((10.0, 20.0, 60.0))]
    out = engine.judge_all(ws, {"F1": fd}, rules)
    assert all(v.verdict == "reached_roots" for v in out)
    assert all(v.suggestion_m3 == 20 for v in out)


# ---------------------------------------------------------------- data checks & fix list


def test_sensor_checks_at_limit_not_reported_as_stuck():
    pts = [(DAY0 + timedelta(days=i), 199.0) for i in range(10)]
    checks = engine.sensor_checks({"F1": FieldData(tension=Series(pts))}, Rules())
    kinds = {c["kind"] for c in checks}
    assert "at_limit" in kinds and "stuck" not in kinds
    at = next(c for c in checks if c["kind"] == "at_limit")
    assert at["count"] == 10 and at["share"] == 100


def test_sensor_checks_stuck_value_and_gap():
    pts = [(DAY0 + timedelta(days=i), 42.0) for i in range(6)] + [(DAY0 + timedelta(days=10), 30.0)]
    checks = engine.sensor_checks({"F1": FieldData(tension=Series(pts))}, Rules())
    stuck = next(c for c in checks if c["kind"] == "stuck")
    assert stuck["value"] == 42 and stuck["hours"] == 120
    gap = next(c for c in checks if c["kind"] == "gap")
    assert gap["hours"] == 120


def test_fix_list_orders_repeated_no_trace_first():
    vs = sample_verdicts()
    checks = [{"field": "B", "kind": "stuck", "hours": 100}, {"field": "B", "kind": "gap", "hours": 50}]
    unlogged = [{"field": "C", "date": "2024-07-01"}, {"field": "C", "date": "2024-07-05"}]
    items = engine.fix_list(vs, checks, unlogged)
    assert [i["kind"] for i in items] == ["repeated_no_trace", "stuck", "unlogged_water"]
    assert items[0] == {"field": "A", "kind": "repeated_no_trace", "year": 2024, "count": 2, "m3": 25,
                        "dates": ["2024-07-10", "2024-07-10"], "hint": "sensor_works", "roots_same_season": 1}
    assert items[2]["count"] == 2


def test_build_fields_splits_kinds_and_drops_bad_tension():
    rs = [Reading("F1", DAY0, "tension", None, 40.0, "WATERMARK"),
          Reading("F1", DAY0 + timedelta(days=1), "tension", None, 999.0, "WATERMARK"),
          Reading("F1", DAY0, "rain", None, 2.0, "RAINMM"),
          Reading("F2", DAY0, "soil", 30.0, 25.0, "sm_30cm")]
    fields = engine.build_fields(rs, Rules())
    assert len(fields["F1"].tension) == 1 and fields["F1"].rain.v == [2.0]
    assert 30.0 in fields["F2"].soil and fields["F2"].tension is None


# ---------------------------------------------------------------- configurable thresholds


def test_changed_wet_threshold_changes_verdict():
    fd = tension_field(15, [14, 14, 15])
    assert judge_t(fd).verdict == "no_trace"
    assert judge_t(fd, Rules(wet_cbar=15.0)).reason == "already_wet"


def test_changed_drop_thresholds_change_verdict():
    fd = tension_field(40, [39, 37, 39])  # falls 3 cbar, below 20% of 40
    assert judge_t(fd).verdict == "no_trace"
    assert judge_t(fd, Rules(drop_frac=0.05)).verdict == "reached_roots"
    fd = tension_field(40, [38, 25, 30])  # falls 15 cbar
    assert judge_t(fd, Rules(drop_cbar=20.0)).verdict == "no_trace"


def test_changed_max_threshold_changes_verdict():
    fd = tension_field(150, [150, 150, 150])
    assert judge_t(fd).verdict == "no_trace"
    assert judge_t(fd, Rules(max_cbar=150.0)).reason == "sensor_at_limit"


def test_changed_at_limit_count_changes_check():
    pts = [(DAY0 + timedelta(days=i), 199.0) for i in range(5)]
    fields = {"F1": FieldData(tension=Series(pts))}
    assert "at_limit" not in {c["kind"] for c in engine.sensor_checks(fields, Rules())}
    assert "at_limit" in {c["kind"] for c in engine.sensor_checks(fields, Rules(at_limit_count=5))}


def test_threshold_env_vars_reach_rules(monkeypatch):
    from app import config
    from app.state import State
    defaults = State(config.load()).rules
    assert (defaults.wet_cbar, defaults.dry_cbar, defaults.drop_cbar, defaults.drop_frac,
            defaults.max_cbar, defaults.at_limit_count) == (10.0, 30.0, 3.0, 0.2, 199.0, 7)
    for k, v in {"SOAK_WET_CBAR": "12", "SOAK_DRY_CBAR": "40", "SOAK_DROP_CBAR": "5",
                 "SOAK_DROP_FRAC": "0.1", "SOAK_MAX_CBAR": "180", "SOAK_AT_LIMIT_COUNT": "3"}.items():
        monkeypatch.setenv(k, v)
    r = State(config.load()).rules
    assert (r.wet_cbar, r.dry_cbar, r.drop_cbar, r.drop_frac, r.max_cbar, r.at_limit_count) == \
        (12.0, 40.0, 5.0, 0.1, 180.0, 3)
    assert judge_t(tension_field(12, [12, 12, 12]), r).reason == "already_wet"


# ---------------------------------------------------------------- no-sign next step


@pytest.mark.parametrize("roots,nt,hint", [(1, 1, "sensor_works"), (3, 5, "sensor_works"),
                                           (0, 2, "check_sensor_first"), (0, 7, "check_sensor_first"),
                                           (0, 1, "unknown"), (0, 0, "unknown")])
def test_no_sign_hint_rule(roots, nt, hint):
    assert engine.no_sign_hint(roots, nt) == hint


def test_cause_hints_sensor_works_same_field_and_season_only():
    vs = [V("A", "no_trace", 10, n=1), V("A", "reached_roots", 10, n=2), V("A", "reached_roots", 10, n=3),
          V("A", "reached_roots", 10, n=4, year=2023), V("B", "reached_roots", 10, n=5)]
    engine.cause_hints(vs)
    assert (vs[0].cause_hint, vs[0].roots_same_season) == ("sensor_works", 2)   # 2023 and field B not counted
    assert vs[1].cause_hint is None and vs[1].roots_same_season is None


def test_cause_hints_check_sensor_first_when_no_watering_reached_roots():
    vs = [V("A", "no_trace", 10, n=1), V("A", "no_trace", 10, n=2), V("A", "not_needed", 10, n=3),
          V("A", "reached_roots", 10, n=4, year=2023)]                           # other season: ignored
    engine.cause_hints(vs)
    assert [v.cause_hint for v in vs[:2]] == ["check_sensor_first"] * 2
    assert vs[0].roots_same_season == 0


def test_cause_hints_unknown_with_a_single_judged_watering():
    vs = [V("A", "no_trace", 10, n=1), V("A", "no_sensor", 10, n=2), V("A", "not_needed", 10, n=3)]
    engine.cause_hints(vs)
    assert vs[0].cause_hint == "unknown"
    assert vs[0].public()["cause_hint"] == "unknown" and "roots_same_season" in vs[0].public()


def test_cause_hints_recomputed_after_a_verdict_changes():
    vs = [V("A", "no_trace", 10, n=1), V("A", "no_trace", 10, n=2)]
    engine.cause_hints(vs)
    assert vs[0].cause_hint == "check_sensor_first"
    vs[1] = V("A", "reached_roots", 10, n=2)                                     # e.g. the hourly re-check
    engine.cause_hints(vs)
    assert vs[0].cause_hint == "sensor_works"


def test_overview_counts_no_sign_hints():
    vs = sample_verdicts()
    engine.cause_hints(vs)
    assert engine.overview(vs, [])["no_sign_hints"] == {"sensor_works": 2, "check_sensor_first": 0, "unknown": 1}
