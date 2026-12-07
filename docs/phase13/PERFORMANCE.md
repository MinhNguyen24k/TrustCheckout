# Phase 13 — Performance Checks

## What was measured (and what was not)

Measured: one real call per heavy endpoint against the real
10-finding / 10-case fixture, timed with `time.perf_counter()`
around the TestClient call, in
`Backend/tests/test_performance_phase13.py`. Also measured: the
full test-suite wall time.

**Not measured, and not claimed:** throughput (requests/second),
concurrent-user behaviour, latency under load, or production
latency. No load-test tool (k6, Locust, wrk) was run. A load
test against a single-user SQLite TestClient would measure the
test harness, not the product — presenting such a number as a
system benchmark would be a fabricated result. Real load testing
belongs on the deployed PostgreSQL + Redis stack and is listed
as future work in `REPORT.md`.

## Endpoint timings (fixture data, this VM)

Recorded 2026-12-02 from `pytest tests/test_performance_phase13.py -s`
(Backend suite run; each value is one call — these are timings,
not benchmarks, and will vary run to run):

| Endpoint | Time |
| --- | --- |
| Journey funnel | 0.070 s |
| Journey sessions | 0.030 s |
| Process-mining DFG | 0.090 s |
| Process-mining variants | 0.050 s |
| Process-mining bottlenecks | 0.048 s |
| Process-mining conformance (PM4Py token replay) | 0.048 s |
| Risk compute (TRS) | 0.104 s |
| Recommendations generate (BPS) | 0.090 s |
| Report generate (management summary) | 0.090 s |
| Report export JSON | 0.024 s |
| Report export CSV | 0.021 s |
| Business overview | 0.047 s |

Slowest single call: **risk compute, 0.104 s**. Every call is
more than two orders of magnitude inside the test's 30 s upper
bound. The bound is deliberately generous: it exists to catch a
regression (an N+1 query, an unbounded PM4Py replay, a missing
index), not to assert the system is fast.

Notes on the numbers:

- The fixture is small (30 events, 10 cases, 10 findings). The
  timings say nothing about a 100,000-row import — the import
  path itself caps at `MAX_IMPORT_ROWS = 100000` and validates
  row by row, so large imports are the known scaling question,
  not the analytics endpoints.
- PM4Py conformance (token-based replay) is the expected
  hotspot on larger logs; on this fixture it is 0.048 s.
- The TestClient call includes full request/response handling
  but no real network and no PostgreSQL round-trip (SQLite file
  DB). Production numbers will differ.

## Test-suite timings (this VM)

| Suite | Result | Wall time |
| --- | --- | --- |
| Backend (`Backend/`, `pytest -q`) | 249 passed | 151.84 s (2m31s) |
| MCP (`MCP/`, `pytest -q`) | 27 passed | 91.89 s (1m31s) |
| Phase 13 tests only (E2E + security + performance) | 21 passed | ~16 s |

The suite is slow in this VM mostly because every test pays
app/test-client setup (~7 s per test in the Phase 8 notes);
the 10 slowest items in the suite are setups, not business
computations. That is a test-harness cost, not a product
latency claim — and it is why the per-endpoint timings above
are measured *inside* one test, after setup.

## Resource notes

- The demo script (`Backend/scripts/demo_scenario.py`) runs the
  whole flow in ~5 s in-process (excluding interpreter start).
- Audit evidence and uploaded CSVs are stored on local disk
  under `STORAGE_PATH`; the Phase 13 fixture produces a handful
  of small files (4 HTML snapshots, 1 CSV). No storage pressure
  was observed.
- `/tmp` in this VM is a 512 MB tmpfs: do not put test databases
  or Playwright downloads there (Phase 5/12 notes still apply).
