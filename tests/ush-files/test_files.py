import importlib
import json
import re
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-files.fixtures")
files = load("ush-files", "files")
check_report = load("ush-common", "check_report")

CONTRACT = ROOT / "skills" / "ush-files" / "references" / "summary-contract.md"
MACHINE_DEFAULTS = ("default_list_drives", "default_scan_dir", "default_disk_usage",
                    "default_is_admin", "default_shell_folder")


def contract_section(heading):
    """The text of ``## <heading>`` of summary-contract.md, up to the next ``## ``."""
    text = CONTRACT.read_text(encoding="utf-8")
    return text.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]


def first_cell_names(text):
    """The backticked names in the first cell of each row of the first table in
    ``text`` (header and separator rows left out); a cell may hold several."""
    lines = text.splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith("|"))
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append(line)
    return [name for row in rows[2:] for name in re.findall(r"`([^`]+)`", row.split("|")[1])]


def contract_keys():
    """The top-level keys of the summary by the contract: the key-shaped backticked
    tokens of "Besides the shared fields (...)", then the first cells of its table."""
    section = contract_section("Top-level fields")
    parenthesis, rest = section.split("Besides the shared fields (", 1)[1].split(")", 1)
    shared = [token for token in re.findall(r"`([^`]+)`", parenthesis)
              if re.fullmatch(r"[a-z_]+", token)]
    return set(shared) | set(first_cell_names(rest))


def contract_sources(letter):
    """The source names of the contract's "Sources" table, ``<L>`` as ``letter``."""
    return [name.replace("<L>", letter) for name in first_cell_names(contract_section("Sources"))]


def loop_body(text, keyword):
    """The text between the ``{`` that opens the first ``keyword`` loop of a PowerShell
    ``text`` and its matching ``}``; braces inside quoted strings are skipped."""
    start = text.index("{", text.index(keyword)) + 1
    depth, quote, index = 1, None, start
    while depth:
        char = text[index]
        if quote:
            quote = None if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        index += 1
    return text[start:index - 1]


def statuses(summary):
    return {entry["name"]: entry["status"] for entry in summary["sources"]}


def source(summary, name):
    [entry] = [entry for entry in summary["sources"] if entry["name"] == name]
    return entry


def not_checked_for(summary, what):
    return [entry for entry in summary["not_checked"] if entry["what"] == what]


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


def run_failing(data_dir, args=(), env=None):
    """``main()`` with ``args`` and every injected machine function, ``is_admin``
    included, failing the test."""
    fake = fixtures.FakeMachine()
    for name in ("list_drives", "scan_dir", "disk_usage", "shell_folder"):
        setattr(fake, name, fail_machine)
    return fixtures.run_main(files, data_dir, fake, env=env, args=args,
                             is_admin=fail_machine)


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.data_dir = self.new_dir()

    def new_dir(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).absolute()

    def run_tree(self, tree=None, data_dir=None, now=fixtures.NOW, admin=False, env=None,
                 **machine):
        """A run over ``tree``; returns the summary."""
        fake = fixtures.FakeMachine(tree, **machine)
        return fixtures.run_summary(self, files, data_dir or self.data_dir, fake,
                                    admin=admin, now=now, env=env)

    def no_machine(self):
        """Patch every default machine function to fail the test."""
        stack = mock.patch.multiple(files, **dict.fromkeys(MACHINE_DEFAULTS, fail_machine))
        stack.start()
        self.addCleanup(stack.stop)


class TestContract(FilesTest):
    def test_partial_injection(self):
        self.no_machine()
        fake = fixtures.FakeMachine()
        argv = ["--data-dir", str(self.data_dir)]
        with self.assertRaises(TypeError):
            files.main(argv, list_drives=fake.list_drives, scan_dir=fake.scan_dir,
                       disk_usage=fake.disk_usage, is_admin=lambda: False)
        with self.assertRaises(TypeError):
            files.main(argv, shell_folder=fake.shell_folder)
        self.assertEqual(fake.calls, [])
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_empty_run(self):
        fake = fixtures.FakeMachine()
        code, printed, _ = fixtures.run_main(files, self.data_dir, fake)
        self.assertEqual(code, 0)
        summary = json.loads(printed)
        stamp = fixtures.NOW.strftime("%Y%m%d-%H%M%S")
        summary_file = self.data_dir / "work" / f"files-{stamp}.summary.json"
        self.assertEqual(fixtures.read_json(summary_file), summary)
        self.assertTrue(Path(summary["detail_file"]).is_file())

        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-files")
        self.assertIs(summary["elevated"], False)
        names = contract_sources("C")
        self.assertEqual([entry["name"] for entry in summary["sources"]], names)
        self.assertEqual(statuses(summary), {"folders:C": "empty", "large_files:C": "empty",
                                             "drives:C": "read"})
        self.assertEqual((summary["counts"]["drives"], summary["counts"]["folders"]), (1, 1))
        self.assertEqual(summary["baseline"]["status"], "none")
        self.assertIs(summary["baseline"]["saved"], True)
        self.assertTrue((self.data_dir / "state" / "ush-files.json").is_file())
        self.assertEqual(summary["comparison"]["sources"], dict.fromkeys(names, "no_baseline"))
        self.assertEqual(summary["large_files"], [])
        self.assertEqual(summary["changes"], [])
        self.assertEqual([summary[key] for key in ("truncated", "truncated_folders",
                                                   "truncated_large_files",
                                                   "truncated_changes")], [0, 0, 0, 0])

    def test_unreadable_is_not_empty(self):
        denied = "Invented access denial"
        failed = "Invented volume failure"
        env = fixtures.environ(files.CLEANUP_FILE, without=("USERPROFILE",))
        summary = self.run_tree({fixtures.ROOT: PermissionError(denied)},
                                usage=OSError(failed), env=env)
        for name in ("folders:C", "large_files:C", "drives:C"):
            self.assertEqual(source(summary, name)["status"], "unreadable", name)
        self.assertIn(denied, source(summary, "folders:C")["reason"])
        self.assertIn(denied, source(summary, "large_files:C")["reason"])
        self.assertIn(failed, source(summary, "drives:C")["reason"])
        [usage_note] = not_checked_for(summary, "disk usage of drive C:")
        self.assertIn(failed, usage_note["reason"])
        downloads = summary["downloads"]
        self.assertEqual(downloads["status"], "unreadable")
        sizes = {key: value for key, value in downloads.items()
                 if key.startswith(("files", "bytes", "gb"))}
        self.assertTrue(sizes)
        self.assertEqual(sizes, dict.fromkeys(sizes))

        listless = self.run_tree(data_dir=self.new_dir(), drives=OSError("Invented failure"))
        self.assertEqual(len(not_checked_for(listless, "drive list")), 1)
        self.assertEqual(listless["sources"], [])

    def test_elevated_baseline(self):
        summary = self.run_tree(admin=True)
        self.assertIs(summary["elevated"], True)
        state = self.data_dir / "state"
        self.assertTrue((state / "ush-files.elevated.json").is_file())
        self.assertFalse((state / "ush-files.json").exists())

    def test_second_run_reports_growth(self):
        data = fixtures.under("Data")
        first = self.run_tree({fixtures.ROOT: [fixtures.folder("Data")],
                               data: [fixtures.file("one.bin", 1000)]})
        self.assertEqual(first["baseline"]["status"], "none")
        second = self.run_tree({fixtures.ROOT: [fixtures.folder("Data")],
                                data: [fixtures.file("one.bin", 5000)]}, now=fixtures.LATER)
        self.assertNotEqual(second["baseline"]["status"], "none")
        [change] = [change for change in second["changes"] if change["path"] == data]
        self.assertEqual((change["kind"], change["before_bytes"], change["after_bytes"]),
                         ("folder_grew", 1000, 5000))
        self.assertTrue(change["id"].startswith("d"), change["id"])

    def test_detail_and_block_walk_nothing(self):
        summary = self.run_tree()
        before = fixtures.files_in(self.data_dir)
        self.no_machine()
        folder_id = summary["folders"][0]["id"]
        code, printed, _ = self.run_argv(["--detail", folder_id,
                                          "--detail-file", summary["detail_file"]])
        self.assertEqual(code, 0)
        shown = json.loads(printed)
        self.assertEqual((shown["id"], shown["path"]), (folder_id, fixtures.ROOT))
        first_id = summary["cleanup"][0]["id"]
        code, printed, _ = self.run_argv(["--block", first_id])
        self.assertEqual(code, 0)
        self.assertTrue(printed.strip())
        unknown = "c" + str(len(summary["cleanup"]) + 1)
        code, _, _ = self.run_argv(["--block", unknown])
        self.assertEqual(code, 1)
        self.assertEqual(fixtures.files_in(self.data_dir), before)

    def run_argv(self, args):
        return run_failing(self.data_dir, args)

    def test_downloads_block_shows_progress(self):
        listing = self.new_dir() / "files-20261003-120000.downloads.json"
        listing.write_text(json.dumps({"generated_at": "2026-10-03T12:00:00+00:00", "files": [
            {"id": "w1", "path": "invented.zip", "bytes": 10, "last_write": None},
            {"id": "w2", "path": "Invented\\setup.iso", "bytes": 20, "last_write": None},
        ]}), encoding="utf-8")
        code, printed, err = self.run_argv(["--block", "downloads", "--dest",
                                            "D:\\Invented\\Backup", "--list", str(listing)])
        self.assertEqual(code, 0, err)
        run, undo = printed.split("\n\n# downloads undo block", 1)
        for name, block in (("run", run), ("undo", undo)):
            body = loop_body(block, "foreach ($rel in $files)")
            calls = [line for line in body.splitlines() if "Write-Progress" in line]
            self.assertTrue(any("$files.Count" in line for line in calls),
                            f"{name} loop has no Write-Progress with $files.Count: {calls}")

    def test_budget_cuts_folders_first(self):
        threshold = fixtures.read_json(files.SCAN_FILE)["large_file_bytes"]
        names = [f"Dir{n:02d}" for n in range(1, 11)]
        tree = {fixtures.ROOT: [fixtures.folder(name) for name in names]
                + [fixtures.file("big.bin", threshold)]}
        for n, name in enumerate(names, 1):
            tree[fixtures.under(name)] = [fixtures.file("part.bin", 1000 * n)]
        fake = fixtures.FakeMachine(tree)
        code, printed, _ = fixtures.run_main(files, self.new_dir(), fake)
        self.assertEqual(code, 0)
        whole = json.loads(printed)
        self.assertEqual(whole["truncated_folders"], 0)
        self.assertEqual(len(whole["large_files"]), 1)
        budget = len(printed.rstrip("\n")) - 200

        with mock.patch.object(files, "SUMMARY_MAX_CHARS", budget):
            code, printed, _ = fixtures.run_main(files, self.data_dir,
                                                 fixtures.FakeMachine(tree))
        self.assertEqual(code, 0)
        self.assertLessEqual(len(printed.rstrip("\n")), budget)
        summary = json.loads(printed)
        detail = fixtures.read_json(summary["detail_file"])
        self.assertGreater(summary["truncated_folders"], 0)
        self.assertEqual(len(summary["folders"]) + summary["truncated_folders"],
                         len(detail["folders"]))
        self.assertEqual(len(not_checked_for(summary, "folders cut from the summary")), 1)
        self.assertEqual(summary["large_files"], whole["large_files"])
        self.assertEqual(summary["cleanup"], whole["cleanup"])


DATA = ROOT / "skills" / "ush-files" / "data"
PROFILE = DATA / "report-profile.json"


def cleanup_item(summary, entry_id):
    [item] = [item for item in summary["cleanup"] if item["entry"] == entry_id]
    return item


class TestData(FilesTest):
    def setUp(self):
        super().setUp()
        self.scan = fixtures.read_json(files.SCAN_FILE)
        self.threshold = self.scan["large_file_bytes"]
        entries = fixtures.read_json(files.CLEANUP_FILE)["entries"]
        self.bin = next(entry for entry in entries if entry.get("ignore_names"))
        self.aged = next(entry for entry in entries if entry["min_age_days"] > 0)
        self.env = fixtures.environ(files.CLEANUP_FILE)
        self.bin_path = self.expanded(self.bin)
        self.aged_path = self.expanded(self.aged)

    def expanded(self, entry):
        """The first path of a catalogue entry on drive ``C``, as the script expands it."""
        return files.expand_paths(entry["paths"], self.env, ["C"])[0][0]

    def one_file(self, size):
        data = fixtures.under("Data")
        return self.run_tree({fixtures.ROOT: [fixtures.folder("Data")],
                              data: [fixtures.file("video.bin", size)]})

    def test_scan_clean(self):
        summary = self.one_file(self.threshold - 1)
        self.assertEqual(summary["large_files"], [])
        self.assertEqual(summary["counts"]["large_files"], 0)

    def test_scan_match(self):
        summary = self.one_file(self.threshold)
        self.assertEqual([(item["id"], item["bytes"]) for item in summary["large_files"]],
                         [("l1", self.threshold)])
        self.assertEqual(summary["counts"]["large_files"], 1)

    def aged_times(self):
        """An ``mtime`` a day before the entry's age limit, and a ``ctime`` an hour
        before the run."""
        days = self.aged["min_age_days"]
        old = (fixtures.NOW - timedelta(days=days + 1)).timestamp()
        new = (fixtures.NOW - timedelta(hours=1)).timestamp()
        return old, new

    def cleanup_run(self, bin_name, aged_ctime_new):
        old, new = self.aged_times()
        ctime = new if aged_ctime_new else old
        return self.run_tree({self.bin_path: [fixtures.file(bin_name, 4096)],
                              self.aged_path: [fixtures.file("work.tmp", 8192, mtime=old,
                                                             ctime=ctime)]},
                             env=self.env)

    def test_cleanup_clean(self):
        summary = self.cleanup_run(self.bin["ignore_names"][0], aged_ctime_new=True)
        self.assertEqual(cleanup_item(summary, self.bin["id"])["files"], 0)
        aged = cleanup_item(summary, self.aged["id"])
        self.assertEqual((aged["files"], aged["files_older"]), (1, 0))

    def test_cleanup_match(self):
        summary = self.cleanup_run("invented-deleted.docx", aged_ctime_new=False)
        self.assertEqual(cleanup_item(summary, self.bin["id"])["files"], 1)
        aged = cleanup_item(summary, self.aged["id"])
        self.assertEqual((aged["files"], aged["files_older"]), (1, 1))

    def test_cleanup_walks_show_progress(self):
        entries = fixtures.read_json(files.CLEANUP_FILE)["entries"]
        walking = [entry for entry in entries if "while (" in entry["block"]]
        self.assertTrue(walking, "no cleanup block with a while walk was found")
        for entry in walking:
            self.assertIn("Write-Progress", loop_body(entry["block"], "while ("), entry["id"])

    def test_broken_catalogue_stops(self):
        self.no_machine()
        broken = fixtures.broken_catalogue(files.CLEANUP_FILE, self.new_dir())
        with mock.patch.object(files, "CLEANUP_FILE", broken):
            code, _, _ = run_failing(self.data_dir, env=self.env)
        self.assertEqual(code, 2)
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_report_profile_matches(self):
        profile = check_report.load_profile("ush-files")
        raw = fixtures.read_json(PROFILE)
        chain = [f"Deep{n}" for n in range(1, self.scan["depth"] + 2)]
        temp = self.env["TEMP"]

        def tree(size):
            found = {fixtures.ROOT: [fixtures.folder("Data"), fixtures.folder(chain[0])],
                     fixtures.under("Data"): [fixtures.file("one.bin", size)],
                     temp: PermissionError("Invented access denial")}
            for n, name in enumerate(chain):
                found[fixtures.under(*chain[:n + 1])] = (
                    [fixtures.folder(chain[n + 1])] if n + 1 < len(chain)
                    else [fixtures.file("deep.bin", self.threshold)])
            return found

        self.run_tree(tree(1000), env=self.env)
        summary = self.run_tree(tree(5000), now=fixtures.LATER, env=self.env)
        detail = fixtures.read_json(summary["detail_file"])
        saved = fixtures.read_json(self.data_dir / "state" / "ush-files.json")

        self.assertLessEqual(set(files.DETAIL_SECTIONS), set(profile.detail_sections))
        for section in profile.detail_sections:
            self.assertIn(section, detail)
        seen = {item["id"][0] for key in ("folders", "large_files", "changes", "cleanup")
                for item in summary[key]}
        self.assertEqual(set(raw["id_letters"]), seen)
        for path in profile.required_lists:
            self.assertIsInstance(check_report.dotted(summary, path), list, path)
        for key in profile.required_keys:
            self.assertIn(key, summary)
        keys = fixtures.keys_at_any_depth([summary, detail, saved])
        for key in raw["path_keys"] + raw["id_keys"]:
            self.assertIn(key, keys)
        for cut in profile.truncated:
            self.assertIsInstance(summary.get(cut["list"]), list, cut["list"])
            self.assertIn(cut["count_key"], summary)


if __name__ == "__main__":
    unittest.main()
