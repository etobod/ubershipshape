"""Hand-written builders for the ush-processes tests.

``FakePs`` stands in for PowerShell: it answers each job of a run from a map of job name to
rows (or to a failure), writes the rows to the job's output file as PowerShell would, and
records the job names it is called with. Every pid, process name, path, port and baseline
item here is invented.
"""

import contextlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

# The jobs main() runs when no process lacks a path: the six first jobs, file_facts and
# the two port jobs. image_paths is left out on purpose: a run whose processes all have a
# path (or none by nature, or no start time) must not start it.
RUN_JOBS = (
    "processes", "perf", "owners", "memory", "services", "network_profiles",
    "file_facts", "tcp_listeners", "udp_endpoints",
)

NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 3, 11, 9, 15, 0, tzinfo=timezone.utc)
LATEST = datetime(2026, 3, 12, 9, 15, 0, tzinfo=timezone.utc)
STARTED = "2026-03-10T08:00:00+00:00"


def failed(code, stderr):
    """The answer of a job that exits with ``code`` and writes ``stderr``."""
    return {"failed": (code, stderr)}


class FakePs:
    """A fake ``run_ps``. ``jobs`` maps a job name to its rows or to ``failed(...)``. By
    default every job of ``RUN_JOBS`` gives no rows; a job outside the map fails the
    test."""

    def __init__(self, test, jobs=None):
        self.test = test
        self.jobs = {job: [] for job in RUN_JOBS}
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


def program_path(name):
    """An invented executable path ``C:\\Invented\\<name>\\<name>.exe``."""
    return "C:\\Invented\\" + name + "\\" + name + ".exe"


def process(pid, name, path, parent=1000, started=STARTED, working_set=None):
    """One row of the processes job. ``path`` None is an empty ``ExecutablePath``;
    ``started`` None an empty ``CreationDate`` (so image_paths is not asked for it)."""
    return {"ProcessId": pid, "ParentProcessId": parent, "Name": name,
            "ExecutablePath": path,
            "CommandLine": None if path is None else f'"{path}"',
            "SessionId": 1,
            "WorkingSetSize": working_set if working_set is not None else 4096 * pid,
            "PrivatePageCount": 2048 * pid, "CreationDate": started}


def tcp_listener(pid, port, address="127.0.0.1"):
    """One row of the tcp_listeners job."""
    return {"LocalAddress": address, "LocalPort": port, "OwningProcess": pid}


def write_inventory(data_dir, elevated=False, sources=None, created_at=None):
    """A minimal valid ush-inventory baseline in ``<data_dir>/state/``; returns its path.
    By default every source processes.py reads is there, with no items."""
    state = Path(data_dir) / "state"
    state.mkdir(parents=True, exist_ok=True)
    all_sources = {name: {} for name in (
        "run_keys", "startup_folders", "scheduled_tasks", "services", "win32_programs",
        "msix_programs")}
    all_sources.update(sources or {})
    data = {"schema_version": 1, "skill": "ush-inventory", "elevated": elevated,
            "created_at": (created_at or NOW - timedelta(days=2)).isoformat(),
            "sources": all_sources}
    path = state / ("ush-inventory.elevated.json" if elevated else "ush-inventory.json")
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def run_key_item(target, enabled=True):
    """A ``run_keys`` item of an ush-inventory baseline whose one fact starts
    ``target``."""
    return {"kind": "run_key", "enabled": enabled,
            "facts": [{"path": target, "expanded_path": target, "program": None}]}


def broken_copy(source, folder):
    """A copy of the data file ``source`` in ``folder``, with the same name, that is
    not valid JSON; returns its path."""
    path = Path(folder) / Path(source).name
    path.write_text(Path(source).read_text(encoding="utf-8")[:-2], encoding="utf-8")
    return path


def keys_at_any_depth(value):
    """Every dictionary key in ``value``, at any depth."""
    if isinstance(value, dict):
        return set(value).union(*(keys_at_any_depth(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(keys_at_any_depth(v) for v in value))
    return set()


def values_of(value, key):
    """Every value of ``key`` in ``value``, at any depth."""
    if isinstance(value, dict):
        found = [value[key]] if key in value else []
        return found + [v for item in value.values() for v in values_of(item, key)]
    if isinstance(value, list):
        return [v for item in value for v in values_of(item, key)]
    return []


def run_main(module, data_dir, fake, admin=False, now=NOW, args=()):
    """``main()`` with ``fake``; returns ``(code, stdout, stderr)``. ``data_dir`` None
    passes no ``--data-dir``."""
    out, err = io.StringIO(), io.StringIO()
    argv = (["--data-dir", str(data_dir)] if data_dir is not None else []) + list(args)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = module.main(argv, run_ps=fake, is_admin=lambda: admin, now=now)
    return code, out.getvalue(), err.getvalue()


def run_summary(test, module, data_dir, fake, admin=False, now=NOW):
    """A collection run that must succeed; returns its summary as printed."""
    code, printed, _ = run_main(module, data_dir, fake, admin, now)
    test.assertEqual(code, 0)
    test.assertEqual(fake.outside, [])
    return json.loads(printed)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def group_with_path(groups, path):
    """The one group of ``groups`` whose ``path`` is ``path``."""
    [group] = [group for group in groups if group["path"] == path]
    return group
