# Lens release tracker

[Issues](https://github.com/amangit1314/lens/issues) · [Milestones](https://github.com/amangit1314/lens/milestones) · [CI runs](https://github.com/amangit1314/lens/actions)

## 0.1.0 · Reproducible release

| Work | Evidence | State |
|---|---|---|
| [#1](https://github.com/amangit1314/lens/issues/1) Trace two real applications with payload capture off | [Groq probes and model error](VERIFICATION.md) | Verified locally |
| [#2](https://github.com/amangit1314/lens/issues/2) Measure synchronous SQLite overhead | [Benchmark and methodology](BENCHMARK.md) | Verified locally |
| [#3](https://github.com/amangit1314/lens/issues/3) Block a known wrong answer before release | [Executable demo](../examples/check-regression.sh) | Verified locally |
| Verify the installed wheel on hosted runners | [Checks](https://github.com/amangit1314/lens/actions) | Pending hosted CI |
| [#4](https://github.com/amangit1314/lens/issues/4) Publish a versioned artifact | [Releases](https://github.com/amangit1314/lens/releases) | Source install verified, wheel in draft |

## Next reliability work

- [#5](https://github.com/amangit1314/lens/issues/5) **Judge reliability.** Reject malformed verdicts, including string booleans and scores outside 0–1. Compare a fixed rubric against human labels and report disagreements separately from provider errors.
- [#6](https://github.com/amangit1314/lens/issues/6) **Streaming coverage.** Test early cancellation and late provider errors for sync and async streams. Verify consumption duration and token counts where available.
- [#7](https://github.com/amangit1314/lens/issues/7) **Cross-process context.** Demonstrate parent-child linkage between a request and a queue worker with concurrent jobs, including missing or malformed context.

For each change, record a reproduction and acceptance test in an issue. Link the pull request and close the issue with a test run, measurement or release link. The first release records prior local work retrospectively.
