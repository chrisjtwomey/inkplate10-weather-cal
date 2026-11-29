"""The Skyline theme: the weather now over a Cork skyline, by day or by night.

The backgrounds come from city-silhouette-creator's kit cork/v1, built with its
tools/build_landscape_background.py: one picture of each sky by day and by night,
in one or more compositions, at html/skyline/sky/{day|night}-{sky}-{n}.png. Each
is anchored to the bottom of the inner area, so a shorter inner area crops sky,
not the river or the text.
"""
import datetime as dt
import random

from airium import Airium

from .page import Page
from weather.service import sky_of

# How many compositions each sky has. The page picks one at random at each render.
SKY_PICTURES = {"clear": 1, "light": 1, "partly": 5, "cloudy": 3, "rain": 3, "snow": 3, "thunder": 4, "fog": 3}


def sky_picture(sky, time_of_day, pick=random.randint):
    """The path, under html/, of one picture of this sky at this time of day."""
    return f"skyline/sky/{time_of_day}-{sky}-{pick(1, SKY_PICTURES[sky])}.png"


class SkylineCurrentPage(Page):
    requires = ("map_url", "current_conditions", "daily_summary")

    def __init__(self, *geometry, **kwargs):
        super().__init__("current", *geometry, **kwargs)

    def template(self, **kwargs):
        now = dt.datetime.now()
        cc = kwargs["current_conditions"]
        summary = kwargs.get("daily_summary") or {}
        time_of_day = "day" if cc.get("is_day", True) else "night"
        sky = cc.get("sky") or sky_of(cc.get("icon"))
        hour = (now + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
        low, high = summary.get("temperature", {}).get("min"), summary.get("temperature", {}).get("max")

        self.log.info("Rendering %s page (skyline, %s, %s) for %s", self.name, sky, time_of_day, now.date())
        self.airium = a = Airium()
        a("<!DOCTYPE html>")
        with a.html(lang="en"):
            with a.head():
                a.meta(charset="utf-8")
                a.title(_t=self.words["title_current"])
                a.link(rel="stylesheet", href="styles.css")
                a.link(rel="stylesheet", href="skyline/skyline.css")
            with a.body(klass=time_of_day, style=self.layout_css_variables()):
                with a.div(klass="inner-canvas-outer"):
                    with a.div(klass="inner-canvas"):
                        with a.div(klass="inner-canvas-content scene",
                                   style=f"background-image: url('{sky_picture(sky, time_of_day)}')"):
                            a.p(id="temp", _t=f"{cc['temperature']['value']}°")
                            a.p(id="cond", _t=cc.get("weather_text") or self.words.sky(sky, time_of_day))
                            with a.div(id="foot"):
                                parts = [self.words.day_range(low, high)] if low is not None and high is not None else []
                                parts.append(self.words.rain(summary.get("rain_probability", 0)))
                                a.p(id="today", _t=" · ".join(parts))
                                with a.p(id="where"):
                                    if self.place:
                                        a.span(_t=self.place)
                                    a.span(_t=self.words.hour_and_day(hour))
