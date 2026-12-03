"""Rain sources and prefecture lookup. No network: httpx is replaced by a fake client."""
from datetime import datetime, timedelta, timezone

import pytest

from app import weather
from app.engine import FieldData, Series

UTC = timezone.utc
T0 = datetime(2024, 7, 10, tzinfo=UTC)
A, B = T0 - timedelta(hours=24), T0 + timedelta(hours=48)


def fd_with(gauge=None, public=None):
    fd = FieldData()
    if gauge is not None:
        fd.rain = Series(gauge)
    if public is not None:
        fd.public_rain = Series(public)
        fd.public_rain_source = weather.source_label("LARISAS")
        fd.public_rain_town = weather.town("LARISAS")
    return fd


def test_rain_between_prefers_field_gauge():
    fd = fd_with(gauge=[(T0, 1.0), (T0 + timedelta(hours=1), 0.5)], public=[(T0, 9.0)])
    assert fd.rain_between(A, B) == (1.5, weather.FIELD_GAUGE, None)


def test_gauge_reading_zero_is_zero_not_public():
    fd = fd_with(gauge=[(T0, 0.0)], public=[(T0, 9.0)])
    assert fd.rain_between(A, B) == (0.0, weather.FIELD_GAUGE, None)


def test_rain_between_falls_back_to_public_rain():
    # gauge exists but has nothing in this window
    fd = fd_with(gauge=[(T0 - timedelta(days=30), 4.0)], public=[(T0, 2.0), (T0 + timedelta(hours=3), 3.25)])
    mm, src, town = fd.rain_between(A, B)
    assert mm == 5.2 or mm == 5.3     # rounded to 1 decimal
    assert src == "Open-Meteo archive at Larisa (prefecture capital)" and town == "Larisa"


def test_rain_between_none_when_no_data():
    assert FieldData().rain_between(A, B) == (None, None, None)
    fd = fd_with(gauge=[(T0 - timedelta(days=30), 4.0)], public=[(T0 + timedelta(days=30), 2.0)])
    assert fd.rain_between(A, B) == (None, None, None)


def test_rain_between_window_is_inclusive():
    fd = fd_with(gauge=[(A, 1.0), (B, 2.0), (B + timedelta(seconds=1), 50.0)])
    assert fd.rain_between(A, B)[0] == 3.0


@pytest.mark.parametrize("name", ["N. LARISAS", "n-larisas", "N LARISAS", "Nomos Larisas", "larisas",
                                  "Ν. Λαρίσης", "ΛΑΡΙΣΑΣ", "  N.  LARISAS "])
def test_prefecture_names_normalise_to_larisa(name):
    c = weather.capital_for(name)
    assert c is not None
    key, town, lat, lon = c
    assert key == "LARISAS" and town == "Larisa"
    assert (lat, lon) == (39.6390, 22.4191)


@pytest.mark.parametrize("name", [None, "", "N. ATLANTIS", "PARIS"])
def test_unknown_prefecture_is_none(name):
    assert weather.capital_for(name) is None


def test_other_prefectures_and_greek_aliases():
    assert weather.capital_for("N. PELLAS")[1] == "Edessa"
    assert weather.capital_for("Ν. Ημαθίας")[1] == "Veroia"
    assert weather.capital_for("AGIO OROS")[1] == "Karyes"
    assert all(len(v) == 3 for v in weather.CAPITALS.values())


def test_source_label():
    assert weather.source_label("PELLAS") == "Open-Meteo archive at Edessa (prefecture capital)"


class FakeResp:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise weather.httpx.HTTPStatusError("boom", request=None, response=None)

    def json(self):
        return self.payload


class FakeClient:
    calls: list = []

    def __init__(self, timeout=None):
        pass

    def get(self, url, params=None):
        FakeClient.calls.append(params)
        if params["start_date"].startswith("2024"):
            # Athens summer time is UTC+3
            return FakeResp({"hourly": {"time": ["2024-07-10T03:00", "2024-07-10T04:00", "2024-07-10T05:00"],
                                        "precipitation": [1.2, None, 0.0]}})
        return FakeResp({"hourly": {"time": [], "precipitation": []}})

    def close(self):
        pass


@pytest.fixture
def fake_net(monkeypatch, tmp_path):
    FakeClient.calls = []
    monkeypatch.setattr(weather.httpx, "Client", FakeClient)
    monkeypatch.setattr(weather, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(weather, "CACHE_FILE", tmp_path / "rain.json")
    return tmp_path


def test_load_rain_parses_open_meteo_and_converts_to_utc(fake_net):
    out, rep = weather.load_rain({"N. LARISAS", "N. NOWHERE"})
    assert list(out) == ["LARISAS"]
    assert out["LARISAS"] == [(datetime(2024, 7, 10, 0, tzinfo=UTC), 1.2),
                              (datetime(2024, 7, 10, 2, tzinfo=UTC), 0.0)]   # None hour skipped
    assert rep["ok"] is True and rep["rows"] == 2
    assert rep["meta"]["prefectures_unmapped"] == ["N. NOWHERE"]
    assert rep["meta"]["fetched_now"] == 1
    assert len(FakeClient.calls) == 6                                         # one request per year
    assert all(p["hourly"] == "precipitation" and p["latitude"] == 39.639 for p in FakeClient.calls)
    assert (fake_net / "rain.json").exists()


def test_load_rain_uses_cache_second_time(fake_net):
    weather.load_rain({"N. LARISAS"})
    FakeClient.calls = []
    out, rep = weather.load_rain({"N. LARISAS"})
    assert FakeClient.calls == [] and rep["meta"]["from_cache"] == 1
    assert len(out["LARISAS"]) == 2


def test_load_rain_failure_reports_error_and_invents_nothing(fake_net, monkeypatch):
    class Down(FakeClient):
        def get(self, url, params=None):
            return FakeResp({}, status=503)
    monkeypatch.setattr(weather.httpx, "Client", Down)
    monkeypatch.setattr(weather.time, "sleep", lambda s: None)
    out, rep = weather.load_rain({"N. LARISAS"})
    assert out == {} and rep["ok"] is False
    assert "LARISAS" in rep["error"] and rep["meta"]["prefectures_failed"] == ["LARISAS"]
