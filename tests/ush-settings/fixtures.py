"""Hand-written builders for the ush-settings tests.

``FakePs`` stands in for PowerShell: it answers each job of a run from a map of job name to
rows (or to a failure), writes the rows to the job's output file as PowerShell would, and
records the job names it is called with. ``registry_answer`` builds the ``registry_values``
rows from the job's input file. Every value, app and adapter name here is invented.
"""

import contextlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

# The jobs main() runs in a non-elevated run. The admin-only job (shadow_storage) is left
# out on purpose: a non-elevated run must not start it, so a call to it fails the test.
RUN_JOBS = (
    "registry_values", "wifi_adapter", "services", "firewall", "security_center",
    "defender", "device_guard", "powercfg", "dns", "appx", "delivery_optimization",
    "optional_features", "capability_usage",
)
ADMIN_JOBS = ("shadow_storage",)

NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 3, 11, 9, 15, 0, tzinfo=timezone.utc)
LATEST = datetime(2026, 3, 12, 9, 15, 0, tzinfo=timezone.utc)


def failed(code, stderr):
    """The answer of a job that exits with ``code`` and writes ``stderr``."""
    return {"failed": (code, stderr)}


class FakePs:
    """A fake ``run_ps``. ``jobs`` maps a job name to its rows, to ``failed(...)`` or to a
    function of the output path that returns the rows (for a job that reads its input
    file). By default every job of ``RUN_JOBS`` (and, with ``admin``, of ``ADMIN_JOBS``)
    gives no rows."""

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
        rows = answer(Path(out_path)) if callable(answer) else answer
        Path(out_path).write_text(json.dumps(rows), encoding="utf-8")
        return 0, ""


def input_rows(out_path):
    """The content of the input file an input job writes next to its output file
    (``<stamp>.<job>.json`` -> ``<stamp>.<job>.input.json``)."""
    path = out_path.with_name(out_path.name[:-len(".json")] + ".input.json")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def location_key(location):
    """``(hive, path, name)`` of a catalogue location, the key of ``registry_answer``."""
    return (location["hive"], location["path"], location["name"])


def registry_answer(values=None, kinds=None, omit=()):
    """The answer of the registry_values job: a row for every location of its input file,
    ``absent`` unless ``values`` gives it a value for its ``(hive, path, name)``; a
    ``present`` row has the kind from ``kinds`` (default ``DWord``). A location in
    ``omit`` gets no row at all."""
    values = values or {}
    kinds = kinds or {}

    def answer(out_path):
        rows = []
        for location in input_rows(out_path)["locations"]:
            key = location_key(location)
            if key in omit:
                continue
            row = {"hive": key[0], "path": key[1], "name": key[2], "status": "absent",
                   "value": None, "kind": None, "error": None}
            if key in values:
                row |= {"status": "present", "value": values[key],
                        "kind": kinds.get(key, "DWord")}
            rows.append(row)
        return rows
    return answer


def usage_row(n, capability="webcam", value="Allow"):
    """One row of the capability_usage job: a packaged app ``Example.App<n>`` that last
    used ``capability`` at an invented time."""
    start = 133500000000000000 + n * 10_000_000
    return {"capability": capability, "packaged": True,
            "subkey": f"Example.App{n:04d}_invented0000", "value": value,
            "last_used_start": start, "last_used_stop": start + 600_000_000,
            "error": None}


def numeric_registry_entry(entries, default_outside=False):
    """The first ``registry`` entry whose ``expected`` is a list of numbers (and, with
    ``default_outside``, whose ``default`` is not in it)."""
    for entry in entries:
        expected = entry["expected"]
        if entry["read"]["type"] != "registry" or not isinstance(expected, list) \
                or not expected:
            continue
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in expected):
            continue
        if default_outside and entry.get("default") in expected:
            continue
        return entry
    raise AssertionError("the catalogue has no such registry entry")


def role_location(entry, role):
    """The ``registry_answer`` key of the location of ``entry`` with ``role``."""
    [location] = [location for location in entry["read"]["locations"]
                  if location["role"] == role]
    return location_key(location)


def broken_catalogue(source, folder):
    """A copy of the catalogue at ``source`` in ``folder`` whose first entry lacks
    ``expected``; returns its path."""
    data = json.loads(Path(source).read_text(encoding="utf-8"))
    del data["entries"][0]["expected"]
    path = Path(folder) / "settings-catalogue.json"
    path.write_text(json.dumps(data), encoding="utf-8")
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
