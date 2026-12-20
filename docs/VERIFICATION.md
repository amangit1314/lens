# Lens 0.1.0 local release checks

On 2026-12-20 a clean Python 3.12 environment loaded the wheel from site-packages. Both probes used synthetic input, temporary SQLite stores and LENS_CAPTURE_PAYLOADS=0. Only the consumer source modules and their required dependencies were loaded. No GitHub lookup, application submission or full agent workflow ran.

| Consumer entry point | Parent span | Groq child duration | Input / output tokens | Result |
|---|---|---:|---:|---|
| repo-rag GroqLLMClient.chat | manual smoke span | 686 ms | 85 / 47 | correct arithmetic |
| ApplyPilot extract_job | decorated extract_job | 596 ms | 281 / 115 | parsed job title |

Both successful requests used openai/gpt-oss-120b. ApplyPilot first received HTTP 404 for llama-3.3-70b-versatile. Lens recorded both failed attempts as error children. The extractor handled the error, so its parent completed normally. The successful retry used a process-only GROQ_MODEL override. Review model availability before relying on the default.

These are individual measurements. Run `bash examples/check-regression.sh` with the installed CLI to reproduce the offline check. The two synthetic cases should pass initially. Changing the arithmetic answer should produce one failure and identify math in the HTML report.

## Distribution

The final artifact is `lens-0.1.0-py3-none-any.whl` with SHA-256 `d04fb94809ba9dea71906e19ba3f0b950b7bdc22eefcdcaeb70bd83465f73505`. The live probes preceded the final CLI lookup, dataset validation and report escaping fixes. The clean Python 3.11 wheel demo passed after those fixes.

Both consumers now use a relative wheel path inside their own repository. The lockfiles passed `uv lock --check` and dry-run sync resolved each local wheel. Include each vendor file in its consumer commit. Do not stage raw databases, generated reports or local agent links.

All 74 Lens tests passed locally on Python 3.11, 3.12 and 3.15, including the four installed SDK patch checks. Both bundled wheels matched the final artifact byte for byte. ApplyPilot's isolated tracing test passed with database fixtures disabled. Docker builds and full consumer suites were not run.

## Public release

[Six hosted jobs](https://github.com/amangit1314/lens/actions/runs/50617800402) verified the pinned release and development source on Python 3.11, 3.12 and 3.15. Each job built and installed a wheel outside the checkout.

[Version 0.1.0](https://github.com/amangit1314/lens/releases/tag/v0.1.0) points to commit `ca43b5f4f0b405f1bd8af0f12e50d270ecbf1945`. The anonymous download matched SHA256SUMS and the original local digest. Two fresh Python 3.12 environments installed the wheel from its public URL. Both reported 0.1.0, passed the 2/2 baseline and detected the injected math failure at 1/2. The evaluation and the regression gate each exited 1 as expected.
