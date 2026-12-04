"""The Skyline theme: the weather over a Cork skyline, by day or by night.

The backgrounds come from city-silhouette-creator's kit cork/v1, built with its
tools/build_landscape_background.py: one picture of each sky by day and by night,
in one or more compositions, at html/skyline/sky/{day|night}-{sky}-{n}.png, with a
copy without stars, streaks, rain or snow at sky/clean/. Each is PICTURE_HEIGHT
tall. On an inner area LAYOUT_HEIGHT tall, every page raises the picture by RAISED
over the band at the bottom, so the river shows above the band. A taller inner area
keeps the picture there and the band moves down over more river; a shorter one moves
the picture up with the band, cropping sky, not the river. The top text keeps its
place on the picture.
"""
import datetime as dt
import random
import re
from collections import namedtuple
from xml.sax.saxutils import escape

from airium import Airium
from epd_server.page import SkipPage

from .page import Page
from .tomorrow import TomorrowPage
from weather.service import sky_of

# How many compositions each sky has. The page picks one at random at each render.
SKY_PICTURES = {"clear": 1, "light": 1, "partly": 5, "cloudy": 3, "rain": 3, "snow": 3, "thunder": 4, "fog": 3}


PICTURE_HEIGHT = 1100      # the pictures' height
TEXT_MARGIN = 6            # how far round each letter the picture's stars, streaks, rain and snow are cleared
LAYOUT_HEIGHT = 1125       # the inner height the pages are laid out for: a taller one keeps the picture where it is
RAISED = 50                # how far the pages raise the picture above the band; more brings clouds into the text
COLUMNS = 6                # the most columns a band shows
WHITE_DAY_SKIES = ("clear", "light")    # the day skies light enough for black text; the rest take white
RAIN_STEPS = 5             # the shades of a column by its chance of rain: 0-20%, 21-40%, ... 81-100%


def sky_picture(sky, time_of_day, pick=random.randint):
    """The path, under html/, of one picture of this sky at this time of day."""
    return f"skyline/sky/{time_of_day}-{sky}-{pick(1, SKY_PICTURES[sky])}.png"


def clean_copy(picture):
    """The picture's copy without stars, streaks, rain or snow, laid under the text."""
    folder, name = picture.rsplit("/", 1)
    return f"{folder}/clean/{name}"


MINUS = re.compile(r"-(?=\d)")


def thick_minus(text, tag="tspan"):
    """The text escaped, each minus sign drawn from the font's smallest optical size, which draws it
    heavier than the larger sizes do."""
    return MINUS.sub(f"""<{tag} style="font-variation-settings: 'opsz' 6">-</{tag}>""", escape(text))


def rain_step(percent):
    """The shade, 0 to RAIN_STEPS - 1, of a column with this chance of rain."""
    return min(max(round(percent or 0) - 1, 0) // (100 // RAIN_STEPS), RAIN_STEPS - 1)


RAIN_DROP = ('<svg class="drop" viewBox="0 0 36 47" aria-hidden="true">'
             '<mask id="drop-shine"><rect width="36" height="47" fill="#fff"/>'
             '<path d="M10 31 A8 8 0 0 0 18 39" fill="none" stroke="#000" stroke-width="4.5" stroke-linecap="round"/></mask>'
             '<path d="M18 2 C18 2 3 21 3 31 A15 15 0 0 0 33 31 C33 21 18 2 18 2 Z" mask="url(#drop-shine)"/></svg>')

BATTERY_BAR = 20           # the glyph's charge bar when full, in its own units


def battery_glyph(percent):
    """A battery outline in the text's colour, its bar filled as far as ``percent``."""
    return ('<svg viewBox="0 0 34 18" aria-hidden="true">'
            '<rect x="1.5" y="1.5" width="27" height="15" rx="3" fill="none" stroke="currentColor" stroke-width="3"/>'
            '<rect x="30" y="6" width="3" height="6" fill="currentColor"/>'
            f'<rect class="charge" x="5" y="5" width="{BATTERY_BAR * percent / 100:.1f}" height="8" fill="currentColor"/>'
            '</svg>')


Column = namedtuple("Column", "heading value detail aside rain", defaults=("", "", None))
Column.__doc__ = """One column of the band. aside: small text after the value; rain: a chance of rain that shades
the column and puts a raindrop before the percentage, which is the detail or, with no detail, the value."""


def text_over_sky(lines, picture, bottom):
    """The page's top text as SVG: under each line, the picture's clean copy cut to the letters'
    shapes plus TEXT_MARGIN, so no star or raindrop touches a letter whatever the text's size.
    lines: (id, text, x, baseline, font size); the baseline and the picture's bottom are measured
    from the inner area's top."""
    def texts(attributes):
        return "".join(f'<text {attributes.format(id=id_)} x="{x}" y="{baseline}" font-size="{size}">{thick_minus(text)}</text>'
                       for id_, text, x, baseline, size in lines)
    outline = f'fill="#fff" stroke="#fff" stroke-width="{2 * TEXT_MARGIN}" stroke-linejoin="round"'
    with_id = 'id="{id}"'
    return (f'<svg class="sky-text" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">'
            f'<defs><mask id="clear-round-text" maskUnits="userSpaceOnUse">'
            f'{texts(outline)}</mask></defs>'
            f'<image href="{clean_copy(picture)}" x="0" y="{bottom - PICTURE_HEIGHT}" width="825" height="{PICTURE_HEIGHT}" '
            f'mask="url(#clear-round-text)"/>'
            f'<g class="words">{texts(with_id)}</g></svg>')


def nearest_hour():
    """Now, rounded to the nearest hour."""
    return (dt.datetime.now() + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)


def every_nth(entries, most):
    """At most ``most`` entries, evenly spaced from the first."""
    return entries[::-(-len(entries) // most)]


class SkylinePage(Page):
    """A Skyline page: the large top text and a line of words over the raised sky picture, then the band
    with a row of columns and the place line."""

    def _draw(self, title, sky, time_of_day, big, word, columns, when, battery):
        picture = sky_picture(sky, time_of_day)
        bottom = min(self.image_inner_height, LAYOUT_HEIGHT) - RAISED
        self.log.info("Rendering %s page (skyline, %s, %s)", self.name, sky, time_of_day)
        self.airium = a = Airium()
        a("<!DOCTYPE html>")
        with a.html(lang="en"):
            with a.head():
                a.meta(charset="utf-8")
                a.title(_t=title)
                a.link(rel="stylesheet", href="styles.css")
                a.link(rel="stylesheet", href="skyline/skyline.css")
            grey = time_of_day == "day" and sky not in WHITE_DAY_SKIES
            with a.body(klass=f"{time_of_day} grey-sky" if grey else time_of_day, style=self.layout_css_variables()):
                with a.div(klass="inner-canvas-outer"):
                    with a.div(klass="inner-canvas"):
                        with a.div(klass="inner-canvas-content scene",
                                   style=f"background-image: url('{picture}'); "
                                         f"background-position: center {bottom - PICTURE_HEIGHT}px"):
                            a(text_over_sky((("temp", big, 52, bottom - 805, 250), ("cond", word, 60, bottom - 707, 62)),
                                            picture, bottom))
                            a.div(klass="band")
                            with a.div(id="foot"):
                                self._columns(a, columns)
                                with a.p(id="where"):
                                    charge = (f'<span class="battery">{battery_glyph(battery)}{battery}%</span>'
                                              if battery is not None else "")
                                    if self.place or charge:
                                        a.span(_t=escape(self.place or "") + charge)
                                    a.span(_t=when)

    def _draw_day(self, title, day, columns, when, battery):
        """Writes a page whose top text is a day's high and sky, over that sky by day."""
        sky = day.get("sky") or sky_of(day.get("icon"))
        self._draw(title, sky, "day", f"{day['temperature']['max']}°", self.words.sky(sky, "day"), columns, when,
                   battery)

    def _columns(self, a, columns):
        with a.div(klass="columns"):
            for column in columns:
                with a.div(**self._classes(column)):
                    a.p(klass="heading", _t=column.heading)
                    self._figures(a, column)

    @staticmethod
    def _classes(column, *classes):
        """The column's classes: these, and its shade if it has a chance of rain."""
        if column.rain is not None:
            classes += ("rain", f"rain-{rain_step(column.rain)}")
        return {"klass": " ".join(classes)} if classes else {}

    @staticmethod
    def _figures(a, column):
        """The column's value and detail, with a raindrop before its chance of rain."""
        drop = RAIN_DROP if column.rain is not None else ""
        aside = f'<span class="aside">{thick_minus(column.aside, "span")}</span>' if column.aside else ""
        a.p(klass="value", _t=("" if column.detail else drop) + thick_minus(column.value, "span") + aside)
        a.p(klass="detail", _t=(drop if column.detail else "") + thick_minus(column.detail, "span"))

    def _rain(self, chance):
        return Column(self.words["rain"], self.words.percent(chance), rain=chance)


class SkylineCurrentPage(SkylinePage):
    requires = ("map_url", "current_conditions", "daily_summary", "battery_percent")

    def __init__(self, *geometry, **kwargs):
        super().__init__("current", *geometry, **kwargs)

    def template(self, **kwargs):
        cc = kwargs["current_conditions"]
        summary = kwargs.get("daily_summary") or {}
        time_of_day = "day" if cc.get("is_day", True) else "night"
        sky = cc.get("sky") or sky_of(cc.get("icon"))
        low, high = summary.get("temperature", {}).get("min"), summary.get("temperature", {}).get("max")
        columns = [Column(self.words["low"], f"{low}°"), Column(self.words["high"], f"{high}°")] \
            if low is not None and high is not None else []
        columns.append(self._rain(summary.get("rain_probability", 0)))
        self._draw(self.words["title_current"], sky, time_of_day, f"{cc['temperature']['value']}°",
                   cc.get("weather_text") or self.words.sky(sky, time_of_day), columns,
                   self.words.hour_and_day(nearest_hour()), kwargs["battery_percent"])


class SkylineDayPage(SkylinePage):
    """A day's forecast: its high large, its sky in words, and its low, rain and wind in the band."""

    def _forecast(self, title, day, when, battery):
        wind = day.get("wind")
        columns = [Column(self.words["low"], f"{day['temperature']['min']}°"), self._rain(day.get("rain_probability", 0))]
        if wind:
            columns.append(Column(self.words["wind"], str(round(wind["value"])), self.words[wind["unit"]]))
        self._draw_day(title, day, columns, when, battery)


class SkylineTodayPage(SkylineDayPage):
    requires = ("map_url", "daily_summary", "battery_percent")

    def __init__(self, *geometry, **kwargs):
        super().__init__("today", *geometry, **kwargs)

    def template(self, **kwargs):
        self._forecast(self.words["title_today"], kwargs["daily_summary"], self.words.date_long(dt.date.today()),
                       kwargs["battery_percent"])


class SkylineTomorrowPage(SkylineDayPage):
    requires = ("map_url", "daily_forecasts", "battery_percent")

    def __init__(self, *geometry, **kwargs):
        super().__init__("tomorrow", *geometry, **kwargs)

    def template(self, **kwargs):
        day = TomorrowPage.pick_tomorrow(kwargs["daily_forecasts"])
        if day is None:
            raise SkipPage("no forecast entry for tomorrow in daily_forecasts")
        self._forecast(self.words["title_tomorrow"], day, self.words.tomorrow(day["dt"]), kwargs["battery_percent"])


class SkylineHourlyPage(SkylinePage):
    """Today's high and sky at the top; in the band, up to COLUMNS hours with their temperature and chance of rain."""
    requires = ("map_url", "daily_summary", "hourly_forecasts", "battery_percent")

    def __init__(self, *geometry, **kwargs):
        super().__init__("hourly", *geometry, **kwargs)

    def template(self, **kwargs):
        hours = kwargs["hourly_forecasts"]
        if not hours:
            raise SkipPage("no hourly forecasts")
        columns = [Column(self.words.hour(h["dt"]), f"{h['temperature']['value']}°",
                          self.words.percent(h["rain_probability"]), rain=h["rain_probability"])
                   for h in every_nth(hours, COLUMNS)]
        self._draw_day(self.words["title_hourly"], kwargs["daily_summary"], columns,
                       self.words.hour_and_day(nearest_hour()), kwargs["battery_percent"])

    def _columns(self, a, columns):
        """The hours on a time axis, over their columns, so the band reads as a timeline and not as Daily's cards."""
        with a.div(klass="columns time-axis"):
            for column in columns:
                with a.div():
                    a.p(klass="heading", _t=column.heading)
        with a.div(klass="columns"):
            for column in columns:
                with a.div(**self._classes(column)):
                    self._figures(a, column)


class SkylineDailyPage(SkylinePage):
    """Today's high and sky at the top; in the band, up to COLUMNS days with their high, low and chance of rain."""
    requires = ("map_url", "daily_summary", "daily_forecasts", "battery_percent")

    def __init__(self, *geometry, **kwargs):
        super().__init__("daily", *geometry, **kwargs)

    def template(self, **kwargs):
        days = kwargs["daily_forecasts"]
        if not days:
            raise SkipPage("no daily forecasts")
        columns = [Column(self.words.weekday_short(d["dt"]), f"{d['temperature']['max']}°",
                          self.words.percent(d.get("rain_probability", 0)), aside=f"{d['temperature']['min']}°",
                          rain=d.get("rain_probability", 0))
                   for d in days[:COLUMNS]]
        self._draw_day(self.words["title_daily"], kwargs["daily_summary"], columns,
                       self.words.date_long(dt.date.today()), kwargs["battery_percent"])

    def _columns(self, a, columns):
        """Each day a card with its name in a tab, like a calendar page, so the band does not read as Hourly's timeline."""
        with a.div(klass="columns"):
            for column in columns:
                with a.div(**self._classes(column, "card")):
                    a.p(klass="heading", _t=column.heading)
                    self._figures(a, column)
