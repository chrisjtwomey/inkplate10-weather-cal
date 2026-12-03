"""Weather-service parsers driven by canned JSON fixtures via `responses`."""
import inspect
import json
import re
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests
import responses
from freezegun import freeze_time

from weather.accuweather import accuweather
from weather.meteireann import meteireann
from weather.openmeteo import openmeteo
from weather.openweathermap import openweathermap
from weather.accuweather.accuweather import AccuweatherService
from weather.openweathermap.openweathermap import OpenWeatherMapService
from weather.mock import mock
from weather.mock.mock import MockWeatherService
from weather.meteireann.meteireann import MetEireannService
from weather.openmeteo.openmeteo import OpenMeteoService
from weather.registry import registered_services, _REGISTRY
from weather.service import (DATASET_NAMES, REQUEST_TIMEOUT_S, RETRY_WAITS_S, SKIES, DeferredWeather,
                             WeatherFetchError, WeatherService, sky_of)


def _load(fixtures_dir, name):
    with open(fixtures_dir / name) as f:
        return json.load(f)


# ====================================================================
# Accuweather
# ====================================================================

@pytest.fixture
def accuweather_endpoints(fixtures_dir):
    """Register all four accuweather endpoints with canned responses."""
    location = _load(fixtures_dir, "accuweather_location.json")
    daily = _load(fixtures_dir, "accuweather_daily.json")
    current = _load(fixtures_dir, "accuweather_current.json")
    hourly = _load(fixtures_dir, "accuweather_hourly.json")
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(rsps.GET,
                 re.compile(r"https://dataservice\.accuweather\.com/locations/v1/search.*"),
                 json=location)
        rsps.add(rsps.GET,
                 re.compile(r"https://dataservice\.accuweather\.com/forecasts/v1/daily/1day/.*"),
                 json=daily)
        rsps.add(rsps.GET,
                 re.compile(r"https://dataservice\.accuweather\.com/currentconditions/v1/.*"),
                 json=current)
        rsps.add(rsps.GET,
                 re.compile(r"https://dataservice\.accuweather\.com/forecasts/v1/hourly/12hour/.*"),
                 json=hourly)
        yield rsps


def test_accuweather_resolves_location_key_on_init(accuweather_endpoints):
    svc = AccuweatherService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    assert svc.location_key == "213373"


def test_accuweather_daily_summary_parses_metric(accuweather_endpoints):
    svc = AccuweatherService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    summary = svc.get_daily_summary()

    assert summary["temperature"]["unit"] == "\N{DEGREE SIGN}C"
    assert summary["temperature"]["min"] == 10                 # round(10.3) actual
    assert summary["temperature"]["max"] == 20                 # round(19.5) actual
    assert summary["temperature"]["feels_like"] == 18          # round(18.2) RealFeel max
    assert summary["rain_probability"] == 35
    assert summary["icon"] == "icon/day/partly-clear.png"      # Day.Icon=3 -> partly-clear
    assert summary["humidity"] == 64
    assert summary["wind"]["unit"] == "kmh"
    assert summary["wind"]["value"] == pytest.approx(12.4)


def test_accuweather_daily_summary_parses_imperial(accuweather_endpoints):
    svc = AccuweatherService(apikey="fake-key", location="Cork", num_hours=6, metric=False)
    summary = svc.get_daily_summary()
    assert summary["temperature"]["unit"] == "\N{DEGREE SIGN}F"
    assert summary["wind"]["unit"] == "mph"
    assert summary["wind"]["value"] == pytest.approx(7.7)


def test_accuweather_hourly_forecast_returns_requested_count(accuweather_endpoints):
    svc = AccuweatherService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    hourly = svc.get_hourly_forecast()
    assert len(hourly) == 6

    first = hourly[0]
    assert isinstance(first["dt"], datetime)
    assert first["temperature"]["unit"] == "\N{DEGREE SIGN}C"
    assert first["temperature"]["value"] == 18                 # Temperature, not RealFeel (16)
    assert first["wind"]["unit"] == "kmh"
    assert first["wind"]["direction_degrees"] == 270
    assert first["humidity"] == 60
    assert first["rain_probability"] == 10
    assert first["icon"] == "icon/day/clear.png"               # Icon=1 -> clear day


def test_accuweather_5day_forecast_uses_the_actual_temperature(fixtures_dir):
    location = _load(fixtures_dir, "accuweather_location.json")
    daily = _load(fixtures_dir, "accuweather_daily.json")
    entry = daily["DailyForecasts"][0]
    entry["EpochDate"] = 1747900800
    entry["Day"]["Wind"] = {"Speed": {"Value": 12.4}}
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(rsps.GET,
                 re.compile(r"https://dataservice\.accuweather\.com/locations/v1/search.*"),
                 json=location)
        rsps.add(rsps.GET,
                 re.compile(r"https://dataservice\.accuweather\.com/forecasts/v1/daily/5day/.*"),
                 json=daily)
        svc = AccuweatherService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
        first = svc.get_5day_forecast()[0]
    assert first["temperature"]["min"] == 10    # round(10.3), not RealFeel (8.6)
    assert first["temperature"]["max"] == 20    # round(19.5), not RealFeel (18.2)


def test_accuweather_raises_on_empty_location_response(fixtures_dir):
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(rsps.GET,
                 re.compile(r"https://dataservice\.accuweather\.com/locations/v1/search.*"),
                 json=[])
        with pytest.raises(ValueError, match="Unexpected response"):
            AccuweatherService(apikey="fake-key", location="Cork")


# ====================================================================
# OpenWeatherMap
# ====================================================================

@pytest.fixture
def openweathermap_endpoints(fixtures_dir):
    geo = _load(fixtures_dir, "openweathermap_geo.json")
    weather = _load(fixtures_dir, "openweathermap_weather.json")
    forecast = _load(fixtures_dir, "openweathermap_forecast.json")
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(rsps.GET,
                 re.compile(r"https://api\.openweathermap\.org/geo/1\.0/direct.*"),
                 json=geo)
        rsps.add(rsps.GET,
                 re.compile(r"https://api\.openweathermap\.org/data/2\.5/weather.*"),
                 json=weather)
        rsps.add(rsps.GET,
                 re.compile(r"https://api\.openweathermap\.org/data/2\.5/forecast.*"),
                 json=forecast)
        yield rsps


def test_openweathermap_resolves_coords_on_init(openweathermap_endpoints):
    svc = OpenWeatherMapService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    # The service rounds its lat/lon at construction.
    assert svc.lat == 52       # round(51.8985)
    assert svc.lon == -8       # round(-8.4756)


def test_openweathermap_daily_summary_parses(openweathermap_endpoints):
    svc = OpenWeatherMapService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    summary = svc.get_daily_summary()
    assert summary["temperature"]["min"] == 11   # round(11.0)
    assert summary["temperature"]["max"] == 18   # round(17.8)
    assert summary["icon"] == "icon/day/partly-clear.png"   # "03d" -> partly-clear


def test_openweathermap_hourly_forecast_parses(openweathermap_endpoints):
    svc = OpenWeatherMapService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    hourly = svc.get_hourly_forecast()
    assert len(hourly) == 6
    first = hourly[0]
    assert isinstance(first["dt"], datetime)
    assert first["temperature"]["value"] == 18   # main.temp, not feels_like (16)
    assert first["humidity"] == 60
    assert first["wind"]["direction_degrees"] == 250
    assert first["rain_probability"] == 10       # round(0.1 * 100)
    assert first["icon"] == "icon/day/clear.png" # "01d" -> clear


def test_openweathermap_asks_for_nothing_at_0_hours(openweathermap_endpoints):
    svc = OpenWeatherMapService(apikey="fake-key", location="Cork", num_hours=0, metric=True)
    assert svc.get_hourly_forecast() == []
    assert not any("/forecast" in call.request.url for call in openweathermap_endpoints.calls)


def test_openweathermap_raises_on_non_200_forecast(fixtures_dir):
    geo = _load(fixtures_dir, "openweathermap_geo.json")
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(rsps.GET,
                 re.compile(r"https://api\.openweathermap\.org/geo/1\.0/direct.*"),
                 json=geo)
        rsps.add(rsps.GET,
                 re.compile(r"https://api\.openweathermap\.org/data/2\.5/forecast.*"),
                 json={"cod": "401", "message": "Invalid API key"})
        svc = OpenWeatherMapService(apikey="fake-key", location="Cork")
        with pytest.raises(ValueError, match="Non-200 response"):
            svc.get_hourly_forecast()


# ====================================================================
# Interface conformance
# ====================================================================

def test_all_registered_services_are_weather_service_subclasses():
    """Every entry in the registry must be a concrete WeatherService subclass."""
    assert len(_REGISTRY) > 0, "Registry is empty — service modules not imported"
    for name, cls in _REGISTRY.items():
        assert issubclass(cls, WeatherService), (
            f"{name!r} ({cls.__name__}) is not a subclass of WeatherService"
        )


def test_weather_service_abc_cannot_be_instantiated_directly():
    """WeatherService is abstract and must not be directly instantiatable."""
    import pytest
    with pytest.raises(TypeError):
        WeatherService(  # type: ignore[abstract]
            apikey=None, baseurl=None, service_name="test"
        )


def test_incomplete_service_raises_on_instantiation():
    """A subclass missing abstract methods must raise TypeError at instantiation."""
    class IncompleteService(WeatherService):
        def get_current_conditions(self) -> dict:  # type: ignore[override]
            return {}
        # get_5day_forecast, get_daily_summary, get_hourly_forecast not implemented

    with pytest.raises(TypeError):
        IncompleteService(apikey=None, baseurl=None, service_name="incomplete")  # type: ignore[abstract]


# ====================================================================
# Met Éireann
# ====================================================================

@pytest.fixture
def meteirann_endpoints(fixtures_dir):
    xml_body = (fixtures_dir / "meteirann_forecast.xml").read_text()
    nominatim_response = [{"lat": "53.3498", "lon": "-6.2603", "display_name": "Dublin, Ireland"}]
    # The parsers keep only entries at or after now, and the canned forecast runs
    # from 2026-06-14T10:00Z to 2026-06-18T18:00Z.
    with (
        freeze_time("2026-06-14 09:00:00"),
        responses.RequestsMock(assert_all_requests_are_fired=False) as rsps,
    ):
        rsps.add(rsps.GET,
                 re.compile(r"https://nominatim\.openstreetmap\.org/search.*"),
                 json=nominatim_response)
        rsps.add(rsps.GET,
                 re.compile(r"http://openaccess\.pf\.api\.met\.ie/metno-wdb2ts/locationforecast.*"),
                 body=xml_body,
                 content_type="application/xml")
        yield rsps


def test_meteirann_resolves_coords_on_init(meteirann_endpoints):
    svc = MetEireannService(location="Dublin", num_hours=6, metric=True)
    assert svc.lat == 53.3498
    assert svc.lon == -6.2603


def test_meteirann_raises_on_empty_geocode_response(fixtures_dir):
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(rsps.GET,
                 re.compile(r"https://nominatim\.openstreetmap\.org/search.*"),
                 json=[])
        with pytest.raises(ValueError, match="no results"):
            MetEireannService(location="Nowhereville")


def test_meteirann_daily_summary_parses_metric(meteirann_endpoints):
    svc = MetEireannService(location="Dublin", num_hours=6, metric=True)
    summary = svc.get_daily_summary()
    assert summary["temperature"]["unit"] == "\N{DEGREE SIGN}C"
    assert summary["temperature"]["min"] <= summary["temperature"]["max"]
    assert summary["temperature"]["feels_like"] is not None
    assert summary["wind"]["unit"] == "kmh"
    assert 0 <= summary["rain_probability"] <= 100
    assert summary["pollen"] is None


def test_meteirann_daily_summary_parses_imperial(meteirann_endpoints):
    svc = MetEireannService(location="Dublin", num_hours=6, metric=False)
    summary = svc.get_daily_summary()
    assert summary["temperature"]["unit"] == "\N{DEGREE SIGN}F"
    assert summary["wind"]["unit"] == "mph"
    # Fahrenheit values should be higher than the Celsius originals
    assert summary["temperature"]["max"] > 32


def test_meteirann_hourly_forecast_returns_requested_count(meteirann_endpoints):
    svc = MetEireannService(location="Dublin", num_hours=4, metric=True)
    hourly = svc.get_hourly_forecast()
    assert 1 <= len(hourly) <= 4
    first = hourly[0]
    assert isinstance(first["dt"], datetime)
    assert first["temperature"]["unit"] == "\N{DEGREE SIGN}C"
    assert "value" in first["wind"]
    assert "direction_degrees" in first["wind"]


def test_meteirann_dominant_symbol_zero_width_window(meteirann_endpoints):
    # Late in the day the live feed leaves one instant, so the daily summary
    # builds a window with from_dt == to_dt. The symbol must still resolve
    # from the next hour's period.
    svc = MetEireannService(location="Dublin", num_hours=6, metric=True)
    at = datetime(2026, 6, 14, 23, 0, tzinfo=timezone.utc)
    periods = [{"from_dt": at, "to_dt": at + timedelta(hours=1), "symbol": "Sun"}]
    assert svc._dominant_symbol(periods, at, at) == "Sun"


def test_meteirann_dominant_symbol_weights_by_overlap(meteirann_endpoints):
    # One 6-hour Cloud period must outweigh two 1-hour Sun periods.
    svc = MetEireannService(location="Dublin", num_hours=6, metric=True)
    day = datetime(2026, 6, 14, 6, 0, tzinfo=timezone.utc)
    periods = [
        {"from_dt": day, "to_dt": day + timedelta(hours=6), "symbol": "Cloud"},
        {"from_dt": day + timedelta(hours=6), "to_dt": day + timedelta(hours=7), "symbol": "Sun"},
        {"from_dt": day + timedelta(hours=7), "to_dt": day + timedelta(hours=8), "symbol": "Sun"},
    ]
    assert svc._dominant_symbol(periods, day, day + timedelta(hours=8)) == "Cloud"


def test_meteirann_is_night_tracks_cork_sun_times(meteirann_endpoints):
    svc = MetEireannService(location="Dublin", num_hours=6, metric=True)
    svc.lat, svc.lon = 51.8985, -8.4726  # Cork
    # Mid-June: sun up ~04:57-21:04 UTC. Mid-December: ~08:38-16:33 UTC.
    assert not svc._is_night(datetime(2026, 6, 14, 12, 0, tzinfo=timezone.utc))
    assert svc._is_night(datetime(2026, 6, 14, 23, 0, tzinfo=timezone.utc))
    assert not svc._is_night(datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc))
    assert svc._is_night(datetime(2026, 12, 21, 17, 30, tzinfo=timezone.utc))


def test_meteirann_icon_for_uses_night_variant(meteirann_endpoints):
    svc = MetEireannService(location="Dublin", num_hours=6, metric=True)
    noon = datetime(2026, 6, 14, 12, 0, tzinfo=timezone.utc)
    midnight = datetime(2026, 6, 14, 23, 30, tzinfo=timezone.utc)
    assert svc._icon_for("Sun", noon) == "icon/day/clear.png"
    assert svc._icon_for("Sun", midnight) == "icon/night/clear.png"


def test_meteirann_hourly_icons_use_night_variants(meteirann_endpoints, monkeypatch):
    # The first fixture hour is PartlyCloud; at night it must map to the
    # night icon, not the day one.
    monkeypatch.setattr(MetEireannService, "_is_night", lambda self, dt: True)
    svc = MetEireannService(location="Dublin", num_hours=1, metric=True)
    hourly = svc.get_hourly_forecast()
    assert hourly[0]["icon"] == "icon/night/partly-clear.png"


def test_meteirann_5day_forecast_returns_up_to_5_days(meteirann_endpoints):
    svc = MetEireannService(location="Dublin", num_hours=6, metric=True)
    forecast = svc.get_5day_forecast()
    assert 1 <= len(forecast) <= 5
    for entry in forecast:
        assert isinstance(entry["dt"], datetime)
        assert entry["temperature"]["min"] <= entry["temperature"]["max"]


# Open-Meteo
# ====================================================================

@pytest.fixture
def openmeteo_endpoints(fixtures_dir):
    geocoding_data = json.loads((fixtures_dir / "openmeteo_geocoding.json").read_text())
    forecast_data = json.loads((fixtures_dir / "openmeteo_forecast.json").read_text())
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(rsps.GET,
                 re.compile(r"https://geocoding-api\.open-meteo\.com/v1/search.*"),
                 json=geocoding_data)
        rsps.add(rsps.GET,
                 re.compile(r"https://api\.open-meteo\.com/v1/forecast.*"),
                 json=forecast_data)
        yield rsps


def test_openmeteo_resolves_coords_on_init(openmeteo_endpoints):
    svc = OpenMeteoService(location="Dublin", num_hours=6, metric=True)
    assert svc.lat == 53.3331
    assert svc.lon == -6.2489


def test_openmeteo_raises_on_empty_geocode_response(fixtures_dir):
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(rsps.GET,
                 re.compile(r"https://geocoding-api\.open-meteo\.com/v1/search.*"),
                 json={})
        with pytest.raises(ValueError, match="no results"):
            OpenMeteoService(location="Nowhereville")


def test_openmeteo_daily_summary_parses_metric(openmeteo_endpoints):
    svc = OpenMeteoService(location="Dublin", num_hours=6, metric=True)
    summary = svc.get_daily_summary()
    assert summary["temperature"]["unit"] == "\N{DEGREE SIGN}C"
    assert summary["temperature"]["min"] <= summary["temperature"]["max"]
    assert summary["temperature"]["feels_like"] is not None
    assert summary["wind"]["unit"] == "kmh"
    assert 0 <= summary["rain_probability"] <= 100
    assert summary["pollen"] is None


def test_openmeteo_daily_summary_parses_imperial(openmeteo_endpoints):
    svc = OpenMeteoService(location="Dublin", num_hours=6, metric=False)
    summary = svc.get_daily_summary()
    assert summary["temperature"]["unit"] == "\N{DEGREE SIGN}F"
    assert summary["wind"]["unit"] == "mph"


def test_openmeteo_hourly_forecast_returns_requested_count(openmeteo_endpoints):
    svc = OpenMeteoService(location="Dublin", num_hours=6, metric=True)
    hourly = svc.get_hourly_forecast()
    # Fixture has current.time = 2026-06-14T10:00 and hourly entries from 10:00 onward
    assert len(hourly) == 6
    first = hourly[0]
    assert isinstance(first["dt"], datetime)
    assert first["temperature"]["unit"] == "\N{DEGREE SIGN}C"
    assert "value" in first["wind"]
    assert "direction_degrees" in first["wind"]
    assert 0 <= first["rain_probability"] <= 100


def test_openmeteo_5day_forecast_returns_5_days(openmeteo_endpoints):
    svc = OpenMeteoService(location="Dublin", num_hours=6, metric=True)
    forecast = svc.get_5day_forecast()
    assert len(forecast) == 5
    for entry in forecast:
        assert isinstance(entry["dt"], datetime)
        assert entry["temperature"]["min"] <= entry["temperature"]["max"]
        assert entry["sunrise"] is not None
        assert entry["sunset"] is not None
        assert entry["hours_of_sun"] is not None


def test_openmeteo_current_conditions(openmeteo_endpoints):
    svc = OpenMeteoService(location="Dublin", num_hours=6, metric=True)
    cc = svc.get_current_conditions()
    assert cc["temperature"]["unit"] == "\N{DEGREE SIGN}C"
    assert cc["temperature"]["value"] == 14
    assert cc["temperature"]["feels_like"] == 12
    assert cc["humidity"] == 74
    assert cc["wind"]["unit"] == "kmh"
    assert cc["uv_index"] is None


# ── Requests ─────────────────────────────────────────────────────────

KEYED_URL = "http://weather.test/forecast?apikey=SECRET"


@pytest.fixture
def service():
    return MockWeatherService(location="Cork")


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    """The seconds ``_get`` waited, in order. It does not really wait."""
    waited = []
    monkeypatch.setattr("weather.service.time.sleep", waited.append)
    return waited


def test_a_request_has_a_timeout(service):
    with responses.RequestsMock() as rsps:
        rsps.add(rsps.GET, KEYED_URL, json={})
        service._get(KEYED_URL)
        assert rsps.calls[0].request.req_kwargs["timeout"] == REQUEST_TIMEOUT_S


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_a_refused_request_names_the_provider_and_status_but_not_the_key(service, status):
    with responses.RequestsMock() as rsps:
        rsps.add(rsps.GET, KEYED_URL, status=status)
        with pytest.raises(WeatherFetchError) as caught:
            service._get(KEYED_URL)
    assert caught.value.status == status
    assert str(caught.value) == f"mock: status {status}"


@pytest.mark.parametrize("error", [requests.ConnectTimeout, requests.ReadTimeout, requests.ConnectionError])
def test_no_answer_keeps_the_key_out_of_the_error_and_its_cause(service, error):
    with responses.RequestsMock() as rsps:
        rsps.add(rsps.GET, KEYED_URL, body=error(f"failed: {KEYED_URL}"))
        with pytest.raises(WeatherFetchError) as caught:
            service._get(KEYED_URL)
    assert "SECRET" not in "".join(traceback.format_exception(caught.value))
    assert caught.value.status is None


def test_a_request_with_no_answer_is_tried_again(service, waits):
    with responses.RequestsMock() as rsps:
        rsps.add(rsps.GET, KEYED_URL, body=requests.ConnectionError())
        rsps.add(rsps.GET, KEYED_URL, json={"ok": True})
        assert service._get(KEYED_URL).json() == {"ok": True}
    assert waits == [RETRY_WAITS_S[0]]


def test_a_server_fault_is_tried_again(service, waits):
    with responses.RequestsMock() as rsps:
        rsps.add(rsps.GET, KEYED_URL, status=503)
        rsps.add(rsps.GET, KEYED_URL, status=500)
        rsps.add(rsps.GET, KEYED_URL, json={"ok": True})
        assert service._get(KEYED_URL).json() == {"ok": True}
    assert waits == list(RETRY_WAITS_S)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429])
def test_a_refusal_is_not_tried_again(service, waits, status):
    with responses.RequestsMock() as rsps:
        rsps.add(rsps.GET, KEYED_URL, status=status)
        with pytest.raises(WeatherFetchError):
            service._get(KEYED_URL)
        assert len(rsps.calls) == 1
    assert waits == []


def test_the_last_failure_is_raised_after_every_try(service, waits):
    with responses.RequestsMock() as rsps:
        rsps.add(rsps.GET, KEYED_URL, status=503)
        with pytest.raises(WeatherFetchError) as caught:
            service._get(KEYED_URL)
        assert len(rsps.calls) == len(RETRY_WAITS_S) + 1
    assert caught.value.status == 503
    assert waits == list(RETRY_WAITS_S)


def test_a_retry_keeps_the_key_out_of_the_log(service, caplog):
    with responses.RequestsMock() as rsps:
        rsps.add(rsps.GET, KEYED_URL, body=requests.ConnectionError(f"failed: {KEYED_URL}"))
        with pytest.raises(WeatherFetchError):
            service._get(KEYED_URL)
    assert "mock: ConnectionError" in caplog.text
    assert "SECRET" not in caplog.text


def test_every_try_fits_inside_the_default_render_lead():
    tries = len(RETRY_WAITS_S) + 1
    assert tries * REQUEST_TIMEOUT_S + sum(RETRY_WAITS_S) < 120


@pytest.mark.parametrize("module", [accuweather, meteireann, openmeteo, openweathermap])
def test_every_provider_requests_through_the_one_function(module):
    assert "requests." not in inspect.getsource(module)


def test_accuweather_says_a_403_on_the_5_day_forecast_may_need_a_plan_upgrade(accuweather_endpoints):
    svc = AccuweatherService(apikey="key", location="Cork")
    accuweather_endpoints.add(accuweather_endpoints.GET,
                              re.compile(r".*/forecasts/v1/daily/5day/.*"), status=403)
    with pytest.raises(PermissionError, match="plan upgrade"):
        svc.get_5day_forecast()


# ── A provider made at the first fetch ───────────────────────────────

def test_a_deferred_provider_is_made_once_at_the_first_fetch():
    made = []

    def make():
        made.append(1)
        return MockWeatherService(location="Cork")

    source = DeferredWeather(make)
    fetchers = source.datasets()
    source.invalidate()
    assert not made
    fetchers["daily_summary"]()
    fetchers["current_conditions"]()
    assert len(made) == 1


def test_a_deferred_provider_tries_again_after_a_failure():
    tries = []

    def make():
        tries.append(1)
        if len(tries) == 1:
            raise WeatherFetchError("mock: ConnectionError")
        return MockWeatherService(location="Cork")

    fetch = DeferredWeather(make).datasets()["daily_summary"]
    with pytest.raises(WeatherFetchError):
        fetch()
    assert fetch()


def test_a_deferred_provider_offers_what_a_provider_offers():
    assert set(DATASET_NAMES) == set(MockWeatherService(location="Cork").datasets())


def test_accuweather_sends_its_key_over_https_only(accuweather_endpoints):
    AccuweatherService(apikey="key", location="Cork")
    assert accuweather_endpoints.calls[0].request.url.startswith("https://")


# ── Day or night now ─────────────────────────────────────────────────

def test_accuweather_says_day_by_default_when_the_feed_leaves_it_out(accuweather_endpoints):
    svc = AccuweatherService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    assert svc.get_current_conditions()["is_day"] is True


def test_openweathermap_reads_day_from_the_icon_code(openweathermap_endpoints):
    svc = OpenWeatherMapService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    assert svc.get_current_conditions()["is_day"] is True          # the fixture's icon is 03d


def test_openmeteo_passes_on_is_day(openmeteo_endpoints):
    svc = OpenMeteoService(location="Dublin", num_hours=6, metric=True)
    assert svc.get_current_conditions()["is_day"] is True          # the fixture's current is_day is 1


def test_meteirann_says_day_or_night_from_the_sun_now_even_when_cached(meteirann_endpoints):
    svc = MetEireannService(location="Dublin", num_hours=6, metric=True)
    with freeze_time(datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)):
        assert svc.get_current_conditions()["is_day"] is True
    with freeze_time(datetime(2026, 12, 21, 17, 30, tzinfo=timezone.utc)):
        assert svc.get_current_conditions()["is_day"] is False


@pytest.mark.parametrize("now, day", [("2026-11-13 09:00", True), ("2026-11-13 23:00", False)])
def test_mock_says_day_from_6_to_20(now, day):
    with freeze_time(now):
        cc = MockWeatherService(location="Cork", num_hours=6, metric=True).get_current_conditions()
    assert cc["is_day"] is day
    assert cc["icon"] in (mock._DAY_ICONS if day else mock._NIGHT_ICONS)


# ── The kind of sky now ──────────────────────────────────────────────

@pytest.mark.parametrize("icon, light, sky", [
    ("icon/day/clear.png", False, "clear"), ("icon/night/clear.png", True, "light"),
    ("icon/day/partly-clear.png", False, "partly"), ("icon/night/partly-clear.png", True, "light"),
    ("icon/day/partly-clear-windy.png", False, "partly"), ("icon/cloudy.png", False, "cloudy"),
    ("icon/cloudy-windy.png", False, "cloudy"), ("icon/rainy.png", False, "rain"),
    ("icon/day/partly-clear-showers.png", False, "rain"), ("icon/cloudy-snowy.png", False, "snow"),
    ("icon/icy.png", False, "snow"), ("icon/rainy-thunder.png", False, "thunder"),
    ("icon/foggy.png", False, "fog"), ("", False, "cloudy"), (None, False, "cloudy"),
])
def test_sky_of_an_icon(icon, light, sky):
    assert sky_of(icon, light=light) == sky


def test_every_providers_icon_has_a_sky():
    for path in Path(__file__).parent.parent.glob("weather/*/icon-map.json"):
        for icon in json.loads(path.read_text()).values():
            assert sky_of(f"icon/{icon}") in SKIES, (path.parent.name, icon)


def _sky_now(svc):
    cc = svc.get_current_conditions()
    assert cc["sky"] in SKIES
    return cc


def test_accuweather_gives_the_sky_now(accuweather_endpoints):
    _sky_now(AccuweatherService(apikey="fake-key", location="Cork", num_hours=6, metric=True))


def test_openmeteo_gives_the_sky_now(openmeteo_endpoints):
    _sky_now(OpenMeteoService(location="Dublin", num_hours=6, metric=True))


def test_meteireann_gives_the_sky_now(meteirann_endpoints):
    _sky_now(MetEireannService(location="Dublin", num_hours=6, metric=True))


@pytest.mark.parametrize("metric", [True, False])
def test_mock_days_low_is_below_its_high(metric):
    svc = MockWeatherService(location="Cork", num_hours=6, metric=metric)
    for seed in range(200):
        svc._seed = seed
        t = svc.get_daily_summary()["temperature"]
        assert t["min"] < t["max"], (seed, t)


def test_mock_gives_the_sky_of_its_icon():
    cc = _sky_now(MockWeatherService(location="Cork", num_hours=6, metric=True))
    assert cc["sky"] == sky_of(cc["icon"])


def test_openweathermap_scattered_clouds_is_partly_cloudy(openweathermap_endpoints):
    svc = OpenWeatherMapService(apikey="fake-key", location="Cork", num_hours=6, metric=True)
    assert svc.get_current_conditions()["sky"] == "partly"                 # the fixture's icon is 03d: scattered
