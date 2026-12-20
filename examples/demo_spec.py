"""Runnable demo: a fake 'model' so the example needs no API key.

Run:  LENS_JUDGE=stub lens eval examples/demo_spec.py --dataset examples/demo_dataset.yaml
"""
from lens import span
from lens.eval.scorers import contains, llm_judge, latency_under

label = "demo"


def target(prompt: str) -> str:
    with span("fake-llm", kind="llm") as sp:
        sp.set_model("gpt-4o-mini")
        sp.set_usage(20, 5)
        if "2 + 2" in prompt:
            return "4"
        return "hello, world"


scorers = [contains(), llm_judge("The answer directly addresses the prompt."), latency_under(5000)]
