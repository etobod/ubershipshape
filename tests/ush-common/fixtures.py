"""Hand-written builders for the ush-common tests.

The report checker reads the profile of the summary's ``skill``; these builders use
``ush-processes``, whose profile requires every id of the ``groups`` and ``ports`` lists to
be named and opens the report with the summary section.

The state-file builders write ``<data dir>/state/accepted.json`` and
``<data dir>/state/review-dates.json`` in the shapes ``accepted._check`` and
``review_dates._check`` accept, and the runall detail files ``accepted.py --remove`` and
``review_dates.py --set`` read. Every key, name and date is invented.
"""

import json
from pathlib import Path


def summary(folder, groups=None):
    """An invented ush-processes summary in ``folder``, with its detail file; returns the
    summary path. Each group is ``(id, name, [(pid, memory_private_mb), ...])``. As in
    processes.py, a detail group holds its process items and the summary group is the
    same group without them, so a process's own memory is found only in the detail file
    (by default 300 and 212 in g1, which add up to its 512)."""
    folder = Path(folder)
    groups = groups if groups is not None else [
        ("g1", "alpha.exe", [(4100, 300), (4104, 212)]),
        ("g2", "beta.exe", [(5200, 64)]),
    ]
    summary_file = folder / "processes-summary.json"
    detail_file = folder / "processes-detail.json"
    detail_groups = [
        {"id": ident, "name": name, "count": len(processes),
         "pids": [pid for pid, _ in processes],
         "memory_private_mb": sum(memory for _, memory in processes),
         "processes": [{"pid": pid, "name": name, "memory_private_mb": memory,
                        "group": ident} for pid, memory in processes]}
        for ident, name, processes in groups]
    data = {
        "skill": "ush-processes",
        "summary_file": str(summary_file),
        "detail_file": str(detail_file),
        "counts": {"groups": len(groups), "ports": 0},
        "groups": [{key: value for key, value in group.items() if key != "processes"}
                   for group in detail_groups],
        "ports": [],
        "truncated": 0,
    }
    detail = {"groups": detail_groups, "ports": []}
    summary_file.write_text(json.dumps(data), encoding="utf-8")
    detail_file.write_text(json.dumps(detail), encoding="utf-8")
    return summary_file


def report(folder, summary_file, body, summary_line=True, not_checked=True):
    """A report in ``folder`` on ``summary_file`` whose groups section holds ``body`` (a
    list of lines); returns ``(path, lines)``."""
    lines = []
    if summary_line:
        lines.append(f"<!-- ush:summary {summary_file} -->")
    lines += ["# Raport", "", "<!-- ush:attention -->", "## Podsumowanie", "",
              "Zalecenia niskie: 0", "", "## Grupy", ""]
    lines += body
    lines += ["", "## Nie sprawdzono"]
    if not_checked:
        lines.append("<!-- ush:not-checked -->")
    lines += ["", "Nic."]
    path = Path(folder) / "processes-report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path, lines


def write_state(data_dir, file_name, entries):
    """Write ``{"schema_version": 1, "entries": entries}`` to
    ``<data_dir>/state/<file_name>``; returns the path."""
    path = Path(data_dir) / "state" / file_name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 1, "entries": list(entries)}),
                    encoding="utf-8")
    return path


def accepted_entry(key, item_id="x1", accepted_on="2026-03-01"):
    """One entry of ``state/accepted.json``: an accepted ush-inventory autostart item
    (kind ``autostart``, whose key is the item's ``key``)."""
    return {"kind": "autostart", "key": key, "skill": "ush-inventory",
            "evidence": f"ush-inventory {item_id}", "accepted_on": accepted_on,
            "facts": {"source": "run_hkcu", "kind": "run", "command": "example.exe",
                      "targets": [], "facts": []}}


def write_accepted(data_dir, entries):
    """``state/accepted.json`` with ``entries``; returns the path."""
    return write_state(data_dir, "accepted.json", entries)


def runall_accepted_detail(folder, entries):
    """A runall detail file in ``folder`` whose ``accepted`` list names each entry as
    ``a<n>`` (n from 1, in order) with its kind and key; returns the path."""
    path = Path(folder) / "runall-accepted-detail.json"
    listed = [{"id": f"a{n}", "kind": entry["kind"], "key": entry["key"],
               "evidence": entry["evidence"]}
              for n, entry in enumerate(entries, 1)]
    path.write_text(json.dumps({"accepted": listed}), encoding="utf-8")
    return path


def review_item(item_id, key, name, state="no_decision", kind="program"):
    """One item of a runall detail file's ``review`` list."""
    return {"id": item_id, "kind": kind, "key": key, "name": name, "state": state}


def runall_review_detail(folder, items):
    """A runall detail file in ``folder`` with the ``review`` list ``items``; returns the
    path."""
    path = Path(folder) / "runall-review-detail.json"
    path.write_text(json.dumps({"review": list(items)}), encoding="utf-8")
    return path


def review_entry(key, name, decided_on="2026-03-01", period="1y", review_on="2027-03-01",
                 kind="program"):
    """One entry of ``state/review-dates.json`` (``review_on`` null for period none)."""
    return {"kind": kind, "key": key, "name": name, "decided_on": decided_on,
            "period": period, "review_on": None if period == "none" else review_on}


def write_review_dates(data_dir, entries):
    """``state/review-dates.json`` with ``entries``; returns the path."""
    return write_state(data_dir, "review-dates.json", entries)
