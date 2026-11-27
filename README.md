# CI Test Execution Audit

Audit whether a CI lane ran its required CTest cases and exercised the expected implementation for each one. The Python CLI compares CTest JUnit reports with a JSON contract and emits a JSON verdict with case-level evidence.

## Run the demo

You need Python 3 (tested with 3.12), CMake and CTest 3.26 or newer, a C++17 compiler, and a build tool such as Make. The CLI uses only the Python standard library. From a fresh checkout on Linux or macOS, run:

```sh
case "$(uname -s)" in
  Linux) lane=linux ;;
  Darwin) lane=macos ;;
esac

python3 -m unittest discover -s tests -v
cmake -S examples/ctest -B build
cmake --build build
ctest --test-dir build --output-on-failure --no-tests=error -R '^dot\.scalar$' --output-junit scalar.xml
ctest --test-dir build --output-on-failure --no-tests=error -R '^dot\.pairwise$' --output-junit pairwise.xml
python3 -m ci_test_execution_audit --contract examples/contract.json \
  --lane "$lane" --report build/scalar.xml --report build/pairwise.xml > build/audit.json
cat build/audit.json
```

Both cases should report `passed`, and the overall verdict should be `passed` with exit code 0. The demo runs separate scalar and pairwise dot-product implementations on fixed synthetic vectors. Each test emits its backend trace after calling its implementation and checks the result before exiting.

To see how the audit handles a CTest listing, keep the same shell and replace the two execution reports with a listing-only report:

```sh
ctest --test-dir build -N --output-junit listing.xml
audit_exit=0
python3 -m ci_test_execution_audit --contract examples/contract.json \
  --lane "$lane" --report build/listing.xml > build/listing-audit.json || audit_exit=$?
cat build/listing-audit.json
test "$audit_exit" -eq 1
```

The listing shows both registered tests. The audit should return `failed` with both required cases marked `missing`.

## Use it in CI

1. Declare the runner label and required cases for each lane in a version 1 contract. Map each exact CTest testcase name to its required backend ID. Start with the [example contract](examples/contract.json) and the [JSON schema](contract.schema.json).
2. Emit a complete line such as `CI_AUDIT_BACKEND=scalar` from the executed backend path. The auditor reads the line from that testcase's JUnit `system-out`. Backend IDs begin with an ASCII letter or digit and may also contain underscores, dots, and hyphens.
3. Generate a fresh CTest JUnit file per shard. Pass one `--report` per expected shard, including its path when the file is absent. Use distinct paths and unique testcase names across the reports.
4. Run the auditor after CTest, even when a shard fails, so the audit can preserve partial evidence. [The GitHub Actions workflow](.github/workflows/audit.yml) runs this pattern on Ubuntu and macOS and uploads the available JUnit files and JSON verdict for each lane.

## Read the verdict

| Exit | Verdict | Meaning |
| --- | --- | --- |
| 0 | `passed` or `passed_with_waivers` | Each required case has a confirmed pass and matching trace, or an active waiver for its observed outcome. |
| 1 | `failed` | At least one case or report requirement is unmet, or a testcase name is duplicated. |
| 2 | `invalid_input` or CLI error | A report is unreadable or malformed, or the arguments or contract are invalid. Argument and contract errors go to stderr. |

A confirmed pass requires CTest status `run`, no failure, error, or skip marker, and one distinct backend ID matching the contract. With readable reports, an absent testcase is `missing`. With an absent or invalid shard, an unseen testcase has `insufficient_evidence`. A testcase without a confirmed CTest pass or backend trace can also have `insufficient_evidence`. The JSON includes report status, recorded CTest status, observed backend IDs, duplicate IDs, and case results.

Optional lane-level `waivers` map a required case name to an `outcome` of `missing` or `skipped`, a nonempty `reason`, and an `expires_on` date in `YYYY-MM-DD` format. A waiver applies through that date in UTC. The result retains the original outcome and records whether the waiver applied or expired. Missing or invalid reports, duplicate IDs, failures, backend mismatches, and insufficient evidence still block the lane.

The auditor uses the runner label declared in the contract and the expected report paths supplied by the caller. Its conclusions depend on fresh reports and traces emitted by the actual test code. The XML reader targets CTest's JUnit format. See the [milestone log](PROGRESS.md) for the verification scope.

## License

[MIT](LICENSE). The C++ demo and regression fixtures use original synthetic examples.
