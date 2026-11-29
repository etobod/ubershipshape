import importlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-advice.fixtures")
advice = load("ush-advice", "advice")
check_report = load("ush-common", "check_report")

CONTRACT = ROOT / "skills" / "ush-advice" / "references" / "summary-contract.md"
LISTS = ("updates", "exploited", "firmware", "issues")  # the contract's comparison keys


def contract_section(heading):
    """The text of ``## <heading>`` of summary-contract.md, up to the next ``## ``."""
    text = CONTRACT.read_text(encoding="utf-8")
    return text.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]


def first_cell_names(text):
    """The backticked names in the first cell of each row of the first table in
    ``text`` (header and separator rows left out)."""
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


def statuses(summary):
    return {entry["name"]: entry["status"] for entry in summary["sources"]}


def whats(summary):
    return [entry["what"] for entry in summary["not_checked"]]


def not_checked_for(summary, what):
    return [entry for entry in summary["not_checked"] if entry["what"] == what]


def by_title(items, title):
    [item] = [item for item in items if item["title"] == title]
    return item


class AdviceTest(unittest.TestCase):
    def setUp(self):
        self.data_dir = self.new_dir()

    def new_dir(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).absolute()

    def run_summary(self, findings=None, data_dir=None, now=fixtures.NOW, answers=None,
                    **search):
        """A run that must succeed, with a findings file of ``findings`` when it is not
        None (``search``: ``left_out`` and ``statuses`` of ``write_findings``); returns
        ``(summary, printed text, fake run_ps)``."""
        args = []
        if findings is not None:
            args = ["--findings", fixtures.write_findings(advice, self.new_dir(), findings,
                                                          **search)]
        fake = fixtures.FakeRunPs(answers)
        code, printed, err = fixtures.run_main(advice, data_dir or self.data_dir, fake,
                                               args, now)
        self.assertEqual(code, 0, err)
        return json.loads(printed), printed, fake


class TestContract(AdviceTest):
    def test_empty_run(self):
        summary, _, fake = self.run_summary()
        self.assertEqual(fake.calls, list(fixtures.JOB_NAMES))
        stamp = fixtures.NOW.strftime("%Y%m%d-%H%M%S")
        summary_file = self.data_dir / "work" / f"advice-{stamp}.summary.json"
        self.assertEqual(fixtures.read_json(summary_file), summary)
        self.assertTrue(Path(summary["detail_file"]).is_file())

        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-advice")
        names = first_cell_names(contract_section("Sources"))
        self.assertEqual([entry["name"] for entry in summary["sources"]], names)
        self.assertEqual(statuses(summary), dict.fromkeys(names, "empty"))
        self.assertCountEqual(whats(summary),
                              ["job os_version", "job firmware", "web search", "packages"])
        self.assertEqual([summary[name] for name in LISTS], [None] * len(LISTS))
        self.assertEqual(summary["comparison"], dict.fromkeys(LISTS, "not_read"))
        self.assertEqual((summary["baseline"]["status"], summary["baseline"]["saved"]),
                         ("none", False))
        self.assertFalse((self.data_dir / "state" / "ush-advice.json").exists())

    def test_unreadable_source(self):
        failure = "Invented hotfix failure"
        summary, _, _ = self.run_summary(answers={"hotfixes": (1, failure)})
        [entry] = [entry for entry in summary["sources"] if entry["name"] == "hotfixes"]
        self.assertEqual((entry["status"], entry["reason"]), ("unreadable", failure))
        [note] = [entry for entry in summary["not_checked"] if "hotfixes" in entry["what"]]
        self.assertEqual(note["what"], "job hotfixes")
        self.assertIsNone(summary["machine"]["hotfixes"])
        self.assertEqual(statuses(summary), {"os_version": "empty", "hotfixes": "unreadable",
                                             "firmware": "empty"})

    def test_findings_all_read(self):
        summary, _, _ = self.run_summary(findings=[])
        self.assertEqual([summary[name] for name in LISTS], [[]] * len(LISTS))
        self.assertEqual([what for what in whats(summary)
                          if what == "web search" or what.startswith("search ")], [])
        self.assertIs(summary["baseline"]["saved"], True)
        self.assertTrue((self.data_dir / "state" / "ush-advice.json").is_file())
        self.assertEqual(summary["comparison"], dict.fromkeys(LISTS, "no_baseline"))

    def test_missing_search_is_null(self):
        summary, _, _ = self.run_summary(findings=[], left_out=["kev"])
        [kev] = [entry for entry in summary["searches"] if entry["name"] == "kev"]
        self.assertEqual(kev["status"], "missing")
        self.assertEqual(len(not_checked_for(summary, "search kev")), 1)
        self.assertIsNone(summary["exploited"])
        self.assertEqual(summary["issues"], [])

    def two_runs(self):
        """The first run with issue A, the second with A and B; returns the second."""
        first, second = fixtures.issue(1), fixtures.issue(2)
        self.run_summary(findings=[first])
        summary, _, _ = self.run_summary(findings=[first, second], now=fixtures.LATER)
        return summary, first["title"], second["title"]

    def test_second_run_marks_new(self):
        summary, title_a, title_b = self.two_runs()
        self.assertEqual(summary["comparison"]["issues"], "compared")
        self.assertIs(by_title(summary["issues"], title_b)["new"], True)
        self.assertIs(by_title(summary["issues"], title_a)["new"], False)

    def test_detail_starts_no_job(self):
        summary, _, title_b = self.two_runs()
        item_b = by_title(summary["issues"], title_b)
        detail = fixtures.read_json(summary["detail_file"])
        fake = fixtures.no_jobs()
        code, printed, _ = fixtures.run_main(
            advice, self.data_dir, fake,
            ["--detail", item_b["id"], "--detail-file", summary["detail_file"]])
        self.assertEqual(code, 0)
        [expected] = [item for item in detail["issues"] if item["id"] == item_b["id"]]
        self.assertEqual(json.loads(printed), expected)
        self.assertEqual(expected["title"], title_b)
        unknown = "i" + str(len(detail["issues"]) + 1)
        code, _, _ = fixtures.run_main(
            advice, self.data_dir, fake,
            ["--detail", unknown, "--detail-file", summary["detail_file"]])
        self.assertEqual(code, 1)
        self.assertEqual(fake.calls, [])

    def test_bad_findings_stop(self):
        broken = fixtures.issue(1)
        del broken["title"]
        path = fixtures.write_findings(advice, self.new_dir(), [broken])
        fake = fixtures.no_jobs()
        code, _, _ = fixtures.run_main(advice, self.data_dir, fake, ["--findings", path])
        self.assertEqual(code, 2)
        self.assertEqual(fake.calls, [])
        self.assertFalse((self.data_dir / "work").exists())
        self.assertFalse((self.data_dir / "state").exists())

    def test_budget_cuts_issues_first(self):
        findings = ([fixtures.update(), fixtures.exploited()]
                    + [fixtures.issue(number) for number in range(1, 21)])
        whole, printed, _ = self.run_summary(findings=findings, data_dir=self.new_dir())
        self.assertIsInstance(whole["exploited"], list)
        self.assertTrue(whole["exploited"])
        self.assertEqual(whole["truncated"], 0)
        budget = len(printed.rstrip("\n")) - 200

        with mock.patch.object(advice, "SUMMARY_MAX_CHARS", budget):
            summary, printed, _ = self.run_summary(findings=findings)
        self.assertLessEqual(len(printed.rstrip("\n")), budget)
        detail = fixtures.read_json(summary["detail_file"])
        self.assertGreater(summary["truncated"], 0)
        self.assertEqual(len(summary["issues"]) + summary["truncated"], len(detail["issues"]))
        self.assertEqual(len(not_checked_for(summary, "issues cut from the summary")), 1)
        for name in ("exploited", "updates", "firmware"):
            self.assertEqual(summary[name], whole[name], name)


DATA = ROOT / "skills" / "ush-advice" / "data"
PROFILE = DATA / "report-profile.json"


class TestData(AdviceTest):
    def setUp(self):
        super().setUp()
        self.products = fixtures.read_json(advice.PRODUCTS_FILE)["products"]
        self.sources = fixtures.read_json(advice.SOURCES_FILE)["sources"]

    def machine_of(self, row):
        summary, _, _ = self.run_summary(answers={"os_version": [row]})
        return summary["machine"]

    def test_products_clean(self):
        version, architecture = "INVENTED9", "INVENTEDARCH"
        self.assertNotIn(f"{version}|{architecture}", self.products)
        machine = self.machine_of(fixtures.os_row(display_version=version,
                                                  architecture=architecture))
        self.assertIsNone(machine["product"])
        self.assertIn(advice.PRODUCTS_FILE.name, machine["product_reason"])

    def test_products_match(self):
        key, name = next(iter(self.products.items()))
        version, architecture = key.split("|")
        self.assertNotEqual(version.lower(), version)
        machine = self.machine_of(fixtures.os_row(display_version=version.lower(),
                                                  architecture=architecture))
        self.assertEqual((machine["product"], machine["product_reason"]), (name, None))

    def listed_of(self, hosts):
        """``listed`` of one issue per host, in order, with every search read."""
        findings = [fixtures.issue(number, host=host) for number, host in enumerate(hosts, 1)]
        summary, _, _ = self.run_summary(findings=findings)
        return [item["listed"] for item in summary["issues"]]

    def test_sources_clean(self):
        domains = [domain for source in self.sources for domain in source["domains"]]
        near = "near" + domains[0]  # ends with a listed domain, no dot before it
        self.assertFalse(any(near.endswith("." + domain) for domain in domains))
        self.assertNotIn(fixtures.HOST, domains)
        self.assertEqual(self.listed_of([fixtures.HOST, near]), [False, False])

    def test_sources_match(self):
        domain = self.sources[0]["domains"][0]
        self.assertEqual(self.listed_of([domain, "invented." + domain]), [True, True])

    def test_broken_products_stops(self):
        broken = self.new_dir() / advice.PRODUCTS_FILE.name
        broken.write_text(json.dumps({"products": {}}), encoding="utf-8")
        fake = fixtures.no_jobs()
        with mock.patch.object(advice, "PRODUCTS_FILE", broken):
            code, _, _ = fixtures.run_main(advice, self.data_dir, fake)
        self.assertEqual(code, 2)
        self.assertEqual(fake.calls, [])
        self.assertFalse((self.data_dir / "work").exists())
        self.assertFalse((self.data_dir / "state").exists())

    def test_report_profile_matches(self):
        profile = fixtures.read_json(PROFILE)
        query = "Invented search " + r"Z:\Invented\notes.txt"
        findings = [fixtures.update(), fixtures.exploited(), fixtures.firmware(),
                    fixtures.issue(1, query=query)]
        summary, _, _ = self.run_summary(findings=findings)
        detail = fixtures.read_json(summary["detail_file"])
        self.assertTrue(summary["query_warnings"])

        self.assertEqual(set(profile["detail_sections"]), set(advice.DETAIL_SECTIONS))
        for section in profile["detail_sections"]:
            self.assertIn(section, detail)
        seen = {item["id"][0] for name in LISTS for item in summary[name]}
        self.assertEqual(len(seen), len(LISTS))
        self.assertLessEqual(seen, set(profile["id_letters"]))
        for path in profile["required_lists"]:
            self.assertIsInstance(check_report.dotted(summary, path), list, path)
        for key in profile["required_keys"]:
            self.assertIn(key, summary)
        keys = fixtures.keys_at_any_depth([summary, detail])
        for key in profile["path_keys"] + profile["id_keys"]:
            self.assertIn(key, keys)
        for cut in profile["truncated"]:
            self.assertIn(cut["list"], summary)
            self.assertIsInstance(summary.get(cut["count_key"]), int, cut["count_key"])


if __name__ == "__main__":
    unittest.main()
