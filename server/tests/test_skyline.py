"""The Skyline theme's current page (views/skyline.py): its sky pictures and its words for the sky."""
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from freezegun import freeze_time

import weather.mock.mock  # noqa: F401  (registers "mock")
from views.skyline import SKY_PICTURES, SkylineCurrentPage, sky_picture
from views.words import SKYLINE
from weather.registry import create
from weather.service import SKIES

HTML = Path(__file__).parent.parent / "views" / "html"


def test_every_sky_has_its_pictures_by_day_and_night():
    assert set(SKY_PICTURES) == set(SKIES)
    for sky, count in SKY_PICTURES.items():
        for time_of_day in ("day", "night"):
            for n in range(1, count + 1):
                assert (HTML / sky_picture(sky, time_of_day, pick=lambda a, b, n=n: n)).is_file(), (sky, time_of_day, n)


def test_every_sky_has_words_by_day_and_night():
    for sky in SKIES:
        assert SKYLINE.sky(sky, "day") and SKYLINE.sky(sky, "night")
    assert (SKYLINE.sky("clear", "day"), SKYLINE.sky("clear", "night")) == ("Sunny", "Clear")


@pytest.fixture
def data():
    with freeze_time("2026-11-13 09:00:00"):
        weather = create("mock", location="Cork", num_hours=6, metric=True)
        return {"current_conditions": weather.get_current_conditions(), "daily_summary": weather.get_daily_summary(),
                "map_url": "map.png"}


def _render(data, **conditions):
    page = SkylineCurrentPage(825, 1200, words=SKYLINE, place="Cork")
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
