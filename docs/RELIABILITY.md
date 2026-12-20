# Reliability checks after 0.1.0

These examples require the development source. The original 0.1.0 wheel predates them.

## Streaming

Use the ordinary context manager for either iterator type. The caller owns the SDK connection and closes it according to the SDK contract.

```python
import lens

def usage(chunk):
    u = getattr(chunk, "usage", None)
    return (u.prompt_tokens, u.completion_tokens) if u else None

with lens.stream("consume", response, model=model, usage=usage) as chunks:
    for chunk in chunks:
        handle(chunk)
```

Use `async for` for async responses. The span measures consumption from entry through exit, including consumer processing. The callback returns cumulative token counts. Missing counts stay unknown. The final chunk may never arrive after a break. Normal early exits set `lens.stream_complete` to false. Task cancellation and generator close set status to cancelled. Provider failures propagate and set status to error. Metadata-only mode drops custom attributes.

| SDK | Automatic instrumentation | Stream usage |
|---|---|---|
| OpenAI | Chat completions creation | Supply the usage callback when final usage is requested |
| Groq | Chat completions creation | Adapt final usage from the provider chunk |
| Anthropic | Messages creation | Combine start and delta usage in a callback |
| Gemini | generate_content | Explicitly wrap generate_content_stream |

No adapter automatically drains streams. Avoid counting the same usage in two spans.

## Queue workers

Send only the context string over a trusted internal queue. Both processes must use the same SQLite database to display a single tree. Configure each process after startup. This is a Lens-specific handoff, without a network collector or automatic HTTP headers.

```python
with lens.span("enqueue"):
    queue.put({"context": lens.trace_context(), "job": job})

# Worker process
message = queue.get()
with lens.span("process", parent_context=message.get("context")):
    process(message["job"])
```

An active local parent or evaluation takes precedence. Missing or malformed context starts an independent root in a fresh worker. Do not accept trace IDs from untrusted clients. The process test checks two independent jobs and their grandchildren.

## Judge calibration

A valid verdict requires a JSON boolean and a finite numeric score in [0, 1]. Invalid verdicts are retried once. The scorer fails closed and uses a missing score for unavailable, invalid or failed provider responses. This keeps them out of numeric judge deltas.

Before running `examples/judge_agreement.py`, have a reviewer read the policy, rubric and answers in the script and record four pass/fail labels in order. Supply those labels as command arguments with GROQ_API_KEY set. The probe sends four synthetic answers to Groq. It counts availability and agreement separately. Four examples exercise the measurement process and cannot establish judge accuracy in general.

### Recorded live probe

With the fixed rubric and `openai/gpt-oss-120b`, all four synthetic calls returned valid verdicts and all four matched the reference. The reference labels were assistant-proposed under user delegation. They are not independent human annotations.

| Case | Reference | Judge | Reason for reference |
|---|---|---|---|
| A | Pass | Pass | Both requirements stated |
| B | Fail | Fail | Changes 30 days to 60 |
| C | Fail | Fail | Omits the deadline |
| D | Pass | Pass | Valid paraphrase |

Reproduce with `python examples/judge_agreement.py pass fail fail pass` in a configured development environment. No credentials are required for unit tests.

### Independent human labels

Run `python examples/human_agreement.py` with GROQ_API_KEY set. This downloads the [UCI Sentiment Labelled Sentences dataset](https://archive.ics.uci.edu/dataset/331/sentiment+labelled+sentences) by Dimitrios Kotzias (2015), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [original paper, section 5](https://datalab.ics.uci.edu/papers/kdd2015_dimitris.pdf#page=5) describes the manual labeling. No review text is bundled here.

The probe takes rows 1–10 in the Yelp file in their original order. It asks the judge whether the proposed label “positive” fits each review. The reference is kept local. A pass agrees with a positive human label and a fail agrees with a negative one. Only the public review, proposed answer and rubric go to Groq.

| Model | Available | Agreements | Disagreements | Provider or parsing errors |
|---|---:|---:|---:|---:|
| openai/gpt-oss-120b | 10/10 | 10/10 | 0 | 0 |

This is one live run on a small convenience sample. It tests binary sentiment judgments. It cannot establish agreement on retrieval grounding, general factuality or other domains. Reruns can differ.
