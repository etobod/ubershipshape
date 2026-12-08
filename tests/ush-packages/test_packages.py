import importlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-packages.fixtures")
packages = load("ush-packages", "packages")

CONTRACT = ROOT / "skills" / "ush-packages" / "references" / "summary-contract.md"
MANAGERS = ROOT / "skills" / "ush-packages" / "data" / "managers.json"


def contract_keys():
    """The summary keys of summary-contract.md "Summary fields": every backticked name
    in the first cell of each row of its table (the first row names the shared ones)."""
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split("\n## Summary fields\n", 1)[1].split("\n#", 1)[0]
    keys = set()
    for row in (line for line in section.splitlines() if line.startswith("| `")):
        keys.update(re.findall(r"`([^`]+)`", row.split("|")[1]))
    return keys


def manager_names():
    return [entry["name"] for entry in json.loads(MANAGERS.read_text(encoding="utf-8"))]


def statuses(summary):
    return {entry["name"]: entry["status"] for entry in summary["sources"]}


def source(summary, name):
    return next(entry for entry in summary["sources"] if entry["name"] == name)


def package_ids(summary):
    return {item["name"]: item["id"] for item in summary["packages"]}


GO_FIELDS = ("name", "module", "version", "go_version")
APPDATA = r"C:\Example\AppData\Roaming"
GO_ENV_FILE = APPDATA + r"\go\env"
USERPROFILE = r"C:\Example\Users\example-user"


def go_fields(item):
    return {key: item.get(key) for key in GO_FIELDS}


def hello_binary(version="v1.2.3"):
    return fixtures.go_binary("example.invalid/hello", "example.invalid/hello", version,
                              "go1.22.0")


class TestContract(unittest.TestCase):
    def setUp(self):
        self.data_dir = self.new_data_dir()

    def new_data_dir(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).absolute()

    def test_partial_injection(self):
        fake = fixtures.FakePs(self)
        argv = ["--data-dir", str(self.data_dir)]
        with mock.patch.object(packages, "default_run_ps", fixtures.fail_machine), \
                mock.patch.object(packages, "default_is_admin", fixtures.fail_machine):
            with self.assertRaises(TypeError):
                packages.main(argv, run_ps=fake)
            with self.assertRaises(TypeError):
                packages.main(argv, is_admin=lambda: False)
        self.assertEqual(fake.calls, [])
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_empty_run(self):
        fake, disk = fixtures.FakePs(self), fixtures.FakeDisk()
        code, printed = fixtures.run_main(packages, self.data_dir, fake, disk)
        self.assertEqual(code, 0)
        self.assertEqual(fake.outside, [])
        summary = json.loads(printed)
        written = list((self.data_dir / "work").glob("packages-*.summary.json"))
        self.assertEqual(len(written), 1)
        self.assertEqual(json.loads(written[0].read_text(encoding="utf-8")), summary)
        self.assertTrue(Path(summary["detail_file"]).is_file())
        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-packages")
        self.assertEqual([(entry["name"], entry["status"]) for entry in summary["sources"]],
                         [(name, "empty") for name in packages.SOURCES])
        names = manager_names()
        self.assertEqual(list(summary["managers"]), names)
        expected_states = {name: "not_present" for name in names}
        expected_states.update(pip="read")
        self.assertEqual({name: entry["state"] for name, entry in summary["managers"].items()},
                         expected_states)
        self.assertEqual(summary["managers"]["go"],
                         {"state": "not_present", "looked_in": [r"%USERPROFILE%\go\bin"]})
        self.assertEqual([entry for entry in summary["not_checked"]
                          if entry["reason"] == packages.NOT_READ_YET], [])
        self.assertEqual([entry for entry in summary["not_checked"]
                          if entry["what"].startswith(("go", "Go"))], [])
        self.assertEqual(summary["packages"], [])
        self.assertEqual(summary["changes"], [])
        self.assertEqual(summary["counts"], {"packages": 0, "changes": 0, "added": 0,
                                             "removed": 0, "changed": 0})
        self.assertEqual((summary["truncated"], summary["truncated_changes"]), (0, 0))
        self.assertEqual(summary["comparison"],
                         {name: "no_baseline" for name in packages.SOURCES})
        self.assertEqual(summary["baseline"]["status"], "none")
        self.assertIn("documents_folder", disk.calls)
        self.assertIn("ruby_install_locations", disk.calls)

    def test_unreadable_source(self):
        error = "Example registry error"
        fake = fixtures.FakePs(self, {"python_registrations": fixtures.failed(1, error)})
        summary = fixtures.run_summary(self, packages, self.data_dir, fake)
        self.assertEqual(source(summary, "pip_packages"),
                         {"name": "pip_packages", "status": "unreadable", "reason": error})
        self.assertEqual(summary["managers"]["pip"]["state"], "unreadable")
        self.assertIn({"what": "pip_packages", "reason": error}, summary["not_checked"])
        expected = {name: "empty" for name in packages.SOURCES}
        expected["pip_packages"] = "unreadable"
        self.assertEqual(statuses(summary), expected)

    def test_second_run_changes(self):
        first = fixtures.run_summary(
            self, packages, self.data_dir,
            fixtures.FakePs(self, fixtures.one_python([("alpha-example", "1.0"),
                                                       ("beta-example", "1.0")])))
        second = fixtures.run_summary(
            self, packages, self.data_dir,
            fixtures.FakePs(self, fixtures.one_python([("alpha-example", "2.0"),
                                                       ("gamma-example", "1.0")])),
            now=fixtures.LATER)
        self.assertEqual(first["baseline"]["status"], "none")
        self.assertEqual(second["baseline"]["status"], "compared")
        self.assertEqual(second["comparison"]["pip_packages"], "compared")
        self.assertEqual(sorted((change["name"], change["change"])
                                for change in second["changes"]),
                         [("alpha-example", "changed"), ("beta-example", "removed"),
                          ("gamma-example", "added")])
        self.assertTrue(all(change["id"].startswith("c") for change in second["changes"]))
        self.assertEqual({key: second["counts"][key] for key in ("changed", "removed",
                                                                 "added")},
                         {"changed": 1, "removed": 1, "added": 1})
        self.assertTrue(package_ids(first)["alpha-example"].startswith("k"))
        self.assertEqual(package_ids(second)["alpha-example"],
                         package_ids(first)["alpha-example"])

    def test_unreadable_keeps_items(self):
        environ = {"CARGO_HOME": fixtures.CARGO_ROOT}
        record = fixtures.CARGO_ROOT + r"\.crates.toml"
        files = {record: fixtures.crates_toml([("example-crate", "1.0.0")])}
        first = fixtures.run_summary(self, packages, self.data_dir, fixtures.FakePs(self),
                                     fixtures.FakeDisk(files), environ)
        self.assertEqual([(item["name"], item.get("from_baseline")) for item in
                          first["packages"]], [("example-crate", None)])
        broken = fixtures.FakeDisk(files, errors={("read_text", record):
                                                  PermissionError("access denied")})
        second = fixtures.run_summary(self, packages, self.data_dir, fixtures.FakePs(self),
                                      broken, environ, now=fixtures.LATER)
        self.assertEqual([(item["name"], item["version"], item.get("from_baseline"))
                          for item in second["packages"]],
                         [("example-crate", "1.0.0", True)])
        self.assertEqual(second["changes"], [])
        self.assertEqual(statuses(second)["cargo_packages"], "unreadable")
        self.assertEqual(second["comparison"]["cargo_packages"], "not_read")

    def test_detail_starts_no_job(self):
        first = fixtures.run_summary(
            self, packages, self.data_dir,
            fixtures.FakePs(self, fixtures.one_python([("alpha-example", "1.0"),
                                                       ("beta-example", "1.0")])))
        item_id = package_ids(first)["alpha-example"]
        detail = json.loads(Path(first["detail_file"]).read_text(encoding="utf-8"))
        expected = next(item for item in detail["packages"] if item["id"] == item_id)
        fake = fixtures.FakePs(self)
        code, printed = fixtures.run_main(
            packages, self.data_dir, fake,
            args=("--detail", item_id, "--detail-file", first["detail_file"]))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(printed), expected)
        code, printed = fixtures.run_main(
            packages, self.data_dir, fake,
            args=("--detail", "k999", "--detail-file", first["detail_file"]))
        self.assertEqual((code, printed), (1, ""))
        self.assertEqual(fake.calls, [])

    def test_budget_cuts_packages_first(self):
        many = [(f"example-package-{n:03}", "1.0") for n in range(600)]
        code, printed = fixtures.run_main(packages, self.data_dir,
                                          fixtures.FakePs(self, fixtures.one_python(many)))
        self.assertEqual(code, 0)
        self.assertLessEqual(len(printed.rstrip("\n")), packages.SUMMARY_MAX_CHARS)
        summary = json.loads(printed)
        self.assertEqual(summary["counts"]["packages"], len(many))
        self.assertGreater(summary["truncated"], 0)
        self.assertEqual(summary["truncated_changes"], 0)
        self.assertEqual(len(summary["packages"]) + summary["truncated"],
                         summary["counts"]["packages"])
        detail = json.loads(Path(summary["detail_file"]).read_text(encoding="utf-8"))
        self.assertEqual([item["id"] for item in summary["packages"]],
                         [item["id"] for item in detail["packages"]][:len(summary["packages"])])
        # A second run with a few changes: the packages are cut, the changes kept.
        changed = [(name, "2.0") for name, _ in many[:50]] + many[50:]
        code, printed = fixtures.run_main(packages, self.data_dir,
                                          fixtures.FakePs(self, fixtures.one_python(changed)),
                                          now=fixtures.LATER)
        self.assertEqual(code, 0)
        self.assertLessEqual(len(printed.rstrip("\n")), packages.SUMMARY_MAX_CHARS)
        second = json.loads(printed)
        self.assertEqual(second["counts"]["changes"], 50)
        self.assertEqual((len(second["changes"]), second["truncated_changes"]), (50, 0))
        self.assertGreater(second["truncated"], 0)
        self.assertEqual(len(second["packages"]) + second["truncated"], len(many))

    def test_empty_folder_is_read(self):
        environ = {"CARGO_HOME": fixtures.CARGO_ROOT}
        present = fixtures.run_summary(self, packages, self.data_dir, fixtures.FakePs(self),
                                       fixtures.FakeDisk(folders=[fixtures.CARGO_ROOT]),
                                       environ)
        cargo = present["managers"]["cargo"]
        self.assertEqual((cargo.get("state"), cargo.get("count")), ("read", 0))
        self.assertEqual(statuses(present)["cargo_packages"], "empty")
        absent = fixtures.run_summary(self, packages, self.new_data_dir(),
                                      fixtures.FakePs(self), fixtures.FakeDisk(), environ)
        self.assertEqual(absent["managers"]["cargo"],
                         {"state": "not_present", "looked_in": [fixtures.CARGO_ROOT]})

    def test_go_binaries(self):
        gobin = r"C:\Example\go-bin"
        environ = {"GOBIN": gobin}

        def disk(version):
            return fixtures.FakeDisk(binaries={
                gobin + r"\hello.exe": hello_binary(version),
                gobin + r"\legacy-tool.exe": fixtures.go_binary(
                    "example.invalid/legacy", "example.invalid/legacy", "v0.9.0", "go1.17",
                    inline=False),
                gobin + r"\not-go.exe": fixtures.not_go_binary()})

        first = fixtures.run_summary(self, packages, self.data_dir, fixtures.FakePs(self),
                                     disk("v1.2.3"), environ)
        self.assertEqual(first["managers"]["go"],
                         {"state": "read", "folder_from": "GOBIN", "count": 1,
                          "unreadable": 1, "other_files": 1})
        self.assertEqual(statuses(first)["go_binaries"], "read")
        self.assertEqual(sorted(item["name"] for item in first["packages"]),
                         ["example.invalid/hello", "legacy-tool"])
        hello = next(item for item in first["packages"]
                     if item["name"] == "example.invalid/hello")
        self.assertEqual(go_fields(hello),
                         {"name": "example.invalid/hello", "module": "example.invalid/hello",
                          "version": "v1.2.3", "go_version": "go1.22.0"})
        self.assertEqual([entry["what"] for entry in first["not_checked"]
                          if entry["what"] == "legacy-tool"], ["legacy-tool"])

        second = fixtures.run_summary(self, packages, self.data_dir, fixtures.FakePs(self),
                                      disk("v1.3.0"), environ, now=fixtures.LATER)
        self.assertEqual(second["comparison"]["go_binaries"], "compared")
        self.assertEqual([(change["name"], change["change"], change.get("module"),
                           change.get("go_version")) for change in second["changes"]],
                         [("example.invalid/hello", "changed", "example.invalid/hello",
                           "go1.22.0")])
        self.assertEqual(package_ids(second)["example.invalid/hello"],
                         package_ids(first)["example.invalid/hello"])

    def test_go_folder_from_env_file(self):
        def run(environ, files=None, binaries=None, errors=None):
            disk = fixtures.FakeDisk(files, errors=errors, binaries=binaries)
            return fixtures.run_summary(self, packages, self.new_data_dir(),
                                        fixtures.FakePs(self), disk,
                                        {"APPDATA": APPDATA, "USERPROFILE": USERPROFILE,
                                         **environ})

        def where(summary):
            go = summary["managers"]["go"]
            return (go.get("state"), go.get("folder_from"), go.get("count"),
                    sorted(item["name"] for item in summary["packages"]))

        hello = ["example.invalid/hello"]

        # GOPATH from the env file (no GOBIN or GOPATH in the environment).
        gopath_file = r"C:\Example\gopath-from-file"
        summary = run({}, files={GO_ENV_FILE: "# invented go env file\n\n"
                                               f"GOPATH={gopath_file}\n"},
                      binaries={gopath_file + r"\bin\hello.exe": hello_binary()})
        self.assertEqual(where(summary), ("read", "go env GOPATH", 1, hello))

        # GOPATH in the environment, GOBIN in the env file: the file's GOBIN wins.
        gopath_env = r"C:\Example\gopath-env"
        gobin_file = r"C:\Example\gobin-from-file"
        other = fixtures.go_binary("example.invalid/other", "example.invalid/other",
                                   "v2.0.0", "go1.22.0")
        summary = run({"GOPATH": gopath_env}, files={GO_ENV_FILE: f"GOBIN={gobin_file}\n"},
                      binaries={gobin_file + r"\hello.exe": hello_binary(),
                                gopath_env + r"\bin\other.exe": other})
        self.assertEqual(where(summary), ("read", "go env GOBIN", 1, hello))

        # A GOPATH of two entries: the first one's bin is read, one not_checked line more.
        first_entry = r"C:\Example\gopath-one"
        binaries = {first_entry + r"\bin\hello.exe": hello_binary()}
        single = run({"GOPATH": first_entry}, binaries=binaries)
        double = run({"GOPATH": first_entry + r";C:\Example\gopath-two"}, binaries=binaries)
        self.assertEqual(where(single), ("read", "GOPATH", 1, hello))
        self.assertEqual(where(double), ("read", "GOPATH", 1, hello))
        self.assertEqual(len(double["not_checked"]), len(single["not_checked"]) + 1)
        for entry in single["not_checked"]:
            self.assertIn(entry, double["not_checked"])

        # An env file that cannot be read: one not_checked line, the default folder is read.
        default_bin = {USERPROFILE + r"\go\bin\hello.exe": hello_binary()}
        without_file = run({}, binaries=default_bin)
        denied = PermissionError("access denied")
        broken = run({}, files={GO_ENV_FILE: f"GOPATH={gopath_file}\n"},
                     binaries=default_bin,
                     errors={("read_text", GO_ENV_FILE): denied,
                             ("read_range", GO_ENV_FILE): denied})
        self.assertEqual(where(without_file), ("read", "default", 1, hello))
        self.assertEqual(where(broken), ("read", "default", 1, hello))
        self.assertEqual(len(broken["not_checked"]), len(without_file["not_checked"]) + 1)
        for entry in without_file["not_checked"]:
            self.assertIn(entry, broken["not_checked"])

        # No env file and no default folder.
        summary = run({})
        self.assertEqual(summary["managers"]["go"],
                         {"state": "not_present", "looked_in": [r"%USERPROFILE%\go\bin"]})


class TestData(unittest.TestCase):
    def setUp(self):
        self.data_dir = TestContract.new_data_dir(self)
        self.copy_dir = TestContract.new_data_dir(self)
        entries, reason = packages.load_managers(packages.MANAGERS_FILE)
        self.assertIsNone(reason)
        self.entries = entries

    def run_with_managers(self, entries):
        path = fixtures.managers_copy(self.copy_dir, entries)
        with mock.patch.object(packages, "MANAGERS_FILE", path):
            return fixtures.run_summary(self, packages, self.data_dir, fixtures.FakePs(self))

    def test_managers_match(self):
        invented = {"name": "example-manager", "step": 99, "read": False}
        entries = [self.entries[0], invented, *self.entries[1:]]
        summary = self.run_with_managers(entries)
        self.assertEqual(list(summary["managers"]), [entry["name"] for entry in entries])
        self.assertEqual(summary["managers"]["example-manager"], {"state": "not_read"})
        self.assertEqual([entry for entry in summary["not_checked"]
                          if entry["what"] == "example-manager"],
                         [{"what": "example-manager", "reason": packages.NOT_READ_YET}])

    def test_broken_managers_named(self):
        summary = self.run_with_managers([*self.entries, dict(self.entries[0])])
        self.assertEqual(list(summary["managers"]), list(packages.READ_MANAGERS))
        self.assertEqual([name for name, entry in summary["managers"].items()
                          if entry["state"] == "not_read"], [])
        self.assertEqual(len([entry for entry in summary["not_checked"]
                              if entry["what"] == "managers.json"]), 1)

    def test_report_profile_matches(self):
        profile = json.loads((ROOT / "skills" / "ush-packages" / "data"
                              / "report-profile.json").read_text(encoding="utf-8"))
        fixtures.run_summary(
            self, packages, self.data_dir,
            fixtures.FakePs(self, fixtures.one_python([("alpha-example", "1.0"),
                                                       ("beta-example", "1.0")])))
        summary = fixtures.run_summary(
            self, packages, self.data_dir,
            fixtures.FakePs(self, fixtures.one_python([("alpha-example", "2.0"),
                                                       ("gamma-example", "1.0")])),
            now=fixtures.LATER)
        detail = json.loads(Path(summary["detail_file"]).read_text(encoding="utf-8"))
        self.assertEqual(set(profile["detail_sections"]), set(packages.DETAIL_SECTIONS))
        letters = {}
        for name in profile["detail_sections"]:
            self.assertIsInstance(detail[name], list, name)
            self.assertTrue(detail[name], name)
            for item in detail[name]:
                self.assertRegex(item["id"], r"^[a-z][1-9][0-9]*$")
            letters[name] = {item["id"][0] for item in detail[name]}
        self.assertEqual(set(profile["id_letters"]), set().union(*letters.values()))
        self.assertEqual(set(profile["id_letters"]), {"k", "c"})
        self.assertEqual([(entry["list"], entry["count_key"]) for entry in profile["truncated"]],
                         list(packages.CUT_LISTS))
        for entry in profile["truncated"]:
            self.assertEqual({entry["prefix"]}, letters[entry["list"]], entry["list"])
        self.assertTrue(set(profile["required_keys"]) <= set(summary))


if __name__ == "__main__":
    unittest.main()
