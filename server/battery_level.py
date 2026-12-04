"""The display's battery level for the pages.

The board reports its charge on every request, and the server keeps the latest.
A page is drawn before the wake that shows it, so it shows the charge from the
wake before; a battery moves about a percent a day, so that is near enough.
After a server restart there is no report until the board's next request, so
until then the level comes from the newest reading in the board's log, which
reaches the server only with MQTT logging on.
"""
from __future__ import annotations

from collections.abc import Callable

from epd_server import LogStore
from epd_server.source import DataSource

from battery_reminder import PERCENT_LINE, PERCENT_WORDS


class BatterySource(DataSource):
    """``battery_percent``: the level the board reported last, else the level in the
    newest log line that states one, else None."""

    def __init__(self, reported: Callable[[], int | None], store: LogStore):
        self.reported = reported
        self.store = store

    def _logged(self) -> int | None:
        lines = self.store.lines(contains=PERCENT_WORDS, limit=1)
        match = PERCENT_LINE.search(lines[-1]["text"]) if lines else None
        return int(match.group(1)) if match else None

    def _percent(self) -> int | None:
        reported = self.reported()
        return reported if reported is not None else self._logged()

    def datasets(self):
        return {"battery_percent": self._percent}
