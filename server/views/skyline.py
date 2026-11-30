"""The Skyline theme: the weather now over a Cork skyline, by day or by night.

The backgrounds come from city-silhouette-creator's kit cork/v1, built with its
tools/build_landscape_background.py: one picture of each sky by day and by night,
in one or more compositions, at html/skyline/sky/{day|night}-{sky}-{n}.png, with a
copy without stars, streaks, rain or snow at sky/clean/. Each is PICTURE_HEIGHT
tall and anchored to the bottom of the inner area, so a shorter inner area crops
sky, not the river or the text. The top text keeps its place on the picture.
"""
import datetime as dt
import random
import re
from xml.sax.saxutils import escape

from airium import Airium

from .page import Page
from weather.service import sky_of

# How many compositions each sky has. The page picks one at random at each render.
SKY_PICTURES = {"clear": 1, "light": 1, "partly": 5, "cloudy": 3, "rain": 3, "snow": 3, "thunder": 4, "fog": 3}


PICTURE_HEIGHT = 1100      # the pictures' height; each sits on the inner area's bottom
TEXT_MARGIN = 6            # how far round each letter the picture's stars, streaks, rain and snow are cleared


def sky_picture(sky, time_of_day, pick=random.randint):
    """The path, under html/, of one picture of this sky at this time of day."""
    return f"skyline/sky/{time_of_day}-{sky}-{pick(1, SKY_PICTURES[sky])}.png"


def clean_copy(picture):
    """The picture's copy without stars, streaks, rain or snow, laid under the text."""
    folder, name = picture.rsplit("/", 1)
    return f"{folder}/clean/{name}"


MINUS = re.compile(r"-(?=\d)")


def thick_minus(text, tag="tspan"):
    """The text escaped, each minus sign drawn from the font's small-text design: at display sizes
    Bodoni Moda draws "-" as a hairline that the panel loses."""
    return MINUS.sub(f"""<{tag} style="font-variation-settings: 'opsz' 6">-</{tag}>""", escape(text))


def text_over_sky(lines, picture, height):
    """The page's top text as SVG: under each line, the picture's clean copy cut to the letters'
    shapes plus TEXT_MARGIN, so no star or raindrop touches a letter whatever the text's size.
    lines: (id, text, x, baseline, font size), the baseline measured from the inner area's top."""
    def texts(attributes):
        return "".join(f'<text {attributes.format(id=id_)} x="{x}" y="{baseline}" font-size="{size}">{thick_minus(text)}</text>'
                       for id_, text, x, baseline, size in lines)
    outline = f'fill="#fff" stroke="#fff" stroke-width="{2 * TEXT_MARGIN}" stroke-linejoin="round"'
    return (f'<svg class="sky-text" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">'
            f'<defs><mask id="clear-round-text" maskUnits="userSpaceOnUse">'
            f'{texts(outline)}</mask></defs>'
            f'<image href="{clean_copy(picture)}" x="0" y="{height - PICTURE_HEIGHT}" width="825" height="{PICTURE_HEIGHT}" '
            f'mask="url(#clear-round-text)"/>'
            f'<g class="words">{texts('id="{id}"')}</g></svg>')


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
        picture = sky_picture(sky, time_of_day)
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
                                   style=f"background-image: url('{picture}')"):
                            height = self.image_inner_height
                            a(text_over_sky((("temp", f"{cc['temperature']['value']}°", 52, height - 855, 250),
                                             ("cond", cc.get("weather_text") or self.words.sky(sky, time_of_day), 60,
                                              height - 757, 62)), picture, height))
                            with a.div(id="foot"):
                                parts = [self.words.day_range(low, high)] if low is not None and high is not None else []
                                parts.append(self.words.rain(summary.get("rain_probability", 0)))
                                a.p(id="today", _t=thick_minus(" · ".join(parts), "span"))
                                with a.p(id="where"):
                                    if self.place:
                                        a.span(_t=self.place)
                                    a.span(_t=self.words.hour_and_day(hour))
