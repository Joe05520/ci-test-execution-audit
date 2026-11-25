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
