"""Hand-written builders for the ush-common tests.

The report checker reads the profile of the summary's ``skill``; these builders use
``ush-processes``, whose profile requires every id of the ``groups`` and ``ports`` lists to
be named and opens the report with the summary section.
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
