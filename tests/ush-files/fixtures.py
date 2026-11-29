"""Hand-written builders for the ush-files tests.

``FakeMachine`` stands in for the five machine functions of ``files.main()`` (the
``is_admin`` answer comes from ``run_main``): one fixed drive ``C``, a ``scan_dir`` over a
map from path (compared case-folded) to entries, ``[]`` for any other path, invented disk
sizes and no Downloads shell folder value. Every path, name, size and time here is
invented.
"""

import contextlib
import io
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 3, 11, 9, 15, 0, tzinfo=timezone.utc)
OLD = (NOW - timedelta(days=400)).timestamp()  # an invented time long before NOW
DRIVE_FIXED = 3  # GetDriveTypeW of a fixed drive (the module docstring)
USAGE = (500 * 1024 ** 3, 200 * 1024 ** 3, 300 * 1024 ** 3)  # total, used, free
ROOT = "C:\\"
ENV_NAME = re.compile(r"%([^%]+)%")


def under(*names):
    """The invented path ``C:\\<name>\\<name>...``."""
    return ROOT + "\\".join(names)


def folder(name, mtime=OLD):
    """A directory entry of ``scan_dir``."""
    return {"name": name, "is_dir": True, "size": 0, "attributes": 0x10,
            "reparse_tag": 0, "mtime": mtime, "ctime": mtime}


def file(name, size, mtime=OLD, ctime=None):
    """A file entry of ``scan_dir``; ``ctime`` None is the same time as ``mtime``."""
    return {"name": name, "is_dir": False, "size": size, "attributes": 0x20,
            "reparse_tag": 0, "mtime": mtime, "ctime": mtime if ctime is None else ctime}


def raise_or(value):
    if isinstance(value, BaseException):
        raise value
    return value


class FakeMachine:
    """The machine functions of ``files.main()``. ``tree`` maps a path to its entries or
    to an ``OSError`` to raise; ``drives`` and ``usage`` may be an ``OSError`` too."""

    def __init__(self, tree=None, drives=(("C", DRIVE_FIXED),), usage=USAGE):
        self.tree = {path.casefold(): value for path, value in (tree or {}).items()}
        self.drives = drives
        self.usage = usage
        self.shell = None  # the Downloads shell folder value: not set
        self.calls = []

    def list_drives(self):
        self.calls.append(("list_drives",))
        return list(raise_or(self.drives))

    def scan_dir(self, path):
        self.calls.append(("scan_dir", path))
        return list(raise_or(self.tree.get(path.casefold(), [])))

    def disk_usage(self, path):
        self.calls.append(("disk_usage", path))
        return raise_or(self.usage)

    def shell_folder(self, name):
        self.calls.append(("shell_folder", name))
        return self.shell


def environ(cleanup_file, without=()):
    """``USERPROFILE`` and every ``%NAME%`` of the catalogue at ``cleanup_file``, each an
    invented folder ``C:\\Invented\\<NAME>``; nothing from ``os.environ``. The names in
    ``without`` are left out."""
    catalogue = json.loads(Path(cleanup_file).read_text(encoding="utf-8"))
    names = {"USERPROFILE"}
    for entry in catalogue["entries"]:
        for path in entry["paths"]:
            names.update(ENV_NAME.findall(path))
    return {name: under("Invented", name) for name in sorted(names) if name not in without}


def run_main(module, data_dir, machine, admin=False, now=NOW, env=None, args=(),
             is_admin=None):
    """``main()`` with the fakes of ``machine``; returns ``(code, stdout, stderr)``.
    ``env`` None is ``environ`` of the module's ``CLEANUP_FILE``; ``is_admin`` None
    answers ``admin``."""
    env = environ(module.CLEANUP_FILE) if env is None else env
    is_admin = (lambda: admin) if is_admin is None else is_admin
    out, err = io.StringIO(), io.StringIO()
    argv = ["--data-dir", str(data_dir)] + list(args)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = module.main(argv, list_drives=machine.list_drives,
                           scan_dir=machine.scan_dir, disk_usage=machine.disk_usage,
                           is_admin=is_admin, now=now, environ=env,
                           shell_folder=machine.shell_folder)
    return code, out.getvalue(), err.getvalue()


def run_summary(test, module, data_dir, machine, admin=False, now=NOW, env=None):
    """A collection run that must succeed; returns its summary as printed."""
    code, printed, err = run_main(module, data_dir, machine, admin, now, env)
    test.assertEqual(code, 0, err)
    return json.loads(printed)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def files_in(folder):
    """Every file under ``folder``, as paths relative to it."""
    return sorted(str(path.relative_to(folder)) for path in Path(folder).rglob("*")
                  if path.is_file())


def keys_at_any_depth(value):
    """Every dictionary key in ``value``, at any depth."""
    if isinstance(value, dict):
        return set(value).union(*(keys_at_any_depth(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(keys_at_any_depth(v) for v in value))
    return set()


def broken_catalogue(source, folder):
    """A copy of the catalogue ``source`` in ``folder`` whose first entry has no
    ``paths``; returns its path."""
    data = json.loads(Path(source).read_text(encoding="utf-8"))
    del data["entries"][0]["paths"]
    path = Path(folder) / Path(source).name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path
