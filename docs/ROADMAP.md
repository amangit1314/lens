# Lens release tracker

[Issues](https://github.com/amangit1314/lens/issues) · [Milestones](https://github.com/amangit1314/lens/milestones) · [CI runs](https://github.com/amangit1314/lens/actions)

## 0.1.0 · Reproducible release

| Work | Evidence | State |
|---|---|---|
| [#1](https://github.com/amangit1314/lens/issues/1) Trace two real applications with payload capture off | [Groq probes and model error](VERIFICATION.md) | Verified locally |
| [#2](https://github.com/amangit1314/lens/issues/2) Measure synchronous SQLite overhead | [Benchmark and methodology](BENCHMARK.md) | Verified locally |
| [#3](https://github.com/amangit1314/lens/issues/3) Block a known wrong answer before release | [Executable demo](../examples/check-regression.sh) | Verified locally |
| Verify the installed wheel on hosted runners | [Checks](https://github.com/amangit1314/lens/actions/runs/50617800402) | All six jobs passed |
| [#4](https://github.com/amangit1314/lens/issues/4) Publish a versioned artifact | [Releases](https://github.com/amangit1314/lens/releases/tag/v0.1.0) | Published and verified with pip |

## Reliability on main

[PR #8](https://github.com/amangit1314/lens/pull/8) merged after 97 tests passed locally on Python 3.11, 3.12 and 3.15. These changes are on the development branch for 0.2.0 and are outside the 0.1.0 wheel.

| Issue | Progress | Evidence |
|---|---|---|
| [#5 Judge reliability](https://github.com/amangit1314/lens/issues/5) | Strict validation and live calibration complete. | [10 human-labeled cases](RELIABILITY.md#independent-human-labels) |
| [#6 Stream consumption](https://github.com/amangit1314/lens/issues/6) | Closed | [Eight stream tests](../tests/test_stream.py) |
| [#7 Worker context](https://github.com/amangit1314/lens/issues/7) | Closed | [Process handoff and invalid inputs](../tests/test_worker.py) |

For each change, record a reproduction and acceptance test in an issue. Link the pull request and close the issue with a test run, measurement or release link. The first release records prior local work retrospectively.
