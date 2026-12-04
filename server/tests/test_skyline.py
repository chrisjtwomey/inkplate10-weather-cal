"""The Skyline theme's pages (views/skyline.py): their sky pictures, words for the sky, top text and band."""
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from freezegun import freeze_time

import weather.mock.mock  # noqa: F401  (registers "mock")
from epd_server.page import SkipPage
from views.skyline import (COLUMNS, LAYOUT_HEIGHT, PICTURE_HEIGHT, RAISED, SKY_PICTURES, SkylineCurrentPage, SkylineDailyPage,
                           SkylineHourlyPage, SkylineTodayPage, SkylineTomorrowPage, clean_copy, every_nth, rain_step,
                           sky_picture, thick_minus)
from views.words import SKYLINE
from weather.registry import create
from weather.service import SKIES

HTML = Path(__file__).parent.parent / "views" / "html"


def test_every_sky_has_its_pictures_by_day_and_night():
    assert set(SKY_PICTURES) == set(SKIES)
    for sky, count in SKY_PICTURES.items():
        for time_of_day in ("day", "night"):
            for n in range(1, count + 1):
                picture = sky_picture(sky, time_of_day, pick=lambda a, b, n=n: n)
                assert (HTML / picture).is_file(), picture
                assert (HTML / clean_copy(picture)).is_file(), clean_copy(picture)


def test_every_sky_has_words_by_day_and_night():
    for sky in SKIES:
        assert SKYLINE.sky(sky, "day") and SKYLINE.sky(sky, "night")
    assert (SKYLINE.sky("clear", "day"), SKYLINE.sky("clear", "night")) == ("Sunny", "Clear")


@pytest.fixture
def data():
    with freeze_time("2026-11-13 09:00:00"):
        weather = create("mock", location="Cork", num_hours=6, metric=True)
        return {**{name: fetch() for name, fetch in weather.datasets().items()}, "map_url": "map.png",
                "battery_percent": 97}


def _render(data, inner_height=1100, **conditions):
    page = SkylineCurrentPage(825, 1200, 825, inner_height, "center", "top", words=SKYLINE, place="Cork")
    with freeze_time("2026-11-13 09:00:00"):
        page.template(**{**data, "current_conditions": {**data["current_conditions"], **conditions}})
    return BeautifulSoup(str(page.airium), "html.parser")


@pytest.mark.parametrize("sky", SKIES)
def test_the_page_shows_a_picture_of_the_sky_now(data, sky):
    scene = _render(data, sky=sky, is_day=False).select_one(".scene")
    assert scene["style"].startswith(f"background-image: url('skyline/sky/night-{sky}-")


def test_the_page_shows_the_providers_words_or_the_skys(data):
    assert _render(data, weather_text="Light drizzle").select_one("#cond").get_text() == "Light drizzle"
    assert _render(data, weather_text=None, sky="partly").select_one("#cond").get_text() == "Partly cloudy"


def test_a_provider_without_a_sky_has_one_from_its_icon(data):
    conditions = {k: v for k, v in data["current_conditions"].items() if k != "sky"}
    page = SkylineCurrentPage(825, 1200, words=SKYLINE, place="Cork")
    with freeze_time("2026-11-13 09:00:00"):
        page.template(**{**data, "current_conditions": {**conditions, "icon": "icon/foggy.png", "is_day": True}})
    scene = BeautifulSoup(str(page.airium), "html.parser").select_one(".scene")
    assert "skyline/sky/day-fog-" in scene["style"]


def test_the_clean_copy_under_the_text_is_cut_to_the_same_letters(data):
    page = _render(data, sky="rain", is_day=False, weather_text=None, temperature={"value": 8, "unit": "°C"})
    words = [(t.get_text(), t["x"], t["y"], t["font-size"]) for t in page.select(".words text")]
    outlines = [(t.get_text(), t["x"], t["y"], t["font-size"]) for t in page.select("mask text")]
    assert words == outlines == [("8°", "52", "245", "250"), ("Rain", "60", "343", "62")]
    picture = page.select_one(".scene")["style"].split("'")[1]
    assert page.select_one("image")["href"] == clean_copy(picture)


def test_the_text_keeps_its_place_on_the_picture_when_the_inner_area_is_shorter(data):
    page = _render(data, inner_height=1000)
    assert page.select_one("image")["y"] == str(1000 - RAISED - PICTURE_HEIGHT)
    assert page.select_one("#temp")["y"] == str(1000 - 855)


def test_a_taller_inner_area_keeps_the_picture_and_text_in_place(data):
    laid_out, taller = _render(data, inner_height=LAYOUT_HEIGHT), _render(data, inner_height=LAYOUT_HEIGHT + 75)
    top = LAYOUT_HEIGHT - RAISED - PICTURE_HEIGHT
    for page in (laid_out, taller):
        assert page.select_one("image")["y"] == str(top)
        assert page.select_one("#temp")["y"] == str(LAYOUT_HEIGHT - 855)
        assert f"background-position: center {top}px" in page.select_one(".scene")["style"]


def test_a_minus_sign_is_drawn_thick_and_a_hyphen_is_not():
    thick = """<tspan style="font-variation-settings: 'opsz' 6">-</tspan>"""
    assert thick_minus("-3° to -1°") == f"{thick}3° to {thick}1°"
    assert thick_minus("T-storms & rain") == "T-storms &amp; rain"
    assert thick_minus("-3°", "span").startswith("<span ")


def test_a_temperature_below_zero_keeps_its_minus(data):
    page = _render(data, temperature={"value": -12, "unit": "°C"})
    assert page.select_one("#temp").get_text() == "-12°"


@pytest.mark.parametrize("sky, is_day, grey", [("cloudy", True, True), ("thunder", True, True), ("clear", True, False),
                                               ("light", True, False), ("cloudy", False, False)])
def test_the_text_is_white_over_a_grey_day_sky(data, sky, is_day, grey):
    assert ("grey-sky" in _render(data, sky=sky, is_day=is_day).body["class"]) == grey


@pytest.mark.parametrize("percent, step", [(None, 0), (0, 0), (20, 0), (21, 1), (40, 1), (41, 2), (60, 2), (61, 3),
                                           (80, 3), (81, 4), (100, 4)])
def test_the_chance_of_rain_picks_one_of_five_shades(percent, step):
    assert rain_step(percent) == step


def test_every_nth_keeps_at_most_that_many_evenly_spaced():
    assert every_nth(list(range(12)), 6) == [0, 2, 4, 6, 8, 10]
    assert every_nth(list(range(6)), 6) == list(range(6))
    assert every_nth(list(range(3)), 6) == [0, 1, 2]


def _render_page(cls, data):
    page = cls(825, 1200, 825, 1100, "center", "top", words=SKYLINE, place="Cork")
    with freeze_time("2026-11-13 09:00:00"):
        page.template(**{r: data[r] for r in cls.requires})
    return BeautifulSoup(str(page.airium), "html.parser")


def _columns(page):
    return [(_text(c.select_one(".heading")), c.select_one(".value").get_text(), c.select_one(".detail").get_text(),
             c.get("class"), bool(c.select(".drop"))) for c in page.select(".columns:not(.time-axis) > div")]


def _text(tag):
    return tag.get_text() if tag else None


def test_the_hourly_page_shades_each_hour_by_its_chance_of_rain(data):
    data["hourly_forecasts"] = [{**h, "rain_probability": r, "temperature": {"unit": "°C", "value": t}}
                                for h, r, t in zip(data["hourly_forecasts"], (10, 30, 50, 70, 90, 100), (7, 9, 11, -1, 10, 8))]
    columns = _columns(_render_page(SkylineHourlyPage, data))
    assert [(value, detail, shade, drop) for _, value, detail, shade, drop in columns] == [
        ("7°", "10%", ["rain", "rain-0"], True), ("9°", "30%", ["rain", "rain-1"], True),
        ("11°", "50%", ["rain", "rain-2"], True), ("-1°", "70%", ["rain", "rain-3"], True),
        ("10°", "90%", ["rain", "rain-4"], True), ("8°", "100%", ["rain", "rain-4"], True)]


def test_the_hourly_page_puts_its_hours_on_a_time_axis_over_the_columns(data):
    page = _render_page(SkylineHourlyPage, data)
    hours = [h.get_text() for h in page.select(".time-axis > div > .heading")]
    assert hours == [SKYLINE.hour(h["dt"]) for h in every_nth(data["hourly_forecasts"], COLUMNS)]
    assert [heading for heading, *_ in _columns(page)] == [None] * len(hours)


def test_the_daily_page_draws_each_day_as_a_card_under_its_name(data):
    page = _render_page(SkylineDailyPage, data)
    columns = _columns(page)
    assert all("card" in shade for _, _, _, shade, _ in columns)
    assert [heading for heading, *_ in columns] == [SKYLINE.weekday_short(d["dt"]) for d in data["daily_forecasts"][:COLUMNS]]


def test_the_hourly_page_shows_at_most_its_columns(data):
    data["hourly_forecasts"] = data["hourly_forecasts"] * 3
    assert len(_columns(_render_page(SkylineHourlyPage, data))) == COLUMNS


def test_the_daily_page_shows_each_days_high_low_and_rain(data):
    page = _render_page(SkylineDailyPage, data)
    day = data["daily_forecasts"][0]
    heading, value, detail, shade, drop = _columns(page)[0]
    assert value == f"{day['temperature']['max']}°{day['temperature']['min']}°"
    assert page.select_one(".columns .aside").get_text() == f"{day['temperature']['min']}°"
    assert (detail, drop) == (f"{day['rain_probability']}%", True)
    assert f"rain-{rain_step(day['rain_probability'])}" in shade


@pytest.mark.parametrize("cls, dataset", [(SkylineHourlyPage, "hourly_forecasts"), (SkylineDailyPage, "daily_forecasts"),
                                          (SkylineTomorrowPage, "daily_forecasts")])
def test_a_page_without_its_forecasts_is_skipped(data, cls, dataset):
    with pytest.raises(SkipPage):
        _render_page(cls, {**data, dataset: []})


def test_the_today_page_shows_the_low_rain_and_wind_under_the_high(data):
    data["daily_summary"] = {**data["daily_summary"], "temperature": {"unit": "°C", "min": -2, "max": 6},
                             "rain_probability": 47, "wind": {"unit": "kmh", "value": 13.6}, "sky": "cloudy"}
    page = _render_page(SkylineTodayPage, data)
    assert page.select_one("#temp").get_text() == "6°"
    assert _columns(page) == [("Low", "-2°", "", None, False), ("Rain", "47%", "", ["rain", "rain-2"], True),
                              ("Wind", "14", "kph", None, False)]
    assert "skyline/sky/day-cloudy-" in page.select_one(".scene")["style"]


def test_the_tomorrow_page_names_tomorrow_in_the_place_line(data):
    data["battery_percent"] = None
    page = _render_page(SkylineTomorrowPage, data)
    assert [s.get_text() for s in page.select("#where span")] == ["Cork", "Tomorrow, Saturday 14"]


@pytest.mark.parametrize("cls", [SkylineCurrentPage, SkylineTodayPage, SkylineTomorrowPage, SkylineHourlyPage,
                                 SkylineDailyPage])
def test_every_page_shows_the_battery_after_the_place(data, cls):
    where = _render_page(cls, data).select_one("#where > span")
    assert where.contents[0] == "Cork"
    assert where.select_one(".battery").get_text() == "97%"
    assert where.select_one(".battery svg")


def test_the_battery_glyph_fills_with_the_charge(data):
    def fill(percent):
        data["battery_percent"] = percent
        return float(_render_page(SkylineTodayPage, data).select_one(".battery svg .charge")["width"])
    assert fill(100) > fill(50) > fill(5) > 0


def test_no_reading_shows_no_battery(data):
    data["battery_percent"] = None
    assert _render_page(SkylineTodayPage, data).select_one(".battery") is None
