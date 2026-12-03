"""Number parsing and column detection on raw records of unknown shape."""
from datetime import datetime, timezone

import pytest

from app import normalize as n

UTC = timezone.utc


@pytest.mark.parametrize("junk", ["", "   ", "abc", "12abc", "--", "n/a", "1.2.3", "1,2,3", None, True, False,
                                  "nan", "NaN", "inf", "-Infinity", float("nan")])
def test_to_float_junk_is_none(junk):
    assert n.to_float(junk) is None


@pytest.mark.parametrize("raw,val", [(3, 3.0), (2.5, 2.5), ("4", 4.0), (" 12.5 ", 12.5), ("1,5", 1.5),
                                     ("-0,25", -0.25), ("1 000", 1000.0), ("1\u202f000", 1000.0)])
def test_to_float_numbers(raw, val):
    assert n.to_float(raw) == val


def test_to_time_forms():
    assert n.to_time("2024-07-10") == (datetime(2024, 7, 10, tzinfo=UTC), False)
    assert n.to_time("10/07/2024") == (datetime(2024, 7, 10, tzinfo=UTC), False)
    assert n.to_time("2024-07-10T09:00:00+03:00") == (datetime(2024, 7, 10, 6, tzinfo=UTC), True)
    assert n.to_time("2024-07-10T06:00:00Z") == (datetime(2024, 7, 10, 6, tzinfo=UTC), True)
    assert n.to_time(1720591200000)[0] == datetime(2024, 7, 10, 6, tzinfo=UTC)
    assert n.to_time("yesterday") == (None, False)
    assert n.to_time("") == (None, False)


def test_norm_key():
    assert n.norm_key("fieldId") == "field_id"
    assert n.norm_key("Allocated Water (m3)") == "allocated_water_m3"


@pytest.mark.parametrize("name,expected", [
    ("WATERMARK", ("tension", None)), ("soil_tension_cbar", ("tension", None)),
    ("RAINMM", ("rain", None)), ("precipitation", ("rain", None)),
    ("soil_moisture_30cm", ("soil", 30.0)), ("VWC 200mm", ("soil", 20.0)), ("soil water 0.3 m", ("soil", 30.0)),
    ("air_temperature", (None, None)),
])
def test_classify(name, expected):
    assert n.classify(name) == expected


def test_sensor_readings_long_layout():
    rows = [{"fieldId": 101, "timestamp": "2024-07-10T00:00:00Z", "measurement": "WATERMARK", "value": "35,5"},
            {"fieldId": 101, "timestamp": "2024-07-10T00:00:00Z", "measurement": "RAINMM", "value": 2},
            {"fieldId": 101, "timestamp": "2024-07-10T00:00:00Z", "measurement": "AIRTEMP", "value": 30},
            {"timestamp": "2024-07-10T00:00:00Z", "measurement": "RAINMM", "value": 2}]   # no field: dropped
    rs = n.sensor_readings(rows)
    assert [(r.field, r.kind, r.value) for r in rs] == [("101", "tension", 35.5), ("101", "rain", 2.0)]


def test_sensor_readings_wide_layout_and_fractions():
    rows = [{"plot_id": "P1", "date": "2024-07-10", "soil_moisture_10cm": 0.21, "soil_moisture_30cm": "0.30",
             "lat": 39.6, "rain_mm": 0}]
    rs = sorted(n.sensor_readings(rows), key=lambda r: (r.kind, r.depth_cm or 0))
    assert [(r.kind, r.depth_cm, round(r.value, 1)) for r in rs] == [
        ("rain", None, 0.0), ("soil", 10.0, 21.0), ("soil", 30.0, 30.0)]


def test_field_map_override():
    rows = [{"weird": "X9", "when": "2024-07-10", "measurement": "WATERMARK", "value": 12}]
    rs = n.sensor_readings(rows, {"field": "weird", "time": "when"})
    assert len(rs) == 1 and rs[0].field == "X9"


def test_waterings_from_event_list():
    rows = [{"fieldId": 5.0, "year": 2024, "events": [
        {"date": "2024-07-10", "allocatedWaterM3": "40,5"},
        {"date": "2024-07-20T08:00:00Z", "volume": 30},
        {"date": "not a date", "volume": 30}]}]
    ws = n.waterings(rows)
    assert [(w.field, w.ts.date().isoformat(), w.has_time, w.m3, w.year) for w in ws] == [
        ("5", "2024-07-10", False, 40.5, 2024), ("5", "2024-07-20", True, 30.0, 2024)]
    assert ws[1].ref == "row 0, event 1"


def test_yields():
    ys = n.yields([{"field_id": "A", "year": "2024", "crop": "Cotton", "field_area": "12,5",
                    "yield_per_stremma": 380}])
    assert ys == [n.YieldRec("A", 2024, "Cotton", 12.5, 380.0, None)]
