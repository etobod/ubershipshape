"""The run-me-admin.ps1 frame elevates itself and the skills hand it over that way.

Criteria of loc/inbox/070-plan-1-hard-run-me-admin-self-elevation.md (M1 K1-K4, M2 K1-K3),
written by loc-qa. The tests read the plugin's own documents and nothing of the machine.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).absolute().parent.parent
SKILLS = ROOT / "skills"
RUN_ME_DOC = SKILLS / "ush-common" / "references" / "run-me.md"
RUN_ME_SKILLS = ("settings", "health", "inventory", "processes", "files", "runall", "events")
RERUN_SKILLS = ("health", "files", "inventory", "processes", "runall", "settings")
ADMIN_COMMAND = 'powershell -ExecutionPolicy Bypass -File "<cwd>\\run-me-admin.ps1"'
BLOCK = "<the block, word for word>"
# What a skill document must not tell the user (M2 K1); matched in lowercase.
OPEN_ELEVATED = (
    "open an elevated",
    "open a new elevated",
    "run as administrator",
    "start powershell as administrator",
    "start windows powershell as administrator",
    "in an elevated powershell",
    "from an elevated powershell",
    "in an elevated windows powershell",
    "from an elevated windows powershell",
)
QUOTE_MARKS = ("`", '"', "\u201e", "\u201d")
EXECUTION_POLICY_LINE = "# Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force"


def read(path):
    return path.read_text(encoding="utf-8")


def flat(text):
    return " ".join(text.split())


def fences(text):
    """The fenced blocks of a Markdown text, each as a list of its lines."""
    blocks, current = [], None
    for line in text.splitlines():
        if line.strip().startswith("```"):
            if current is None:
                current = []
            else:
                blocks.append(current)
                current = None
        elif current is not None:
            current.append(line)
    return blocks


def prose(text):
    """The text outside fenced blocks, as one line."""
    kept, inside = [], False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            inside = not inside
        elif not inside:
            kept.append(line)
    return flat("\n".join(kept))


def section(text, heading):
    """The text under a '## ' heading, up to the next one."""
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[start:end])


def frame_blocks(text):
    """The run-me file frames of a run-me document text, by file name, lines as written."""
    found = {}
    for block in fences(text):
        joined = "\n".join(block)
        if "Start-Transcript" not in joined:
            continue
        name = "run-me-admin.ps1" if "run-me-admin.out.txt" in joined else "run-me.ps1"
        found[name] = block
    return found


def frames():
    """The run-me file frames in run-me.md, by file name."""
    return {name: [line.strip() for line in block]
            for name, block in frame_blocks(read(RUN_ME_DOC)).items()}


def frame_heads(text):
    """The first three lines, unstripped, of each run-me frame of a run-me document text."""
    return {name: block[:3] for name, block in frame_blocks(text).items()}


def printed_texts():
    """The source of every skill script, where a block printer's header lives."""
    return "\n".join(read(path) for path in sorted(SKILLS.glob("*/scripts/*.py")))


def quotes_printed_header(text, start, end, printed):
    """Whether text[start:end] sits between two quote marks and what they enclose is
    printed by a skill script (a block printer's header); printed is the scripts' source."""
    left = max(text.rfind(mark, 0, start) for mark in QUOTE_MARKS)
    right = min((i for i in (text.find(mark, end) for mark in QUOTE_MARKS) if i >= 0),
                default=-1)
    if left < 0 or right < 0:
        return False
    span = text[left + 1:right]
    return bool(span) and span in printed


def elevated_shell_phrases(documents, printed):
    """The "<name>: <phrase>" list of OPEN_ELEVATED matches in the prose of each
    (name, text) document that quotes_printed_header does not exempt."""
    bad = []
    for name, raw in documents:
        text = prose(raw)
        lowered = text.lower()
        for phrase in OPEN_ELEVATED:
            for match in re.finditer(re.escape(phrase), lowered):
                if not quotes_printed_header(text, match.start(), match.end(), printed):
                    bad.append(f"{name}: {phrase}")
    return bad


class TestRunMeElevation(unittest.TestCase):
    def test_admin_frame_elevates_itself_before_transcript(self):
        lines = frames()["run-me-admin.ps1"]
        check = next(i for i, line in enumerate(lines) if line.startswith("if ("))
        other = lines.index("} else {")
        condition = lines[check]
        self.assertEqual(
            (condition.startswith("if (-not "), "IsInRole(" in condition,
             "[Security.Principal.WindowsBuiltInRole]::Administrator" in condition),
            (True, True, True))

        def branch(i):
            if i < check:
                return "before"
            if i < other:
                return "not elevated"
            return "elevated"

        where = {}
        for token in ("Start-Process", "Start-Transcript", BLOCK, "Stop-Transcript"):
            where[token] = [branch(i) for i, line in enumerate(lines) if token in line]
        self.assertEqual(where, {
            "Start-Process": ["not elevated"],
            "Start-Transcript": ["elevated"],
            BLOCK: ["elevated"],
            "Stop-Transcript": ["elevated"],
        })

        relaunch = next(line for line in lines if "Start-Process" in line)
        # K1 as amended (architect, 2026-12-08): -File takes the file's own path.
        self_path = re.search(r"""-File "' \+ \$PSCommandPath \+ '"'\)""", relaunch)
        self.assertEqual(
            {"program": relaunch.split()[1], "RunAs": "-Verb RunAs" in relaunch,
             "NoExit": "-NoExit" in relaunch, "File": self_path is not None},
            {"program": "powershell.exe", "RunAs": True, "NoExit": True, "File": True})

    def test_admin_command_for_normal_shell(self):
        text = read(RUN_ME_DOC)
        given = section(text, "## What the user is given")
        item = next(part for part in given.split("\n- ") if part.startswith("`run-me-admin.ps1`"))
        commands = [span for span in re.findall(r"`([^`]*)`", flat(item))
                    if span.startswith("powershell")]
        self.assertEqual(
            (commands, "normal powershell" in flat(item).lower(),
             "uac prompt" in flat(item).lower()),
            ([ADMIN_COMMAND], True, True))
        lowered = flat(text).lower()
        phrases = ("run as administrator", "open an elevated", "from an elevated powershell",
                   "in an elevated powershell", "an elevated shell starts elsewhere")
        self.assertEqual([phrase for phrase in phrases if phrase in lowered], [])

    def test_frame_prints_block_start_and_end(self):
        def kind(line):
            if line.startswith("try {"):
                return "try"
            if line.startswith("} finally"):
                return "finally"
            if line == BLOCK:
                return "block"
            if re.fullmatch(r'Write-Host "\[<n>/<N>\] [^"]+ \.\.\."', line):
                return "start"
            if line == 'Write-Host "[<n>/<N>] done"':
                return "done"
            if line.startswith('Write-Host "Finished.'):
                return "finished"
            return None

        order = {name: [kind(line) for line in lines if kind(line)]
                 for name, lines in frames().items()}
        expected = ["try", "start", "block", "done", "finished", "finally"]
        self.assertEqual(order, {"run-me-admin.ps1": expected, "run-me.ps1": expected})

    def test_not_elevated_rerun_accepts_uac(self):
        after = section(read(RUN_ME_DOC), "## After the run")
        paragraphs = [flat(part) for part in after.split("\n\n")]
        rule = [part for part in paragraphs
                if "`elevated` is not `true`" in part or "`elevated` not `true`" in part]
        self.assertEqual(len(rule), 1)
        lowered = rule[0].lower()
        self.assertEqual(
            {"same file again": "same `run-me-admin.ps1` again" in lowered,
             "same command": "with the same command" in lowered,
             "accept uac": "accept the uac prompt" in lowered},
            {"same file again": True, "same command": True, "accept uac": True})

    def test_no_skill_tells_user_to_open_elevated_shell(self):
        docs = sorted(SKILLS.glob("*/SKILL.md")) + sorted(SKILLS.glob("*/references/*.md"))
        documents = [(path.relative_to(ROOT).as_posix(), read(path)) for path in docs]
        self.assertEqual(elevated_shell_phrases(documents, printed_texts()), [])

    def test_skills_name_self_elevation(self):
        said = re.compile(r"run-me-admin\.ps1`?[^.]{0,20}?elevates itself[^.]{0,60}?uac prompt")
        found = {name: bool(said.search(flat(read(SKILLS / f"ush-{name}" / "SKILL.md")).lower()))
                 for name in RUN_ME_SKILLS}
        self.assertEqual(found, {name: True for name in RUN_ME_SKILLS})

    def test_skills_rerun_accepts_uac(self):
        said = re.compile(r"same `run-me-admin\.ps1` again[^.]{0,80}?accept the uac prompt")
        found = {name: bool(said.search(flat(read(SKILLS / f"ush-{name}" / "SKILL.md")).lower()))
                 for name in RERUN_SKILLS}
        self.assertEqual(found, {name: True for name in RERUN_SKILLS})


class TestRunMeFirstLine(unittest.TestCase):
    """AC-07 and AC-10 of loc/inbox/117-plan-1-medium-test-gaps-footprints-runme-writes.md,
    written by loc-qa."""

    def test_frames_start_with_execution_policy_line(self):
        head = [EXECUTION_POLICY_LINE, "", ""]
        self.assertEqual(frame_heads(read(RUN_ME_DOC)),
                         {"run-me.ps1": head, "run-me-admin.ps1": head})
        one_empty = f"```\n{EXECUTION_POLICY_LINE}\n\n# Shell: normal\nStart-Transcript\n```\n"
        self.assertNotEqual(frame_heads(one_empty), {"run-me.ps1": head})

    def test_elevated_shell_scan_exempts_only_quoted_printed_headers(self):
        phrase = "open an elevated"
        header = "Open an elevated Windows PowerShell and paste this block"
        printed = f'print("# {header}")'
        quoted = f'The printer starts its block with "{header}" as its first line.'
        unquoted = "Then open an elevated shell and run the file."
        unprinted = quoted.replace(header, "Open an elevated shell first")

        def exempt(text):
            start = text.lower().index(phrase)
            return quotes_printed_header(text, start, start + len(phrase), printed)

        self.assertEqual((exempt(quoted), exempt(unquoted), exempt(unprinted)),
                         (True, False, False))
        document = f"# Invented skill\n\n{quoted}\n\n{unquoted}\n"
        self.assertEqual(elevated_shell_phrases([("invented/SKILL.md", document)], printed),
                         [f"invented/SKILL.md: {phrase}"])


if __name__ == "__main__":
    unittest.main()
