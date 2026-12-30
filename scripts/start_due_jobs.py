"""GitHub starts planned jobs hours late, or not at all. The train job is started by an outside timer every 20 minutes,
and this script then starts each other job that has not run since its last planned time.
If the source of the energy data did not answer, that job starts again every hour until it works."""
import os
from datetime import datetime, time, timedelta, timezone

from common import http

API = "https://api.github.com/repos/{repo}/actions/workflows/{job}/{what}"
PLANNED = {  # UTC
    "refresh-energy.yml": [time(4, 17), time(15, 17)],
    "live-trains.yml": [time(3, 30)],  # the last trains of the day before have arrived
    "refresh-trains.yml": [time(4, 37)],
    "refresh-filings.yml": [time(6, 25)],  # the SEC makes its file in the evening, New York time
    "refresh-pension.yml": [time(10, 40)],  # one question a day: did DNB publish a new quarter?
    "refresh-savings.yml": [time(10, 50)],
}
RETRY = {"refresh-energy.yml": timedelta(hours=1)}  # after a failed run


def last_planned(now, times):
    """The most recent planned time that is not in the future."""
    days = (now.date() - timedelta(days=1), now.date())
    return max(p for d in days for t in times if (p := datetime.combine(d, t, timezone.utc)) <= now)


def is_due(now, times, last_run, failed=False, retry=None):
    """A failed run counts as a run, unless the job has a retry time."""
    if last_run is None or last_run < last_planned(now, times):
        return True
    return failed and retry is not None and now - last_run >= retry


if __name__ == "__main__":
    repo, now = os.environ["GITHUB_REPOSITORY"], datetime.now(timezone.utc)
    headers = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}
    for job, times in PLANNED.items():
        runs = http("GET", API.format(repo=repo, job=job, what="runs?per_page=1"), headers=headers).json()["workflow_runs"]
        last = datetime.fromisoformat(runs[0]["created_at"]) if runs else None
        failed = bool(runs) and runs[0]["conclusion"] in ("failure", "timed_out")  # empty while the job still runs
        due = is_due(now, times, last, failed, RETRY.get(job))
        if due:
            http("POST", API.format(repo=repo, job=job, what="dispatches"), headers=headers, json={"ref": "main"})
        print(job, "last run", last, "failed" if failed else "", "->", "started" if due else "not due")
