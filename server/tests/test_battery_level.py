from epd_server import LogStore

from battery_level import BatterySource


def _line(percent):
    return f"2026-12-04T11:00:02+00:00 - INFO - approx battery capacity: {percent}%"


def _percent(store, reported=lambda: None):
    return BatterySource(reported, store).datasets()["battery_percent"]()


def test_the_level_is_none_before_any_board_sends_one(tmp_path):
    store = LogStore(str(tmp_path / "logs.db"))
    store.add("display", "2026-12-04T11:00:02+00:00 - INFO - battery voltage: 4.16v")
    assert _percent(store) is None


def test_the_level_is_the_newest_reading(tmp_path):
    store = LogStore(str(tmp_path / "logs.db"))
    store.add("display", _line(96))
    store.add("display", _line(97))
    store.add("display", "2026-12-04T11:00:03+00:00 - INFO - next refresh in 3595 seconds")
    assert _percent(store) == 97


def test_the_level_outlives_a_restart(tmp_path):
    LogStore(str(tmp_path / "logs.db")).add("display", _line(42))
    assert _percent(LogStore(str(tmp_path / "logs.db"))) == 42


def test_the_boards_report_comes_before_the_log(tmp_path):
    store = LogStore(str(tmp_path / "logs.db"))
    store.add("display", _line(90))
    assert _percent(store, reported=lambda: 97) == 97


def test_the_log_stands_in_until_the_board_reports(tmp_path):
    store = LogStore(str(tmp_path / "logs.db"))
    store.add("display", _line(90))
    assert _percent(store, reported=lambda: None) == 90
