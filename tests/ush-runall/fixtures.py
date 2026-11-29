"""Hand-written builders for the ush-runall tests.

``FakeRunChild`` stands in for ``default_run_child``: it answers each child from a map of
skill to a result dict (or to an exception to raise) and records each argv; no process is
ever started. The writers put invented child detail files into the test's data folder and
return the result of a child whose summary names that file in ``detail_file``. Every
program path, port, provider, class and key here is invented.
"""

import contextlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from tests.loader import ROOT

NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
RUNALL_DATA = ROOT / "skills" / "ush-runall" / "data"
CHILDREN_FILE = RUNALL_DATA / "children.json"
ALIASES_FILE = RUNALL_DATA / "driver-link-aliases.json"
PROFILE_FILE = RUNALL_DATA / "report-profile.json"
KINDS_FILE = ROOT / "skills" / "ush-common" / "data" / "accepted-kinds.json"
PROGRAM = r"C:\Example Works\Server\example-server.exe"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def children():
    """The entries of the real ``children.json``, in order."""
    return read_json(CHILDREN_FILE)


def skill_of(argv):
    """The skill of a child's argv: the folder two levels above its script path."""
    return Path(argv[2]).parents[1].name


def printed(summary):
    """The result of a child that exits 0 and prints ``summary``."""
    return {"returncode": 0, "stdout": json.dumps(summary), "stderr_tail": "",
            "duration_s": 1.0}


def exited(code, stderr):
    """The result of a child that exits with ``code`` and writes ``stderr``."""
    return {"returncode": code, "stdout": "", "stderr_tail": stderr, "duration_s": 1.0}


class FakeRunChild:
    """A fake ``run_child(argv, timeout_s)``. ``answers`` maps a skill to a result dict or
    to an exception to raise; by default a child prints ``{"skill": "<its skill>"}``."""

    def __init__(self, answers=None):
        self.answers = dict(answers or {})
        self.calls = []

    def __call__(self, argv, timeout_s):
        self.calls.append(list(argv))
        skill = skill_of(argv)
        answer = self.answers.get(skill, printed({"skill": skill}))
        if isinstance(answer, BaseException):
            raise answer
        return dict(answer)


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


def run_main(module, data_dir, fake, args=(), now=NOW):
    """``main()`` with ``fake``, ``--data-dir`` and a fixed ``now``; the functions that
    start or stop a process fail the test. Returns ``(code, stdout)``."""
    out = io.StringIO()
    with mock.patch.object(module, "default_run_child", fail_machine), \
            mock.patch.object(module, "kill_tree", fail_machine), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = module.main(["--data-dir", str(data_dir), *args], run_child=fake, now=now)
    return code, out.getvalue()


# --- child detail files -----------------------------------------------------------------
def source(name, status="read"):
    return {"name": name, "status": status, "reason": None}


def child_with_detail(data_dir, skill, detail):
    """Write ``detail`` as the child's detail file; the result of a child whose summary
    names it."""
    path = write_json(Path(data_dir) / "children" / f"{skill}.detail.json", detail)
    return printed({"skill": skill, "detail_file": str(path)})


def inventory_detail(additions=(), driver_packages=(), programs=None,
                     sources=("firewall_rules", "driver_packages", "devices")):
    """An ush-inventory detail file; ``programs`` adds that list."""
    detail = {"sources": [source(name) for name in sources], "additions": list(additions),
              "driver_packages": list(driver_packages), "devices": []}
    if programs is not None:
        detail["programs"] = list(programs)
    return detail


def processes_detail(local_ports=(8080,), path=PROGRAM):
    """An ush-processes detail file: one process group of ``path`` listening on TCP
    ``local_ports`` (ids ``t1``...)."""
    return {"sources": [source("tcp_listeners")],
            "groups": [{"id": "g1", "path": path, "path_kind": "file"}],
            "ports": [{"id": f"t{n}", "group": "g1", "local_address": "0.0.0.0",
                       "local_port": port, "scope": "any"}
                      for n, port in enumerate(local_ports, 1)]}


def health_detail(pending_updates=()):
    """An ush-health detail file with its pending updates."""
    return {"sources": [source("pending_updates")], "pending_updates": list(pending_updates)}


def firewall_rule(number, lport, app=PROGRAM):
    """An inventory addition: an active inbound Allow TCP rule ``x<number>``."""
    return {"kind": "firewall_rule", "id": f"x{number}",
            "key": f"firewall:example-rule-{number}", "name": f"Example Server {number}",
            "dir": "In", "action": "Allow", "active": "TRUE", "protocol": 6, "app": app,
            "svc": None, "lport": lport, "profile": "Private"}


def pending_update(number, provider, driver_class):
    """An ush-health pending update ``u<number>`` of type driver."""
    return {"id": f"u{number}", "type": "driver", "title": f"Example driver update {number}",
            "driver_provider": provider, "driver_class": driver_class}


def driver_package(number, provider, driver_class, device_state="non_present"):
    """An ush-inventory driver package ``k<number>``."""
    return {"id": f"k{number}", "provider": provider, "class": driver_class,
            "device_state": device_state, "original_name": f"exampledrv{number}.inf",
            "group": None, "no_device_by_nature": False}


def program(key, name="Example Tool", publisher="Example Works"):
    """An ush-inventory programs item of source win32_programs."""
    return {"id": "p1", "key": key, "name": name, "publisher": publisher,
            "source": "win32_programs"}


# --- the user's files -------------------------------------------------------------------
def write_decisions(data_dir, decisions):
    return write_json(Path(data_dir) / "decisions.json",
                      {"schema_version": 1, "decisions": list(decisions)})


def vendor_decision(decision_id, name):
    """A valid decision with one vendor_absent publisher check."""
    return {"id": decision_id, "made": "2026-03-01", "text": "Example decision (invented)",
            "source": "invented for a test",
            "checks": [{"kind": "vendor_absent", "match": "publisher", "name": name}]}



def accepted_entry(kind, key, item):
    """An entry of ``state/accepted.json`` with the kind's facts copied from ``item``."""
    facts = read_json(KINDS_FILE)["kinds"][kind]["facts"]
    return {"kind": kind, "key": key, "accepted_on": "2026-03-01",
            "facts": {field: item.get(field) for field in facts}}


def write_accepted(data_dir, entries):
    return write_json(Path(data_dir) / "state" / "accepted.json",
                      {"schema_version": 1, "entries": list(entries)})
