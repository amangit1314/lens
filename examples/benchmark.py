"""Paired, warm, single-thread benchmark of one SQLite-backed span."""
import os
import platform
import statistics
import tempfile
from pathlib import Path
from time import perf_counter_ns

import lens


def target():
    return "four"


def traced():
    with lens.span("math", kind="llm") as sp:
        sp.set_model("gpt-4o-mini")
        sp.set_input("2 + 2")
        sp.set_usage(5, 1)
        answer = target()
        sp.set_output(answer)
        return answer


def measure(fn):
    start = perf_counter_ns()
    result = fn()
    elapsed = perf_counter_ns() - start
    assert result == "four"
    return elapsed / 1000


def main():
    print(platform.system(), platform.machine(), platform.python_version(), lens.__version__)
    with tempfile.TemporaryDirectory() as folder:
        for capture in ("0", "1"):
            os.environ["LENS_CAPTURE_PAYLOADS"] = capture
            tracer = lens.configure(str(Path(folder) / f"{capture}.db"))
            for _ in range(100):
                traced()
            samples = {target: [], traced: []}
            for i in range(2000):
                for fn in ((target, traced) if i % 2 else (traced, target)):
                    samples[fn].append(measure(fn))
            tracer.finalize_run()
            assert len(tracer.store.recent_traces(2101)) == 2100
            for fn, times in samples.items():
                print(f"capture={capture} {fn.__name__} p50={statistics.median(times):.3f} "
                      f"p95={sorted(times)[1899]:.3f} us")


if __name__ == "__main__":
    main()
