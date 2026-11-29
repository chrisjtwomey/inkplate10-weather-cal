import os
import json
import logging
import time
from abc import abstractmethod

import requests
from epd_server.source import DataSource

log = logging.getLogger(__name__)

REQUEST_TIMEOUT_S = 20
# The waits before the second and third tries. Three timeouts and these waits fit
# inside the default server.regen_lead_seconds.
RETRY_WAITS_S = (5, 20)
DATASET_NAMES = ("current_conditions", "daily_summary", "hourly_forecasts", "daily_forecasts")
SKIES = ("clear", "light", "partly", "cloudy", "rain", "snow", "thunder", "fog")


def sky_of(icon, light=False):
    """The kind of sky an icon path shows, one of SKIES. ``light`` marks the
    provider's light-cloud code, which shares an icon with clear or partly
    cloudy skies."""
    name = os.path.basename(icon or "").removesuffix(".png")
    if "thunder" in name:
        return "thunder"
    if "snowy" in name or name == "icy":
        return "snow"
    if "showers" in name or name.startswith("rainy"):
        return "rain"
    if name == "foggy":
        return "fog"
    if name in ("clear", "partly-clear", "partly-clear-windy"):
        return "light" if light else ("clear" if name == "clear" else "partly")
    return "cloudy"


class WeatherFetchError(Exception):
    """A provider could not be reached or refused the request. Its message
    holds no URL, since a URL can hold the API key and this reaches the log.
    ``status`` is the HTTP status, or None with no answer."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class DeferredWeather(DataSource):
    """A provider made at the first fetch, by ``make``. A provider looks up its
    location when it is made, so a fault there fails that render, and the next
    one tries again, instead of stopping the server's start."""

    def __init__(self, make):
        self.make = make
        self.service = None

    def _fetch(self, name):
        if self.service is None:
            self.service = self.make()
        return self.service.datasets()[name]()

    def datasets(self):
        return {name: (lambda n=name: self._fetch(n)) for name in DATASET_NAMES}

    def invalidate(self):
        if self.service is not None:
            self.service.invalidate()


class WeatherService(DataSource):
    """A weather provider, exposed to pages as four named datasets.

    Subclasses implement the four ``get_*`` methods. ``datasets()`` maps them
    to the names the views declare in ``Page.requires``:

        current_conditions, daily_summary, hourly_forecasts, daily_forecasts

    Nothing is fetched until a page that needs it is regenerated.

    ``needs_apikey`` says whether the server must be given ``weather.apikey``
    for this provider; a provider whose API is open sets it to False.
    """

    needs_apikey = True

    def __init__(
        self, apikey, baseurl, service_name, num_hours=6, metric=True
    ):
        self.baseurl = baseurl
        self.service_name = service_name
        self.apikey = apikey
        self.units = "metric" if metric else "imperial"
        self.num_hours = num_hours

    def _get(self, url, **kwargs):
        """GET ``url``, with a timeout: a call that never returns would stop
        every later page. No answer or a status of 500 or above gets more tries,
        since a failed fetch leaves the old page up until the next wake.

        Raises:
            WeatherFetchError: a status from 400 to 499, or the last try failed.
        """
        for wait in RETRY_WAITS_S:
            try:
                return self._try_get(url, **kwargs)
            except WeatherFetchError as exc:
                if exc.status is not None and exc.status < 500:
                    raise
                log.warning("%s. Trying again in %d s.", exc, wait)
                time.sleep(wait)
        return self._try_get(url, **kwargs)

    def _try_get(self, url, **kwargs):
        try:
            res = requests.get(url, timeout=REQUEST_TIMEOUT_S, **kwargs)
        except requests.RequestException as exc:
            raise WeatherFetchError(f"{self.service_name}: {type(exc).__name__}") from None
        if res.status_code >= 400:
            raise WeatherFetchError(f"{self.service_name}: status {res.status_code}", res.status_code)
        return res

    def get_icon(self, icon_key):
        icon_key = str(icon_key)

        cwd = os.path.dirname(os.path.realpath(__file__))
        mapfile_path = os.path.join(
            cwd, "..", f"weather/{self.service_name}/icon-map.json"
        )
        icon_map = None
        with open(mapfile_path) as f:
            icon_map = json.load(f)

        if icon_key not in icon_map:
            return ""

        return f"icon/{icon_map[icon_key]}"

    def invalidate_forecast_cache(self):
        """No-op for services that don't cache."""
        pass

    # ── DataSource ────────────────────────────────────────────────────────

    def datasets(self):
        return {
            "current_conditions": self.get_current_conditions,
            "daily_summary": self.get_daily_summary,
            "hourly_forecasts": self.get_hourly_forecast,
            "daily_forecasts": self.get_5day_forecast,
        }

    def invalidate(self):
        self.invalidate_forecast_cache()

    @abstractmethod
    def get_current_conditions(self) -> dict:
        """Return a dict of current weather conditions.

        Expected keys: icon, temperature (unit, value, feels_like),
        wind (unit, value, direction_degrees), humidity, uv_index, weather_text.
        """

    @abstractmethod
    def get_5day_forecast(self) -> list:
        """Return a list of dicts, one per day, for the next 5 days.

        Expected keys per entry: dt, icon, temperature (unit, min, max),
        wind, rain_probability, uv_index, pollen, sunrise, sunset,
        hours_of_sun, hours_of_rain, day_phrase, night_phrase.
        """

    @abstractmethod
    def get_daily_summary(self) -> dict:
        """Return a dict summarising today's forecast.

        Expected keys: icon, temperature (unit, min, max, feels_like),
        wind, humidity, rain_probability, pollen.
        """

    @abstractmethod
    def get_hourly_forecast(self) -> list:
        """Return a list of dicts for the next ``num_hours`` hours.

        Expected keys per entry: dt, icon, temperature (unit, value),
        wind (unit, value, direction_degrees), humidity, rain_probability.
        """
