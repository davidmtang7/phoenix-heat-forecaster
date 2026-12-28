from datetime import date

import pytest

from phx_heat.extract.run import catch_up_start

TODAY = date(2026, 12, 28)


def saved(tmp_path, *days):
    for day in days:
        (tmp_path / f"dt={day}").mkdir()
    return tmp_path


def test_recent_data_needs_only_the_normal_lookback(tmp_path):
    assert catch_up_start(saved(tmp_path, "2026-12-26", "2026-12-27"), TODAY) is None


def test_a_long_gap_is_filled_from_before_the_newest_saved_day(tmp_path):
    assert catch_up_start(saved(tmp_path, "2026-12-01", "2026-12-10"), TODAY) == date(2026, 12, 3)


def test_the_normal_lookback_never_leaves_a_hole(tmp_path):
    """Right at the limit, the normal 7-day download must touch the newest saved day."""
    assert catch_up_start(saved(tmp_path, "2026-12-22"), TODAY) is None
    (tmp_path / "dt=2026-12-22").rmdir()
    assert catch_up_start(saved(tmp_path, "2026-12-21"), TODAY) == date(2026, 12, 14)


def test_no_saved_data_is_an_error(tmp_path):
    with pytest.raises(RuntimeError, match="nothing to catch up"):
        catch_up_start(tmp_path, TODAY)
