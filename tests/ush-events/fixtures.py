"""Hand-written builders for the ush-events tests.

``FakePs`` stands in for PowerShell: it answers each job of a run from a map of job name to
rows (or to a failure), writes the rows to the job's output file as PowerShell would, and
records the job names it is called with. ``FakeDumps`` stands in for the memory dump
inventory. ``FakeMachine`` stands in for the machine functions of ``dumps.py``, ``FakeRun``
and ``FakeIsAdmin`` for those of ``logs.py``. Every provider, message, path and name here is
invented.
"""

import contextlib
import io
import json
import stat as stat_module
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

# The jobs collect() runs, in order.
COLLECT_JOBS = ("oldest:System", "oldest:Application", "A:System", "A:Application",
                "B:System", "R:metrics", "R:records")

NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
LATER = NOW + timedelta(hours=1)
DAYS = 30
WINDOW_START = NOW - timedelta(days=DAYS)


def failed(code, stderr):
    """The answer of a job that exits with ``code`` and writes ``stderr``."""
    return {"failed": (code, stderr)}


class FakePs:
    """A fake ``run_ps``. ``jobs`` maps a job name to its rows or to ``failed(...)``. By
    default every job of ``COLLECT_JOBS`` gives no rows; a job outside the map fails the
    test. ``scripts`` records ``(job, script, out_path)`` of each call, ``out_path`` as a
    string."""

    def __init__(self, test, jobs=None):
        self.test = test
        self.jobs = {job: [] for job in COLLECT_JOBS}
        self.jobs.update(jobs or {})
        self.calls = []
        self.scripts = []
        self.outside = []

    def __call__(self, job, script, out_path):
        self.calls.append(job)
        self.scripts.append((job, script, str(out_path)))
        if job not in self.jobs:
            self.outside.append(job)
            self.test.fail(f"run_ps was called with a job outside its map: {job}")
        answer = self.jobs[job]
        if isinstance(answer, dict) and "failed" in answer:
            return answer["failed"]
        Path(out_path).write_text(json.dumps(answer), encoding="utf-8")
        return 0, ""


class FakeDumps:
    """A fake ``read_dumps``: an empty inventory (no dump file), counting its calls."""

    def __init__(self):
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return {"status": "empty", "reason": None,
                "settings": {"crash_dump_enabled": 7,
                             "minidump_dir": r"Z:\Invented\Minidump",
                             "dump_file": r"Z:\Invented\MEMORY.DMP", "defaulted": []},
                "files": []}


def event_row(provider, event_id, level=2, log="System", record_id=1,
              time=NOW - timedelta(days=1), message="An invented event message."):
    """One event row as the capture projection writes it."""
    return {"ProviderName": provider, "Id": event_id, "Level": level, "LogName": log,
            "RecordId": record_id, "TimeCreated": time.isoformat(), "Message": message,
            "Properties": []}


def oldest_row(log, now=NOW):
    """The row of an ``oldest:<log>`` job whose time lies before the window."""
    return event_row("Example-Oldest", 1, level=4, log=log, record_id=1,
                     time=now - timedelta(days=DAYS + 30))


def covered_jobs(now=NOW):
    """Both ``oldest:`` jobs with a row older than the window, so no log has a
    ``coverage_start``."""
    return {f"oldest:{log}": [oldest_row(log, now)] for log in ("System", "Application")}


def halves_rows(provider, first, second, start_id, now=NOW):
    """``first`` level 2 System events of ``provider`` before the midpoint of a ``DAYS``-day
    window (``run_summary`` passes ``--days DAYS``) and ``second`` after it, with record ids
    from ``start_id`` on. One minute apart: the first half holds at most
    ``DAYS / 3`` days of minutes before rows leave the window."""
    early = now - timedelta(days=DAYS * 2 / 3)
    late = now - timedelta(days=DAYS / 6)
    times = [early] * first + [late] * second
    return [event_row(provider, 100, record_id=start_id + n, time=moment - timedelta(minutes=n))
            for n, moment in enumerate(times)]


DUMP_NAME = "Example-031026-01.dmp"
SECOND_DUMP_NAME = "Example-031026-02.dmp"
# The registry key of the crash dump settings, written out here, not taken from the code.
CRASH_KEY = r"SYSTEM\CurrentControlSet\Control\CrashControl"
DUMP_BYTES = b"An invented memory dump.\n" * 40


class FakeMachine:
    """The seven machine functions of ``dumps.main`` over an invented machine in ``root``:
    MinidumpDir holds one ``.dmp`` of ``DUMP_BYTES``, DumpFile does not exist. ``copy``
    writes ``copy_bytes`` (the source's bytes by default) to the target; ``copies`` and
    ``removed`` record the calls. When ``manifest`` is set, ``remove`` also records the
    manifest's entries as they stand on disk at that moment in ``manifest_at_remove`` (None
    when the manifest does not exist yet). ``dump_names`` lists the ``.dmp`` files of
    MinidumpDir, each of ``DUMP_BYTES``; ``dump_path`` is the first, ``dump_paths`` all."""

    def __init__(self, root, copy_bytes=None, dump_names=(DUMP_NAME,)):
        self.minidump_dir = str(Path(root) / "Minidump")
        self.dump_names = list(dump_names)
        self.dump_paths = [str(Path(root) / "Minidump" / name) for name in self.dump_names]
        self.dump_path = self.dump_paths[0]
        self.values = {"CrashDumpEnabled": 3, "MinidumpDir": self.minidump_dir,
                       "DumpFile": str(Path(root) / "MEMORY.DMP")}
        self.copy_bytes = DUMP_BYTES if copy_bytes is None else copy_bytes
        self.copies, self.removed = [], []
        self.manifest, self.manifest_at_remove = None, []

    def functions(self):
        return {"read_value": self.read_value, "list_dir": self.list_dir, "stat": self.stat,
                "open_file": self.open_file, "copy": self.copy, "remove": self.remove,
                "disk_usage": self.disk_usage}

    def read_value(self, key_path, name):
        if key_path != CRASH_KEY:
            raise FileNotFoundError(key_path)
        return self.values[name]

    def list_dir(self, path):
        if path != self.minidump_dir:
            raise FileNotFoundError(path)
        return [*self.dump_names, "Example-notes.txt"]

    def stat(self, path):
        if path not in self.dump_paths:
            raise FileNotFoundError(path)
        return SimpleNamespace(st_size=len(DUMP_BYTES), st_mode=stat_module.S_IFREG | 0o644,
                               st_mtime=(NOW - timedelta(days=2)).timestamp())

    def open_file(self, path, mode="rb"):
        if path not in self.dump_paths:
            raise FileNotFoundError(path)
        return io.BytesIO(DUMP_BYTES)

    def copy(self, src, dst):
        self.copies.append((src, dst))
        Path(dst).write_bytes(self.copy_bytes)
        return dst

    def remove(self, path):
        self.removed.append(path)
        if self.manifest is not None:
            exists = Path(self.manifest).exists()
            self.manifest_at_remove.append(read_json(self.manifest) if exists else None)

    def disk_usage(self, path):
        return SimpleNamespace(total=10 ** 9, used=0, free=10 ** 9)


class FakeRun:
    """A fake ``run`` for ``logs.main``. ``state`` and ``read`` are the objects of the
    ``state:<log>`` and ``read:export`` jobs; ``export:<log>`` checks that its command is
    exactly ``wevtutil epl <log> <target>`` with a target that does not exist yet, and creates
    the target file. ``jobs`` records each job and ``commands`` the ``(job, command)`` of
    each call; a ``clear:`` job or any other job fails the test."""

    def __init__(self, test, state, read):
        self.test, self.state, self.read = test, state, read
        self.jobs = []
        self.commands = []

    def __call__(self, job, command, out_path):
        self.jobs.append(job)
        self.commands.append((job, command))
        if job.startswith("state:"):
            Path(out_path).write_text(json.dumps(self.state), encoding="utf-8")
        elif job.startswith("export:"):
            self.test.assertEqual(len(command), 4)
            self.test.assertEqual(command[:3], ["wevtutil", "epl", job.removeprefix("export:")])
            self.test.assertFalse(Path(command[3]).exists())
            Path(command[3]).write_bytes(b"An invented exported log.\n")
        elif job == "read:export":
            Path(out_path).write_text(json.dumps(self.read), encoding="utf-8")
        else:
            self.test.fail(f"run was called with a job the test does not allow: {job}")
        return 0, ""


class FakeIsAdmin:
    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def __call__(self):
        self.calls += 1
        return self.answer


def run_main(module, data_dir, fake, dumps, now=NOW, args=(), trend_file=None):
    """``main()`` with both fakes; returns ``(code, stdout)``."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = module.main(["--data-dir", str(data_dir), *args], run_ps=fake, now=now,
                           trend_file=trend_file, read_dumps=dumps)
    return code, out.getvalue()


def run_summary(test, module, data_dir, fake, now=NOW):
    """A collection run that must succeed; returns its summary as printed."""
    code, printed = run_main(module, data_dir, fake, FakeDumps(), now,
                             args=("--days", str(DAYS)))
    test.assertEqual(code, 0)
    test.assertEqual(fake.outside, [])
    return json.loads(printed)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))
