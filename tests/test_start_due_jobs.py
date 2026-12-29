import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from start_due_jobs import is_due, last_planned

TIMES = [time(4, 17), time(15, 17)]


def at(day, hour, minute):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def test_last_planned_time_today_and_yesterday():
    assert last_planned(at(28, 12, 0), TIMES) == at(28, 4, 17)
    assert last_planned(at(28, 15, 17), TIMES) == at(28, 15, 17)
    assert last_planned(at(28, 3, 0), TIMES) == at(27, 15, 17)


def test_a_missed_job_is_due_and_a_finished_one_is_not():
    assert is_due(at(28, 12, 0), TIMES, at(27, 22, 54))
    assert not is_due(at(28, 12, 0), TIMES, at(28, 4, 25))
    assert is_due(at(28, 15, 20), TIMES, at(28, 12, 5))
    assert is_due(at(28, 12, 0), TIMES, None)


def test_a_failed_job_starts_again_after_an_hour():
    hour = timedelta(hours=1)
    assert not is_due(at(28, 5, 0), TIMES, at(28, 4, 25), failed=True, retry=hour)
    assert is_due(at(28, 5, 25), TIMES, at(28, 4, 25), failed=True, retry=hour)
    assert not is_due(at(28, 5, 25), TIMES, at(28, 4, 25), failed=False, retry=hour)
    assert not is_due(at(28, 5, 25), TIMES, at(28, 4, 25), failed=True)
