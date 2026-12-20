# Lens

[![Lens checks](https://github.com/amangit1314/lens/actions/workflows/checks.yml/badge.svg)](https://github.com/amangit1314/lens/actions/workflows/checks.yml) · [Release notes and checksum](https://github.com/amangit1314/lens/releases/tag/v0.1.0)

Trace Python model calls to SQLite and compare evaluations before a release. In the [offline demo](examples/check-regression.sh), one wrong answer drops the pass rate from 2/2 to 1/2. Lens names the failing case and exits 1.

[Engineering decisions and alternatives](docs/ENGINEERING.md) · [Benchmark](docs/BENCHMARK.md) · [Live traces](docs/VERIFICATION.md) · [Roadmap](docs/ROADMAP.md)

Development on main includes [stream tracing, worker handoff and stricter judge validation](docs/RELIABILITY.md). The 0.1.0 release below predates those features.

## Install Lens 0.1.0

```bash
python -m pip install https://github.com/amangit1314/lens/releases/download/v0.1.0/lens-0.1.0-py3-none-any.whl
lens --help
```

Use Python 3.11 or later. To check the download manually, compare the wheel with SHA256SUMS on the release page.

## Try it offline

Use Python 3.11+ and uv from this checkout. The demo runs in a temporary directory with synthetic inputs and a stub judge. It verifies that the HTML report identifies the deliberately broken math case.

```bash
uv sync --locked --all-extras
uv run bash examples/check-regression.sh
uv run --locked --all-extras pytest -q
uv build --wheel
```

## Install in another project

Copy the 0.1.0 wheel from the release page to the other project's `vendor/` folder. Run one of these commands in that project.

```bash
python -m pip install vendor/lens-0.1.0-py3-none-any.whl
# For uv projects with a lockfile
uv add ./vendor/lens-0.1.0-py3-none-any.whl
```

Keep the wheel with the consumer's source and include it in container builds before dependency installation. For upgrades, build a new version, replace the wheel reference and refresh the lockfile. Use the provider SDK already installed in your application.

## Control stored data

Set `LENS_CAPTURE_PAYLOADS=0` before creating the tracer to omit inputs, outputs, exception text, custom attributes, run metadata and scorer details from new SQLite writes. Names, labels, case IDs, model IDs, usage, status, timings and the judge marker remain. Use non-sensitive identifiers. The setting leaves existing data and provider requests unchanged. A live judge receives evaluation content.

By default Lens stores payloads under `.lens/traces.db` in the working directory. Set `LENS_DB` to share a database across processes. Use synthetic data for demos and review reports before sharing.

## Trace

```python
import lens
lens.instrument_openai()           # every chat.completions.create is now a span
# Select the matching adapter at startup. Other options include
# lens.instrument_anthropic()  # messages.create
# lens.instrument_groq()       # chat.completions.create
# lens.instrument_gemini()     # google-genai generate_content

@lens.trace(name="agent_loop")
def run(question): ...

with lens.span("retrieval", kind="retrieval"):
    docs = search(question)
```

```bash
lens traces                        # recent traces: spans, latency, cost
lens show <trace_id> --full        # span tree with prompts/responses
```

### Other providers and streaming

Use a manual span for REST, local models or other SDKs. Place it around the consuming loop to include streaming latency and errors. Automatic SDK spans can end when the stream is returned. They do not collect streamed tokens. Use the same pattern with `async for` in async code.

```python
def collect(chunks, model):
    with lens.span("generate", kind="llm") as sp:
        sp.set_model(model)
        text = "".join(chunks)
        sp.set_output(text)
        return text
```

For API handlers and workers, decorate each sync or async request function with `@lens.trace`. Initialize the adapter in each worker process.

## Eval

`dataset.yaml`:
```yaml
- id: kotlin
  input: "Has Aman used Kotlin?"
  expected: "Snapcart"
```

`eval_spec.py`:
```python
from lens.eval.scorers import contains, llm_judge, latency_under

def target(q: str) -> str:
    return my_agent.answer(q)

scorers = [contains(), llm_judge("Answer is grounded and cites a repo."), latency_under(20000)]
label = "repo-rag"
```

```bash
export GROQ_API_KEY=...            # judge model (or LENS_JUDGE=stub to skip)
lens eval eval_spec.py --dataset dataset.yaml
# -> report-xxxxxxxx.html with pass rate, latency, cost, and a diff vs the last run
```

## CI

`lens eval` prints a full run ID and exits 1 for failed cases. Use the same database and stable case IDs across runs. To compare two saved runs use the current ID first.

```bash
lens diff "$CURRENT_ID" "$BASELINE_ID" --fail-on-regression
```

Exit 1 indicates a newly failing case, judge score drop of at least 0.1, or latency or cost increase of at least 20%. Short timings can be noisy. Exit 2 indicates missing runs or incompatible labels, case IDs or scorers. Without the flag, a valid comparison is informational.
