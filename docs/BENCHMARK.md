# Measuring local tracing overhead

What does one span add to a tiny function? Run `python examples/benchmark.py` after installing the wheel. The script checks every return value and verifies all 2,100 traces per mode reached SQLite.

| Payload capture | Function | Median µs | p95 µs |
|---|---|---:|---:|
| Off | Bare | 0.084 | 0.167 |
| Off | Traced | 89.062 | 137.000 |
| On | Bare | 0.084 | 0.167 |
| On | Traced | 89.230 | 142.584 |

One local run on macOS arm64, CPython 3.11.18, Lens 0.1.0. Each mode uses a fresh temporary database, 100 warm-up calls and 2,000 timed pairs. The pair order alternates. The timer covers a synchronous call, including span creation, model and usage metadata, pricing, serialization if enabled and a SQLite WAL commit. The p95 uses nearest rank.

The median added time was roughly 89 µs. Tiny payloads gave similar results in both modes. Choose capture based on data sensitivity. This run excludes startup, network traffic, concurrent writers and large responses. It cannot establish a production latency budget or a difference between the modes.
