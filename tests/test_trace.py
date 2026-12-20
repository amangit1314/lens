import asyncio
import pytest
from lens import trace, span, configure
from lens.trace import get_tracer
from lens.store import Store

@pytest.fixture(autouse=True)
def fresh(tmp_path):
    configure(str(tmp_path / "t.db"))
    yield
    get_tracer().finalize_run()

def _store(tmp_path):
    return Store(tmp_path / "t.db")

def test_nested_spans_share_trace_and_link_parent(tmp_path):
    with span("root") as root:
        with span("child", kind="tool") as child:
            pass
    s = _store(tmp_path)
    rows = {r.name: r for r in s.spans_for_trace(root.trace_id)}
    assert rows["child"].parent_span_id == root.id
    assert rows["child"].trace_id == root.trace_id
    assert rows["child"].kind == "tool"

def test_exception_marks_span_error(tmp_path):
    with pytest.raises(ValueError):
        with span("boom") as sp:
            raise ValueError("nope")
    s = _store(tmp_path)
    row = s.spans_for_trace(sp.trace_id)[0]
    assert row.status == "error"
    assert "nope" in row.error

def test_usage_sets_cost(tmp_path):
    with span("llm-call", kind="llm") as sp:
        sp.set_model("gpt-4o-mini")
        sp.set_usage(1_000_000, 0)
    s = _store(tmp_path)
    row = s.spans_for_trace(sp.trace_id)[0]
    assert row.cost_usd == 0.15

def test_trace_decorator_sync_and_async(tmp_path):
    @trace(name="sync-fn")
    def f(): return 1

    @trace(name="async-fn", kind="function")
    async def g(): return 2

    f()
    asyncio.run(g())
    s = _store(tmp_path)
    names = {h.name for h in s.recent_traces(10)}
    assert {"sync-fn", "async-fn"} <= names

def test_unwritable_db_degrades_to_noop_not_raise(tmp_path, monkeypatch):
    import sys
    t = sys.modules["lens.trace"]
    monkeypatch.setattr(t, "_tracer", None)
    monkeypatch.setattr(t, "_tracer_broken", False)
    locked = tmp_path / "ro"
    locked.mkdir()
    locked.chmod(0o500)
    monkeypatch.setenv("LENS_DB", str(locked / "child" / "traces.db"))
    with span("x") as sp:  # must not raise into the host app
        sp.set_model("gpt-4o-mini")
        sp.set_usage(1, 2)
    assert sp.trace_id is None  # no-op span


def test_async_nesting_propagates_context(tmp_path):
    async def main():
        with span("outer") as o:
            async def inner():
                with span("inner"):
                    pass
            await inner()
            return o
    o = asyncio.run(main())
    s = _store(tmp_path)
    rows = {r.name: r for r in s.spans_for_trace(o.trace_id)}
    assert rows["inner"].parent_span_id == o.id


def test_bad_usage_cannot_mask_result_or_exception():
    with span("bad usage") as sp:
        sp.set_model("gpt-4o")
        sp.set_usage("bad", 1)
    with pytest.raises(ValueError, match="original"):
        with span("failure") as sp:
            sp.set_model("gpt-4o")
            sp.set_usage("bad", 1)
            raise ValueError("original")


def test_stream_consumption_links_children_and_records_failure(tmp_path):
    def stream():
        with span("first chunk"):
            yield "hello"
        raise RuntimeError("interrupted")

    with pytest.raises(RuntimeError, match="interrupted"):
        with span("consume") as root:
            list(stream())
    tree = _store(tmp_path).span_tree(root.trace_id)
    assert tree[0].status == "error"
    assert tree[0].children[0].name == "first chunk"
