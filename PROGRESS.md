# Milestones

## 2026-11-25 · CTest evidence collection

- Started 2026-11-25 17:06:55 +0800. Initial acceptance finished 2026-11-25 17:38:13 +0800.
- Implemented a Python standard-library CLI, a versioned JSON contract, and a C++/CTest demo. The contract declares the runner and maps exact testcase names to expected backend IDs. The CLI collects exact `CI_AUDIT_BACKEND=<id>` lines from each testcase's JUnit stdout. The demo emits the trace after the selected implementation runs.
- Built and ran the demo on macOS 27.0 arm64 with Apple Clang 21.0.0, CMake/CTest 3.31.6, and Python 3.12.5. CTest passed 2/2. Assertions confirmed that each case reported `status="run"` and contained only its own implementation's trace. A direct invocation with an unsupported backend exited 2 and emitted no trace.
- A synthetic report verified that only complete trace lines in testcase stdout are read. Separate CLI checks rejected duplicate contract keys, an unknown lane, and malformed XML with exit code 2.
- Known limits for this milestone. The runner label comes from the contract. The CLI returns observations from one XML report and has no audit verdict yet. Failure classification, shard handling, waivers, and Linux/macOS Actions validation are part of the next milestone.

To reproduce the CTest run from the project root with CMake 3.21 or later, a C++17 compiler, and Python 3:

```sh
cmake -S examples/ctest -B build
cmake --build build
ctest --test-dir build --output-on-failure --output-junit ctest.xml
python3 -m ci_test_execution_audit --contract examples/contract.json \
  --lane macos --report build/ctest.xml
```

## 2026-11-26 · Verdicts, shards, waivers, and CI

- Started 2026-11-26 17:10:25 +0800. Initial acceptance finished 2026-11-26 17:16:48 +0800.
- A case passes when CTest reports `status="run"` without a failure, error, or skip, and its `system-out` has an exact trace for the expected backend. A different or conflicting trace is a mismatch. An unconfirmed pass or absent trace produces insufficient evidence.
- Pass one `--report` per expected shard. Case IDs must be unique across all supplied reports. A missing report blocks the lane and makes unseen cases unverified. If every supplied report is readable, an absent case is classified as missing.
- A lane may add `waivers` keyed by required case ID. Each waiver specifies `outcome` (`missing` or `skipped`), a reason, and `expires_on` as a date inclusive in UTC. The audit records the original outcome and the waiver status. The CLI exits 0 for `passed` or `passed_with_waivers`, 1 for an unmet audit, and 2 for invalid input.
- The Actions matrix declares `ubuntu-24.04` and `macos-15`. It runs a separate CTest shard per backend and uploads the available reports and audit JSON. Workflow structure passed actionlint 1.7.12.
- All 16 Python regressions and both real CTest shards passed on macOS 27.0 arm64 (Apple Clang 21.0.0, Python 3.12.5, CTest 3.31.6) and Ubuntu 24.04.5 arm64 in a local container (GCC 13.3.0, Python 3.12.3, CTest 3.28.3). Both lane audits returned `passed`.
- A temporary macOS CTest project using the demo source exercised a wrong backend, an explicit skip, a forced failure with a correct trace, a CTest pass without a trace, and an absent case. The auditor returned 1 and produced the five expected outcomes. A separate `ctest -N --output-junit listing.xml` listed four tests and produced zero testcase records. The audit failed. Supplying an absent shard alongside the mixed report also failed.
- Verification scope. The workflow ran locally at the command level. GitHub-hosted execution, including the x64 Linux runner, remains unverified. The runner is declared metadata, and the caller supplies the expected report paths. The audit relies on CTest's report and traces emitted by the test implementation.

Run from the project root. Use `--lane linux` on Linux or `--lane macos` on macOS.

```sh
python3 -m unittest discover -s tests -v
cmake -S examples/ctest -B build
cmake --build build
ctest --test-dir build --output-on-failure --no-tests=error -R '^dot\.scalar$' --output-junit scalar.xml
ctest --test-dir build --output-on-failure --no-tests=error -R '^dot\.pairwise$' --output-junit pairwise.xml
python3 -m ci_test_execution_audit --contract examples/contract.json \
  --lane macos --report build/scalar.xml --report build/pairwise.xml
```

## 2026-11-27 · v0.1.0 release candidate

- Started 2026-11-27 17:00:48 +0800. Local candidate acceptance finished 2026-11-27 17:06:44 +0800.
- Added the MIT license and a README with the sharded C++ demo, a listing-only comparison, and instructions for reading and integrating the audit. All demo and regression inputs are original synthetic examples.
- Executed both README examples from fresh copies of the candidate on macOS 27.0 arm64 (Python 3.12.5 and CTest 3.31.6) and Ubuntu 24.04.5 arm64 in Colima (Python 3.12.3 and CTest 3.28.3). Each platform passed all 16 Python regressions, both CTest shards, and the end-to-end JSON assertions for the backend traces.
- On both platforms, CTest listed both registered tests in the comparison run and emitted zero testcase records. The auditor returned exit code 1, reported both required cases missing, and marked the lane failed. The workflow also passed actionlint 1.7.12.
- The runner label and expected shard paths come from CI configuration. The audit relies on fresh CTest evidence and traces from the test implementation. Consult the repository's Actions run for the GitHub-hosted verification.
