"""Cheap rules over the repository's own files.

The tests read the files git knows (tracked, plus new files not ignored, so a rule also
holds before the first commit) and nothing of the machine. Each failure names the file,
and the line where there is one.
"""

import ast
import json
import re
import subprocess
import unittest
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).absolute().parent.parent
SELF = "tests/test_repo_rules.py"

NETWORK_MODULES = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "poplib",
                   "imaplib", "telnetlib", "xmlrpc", "asyncio"}

# Non-ASCII characters allowed in skills/*/references/*.md: the Polish letters in both
# cases, the dashes and quotes of Polish typography, and four marks. Written as escapes so
# this file stays ASCII.
REFERENCE_CHARS = frozenset(
    "\u0105\u0107\u0119\u0142\u0144\u00f3\u015b\u017a\u017c"
    "\u0104\u0106\u0118\u0141\u0143\u00d3\u015a\u0179\u017b"
    "\u2014\u201e\u201d\u2026\u2705\u274c\U0001f50d\U0001f527"
)

SEP = r"(?:\\\\|\\|/)"
SID = re.compile(r"S-1-5-21-(\d+)-(\d+)-(\d+)")
# A run of hex pairs joined by ':' or '-'; it holds a MAC when six pairs in a row share
# one separator. A run right after or before an IPv6 group ("fe80::", ":1") is part of
# an address, not a MAC.
HEX_RUN = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5,}"
                     r"(?![0-9A-Za-z])")
IPV6_BEFORE = re.compile(r"(?:^|[^0-9A-Za-z])[0-9A-Fa-f]{0,4}:$")
IPV6_AFTER = re.compile(r"^:(?::|[0-9A-Fa-f]{1,4}(?![0-9A-Za-z]))")
PROFILE = re.compile(r"C:" + SEP + r"Users" + SEP + r"([A-Za-z0-9._-]+)( Users)?",
                     re.IGNORECASE)
SHARED_PROFILES = {"public", "default", "all users"}

# Claude Code drops a skill whose front-matter description is longer than this, silently.
DESCRIPTION_CAP = 1024


def repo_files():
    """Paths git knows, relative and with forward slashes, that exist on disk."""
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, check=True).stdout
    names = sorted({name for name in out.decode("utf-8").split("\0") if name})
    return [name for name in names if (ROOT / name).is_file()]


def is_reference(name):
    parts = PurePosixPath(name).parts
    return (len(parts) == 4 and parts[0] == "skills" and parts[2] == "references"
            and parts[3].endswith(".md"))


def lines_of(name):
    return (ROOT / name).read_text(encoding="utf-8", errors="replace").splitlines()


def json_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from json_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from json_keys(item)


def macs(line):
    """The first six same-separator pairs of each hex-pair run that is not IPv6."""
    found = []
    for run in HEX_RUN.finditer(line):
        if IPV6_BEFORE.search(line[:run.start()]) or IPV6_AFTER.search(line[run.end():]):
            continue
        text = run.group(0)
        separators = text[2::3]
        for first in range(len(separators) - 4):
            if len(set(separators[first:first + 5])) == 1:
                found.append(text[3 * first:3 * first + 17])
                break
    return found


def machine_identifiers(line):
    """The machine identifiers found in one line of text."""
    found = []
    for match in SID.finditer(line):
        if match.groups() != ("0", "0", "0"):
            found.append(match.group(0))
    found.extend(macs(line))
    for match in PROFILE.finditer(line):
        name = match.group(1).lower()
        if name == "all" and match.group(2):
            name = "all users"
        if name not in SHARED_PROFILES:
            found.append(match.group(0))
    return found


class RepoRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = repo_files()
        cls.skills = [name for name in cls.files if name.startswith("skills/")]

    def test_ascii_names_and_keys(self):
        bad = [f"{name}: non-ASCII path" for name in self.skills if not name.isascii()]
        for name in self.skills:
            if not name.endswith(".json"):
                continue
            data = json.loads((ROOT / name).read_text(encoding="utf-8"))
            bad.extend(f"{name}: non-ASCII key {key!r}" for key in json_keys(data)
                       if not str(key).isascii())
        self.assertEqual(bad, [])

    def test_files_ascii(self):
        bad = []
        for name in self.files:
            if not name.startswith(("skills/", "tests/")) or is_reference(name):
                continue
            for number, line in enumerate((ROOT / name).read_bytes().splitlines(), 1):
                if not line.isascii():
                    bad.append(f"{name}:{number}: non-ASCII content")
        self.assertEqual(bad, [])

    def test_no_network_imports(self):
        bad = []
        for name in self.skills:
            if not name.endswith(".py") or name.startswith("skills/ush-advice/"):
                continue
            tree = ast.parse((ROOT / name).read_text(encoding="utf-8"), filename=name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    modules = [node.module]
                else:
                    continue
                bad.extend(f"{name}:{node.lineno}: imports {module}" for module in modules
                           if module.split(".")[0] in NETWORK_MODULES)
        self.assertEqual(bad, [])

    def test_no_machine_identifiers(self):
        sep = chr(92)
        zero_sid = "S-1-5-21-" + "-".join(["0"] * 3) + "-1002"
        real_sid = "S-1-5-21-" + "-".join(["12345"] * 3) + "-1001"
        mac = ":".join(["a0"] * 6)
        profile = "C:" + sep + "Users" + sep + "someone" + sep + "AppData"
        shared = "C:" + sep + "Users" + sep + "All Users" + sep + "x"
        word = "C:" + sep + "Users" + sep + "` folder"
        self.assertEqual(machine_identifiers(zero_sid), [])
        self.assertEqual(machine_identifiers(shared), [])
        self.assertEqual(machine_identifiers(word), [])
        dashed = mac.replace(":", "-")
        self.assertEqual(machine_identifiers("MAC:" + mac), [mac])
        self.assertEqual(machine_identifiers("de:" + mac), ["de:" + mac[:-3]])
        self.assertEqual(machine_identifiers(dashed + ":ab"), [dashed])
        self.assertEqual(machine_identifiers(mac + ": found"), [mac])
        self.assertEqual(machine_identifiers("fe80::" + mac), [])
        self.assertEqual(machine_identifiers(mac + "::1"), [])
        self.assertEqual(machine_identifiers("-".join(["a0"] * 3) + ":" + dashed[9:]), [])
        self.assertEqual(machine_identifiers(f"{real_sid} {mac} {profile}"),
                         [real_sid[:-5], mac, profile[:-len(sep + "AppData")]])

        bad = []
        for name in self.files:
            if name == SELF:
                continue
            for number, line in enumerate(lines_of(name), 1):
                bad.extend(f"{name}:{number}: {found}" for found in machine_identifiers(line))
        self.assertEqual(bad, [])

    def test_plugin_version_form(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin.get("name"), "ubershipshape")
        self.assertRegex(str(plugin.get("version")), r"^\d+\.\d+\.\d+$")

    def test_skill_front_matter(self):
        bad = []
        for name in self.skills:
            parts = PurePosixPath(name).parts
            if len(parts) != 3 or parts[2] != "SKILL.md":
                continue
            lines = lines_of(name)
            if not lines or lines[0] != "---" or "---" not in lines[1:]:
                bad.append(f"{name}:1: no front matter between --- lines")
                continue
            fields = {}
            for number, line in enumerate(lines[1:lines.index("---", 1)], 2):
                key, _, value = line.partition(":")
                fields[key.strip()] = (number, value.strip())
            folder = parts[1]
            if fields.get("name", (1, None))[1] != folder:
                bad.append(f"{name}:{fields.get('name', (1,))[0]}: name is not {folder}")
            number, description = fields.get("description", (1, ""))
            if not description:
                bad.append(f"{name}:{number}: no description")
            elif description[0] not in "\"'" and ": " in description:
                bad.append(f"{name}:{number}: unquoted description holds ': '")
            text = description
            if len(text) >= 2 and text[0] in "\"'" and text[-1] == text[0]:
                text = text[1:-1]
            if len(text) > DESCRIPTION_CAP:
                bad.append(f"{name}:{number}: description is {len(text)} characters, "
                           f"over {DESCRIPTION_CAP}")
        self.assertEqual(bad, [])

    def test_data_files_parse(self):
        bad = []
        for name in self.skills:
            parts = PurePosixPath(name).parts
            if len(parts) != 4 or parts[2] != "data" or not parts[3].endswith(".json"):
                continue
            try:
                json.loads((ROOT / name).read_text(encoding="utf-8"))
            except ValueError as error:
                bad.append(f"{name}: {error}")
        self.assertEqual(bad, [])

    def test_reference_charset(self):
        bad = []
        for name in filter(is_reference, self.files):
            data = (ROOT / name).read_bytes()
            if data.startswith(b"\xef\xbb\xbf"):
                bad.append(f"{name}:1: starts with a BOM")
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError as error:
                bad.append(f"{name}: not UTF-8 ({error})")
                continue
            for number, line in enumerate(text.splitlines(), 1):
                stray = sorted({char for char in line
                                if not char.isascii() and char not in REFERENCE_CHARS})
                bad.extend(f"{name}:{number}: character U+{ord(char):04X}" for char in stray)
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
