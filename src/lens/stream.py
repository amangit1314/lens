"""Explicit consumption spans. The caller owns the underlying SDK stream."""
from contextlib import contextmanager

from .trace import span


@contextmanager
def stream(name, chunks, *, model=None, usage=None):
    """Yield a sync or async iterator. usage(chunk) may return cumulative token counts."""
    finished = False
    with span(name, kind="llm") as sp:
        if model is not None:
            sp.set_model(model)

        def observe(chunk):
            if usage is not None:
                try:
                    counts = usage(chunk)
                    if counts is not None:
                        sp.set_usage(*counts)
                except Exception:
                    # A changed provider payload must never drop a chunk.
                    sp.set_attribute("lens.usage_error", True)
            return chunk

        def sync_chunks():
            nonlocal finished
            for chunk in chunks:
                yield observe(chunk)
            finished = True

        async def async_chunks():
            nonlocal finished
            async for chunk in chunks:
                yield observe(chunk)
            finished = True

        try:
            yield async_chunks() if hasattr(chunks, "__aiter__") else sync_chunks()
        finally:
            sp.set_attribute("lens.stream_complete", finished)
