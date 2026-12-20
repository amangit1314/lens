import asyncio
import time

import pytest

import lens


@pytest.fixture
def store(tmp_path):
    return lens.configure(str(tmp_path / "streams.db")).store


def recorded(store):
    assert lens.current_span() is None
    return store.spans_for_trace(store.recent_traces(1)[0].trace_id)[0]


def test_sync_stream(store):
    chunks = [object(), object()]
    with lens.stream("model", chunks, usage=lambda c: (8, 3) if c is chunks[-1] else None) as it:
        assert next(it) is chunks[0]
        assert not store.recent_traces(1)
        time.sleep(0.01)
        assert list(it) == chunks[1:]
    row = recorded(store)
    assert row.duration_ms >= 9 and row.attributes["lens.stream_complete"]
    assert (row.input_tokens, row.output_tokens) == (8, 3)


def test_sync_partial_and_usage_failure(store):
    with lens.stream("model", [1, 2], usage=lambda c: c.usage) as it:
        assert next(it) == 1
    row = recorded(store)
    assert row.attributes == {"lens.stream_complete": False, "lens.usage_error": True}


def test_sync_provider_error(store):
    def chunks():
        yield 1
        raise RuntimeError("late")

    with pytest.raises(RuntimeError, match="late"):
        with lens.stream("model", chunks()) as it:
            list(it)
    assert recorded(store).status == "error"


@pytest.mark.parametrize("mode", ["complete", "break", "error", "cancel"])
def test_async_stream(store, mode):
    async def chunks():
        yield 1
        if mode == "error":
            raise RuntimeError("late")
        if mode == "cancel":
            raise asyncio.CancelledError
        yield 2

    async def consume():
        seen = []
        with lens.stream("model", chunks(), usage=lambda c: (4, c)) as it:
            async for item in it:
                seen.append(item)
                if mode == "break":
                    break
        assert seen == ([1] if mode == "break" else [1, 2])

    if mode in ("error", "cancel"):
        with pytest.raises(RuntimeError if mode == "error" else asyncio.CancelledError):
            asyncio.run(consume())
    else:
        asyncio.run(consume())
    row = recorded(store)
    assert row.status == {"cancel": "cancelled", "error": "error"}.get(mode, "ok")
    assert row.attributes["lens.stream_complete"] is (mode == "complete")
    assert row.output_tokens == (2 if mode == "complete" else 1)


def test_sync_consumer_close(store):
    def consumer():
        with lens.stream("model", [1, 2]) as chunks:
            yield from chunks

    iterator = consumer()
    assert next(iterator) == 1
    iterator.close()
    assert recorded(store).status == "cancelled"
