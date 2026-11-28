"""The Skyline theme: the weather now over a Cork skyline, by day or by night.

The backgrounds come from city-silhouette-creator's kit cork/v1, built with its
tools/build_landscape_background.py. Each is anchored to the bottom of the inner
area, so a shorter inner area crops sky, not the river or the text.
"""
import datetime as dt

from airium import Airium

from .page import Page


class SkylineCurrentPage(Page):
    requires = ("map_url", "current_conditions", "daily_summary")

    def __init__(self, *geometry, **kwargs):
        super().__init__("current", *geometry, **kwargs)

    def template(self, **kwargs):
        now = dt.datetime.now()
        cc = kwargs["current_conditions"]
        summary = kwargs.get("daily_summary") or {}
        time_of_day = "day" if cc.get("is_day", True) else "night"
        hour = (now + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
        low, high = summary.get("temperature", {}).get("min"), summary.get("temperature", {}).get("max")

        self.log.info("Rendering %s page (skyline, %s) for %s", self.name, time_of_day, now.date())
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
                        with a.div(klass="inner-canvas-content scene"):
                            a.p(id="temp", _t=f"{cc['temperature']['value']}°")
                            if cc.get("weather_text"):
                                a.p(id="cond", _t=cc["weather_text"])
                            with a.div(id="foot"):
                                parts = [self.words.day_range(low, high)] if low is not None and high is not None else []
                                parts.append(self.words.rain(summary.get("rain_probability", 0)))
                                a.p(id="today", _t=" · ".join(parts))
                                with a.p(id="where"):
                                    if self.place:
                                        a.span(_t=self.place)
                                    a.span(_t=self.words.hour_and_day(hour))
