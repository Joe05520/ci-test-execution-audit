"""Audit required cases and backend traces in CTest JUnit reports."""

import argparse
from collections import defaultdict
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


IDENTIFIER = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
BACKEND_TRACE = re.compile(rf"CI_AUDIT_BACKEND=({IDENTIFIER})")
WAIVABLE_OUTCOMES = ("missing", "skipped")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def valid_name(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def validate_waivers(lane_name, waivers, required_cases):
    if not isinstance(waivers, dict):
        raise ValueError(f"lane {lane_name!r} waivers must be an object")
    for case_id, waiver in waivers.items():
        label = f"lane {lane_name!r}, waiver for {case_id!r}"
        if case_id not in required_cases:
            raise ValueError(f"{label} must refer to a required case")
        if not isinstance(waiver, dict) or waiver.keys() != {"outcome", "reason", "expires_on"}:
            raise ValueError(f"{label} must contain outcome, reason and expires_on")
        if waiver["outcome"] not in WAIVABLE_OUTCOMES:
            raise ValueError(f"{label} can only cover a missing or skipped case")
        if not valid_name(waiver["reason"]):
            raise ValueError(f"{label} must give a nonempty reason")
        expires_on = waiver["expires_on"]
        try:
            if not isinstance(expires_on, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", expires_on):
                raise ValueError
            date.fromisoformat(expires_on)
        except ValueError as error:
            raise ValueError(
                f"{label} requires a valid expires_on date in YYYY-MM-DD format"
            ) from error


def load_contract(path):
    try:
        contract = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        if not isinstance(contract, dict) or contract.keys() != {"schema_version", "lanes"}:
            raise ValueError("contract must contain schema_version and lanes")
        version = contract["schema_version"]
        if isinstance(version, bool) or version != 1:
            raise ValueError("schema_version must be the integer 1")

        lanes = contract["lanes"]
        if not isinstance(lanes, dict) or not lanes:
            raise ValueError("lanes must be a nonempty object")
        for name, lane in lanes.items():
            if not re.fullmatch(IDENTIFIER, name):
                raise ValueError(f"invalid lane name {name!r}")
            if not isinstance(lane, dict) or lane.keys() - {"waivers"} != {"runner", "required_cases"}:
                raise ValueError(f"lane {name!r} must contain runner and required_cases, with optional waivers")
            if not valid_name(lane["runner"]):
                raise ValueError(f"lane {name!r} must declare a nonempty runner name")
            cases = lane["required_cases"]
            if not isinstance(cases, dict) or not cases:
                raise ValueError(f"lane {name!r} must declare at least one required case")
            for case_id, backend in cases.items():
                if not valid_name(case_id):
                    raise ValueError(f"lane {name!r} has an invalid case ID {case_id!r}")
                if not isinstance(backend, str) or not re.fullmatch(IDENTIFIER, backend):
                    raise ValueError(f"lane {name!r}, case {case_id!r} has an invalid backend ID")
            validate_waivers(name, lane.get("waivers", {}), cases)
    except (OSError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error
    return lanes


def read_report(path):
    root = ET.parse(path).getroot()
    if root.tag not in {"testsuite", "testsuites"}:
        raise ValueError("expected a testsuite or testsuites root")

    cases = []
    for suite in root.iter("testsuite"):
        for case in suite.findall("testcase"):
            case_id = case.get("name")
            if not valid_name(case_id):
                raise ValueError("testcase requires a nonempty name without surrounding whitespace")

            backends = []
            for output in case.findall("system-out"):
                if len(output):
                    raise ValueError(f"testcase {case_id!r} has non-text system-out")
                for line in (output.text or "").splitlines():
                    match = BACKEND_TRACE.fullmatch(line)
                    if match:
                        backends.append(match.group(1))
            cases.append({
                "case_id": case_id,
                "report": str(path),
                "reported_status": case.get("status"),
                "result_elements": [
                    child.tag for child in case if child.tag in {"failure", "error", "skipped"}
                ],
                "observed_backends": backends,
            })
    return cases


def case_outcome(observations, expected_backend, reports_complete):
    if not observations:
        if reports_complete:
            return "missing", "case_absent"
        return "insufficient_evidence", "incomplete_reports"
    if len(observations) > 1:
        return "duplicate_case_id", "multiple_testcase_entries"

    observation = observations[0]
    status = observation["reported_status"]
    markers = set(observation["result_elements"])
    if status == "fail" or markers & {"failure", "error"}:
        return "failed", "test_reported_failure"
    if status in {"notrun", "disabled"} or "skipped" in markers:
        return "skipped", "test_reported_skip"
    if status != "run":
        return "insufficient_evidence", "no_confirmed_ctest_pass"
    backends = set(observation["observed_backends"])
    if not backends:
        return "insufficient_evidence", "backend_trace_absent"
    if backends != {expected_backend}:
        return "mismatched_backend", "unexpected_backend_trace"
    return "passed", "confirmed_pass_and_backend"


def audit_lane(lane_name, lane, report_paths, today):
    reports = []
    observations = []
    by_case = defaultdict(list)
    for path in report_paths:
        report = {"path": str(path)}
        reports.append(report)
        try:
            cases = read_report(path)
        except FileNotFoundError:
            report["status"] = "missing_report"
        except (OSError, ET.ParseError, LookupError, ValueError) as error:
            report.update(status="invalid_report", error=str(error))
        else:
            report.update(status="read", testcase_count=len(cases))
            observations.extend(cases)
            for case in cases:
                by_case[case["case_id"]].append(case)

    reports_complete = all(report["status"] == "read" for report in reports)
    duplicates = {
        case_id: [case["report"] for case in entries]
        for case_id, entries in by_case.items()
        if len(entries) > 1
    }
    blocked = not reports_complete or bool(duplicates)
    applied_waiver = False
    results = {}
    for case_id, expected_backend in lane["required_cases"].items():
        outcome, reason = case_outcome(by_case[case_id], expected_backend, reports_complete)
        result = {"outcome": outcome, "reason": reason}
        results[case_id] = result
        waiver = lane.get("waivers", {}).get(case_id)
        if waiver and waiver["outcome"] == outcome:
            active = today <= date.fromisoformat(waiver["expires_on"])
            result["waiver"] = {**waiver, "status": "applied" if active else "expired"}
            if active:
                applied_waiver = True
                continue
        if outcome != "passed":
            blocked = True

    if any(report["status"] == "invalid_report" for report in reports):
        verdict, exit_code = "invalid_input", 2
    elif blocked:
        verdict, exit_code = "failed", 1
    else:
        verdict, exit_code = "passed_with_waivers" if applied_waiver else "passed", 0
    return {
        "lane": lane_name,
        "declared_runner": lane["runner"],
        "audit_date_utc": today.isoformat(),
        "required_cases": lane["required_cases"],
        "reports": reports,
        "observations": observations,
        "duplicate_case_ids": duplicates,
        "case_results": results,
        "verdict": verdict,
    }, exit_code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--lane", required=True, help="lane name from the contract")
    parser.add_argument(
        "--report", required=True, action="append", type=Path,
        help="expected CTest JUnit report path (repeat for each shard)",
    )
    args = parser.parse_args(argv)

    try:
        lanes = load_contract(args.contract)
        if args.lane not in lanes:
            raise ValueError(f"lane {args.lane!r} is absent from {args.contract}")
        if len({path.resolve() for path in args.report}) != len(args.report):
            raise ValueError("each --report must refer to a distinct path")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")

    evidence, exit_code = audit_lane(
        args.lane, lanes[args.lane], args.report, datetime.now(timezone.utc).date(),
    )
    print(json.dumps(evidence, indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
