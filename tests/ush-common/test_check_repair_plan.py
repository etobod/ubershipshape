import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.loader import COMMON

SCRIPT = COMMON / "check_repair_plan.py"


def plan_lines(run_blocks, undo_lines, notes):
    """An invented plan with all six sections in order. ``run_blocks`` is a list of
    ``(skill, id)`` pairs, each written as a run marker and its fenced block; ``undo_lines``
    and ``notes`` are the lines of the undo and notes sections."""
    lines = ["# Plan naprawy", "", "## Problem", "", "Znaleziono 2 elementy.", "",
             "## Wybrana opcja", "", "Opcja A, ryzyko niskie, uprawnienia administratora.", "",
             "## Bloki do uruchomienia", ""]
    for skill, ident in run_blocks:
        lines += ["Powloka: powershell, ryzyko: niskie, uprawnienia: administrator",
                  f"<!-- ush:block {skill} {ident} -->", "```powershell",
                  "Write-Host 'run'", "```", ""]
    lines += ["## Bloki cofaj\u0105ce", ""]
    lines += undo_lines
    lines += ["", "## Odczyt po zmianie", "", "Ponowne uruchomienie umiejetnosci.", "",
              "## Notatki", ""]
    lines += notes
    return lines


class TestCheck(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def run_check(self, lines):
        path = Path(self.folder.name) / "2026-10-30-test.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), str(path)],
                              capture_output=True, text=True, encoding="utf-8",
                              cwd=self.folder.name, timeout=60, check=False)
        return done.returncode, json.loads(done.stdout)

    def test_marker_outside_run_section(self):
        lines = plan_lines(
            [("ush-files", "a1")],
            ["<!-- ush:undo ush-files a1 -->", "```powershell", "Write-Host 'undo'", "```"],
            ["Uzytkownik zapytal o ten znacznik:", "", "<!-- ush:block ush-files x -->", "",
             "To tylko cytat."])
        code, result = self.run_check(lines)
        self.assertEqual(
            (code, result["ok"], result["missing_sections"], result["blocks_without_undo"]),
            (0, True, [], []))

    def test_block_without_undo(self):
        lines = plan_lines([("ush-files", "x")], ["Brak blokow cofajacych."], ["Brak."])
        code, result = self.run_check(lines)
        self.assertEqual((code, result["ok"], result["missing_sections"]), (1, False, []))
        self.assertEqual(result["blocks_without_undo"], ["ush-files x"])


if __name__ == "__main__":
    unittest.main()
