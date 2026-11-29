"""Hand-written builders for the ush-advice tests.

``FakeRunPs`` stands in for ``run_ps``, the only machine input of ``advice.main()``: a
map from job name to rows (written as JSON to ``out_path``) or to ``(code, stderr)``;
``[]`` to every job by default. ``run_main`` patches ``ENVIRON`` to an empty dict and
``default_run_ps`` to fail the test. Every version, build, id, name, url and title here
is invented.
"""

import contextlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

NOW = datetime(2026, 3, 10, 9, 15, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 3, 11, 9, 15, 0, tzinfo=timezone.utc)
JOB_NAMES = ("os_version", "hotfixes", "firmware")  # the jobs of the contract's Sources
HOST = "invented.example"


class FakeRunPs:
    """``run_ps(job, script, out_path)``: rows or ``(code, stderr)`` per job in
    ``answers``; a job outside the map fails the test. ``calls`` lists the jobs run."""

    def __init__(self, answers=None, only=None):
        self.answers = {job: [] for job in JOB_NAMES} if only is None else dict(only)
        self.answers.update(answers or {})
        self.calls = []

    def __call__(self, job, script, out_path):
        self.calls.append(job)
        if job not in self.answers:
            raise AssertionError(f"the fake run_ps has no answer for the job {job!r}")
        answer = self.answers[job]
        if isinstance(answer, tuple):
            return answer
        Path(out_path).write_text(json.dumps(answer), encoding="utf-8")
        return 0, ""


def no_jobs():
    """A ``FakeRunPs`` that fails the test on any job."""
    return FakeRunPs(only={})


def os_row(display_version="29H9", build="29999", ubr=1111, edition="InventedEdition",
           architecture="AMD64"):
    return {"DisplayVersion": display_version, "CurrentBuild": build, "UBR": ubr,
            "EditionID": edition, "Architecture": architecture}


def hotfix_row(hotfix_id="KB9900001"):
    return {"HotFixID": hotfix_id}


def firmware_row(manufacturer="Invented Maker", model="Invented Model 1",
                 version="INV1.23", release_date="2025-01-15"):
    return {"Manufacturer": manufacturer, "Model": model, "SMBIOSBIOSVersion": version,
            "ReleaseDate": release_date}


def common(kind, number, host=HOST, query=None, title=None):
    return {"kind": kind, "url": f"https://{host}/{kind}/{number}",
            "title": title or f"Invented {kind} {number}", "query": query,
            "published": None}


def issue(number, host=HOST, query=None):
    return common("issue", number, host, query)


def exploited(cve="CVE-2026-90001", number=1):
    return {**common("exploited", number), "cve": cve, "vendor": "Invented Vendor",
            "product": "Invented Product", "date_added": "2026-02-01", "due_date": None,
            "ransomware": None}


def update(cves=("CVE-2026-90001",), month="2026-02", number=1):
    return {**common("update", number), "month": month, "kb": "KB9900001",
            "fixed_build": "29999.1111", "release_type": "security",
            "cves": [{"cve": cve, "severity": "Important"} for cve in cves]}


def firmware(number=1):
    return {**common("firmware", number), "manufacturer": "Invented Maker",
            "model": "Invented Model 1", "version": "INV9.99", "release_date": None}


def write_findings(module, folder, findings=(), left_out=(), statuses=None):
    """A findings file in ``folder``: a ``searches`` entry per id of
    ``module.SEARCH_IDS`` (``read`` unless ``statuses`` says otherwise; the ids in
    ``left_out`` are left out) and ``findings``; returns its path."""
    statuses = statuses or {}
    searches = []
    for search_id in module.SEARCH_IDS:
        if search_id in left_out:
            continue
        status = statuses.get(search_id, "read")
        searches.append({"id": search_id, "status": status,
                         "reason": None if status == "read" else "Invented reason"})
    path = Path(folder) / "findings.json"
    path.write_text(json.dumps({"searches": searches, "findings": list(findings)}),
                    encoding="utf-8")
    return path


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


def run_main(module, data_dir, run_ps, args=(), now=NOW):
    """``main()`` with ``run_ps``, a fixed ``now``, ``ENVIRON`` empty and the default
    ``run_ps`` failing the test; returns ``(code, stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    argv = ["--data-dir", str(data_dir)] + [str(arg) for arg in args]
    with mock.patch.object(module, "ENVIRON", {}), \
            mock.patch.object(module, "default_run_ps", fail_machine), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = module.main(argv, run_ps=run_ps, now=now)
    return code, out.getvalue(), err.getvalue()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def keys_at_any_depth(value):
    """Every dictionary key in ``value``, at any depth."""
    if isinstance(value, dict):
        return set(value).union(*(keys_at_any_depth(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(keys_at_any_depth(v) for v in value))
    return set()
