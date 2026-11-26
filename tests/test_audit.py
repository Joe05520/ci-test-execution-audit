import json
from datetime import date
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from ci_test_execution_audit import audit_lane


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def testcase(name="dot.scalar", status="run", stdout="CI_AUDIT_BACKEND=scalar", marker=None):
    element = ET.Element("testcase", name=name)
    if status is not None:
        element.set("status", status)
    if marker:
        ET.SubElement(element, marker)
    ET.SubElement(element, "system-out").text = stdout
    return element


class AuditTests(unittest.TestCase):
    def setUp(self):
        temporary_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_dir.cleanup)
        self.directory = Path(temporary_dir.name)
        self.contract_path = self.directory / "contract.json"
        self.lane = {"runner": "synthetic-runner", "required_cases": {"dot.scalar": "scalar"}}

    def write_report(self, filename, *cases):
        suite = ET.Element("testsuite", tests=str(len(cases)))
        suite.extend(cases)
        path = self.directory / filename
        ET.ElementTree(suite).write(path, encoding="utf-8")
        return path

    def run_audit(self, *reports):
        self.contract_path.write_text(
            json.dumps({"schema_version": 1, "lanes": {"demo": self.lane}}), encoding="utf-8",
        )
        command = [
            sys.executable, "-m", "ci_test_execution_audit",
            "--lane", "demo", "--contract", str(self.contract_path),
        ]
        for report in reports:
            command.extend(["--report", str(report)])
        return subprocess.run(command, cwd=PROJECT_ROOT, capture_output=True, text=True)

    def assert_case(self, result, code, outcome, reason):
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        audit = json.loads(result.stdout)
        case = audit["case_results"]["dot.scalar"]
        self.assertEqual((case["outcome"], case["reason"]), (outcome, reason))
        return audit

    def test_passes_with_disjoint_shards(self):
        self.lane["required_cases"]["dot.pairwise"] = "pairwise"
        scalar = self.write_report(
            "scalar.xml", testcase(stdout="CI_AUDIT_BACKEND=scalar\nCI_AUDIT_BACKEND=scalar"),
        )
        pairwise = self.write_report(
            "pairwise.xml", testcase("dot.pairwise", stdout="CI_AUDIT_BACKEND=pairwise"),
        )
        audit = self.assert_case(
            self.run_audit(scalar, pairwise), 0, "passed", "confirmed_pass_and_backend",
        )
        self.assertEqual(audit["verdict"], "passed")
        self.assertEqual(audit["case_results"]["dot.pairwise"]["outcome"], "passed")
        self.assertEqual(audit["declared_runner"], "synthetic-runner")
        self.assertEqual([case["report"] for case in audit["observations"]], [str(scalar), str(pairwise)])

    def test_missing_case_in_readable_report(self):
        report = self.write_report("empty.xml")
        self.assert_case(self.run_audit(report), 1, "missing", "case_absent")

    def test_missing_report_blocks_an_otherwise_passing_lane(self):
        report = self.write_report("scalar.xml", testcase())
        missing = self.directory / "absent.xml"
        audit = self.assert_case(
            self.run_audit(report, missing), 1, "passed", "confirmed_pass_and_backend",
        )
        self.assertEqual(audit["verdict"], "failed")
        self.assertEqual(audit["reports"][1], {"path": str(missing), "status": "missing_report"})

    def test_missing_report_leaves_an_unseen_case_unverified(self):
        self.lane["waivers"] = {"dot.scalar": {
            "outcome": "missing", "reason": "Temporary shard migration", "expires_on": "9999-12-31",
        }}
        missing = self.directory / "absent.xml"
        audit = self.assert_case(
            self.run_audit(missing), 1, "insufficient_evidence", "incomplete_reports",
        )
        self.assertNotIn("waiver", audit["case_results"]["dot.scalar"])

    def test_invalid_report_returns_input_error_with_other_evidence(self):
        report = self.write_report("scalar.xml", testcase())
        malformed = self.directory / "broken.xml"
        malformed.write_text("<testsuite>", encoding="utf-8")
        audit = self.assert_case(
            self.run_audit(report, malformed), 2, "passed", "confirmed_pass_and_backend",
        )
        self.assertEqual(audit["verdict"], "invalid_input")
        self.assertEqual(audit["reports"][1]["status"], "invalid_report")
        self.assertTrue(audit["reports"][1]["error"])

    def test_skip_and_disabled_are_distinct_from_pass(self):
        for status, marker in [("notrun", "skipped"), ("disabled", None), ("run", "skipped")]:
            with self.subTest(status=status, marker=marker):
                report = self.write_report("skip.xml", testcase(status=status, marker=marker))
                self.assert_case(self.run_audit(report), 1, "skipped", "test_reported_skip")

    def test_failure_with_correct_trace_still_fails(self):
        for status, marker in [("fail", None), ("run", "failure"), ("notrun", "error")]:
            with self.subTest(status=status, marker=marker):
                report = self.write_report("fail.xml", testcase(status=status, marker=marker))
                self.assert_case(self.run_audit(report), 1, "failed", "test_reported_failure")

    def test_existing_case_with_no_ctest_pass_status_is_insufficient(self):
        for status in (None, "unknown"):
            with self.subTest(status=status):
                report = self.write_report("unconfirmed.xml", testcase(status=status))
                self.assert_case(
                    self.run_audit(report), 1, "insufficient_evidence", "no_confirmed_ctest_pass",
                )

    def test_trace_must_be_a_complete_line_in_this_cases_stdout(self):
        case = testcase(stdout="prefix CI_AUDIT_BACKEND=scalar\nCI_AUDIT_BACKEND=scalar extra")
        ET.SubElement(case, "system-err").text = "CI_AUDIT_BACKEND=scalar"
        suite_stdout = ET.Element("system-out")
        suite_stdout.text = "CI_AUDIT_BACKEND=scalar"
        report = self.write_report("scope.xml", case, testcase("unrelated"), suite_stdout)
        self.assert_case(self.run_audit(report), 1, "insufficient_evidence", "backend_trace_absent")

    def test_wrong_and_conflicting_backend_traces_fail(self):
        for traces in ("CI_AUDIT_BACKEND=pairwise", "CI_AUDIT_BACKEND=scalar\nCI_AUDIT_BACKEND=pairwise"):
            with self.subTest(traces=traces):
                report = self.write_report("wrong.xml", testcase(stdout=traces))
                self.assert_case(
                    self.run_audit(report), 1, "mismatched_backend", "unexpected_backend_trace",
                )

    def test_duplicate_required_id_across_shards_blocks_any_result(self):
        first = self.write_report("first.xml", testcase())
        second = self.write_report("second.xml", testcase(status="fail", marker="failure"))
        audit = self.assert_case(
            self.run_audit(first, second), 1, "duplicate_case_id", "multiple_testcase_entries",
        )
        self.assertEqual(audit["duplicate_case_ids"], {"dot.scalar": [str(first), str(second)]})

    def test_duplicate_extra_id_in_one_report_blocks_lane(self):
        report = self.write_report("dup.xml", testcase(), testcase("extra"), testcase("extra"))
        audit = self.assert_case(self.run_audit(report), 1, "passed", "confirmed_pass_and_backend")
        self.assertEqual(audit["duplicate_case_ids"], {"extra": [str(report), str(report)]})
        self.assertEqual(audit["verdict"], "failed")

    def test_waiver_boundary_is_inclusive_and_only_waives_the_named_outcome(self):
        self.lane["waivers"] = {"dot.scalar": {
            "outcome": "skipped", "reason": "Runner capability temporarily unavailable",
            "expires_on": "2026-11-26",
        }}
        skipped = self.write_report("skip.xml", testcase(status="disabled"))
        empty = self.write_report("empty.xml")
        for report, today, verdict, waiver_status, code in [
            (skipped, date(2026, 11, 26), "passed_with_waivers", "applied", 0),
            (skipped, date(2026, 11, 27), "failed", "expired", 1),
            (empty, date(2026, 11, 26), "failed", None, 1),
        ]:
            with self.subTest(report=report.name, today=today):
                audit, exit_code = audit_lane("demo", self.lane, [report], today)
                self.assertEqual((audit["verdict"], exit_code), (verdict, code))
                result = audit["case_results"]["dot.scalar"]
                self.assertEqual(result.get("waiver", {}).get("status"), waiver_status)

    def test_waiver_can_cover_a_case_missing_from_a_readable_report(self):
        self.lane["waivers"] = {"dot.scalar": {
            "outcome": "missing", "reason": "Temporary platform omission", "expires_on": "9999-12-31",
        }}
        report = self.write_report("empty.xml")
        audit = self.assert_case(self.run_audit(report), 0, "missing", "case_absent")
        self.assertEqual(audit["verdict"], "passed_with_waivers")
        self.assertEqual(audit["case_results"]["dot.scalar"]["waiver"]["status"], "applied")

    def test_invalid_waivers_are_input_errors(self):
        report = self.write_report("ok.xml", testcase())
        valid = {"outcome": "skipped", "reason": "Temporary omission", "expires_on": "2026-11-26"}
        for case, waiver, error in [
            ("unrequired", valid, "must refer to a required case"),
            ("dot.scalar", {**valid, "outcome": "failed"}, "only cover a missing or skipped case"),
            ("dot.scalar", {**valid, "reason": " "}, "must give a nonempty reason"),
            ("dot.scalar", {**valid, "expires_on": "2026-02-30"}, "requires a valid expires_on"),
        ]:
            with self.subTest(case=case, waiver=waiver):
                self.lane["waivers"] = {case: waiver}
                result = self.run_audit(report)
                self.assertEqual(result.returncode, 2)
                self.assertIn(error, result.stderr)

    def test_repeated_report_path_is_an_input_error(self):
        report = self.write_report("scalar.xml", testcase())
        result = self.run_audit(report, report)
        self.assertEqual(result.returncode, 2)
        self.assertIn("each --report must refer to a distinct path", result.stderr)


if __name__ == "__main__":
    unittest.main()
