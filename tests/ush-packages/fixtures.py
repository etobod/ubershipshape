"""Hand-written builders for the ush-packages tests.

``FakePs`` stands in for PowerShell, ``FakeDisk`` for the direct file and registry access of
``packages.DISK``, and ``run_main`` runs ``main()`` with both and an invented environment, so
no test reads this machine. Every name, version and path here is invented.
"""

import contextlib
import io
import json
import ntpath
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 3, 11, 9, 15, 0, tzinfo=timezone.utc)

# The jobs that read an input file written next to their output file.
INPUT_JOBS = ("package_folders", "pipx_homes", "uv_tools", "conda_environments")
# The methods of packages.Disk; run_main makes each real one fail the test.
DISK_METHODS = ("exists", "is_file", "size", "list_dir", "read_text", "read_range",
                "query_catalog", "documents_folder", "ruby_install_locations")

PYTHON_COMPANY = "ExampleCorp"
PYTHON_TAG = "3.99"
PYTHON_INSTALL = r"C:\Example\Python399"
SITE_PACKAGES = PYTHON_INSTALL + r"\Lib\site-packages"
CARGO_ROOT = r"C:\Example\cargo-home"


def failed(code, stderr):
    """The answer of a job that exits with ``code`` and writes ``stderr``."""
    return {"failed": (code, stderr)}


def input_paths(inputs):
    """The raw paths of an input file: ``folders`` (strings or ``{path, layout}``),
    ``homes`` or ``file``."""
    if not isinstance(inputs, dict):
        return []
    paths = []
    for entry in inputs.get("folders") or []:
        paths.append(entry["path"] if isinstance(entry, dict) else entry)
    paths.extend(inputs.get("homes") or [])
    if inputs.get("file") is not None:
        paths.append(inputs["file"])
    return paths


def absent_row(path):
    """The row of an input job for a location that does not exist."""
    return {"path": path, "expanded": None, "status": "absent", "reason": None}


def all_absent(inputs):
    """The answer of an input job when none of its locations exists."""
    return [absent_row(path) for path in input_paths(inputs)]


def read_folders(contents):
    """The answer of ``package_folders``: ``contents`` maps a raw path to its package
    rows; every other path of the input file is absent."""
    folded = {path.casefold(): packages for path, packages in contents.items()}

    def answer(inputs):
        rows = []
        for path in input_paths(inputs):
            if path.casefold() in folded:
                rows.append({"path": path, "expanded": path, "status": "read",
                             "reason": None, "packages": folded[path.casefold()]})
            else:
                rows.append(absent_row(path))
        return rows
    return answer


class FakePs:
    """A fake ``run_ps``. ``jobs`` maps a job name to its rows, to ``failed(...)`` or to a
    function of the parsed input file that returns the rows. By default no Python is
    registered, ``.npmrc`` is absent and every input path is absent."""

    def __init__(self, test, jobs=None):
        self.test = test
        self.jobs = {"python_registrations": [],
                     "npmrc": [{"status": "absent", "lines": None, "reason": None}],
                     **{job: all_absent for job in INPUT_JOBS}}
        self.jobs.update(jobs or {})
        self.calls = []
        self.outside = []

    def __call__(self, job, script, out_path):
        out_path = Path(out_path)
        self.calls.append(job)
        if job not in self.jobs:
            self.outside.append(job)
            self.test.fail(f"run_ps was called with a job outside its map: {job}")
        answer = self.jobs[job]
        if isinstance(answer, dict) and "failed" in answer:
            return answer["failed"]
        if callable(answer):
            input_path = out_path.with_name(out_path.name[:-len(".json")] + ".input.json")
            inputs = (json.loads(input_path.read_text(encoding="utf-8-sig"))
                      if input_path.is_file() else None)
            answer = answer(inputs)
        out_path.write_text(json.dumps(answer), encoding="utf-8")
        return 0, ""


def norm(path):
    return ntpath.normcase(str(path)).rstrip("\\")


class FakeDisk:
    """An object with the methods of ``packages.Disk`` over invented ``files`` (raw path
    -> text), ``binaries`` (raw path -> bytes) and ``folders`` (raw paths); the parents of
    each also exist. ``errors`` maps ``(method, raw path)`` to the exception that method
    raises for that path. The registry reads give no Documents folder and no Ruby
    install. ``calls`` records each method called."""

    def __init__(self, files=None, folders=(), errors=None, binaries=None):
        self.files = {norm(path): text for path, text in (files or {}).items()}
        self.binaries = {norm(path): data for path, data in (binaries or {}).items()}
        self.names = {norm(path): ntpath.basename(path.rstrip("\\"))
                      for path in [*(files or {}), *(binaries or {}), *folders]}
        self.folders = {norm(path) for path in folders}
        self.errors = {(method, norm(path)): exc for (method, path), exc in
                       (errors or {}).items()}
        self.documents = None  # no Documents folder in the user's shell folders
        self.calls = []

    def _call(self, method, path=None):
        self.calls.append(method)
        if path is not None and (method, norm(path)) in self.errors:
            raise self.errors[(method, norm(path))]

    def _exists(self, path):
        key = norm(path)
        return (key in self.files or key in self.binaries or key in self.folders
                or any(other.startswith(key + "\\") for other in self.names))

    def _bytes(self, path):
        """The content of the file ``path`` as bytes, or None when it is no file."""
        key = norm(path)
        if key in self.binaries:
            return self.binaries[key]
        if key in self.files:
            return self.files[key].encode("utf-8")
        return None

    def exists(self, path):
        self._call("exists", path)
        return self._exists(path)

    def is_file(self, path):
        self._call("is_file", path)
        return self._bytes(path) is not None

    def size(self, path):
        self._call("size", path)
        data = self._bytes(path)
        if data is None:
            raise FileNotFoundError(str(path))
        return len(data)

    def list_dir(self, path):
        self._call("list_dir", path)
        key = norm(path)
        if self._bytes(path) is not None:
            raise NotADirectoryError(str(path))
        if not self._exists(path):
            raise FileNotFoundError(str(path))
        children = set()
        for other in self.names:
            if other.startswith(key + "\\"):
                children.add(other[len(key) + 1:].split("\\", 1)[0])
        return sorted(self.names.get(key + "\\" + child, child) for child in children)

    def read_text(self, path, utf16_bom=False):
        self._call("read_text", path)
        if norm(path) not in self.files:
            raise FileNotFoundError(str(path))
        return self.files[norm(path)]

    def read_range(self, path, offset, size):
        self._call("read_range", path)
        data = self._bytes(path)
        if data is None:
            raise FileNotFoundError(str(path))
        return data[offset:offset + size]

    def query_catalog(self, path, sql):
        self._call("query_catalog", path)
        raise AssertionError(f"no catalog is invented for {path}")

    def documents_folder(self):
        self._call("documents_folder")
        return self.documents

    def ruby_install_locations(self):
        self._call("ruby_install_locations")
        return []


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


def run_main(module, data_dir, fake, disk=None, environ=None, now=NOW, args=()):
    """``main()`` with ``fake``, ``disk`` (default: nothing exists), ``environ`` (default:
    empty) and a non-elevated run; every real ``Disk`` method fails the test. Returns
    ``(code, stdout)``."""
    disk = disk if disk is not None else FakeDisk()
    out = io.StringIO()
    with contextlib.ExitStack() as stack:
        for method in DISK_METHODS:
            stack.enter_context(mock.patch.object(module.Disk, method, fail_machine))
        stack.enter_context(mock.patch.object(module, "DISK", disk))
        stack.enter_context(mock.patch.object(module, "ENVIRON", dict(environ or {})))
        stack.enter_context(contextlib.redirect_stdout(out))
        stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
        code = module.main(["--data-dir", str(data_dir), *args], run_ps=fake,
                           is_admin=lambda: False, now=now)
    return code, out.getvalue()


def run_summary(test, module, data_dir, fake, disk=None, environ=None, now=NOW):
    """A collection run that must succeed; returns its summary as printed."""
    code, printed = run_main(module, data_dir, fake, disk, environ, now)
    test.assertEqual(code, 0)
    test.assertEqual(fake.outside, [])
    return json.loads(printed)


def python_row(company=PYTHON_COMPANY, tag=PYTHON_TAG, install_path=PYTHON_INSTALL):
    """One row of the python_registrations job (a PEP 514 registration)."""
    return {"hive": "HKCU", "view": None, "company": company, "tag": tag,
            "install_path": install_path, "sys_version": tag, "sys_architecture": "64bit"}


def package_row(name, version):
    """One package of a python-layout ``package_folders`` row (a dist-info folder)."""
    return {"entry": f"{name}-{version}.dist-info", "name": name, "version": version,
            "status": "read", "reason": None}


def one_python(packages):
    """The jobs of a run with one registered Python whose install folder holds
    ``packages`` (``(name, version)`` pairs)."""
    return {"python_registrations": [python_row()],
            "package_folders": read_folders(
                {SITE_PACKAGES: [package_row(name, version) for name, version in packages]})}


def managers_copy(folder, entries):
    """Write ``entries`` as ``<folder>/managers.json`` and return its path."""
    path = Path(folder) / "managers.json"
    path.write_text(json.dumps(entries, indent=1), encoding="utf-8")
    return path


def crates_toml(crates):
    """The text of a ``.crates.toml`` with ``crates`` (``(name, version)`` pairs)."""
    lines = ["[v1]"]
    for name, version in crates:
        lines.append(f'"{name} {version} (registry+https://example.invalid/index)" '
                     f'= ["{name}.exe"]')
    return "\n".join(lines) + "\n"


# The build information Go's linker embeds (Go's debug/buildinfo): the magic, then the
# pointer size and a flags byte; flag 2 means the two strings follow inline at offset 32.
GO_MAGIC = b"\xff Go buildinf:"
# The 16-byte sentinels around the module information (Go's runtime/debug).
GO_INFO_START = bytes.fromhex("3077af0c9274080241e1c107e6d618e6")
GO_INFO_END = bytes.fromhex("f932433186182072008242104116d8f2")


def uvarint(number):
    """``number`` as an unsigned varint (7 bits per byte, low bits first)."""
    out = bytearray()
    while True:
        low, number = number & 0x7F, number >> 7
        out.append(low | 0x80 if number else low)
        if not number:
            return bytes(out)


def pe_file(sections):
    """The bytes of a minimal 64-bit PE file with ``sections`` (``(name, characteristics,
    content)``), each padded to 512 bytes and placed one after another."""
    count, optional = len(sections), 0xF0
    header = bytearray(0x200)
    header[0:2] = b"MZ"
    header[0x3C:0x40] = (0x40).to_bytes(4, "little")
    header[0x40:0x44] = b"PE\0\0"
    coff = (b"\x64\x86" + count.to_bytes(2, "little") + bytes(12)
            + optional.to_bytes(2, "little") + b"\x22\x00")
    header[0x44:0x58] = coff
    header[0x58:0x5A] = (0x20B).to_bytes(2, "little")
    table, body, pointer = 0x58 + optional, bytearray(), 0x200
    for number, (name, characteristics, content) in enumerate(sections):
        raw = content + bytes(-len(content) % 0x200)
        entry = (name.ljust(8, b"\0") + len(content).to_bytes(4, "little")
                 + ((number + 1) * 0x1000).to_bytes(4, "little")
                 + len(raw).to_bytes(4, "little") + pointer.to_bytes(4, "little")
                 + bytes(12) + characteristics.to_bytes(4, "little"))
        header[table + 40 * number:table + 40 * (number + 1)] = entry
        body += raw
        pointer += len(raw)
    return bytes(header) + bytes(body)


def go_binary(path, module, version, go_version, inline=True):
    """The bytes of a minimal invented Windows program built by Go: a code section, a
    read-only data section and a writable data section (alignment bits set) holding the
    build information 32 bytes in. ``path`` is the main package path, ``module`` and
    ``version`` the main module, ``go_version`` the Go release. ``inline=False`` writes
    the pointer-based header of Go before 1.18 (flags 0, no strings)."""
    if inline:
        info = (f"path\t{path}\nmod\t{module}\t{version}\th1:ZXhhbXBsZQ==\n"
                f"dep\texample.invalid/dependency\tv0.1.0\th1:ZXhhbXBsZQ==\n"
                f"build\t-compiler=gc\n").encode()
        framed = GO_INFO_START + info + GO_INFO_END
        build = (GO_MAGIC + b"\x08\x02" + bytes(16)
                 + uvarint(len(go_version)) + go_version.encode("utf-8")
                 + uvarint(len(framed)) + framed)
    else:
        build = GO_MAGIC + b"\x08\x00" + bytes(16)
    return pe_file([(b".text", 0x60000020, b"\xc3" * 64),
                    (b".rdata", 0x40000040, b"example read-only data"),
                    (b".data", 0xC0500040, bytes(32) + build)])


def not_go_binary():
    """The bytes of a minimal invented Windows program with no Go build information."""
    return pe_file([(b".text", 0x60000020, b"\xc3" * 64),
                    (b".data", 0xC0000040, b"example data")])
