"""Hand-written builders for the ush-inventory tests.

``FakePs`` stands in for PowerShell: it answers each job of a run from a map of job name to
rows (or to a failure), writes the rows to the job's output file as PowerShell would, and
records the job names it is called with. Every name, path and publisher here is invented.
"""

import contextlib
import io
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

# The jobs collect() and main() may run in a non-elevated run. The admin-only jobs
# (capabilities, defender_exclusions) are left out on purpose: a non-elevated run must not
# start them, so a call to one fails the test.
RUN_JOBS = (
    "win32_programs", "msix_programs", "run_keys", "startup_folders", "startup_approved",
    "scheduled_tasks", "services", "shortcuts", "process_paths", "file_facts",
    "portable_exists", "optional_features", "drivers", "driver_packages", "devices",
    "firewall_rules", "firewall_apps", "root_certificates", "hosts", "administrators",
    "vendor_folders", "install_folders", "leftover_keys",
)

NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 3, 11, 9, 15, 0, tzinfo=timezone.utc)


def failed(code, stderr):
    """The answer of a job that exits with ``code`` and writes ``stderr``."""
    return {"failed": (code, stderr)}


class FakePs:
    """A fake ``run_ps``. ``jobs`` maps a job name to its rows, to ``failed(...)`` or to a
    function of the output path that returns the rows (for a job that reads its input
    file). By default every job of ``RUN_JOBS`` gives no rows."""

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
        rows = answer(Path(out_path)) if callable(answer) else answer
        Path(out_path).write_text(json.dumps(rows), encoding="utf-8")
        return 0, ""


def input_rows(out_path):
    """The rows of the input file an input job writes next to its output file
    (``<stamp>.<job>.json`` -> ``<stamp>.<job>.input.json``)."""
    path = out_path.with_name(out_path.name[:-len(".json")] + ".input.json")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def run_main(module, data_dir, fake, now=NOW, args=()):
    """``main()`` with ``fake`` and a non-elevated run; returns ``(code, stdout)``."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = module.main(["--data-dir", str(data_dir), *args], run_ps=fake,
                           is_admin=lambda: False, now=now)
    return code, out.getvalue()


def run_summary(test, module, data_dir, fake, now=NOW):
    """A collection run that must succeed; returns its summary as printed."""
    code, printed = run_main(module, data_dir, fake, now)
    test.assertEqual(code, 0)
    test.assertEqual(fake.outside, [])
    return json.loads(printed)


def win32_row(name, key_name, publisher="Example Works", version="1.0",
              install_location=None, hive="hklm64"):
    """One row of the win32_programs job (an Uninstall subkey)."""
    return {"Hive": hive, "KeyName": key_name, "DisplayName": name,
            "DisplayVersion": version, "Publisher": publisher, "InstallDate": "20260301",
            "SystemComponent": None, "InstallLocation": install_location,
            "DisplayIcon": None, "UninstallString": None}


def msix_row(name, family, signature_kind, publisher="CN=Example Works"):
    """One row of the msix_programs job (an Appx package)."""
    return {"PackageFamilyName": family, "Name": name, "Version": "1.0.0.0",
            "Publisher": publisher, "SignatureKind": signature_kind,
            "InstallLocation": None, "FolderCreated": None}


def driver_row(device_id, inf_name, device_name="Example Sensor"):
    """One row of the drivers job (a signed PnP driver)."""
    return {"InfName": inf_name, "DeviceID": device_id, "DeviceName": device_name,
            "DeviceClass": "Sensor", "DriverProviderName": "Example Works",
            "DriverVersion": "1.0.0.0", "DriverDate": "20260101000000.******+000",
            "Signer": "Example Signer"}


def firewall_rule(value_name, rule_name, fields=()):
    """One value of a firewall rule store: ``v2.33|Key=Value|...|`` with ``Name`` and the
    extra ``fields`` (each written as ``<field>=Example``)."""
    extra = "".join(f"{field}=Example|" for field in fields)
    return {"name": value_name,
            "data": f"v2.33|Action=Allow|Active=TRUE|Dir=In|Name={rule_name}|{extra}"}


def firewall_app_rule(value_name, rule_name, app):
    """One value of a firewall rule store with the program field ``App=<app>``
    (``app`` an invented path such as ``r"C:\\Invented\\Tool\\t.exe"``)."""
    return {"name": value_name,
            "data": f"v2.33|Action=Allow|Active=TRUE|Dir=In|App={app}|Name={rule_name}|"}


def firewall_apps(expanded=None):
    """The answer of the firewall_apps job: every app of its input file answered with
    ``{app, exists: true, expanded}``, ``expanded`` taken from the map ``expanded``
    (keyed by the app as written) or, when absent, the app itself."""
    expanded = expanded or {}

    def answer(out_path):
        return [{"app": app, "exists": True, "expanded": expanded.get(app, app)}
                for app in input_rows(out_path)["apps"]]
    return answer


def firewall_row(rules, store="local"):
    """One row of the firewall_rules job: a store and its rule values."""
    return {"store": store, "values": list(rules)}


def write_footprints(data_dir, text):
    """Write ``text`` as it is to ``<data_dir>/state/footprints.json``; returns the path."""
    path = Path(data_dir) / "state" / "footprints.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def footprints_time_in_shared():
    """A footprints content with one entry and a ``time`` trace in ``shared``: every field
    is well formed, but a time link is never shared, so ``footprints.check`` rejects it."""
    trace = {"kind": "vendor_folders", "key": r"vendor_folder:c:\invented\vendor",
             "first_seen": "2026-03-01", "present": True, "gone_since": None,
             "seen_elevated": False}
    return {"schema_version": 2,
            "entries": [{"key": "win32:hklm64:InventedTool", "name": "Invented Tool",
                         "first_seen": "2026-03-01", "gone_since": None, "traces": []}],
            "shared": [dict(trace, linked_by="time",
                            programs=["win32:hklm64:InventedTool"])],
            "last_run": {}}


def pnputil_row(root):
    """The one row of a pnputil job (devices, driver_packages): exit code 0 and the XML
    text of ``root``."""
    return {"exit_code": 0, "text": ET.tostring(root, encoding="unicode")}


def driver_store(packages):
    """A driver store listing (``pnputil /enum-drivers /format xml``): one ``Driver`` per
    ``(published name, provider, class)``."""
    root = ET.Element("PnpUtil")
    for published, provider, driver_class in packages:
        driver = ET.SubElement(root, "Driver", DriverName=published)
        for tag, value in (("OriginalName", "exampledrv.inf"), ("ProviderName", provider),
                           ("ClassName", driver_class),
                           ("DriverVersion", "03/01/2026 1.0.0.0"),
                           ("SignerName", "Example Signer")):
            ET.SubElement(driver, tag).text = value
    return pnputil_row(root)


def device_listing(devices):
    """A device listing (``pnputil /enum-devices /format xml``): one ``Device`` per
    ``(instance id, class, status, driver name)``."""
    root = ET.Element("PnpUtil")
    for instance, device_class, status, driver_name in devices:
        device = ET.SubElement(root, "Device", InstanceId=instance)
        for tag, value in (("DeviceDescription", "Example Device"),
                           ("ClassName", device_class), ("Status", status),
                           ("DriverName", driver_name)):
            ET.SubElement(device, tag).text = value
    return pnputil_row(root)


def dir_row(name, path):
    """A directory row of the file_facts job (a known folder such as ProgramFiles)."""
    return {"Kind": "dir", "Name": name, "Path": str(path)}


def vendor_roots(children):
    """The answer of the vendor_folders job: every root of its input file read, expanded to
    ``children[n][0]`` for the n-th root, with the child folders named in ``children[n][1]``
    (a root past the list is read with no child)."""
    def answer(out_path):
        rows = []
        for n, root in enumerate(input_rows(out_path)["roots"]):
            expanded, names = children[n] if n < len(children) else (
                out_path.parent / f"root{n}", ())
            rows.append({"root": root, "expanded": str(expanded), "status": "read",
                         "folders": [{"name": name, "path": str(Path(expanded) / name),
                                      "reparse_point": False, "has_entries": True,
                                      "last_write": "2026-03-01T08:00:00Z"}
                                     for name in names]})
        return rows
    return answer
