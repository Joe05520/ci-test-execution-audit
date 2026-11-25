"""Collect case-level execution evidence from a CTest JUnit XML report."""

import argparse
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


IDENTIFIER = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
BACKEND_TRACE = re.compile(rf"CI_AUDIT_BACKEND=({IDENTIFIER})")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def valid_name(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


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
            if not isinstance(lane, dict) or lane.keys() != {"runner", "required_cases"}:
                raise ValueError(f"lane {name!r} must contain runner and required_cases")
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
    except (OSError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error
    return lanes


def read_report(path):
    try:
        root = ET.parse(path).getroot()
        if root.tag not in {"testsuite", "testsuites"}:
            raise ValueError("expected a testsuite or testsuites root")

        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        cases = []
        for suite in suites:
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
                    "reported_status": case.get("status"),
                    "result_elements": [
                        child.tag for child in case if child.tag in {"failure", "error", "skipped"}
                    ],
                    "observed_backends": backends,
                })
    except (OSError, ET.ParseError, LookupError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error
    return cases


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--lane", required=True, help="lane name from the contract")
    parser.add_argument("--report", required=True, type=Path, help="CTest JUnit report")
    args = parser.parse_args(argv)

    try:
        lanes = load_contract(args.contract)
        if args.lane not in lanes:
            raise ValueError(f"lane {args.lane!r} is absent from {args.contract}")
        observations = read_report(args.report)
    except ValueError as error:
        parser.exit(2, f"{parser.prog}: {error}\n")

    lane = lanes[args.lane]
    evidence = {
        "lane": args.lane,
        "declared_runner": lane["runner"],
        "required_cases": lane["required_cases"],
        "report": str(args.report),
        "observations": observations,
    }
    print(json.dumps(evidence, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
