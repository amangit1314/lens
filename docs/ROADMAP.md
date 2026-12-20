# Lens release tracker

[Issues](https://github.com/amangit1314/lens/issues) · [Milestones](https://github.com/amangit1314/lens/milestones) · [CI runs](https://github.com/amangit1314/lens/actions)

## 0.1.0 · Reproducible release

| Work | Evidence | State |
|---|---|---|
| Trace two real applications with payload capture off | [Groq probes and model error](VERIFICATION.md) | Verified locally |
| Measure synchronous SQLite overhead | [Benchmark and methodology](BENCHMARK.md) | Verified locally |
| Block a known wrong answer before release | [Executable demo](../examples/check-regression.sh) | Verified locally |
| Verify the installed wheel on hosted runners | [Checks](../.github/workflows/checks.yml) | Pending hosted CI |
| Publish a versioned artifact | [Releases](https://github.com/amangit1314/lens/releases) | Pending public install check |

## Next reliability work

- **Judge reliability.** Reject malformed verdicts, including string booleans and scores outside 0–1. Compare a fixed rubric against human labels and report disagreements separately from provider errors.
- **Streaming coverage.** Test early cancellation and late provider errors for sync and async streams. Verify consumption duration and token counts where available.
- **Cross-process context.** Demonstrate parent-child linkage between a request and a queue worker with concurrent jobs, including missing or malformed context.

For each change, record a reproduction and acceptance test in an issue. Link the pull request and close the issue with a test run, measurement or release link. The first release records prior local work retrospectively.
