# From an answer to a release decision

Repo-RAG retrieves evidence and answers questions. ApplyPilot extracts structured job information for a workflow. Lens answers a different question about both systems. When behavior changes, which call changed and should we ship it?

## Follow one request

1. An entry span creates a trace ID. Python context variables let a nested retrieval or model call inherit its parent across awaits. Separate services and queue workers need explicit propagation. The [development API](RELIABILITY.md#queue-workers) supports trusted workers sharing a database.
2. An adapter wraps the SDK method once and returns the original response. This avoids a proxy, but SDK paths can change. Installed-SDK tests check all four adapters. A manual span covers other providers and stream consumption.
3. SQLite stores the span tree locally. A synchronous commit makes traces immediately inspectable and adds [measurable overhead](BENCHMARK.md). Use metadata-only capture for sensitive traffic. Identifiers still need care.
4. Scorers check the answer and resource use. Deterministic assertions catch known errors. A live judge can assess a rubric but adds model uncertainty and sends content to a provider. The offline demo uses a passing stub, so its quality signal comes from the deterministic assertion.
5. Compare the candidate with a named baseline. Inspect the failing case and child spans before releasing. Judge calls are marked separately. Token counts come from SDK usage and costs use a static rate table. Free-tier assumptions and missing prices make totals unsuitable for billing.

## A release rehearsal

Run `bash examples/check-regression.sh` with the installed CLI. Two cases pass. The script changes the arithmetic answer from 4 to five and checks the candidate exits 1. The HTML report must identify math and the comparison must exit 1. The script succeeds only when those checks pass. This is an injected pre-release defect, not a production incident.

A separate [live example](VERIFICATION.md) shows why nesting matters. ApplyPilot handled a model error and returned normally. The parent was green, while the two failed provider spans exposed the 404.

## Choosing a tool

| Use case | Consider | Reason |
|---|---|---|
| Inspect a Python call and reproduce a failure on one laptop | Lens | Local SQLite, a Python scorer API and a self-contained HTML report |
| Explore nested traces in a shared observability UI | [Langfuse](https://langfuse.com/docs/observability/overview) | Interactive inspection of latency, cost and model calls |
| Evaluate prompt and model combinations or run red-team checks | [Promptfoo](https://www.promptfoo.dev/docs/intro/) | Evaluation and adversarial testing workflows |

This comparison describes workflow fit. Only Lens was benchmarked here.
