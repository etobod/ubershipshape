"""Hand-written builders for the ush-health tests.

``FakePs`` stands in for PowerShell: it answers each job of a run from a map of job name to
rows (or to a failure), writes the rows to the job's output file as PowerShell would, and
records the job names it is called with. Every disk, device, volume and update here is
invented.
"""

import contextlib
import io
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

# The jobs of a non-elevated run of main() in which no volume has a drive letter and no
# battery is found. encryption and battery_report run only with such a volume or battery,
# so a test that needs them adds them to the map.
RUN_JOBS = (
    "physical_disks", "volumes", "battery", "devices", "secure_boot", "tpm_devices",
    "update_history", "pending_updates", "pending_reboot", "os_version",
    "antivirus_products", "defender",
)
# The jobs that run only with administrator rights: a non-elevated fake leaves them out
# of its map, so a call to one fails the test.
ADMIN_JOBS = ("disk_reliability", "tpm_wmi", "restore_points", "winre")

GIB = 1024 ** 3
NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 3, 11, 9, 15, 0, tzinfo=timezone.utc)


def failed(code, stderr):
    """The answer of a job that exits with ``code`` and writes ``stderr``."""
    return {"failed": (code, stderr)}


class FakePs:
    """A fake ``run_ps``. ``jobs`` maps a job name to its rows or to ``failed(...)``. By
    default every job of ``RUN_JOBS`` (and of ``ADMIN_JOBS`` with ``admin``) gives no
    rows."""

    def __init__(self, test, jobs=None, admin=False):
        self.test = test
        self.jobs = {job: [] for job in RUN_JOBS + (ADMIN_JOBS if admin else ())}
        self.jobs.update(jobs or {})
        self.calls = []
        self.outside = []

    def __call__(self, job, script, out_path):
        self.calls.append(job)
        if job not in self.jobs:
            self.outside.append(job)
            self.test.fail(f"run_ps was called with a job outside its map: {job}")
        answer = self.jobs[job]
        if isinstance(answer, dict) and "failed" in answer:
            return answer["failed"]
        Path(out_path).write_text(json.dumps(answer), encoding="utf-8")
        return 0, ""


def run_main(module, data_dir, fake, admin=False, now=NOW, args=()):
    """``main()`` with ``fake``, an ``is_admin`` that answers ``admin`` and a fixed ``now``;
    returns ``(code, stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = module.main(["--data-dir", str(data_dir), *args], run_ps=fake,
                           is_admin=lambda: admin, now=now)
    return code, out.getvalue(), err.getvalue()


def run_summary(test, module, data_dir, fake, admin=False, now=NOW):
    """A collection run that must succeed; returns its summary as printed."""
    code, printed, _ = run_main(module, data_dir, fake, admin, now)
    test.assertEqual(code, 0)
    test.assertEqual(fake.outside, [])
    return json.loads(printed)


def disk_row(unique_id, name="Example Disk", device_id="0"):
    """One row of the physical_disks job (Get-PhysicalDisk)."""
    return {"DeviceId": device_id, "FriendlyName": name, "MediaType": "SSD",
            "BusType": "NVMe", "Size": 512 * GIB, "HealthStatus": "Healthy",
            "OperationalStatus": "OK", "UniqueId": unique_id}


def volume_row(letter, size_gb=100, free_gb=40):
    """One row of the volumes job (Get-Volume)."""
    return {"DriveLetter": letter, "FileSystem": "NTFS", "Size": size_gb * GIB,
            "SizeRemaining": free_gb * GIB, "HealthStatus": "Healthy"}


def device_row(instance_id, name, status="Error", problem="CM_PROB_FAILED_START"):
    """One row of the devices job (Get-PnpDevice -PresentOnly)."""
    return {"Name": name, "Class": "System", "Status": status, "Problem": problem,
            "InstanceId": instance_id}


def update_row(title, result_code, date, hresult=None):
    """One row of the update_history job (a Windows Update history entry); ``date`` is a
    datetime written as the job writes it (``ToString('o')``: 7 fractional digits, ``Z``)."""
    return {"Title": title, "ResultCode": result_code, "HResult": hresult,
            "Date": date.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f0Z")}


def failed_updates(count, start=NOW - timedelta(days=400)):
    """``count`` failed history entries (ResultCode 4) with distinct invented titles, one
    hour apart, the newest last."""
    return [update_row(f"Example Driver Update {n:04d} for Example Device Family",
                       4, start + timedelta(hours=n), hresult=-2145124329)
            for n in range(count)]


def pending_search(updates, last_search="2026-03-09T08:00:00"):
    """The one object the pending_updates job writes (ConvertTo-Json writes one row as a
    bare object, not a list)."""
    return {"updates": list(updates), "last_search_success": last_search,
            "last_search_error": None}


def pending_update(title, kb):
    """One update of a pending_updates search."""
    return {"title": title, "kb": [kb], "categories": ["Updates"], "type": "software",
            "driver_provider": None, "driver_class": None, "driver_date": None,
            "downloaded": False}


CUMULATIVE_FILE = (Path(__file__).absolute().parents[2] / "skills" / "ush-health" / "data"
                   / "cumulative-updates.json")


def cumulative_entries():
    """The entries of the real cumulative-updates.json."""
    return json.loads(CUMULATIVE_FILE.read_text(encoding="utf-8-sig"))


def line_span(entry):
    """(start, end, line) of the ``line`` group in ``entry``'s example."""
    match = re.search(entry["pattern"], entry["example"])
    return match.start("line"), match.end("line"), match.group("line")


def same_line_title(entry):
    """A later title of the line of ``entry``'s example: its KB number changed and, for a
    build line, the revision after ``<line>.``; the line kept."""
    _, end, _ = line_span(entry)
    example = entry["example"]
    tail = re.sub(r"^\.(\d+)", lambda m: f".{int(m.group(1)) + 7}", example[end:])
    return re.sub(r"KB(\d+)", lambda m: f"KB{int(m.group(1)) + 7}", example[:end] + tail)


def other_line_title(entry):
    """``entry``'s example with its line replaced by another of the same form, differing
    only in its last digit, so a match on part of the line is caught."""
    start, end, line = line_span(entry)
    other = line[:-1] + str((int(line[-1]) + 1) % 10)
    return entry["example"][:start] + other + entry["example"][end:]
