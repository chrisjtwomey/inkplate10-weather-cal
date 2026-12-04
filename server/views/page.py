"""Base page for this project's views.

``epd_server.page.Page`` does the rendering. This subclass only fixes the
output locations for this repo: HTML goes in ``views/html/`` beside the CSS,
icons and fonts so relative links resolve; PNGs go in ``views/`` where
``server.py`` serves them from.
"""
import os

from epd_server.page import Page as _Page

from .words import CLASSIC, Words

_VIEWS_DIR = os.path.dirname(os.path.realpath(__file__))
HTML_DIR = os.path.join(_VIEWS_DIR, "html")
PNG_DIR = _VIEWS_DIR


PICTURES = ("map", "photos")
BATTERY_BAR = 20           # the glyph's charge bar when full, in its own units


def battery_glyph(percent):
    """A battery outline in the text's colour, its bar filled as far as ``percent``."""
    return ('<svg viewBox="0 0 34 18" aria-hidden="true">'
            '<rect x="1.5" y="1.5" width="27" height="15" rx="3" fill="none" stroke="currentColor" stroke-width="3"/>'
            '<rect x="30" y="6" width="3" height="6" fill="currentColor"/>'
            f'<rect class="charge" x="5" y="5" width="{BATTERY_BAR * percent / 100:.1f}" height="8" fill="currentColor"/>'
            '</svg>')


class Page(_Page):
    def __init__(self, name, *geometry, picture="map", words: Words = CLASSIC,
                 picture_height: float | None = None, default_picture_height: float | None = None,
                 place: str | None = None, **kwargs):
        # kwargs lets a caller pass renderer= / quantiser= through unchanged.
        super().__init__(name, *geometry, html_dir=HTML_DIR, png_dir=PNG_DIR, **kwargs)
        self.picture = picture
        self.words = words
        self.place = place
        self.picture_height, self.default_picture_height = picture_height, default_picture_height
        if picture == "photos":
            self.requires = (*type(self).requires, "photo_urls")

    def picture_css_variables(self) -> str:
        """The picture area's height in pixels, how far it grew past the theme's default,
        and that growth as a share of the default, as CSS custom properties; empty at
        the default height."""
        if self.picture_height is None or self.picture_height == self.default_picture_height:
            return ""
        default = self.default_picture_height or self.picture_height
        grow = self.picture_height - default
        return (f"--picture-height:{self.picture_height:.2f}px;--picture-grow:{grow:.2f}px;"
                f"--picture-growth:{grow / default:.4f};")

    @staticmethod
    def battery_corner(a, percent):
        """The display's battery in the page's top right corner, where the display drew it; nothing without
        a reading."""
        if percent is not None:
            a.div(id="battery", klass="battery", _t=f"{battery_glyph(percent)}{percent}%")

    def picture_url(self, data) -> str:
        """Today's photo when this page shows photos and one is ready, else the map."""
        page_type = getattr(self, "page_type", self.name)
        if self.picture == "photos" and data.get("photo_urls", {}).get(page_type):
            return data["photo_urls"][page_type]
        return data["map_url"]
