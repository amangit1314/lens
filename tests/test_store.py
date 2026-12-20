import json
from lens.store import Store, SpanRow

def make_store(tmp_path):
    return Store(tmp_path / "t.db")

def test_run_roundtrip(tmp_path):
    s = make_store(tmp_path)
    s.insert_run("r1", "eval", "repo-rag", "2026-08-28T00:00:00+00:00", "abc123", {"k": 1})
    s.finalize_run("r1", "2026-08-28T00:01:00+00:00")
    run = s.get_run("r1")
    assert run.label == "repo-rag"
    assert run.ended_at == "2026-08-28T00:01:00+00:00"
    assert run.meta == {"k": 1}

def _span(**kw):
    base = dict(id="s1", run_id="r1", trace_id="tr1", parent_span_id=None,
               name="root", kind="function", started_at="2026-08-28T00:00:00+00:00",
               ended_at="2026-08-28T00:00:01+00:00", duration_ms=1000.0, status="ok",
               error=None, model=None, input_tokens=None, output_tokens=None,
               cost_usd=None, attributes={}, input=None, output=None)
    base.update(kw)
    return SpanRow(**base)

def test_span_duplicate_id_skipped(tmp_path):
    s = make_store(tmp_path)
    s.insert_run("r1", "live", "x", "2026-08-28T00:00:00+00:00", None, {})
    s.insert_span(_span())
    s.insert_span(_span(name="changed"))  # same id, must not raise
    rows = s.spans_for_trace("tr1")
    assert len(rows) == 1 and rows[0].name == "root"

def test_span_tree_nesting(tmp_path):
    s = make_store(tmp_path)
    s.insert_run("r1", "live", "x", "2026-08-28T00:00:00+00:00", None, {})
    s.insert_span(_span(id="root", parent_span_id=None))
    s.insert_span(_span(id="child", parent_span_id="root", kind="llm",
                        model="gpt-4o-mini", input_tokens=10, output_tokens=5, cost_usd=0.001))
    tree = s.span_tree("tr1")
    assert len(tree) == 1
    assert tree[0].id == "root"
    assert [c.id for c in tree[0].children] == ["child"]

def test_recent_traces_rollup(tmp_path):
    s = make_store(tmp_path)
    s.insert_run("r1", "live", "x", "2026-08-28T00:00:00+00:00", None, {})
    s.insert_span(_span(id="root"))
    s.insert_span(_span(id="c", parent_span_id="root", cost_usd=0.002))
    heads = s.recent_traces(10)
    assert len(heads) == 1
    assert heads[0].span_count == 2
    assert abs(heads[0].cost_usd - 0.002) < 1e-9

def test_large_payload_roundtrips_without_crash(tmp_path, monkeypatch):
    monkeypatch.setenv("LENS_MAX_PAYLOAD", "200")
    s = make_store(tmp_path)
    s.insert_run("r1", "live", "x", "2026-08-28T00:00:00+00:00", None, {})
    big = [{"role": "user", "content": "x" * 5000}]
    s.insert_span(_span(id="s1", input=big, output="y" * 5000))
    rows = s.spans_for_trace("tr1")  # must not raise JSONDecodeError
    assert len(rows) == 1
    assert rows[0].input["_lens_truncated"] is True
    assert "x" in rows[0].input["preview"]


def test_corrupt_payload_row_is_tolerated(tmp_path):
    s = make_store(tmp_path)
    s.insert_run("r1", "live", "x", "2026-08-28T00:00:00+00:00", None, {})
    s.insert_span(_span(id="s1"))
    s._conn.execute("UPDATE spans SET input_json='{\"unterminated' WHERE id='s1'")
    s._conn.commit()
    rows = s.spans_for_trace("tr1")
    assert rows[0].input == '{"unterminated'


def test_writes_from_multiple_threads_all_land(tmp_path):
    import threading
    s = make_store(tmp_path)
    s.insert_run("r1", "live", "x", "2026-08-28T00:00:00+00:00", None, {})
    errors = []

    def w(i):
        try:
            s.insert_span(_span(id=f"s{i}", parent_span_id=None))
        except Exception as e:  # pragma: no cover
            errors.append(repr(e))

    ts = [threading.Thread(target=w, args=(i,)) for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert errors == []
    assert len(s.spans_for_trace("tr1")) == 8


def test_two_scorers_same_name_both_persist(tmp_path):
    s = make_store(tmp_path)
    s.insert_run("r1", "eval", "d", "2026-08-28T00:00:00+00:00", None, {})
    s.insert_eval_result("r1", "c1", "llm_judge", True, 0.9, {"rubric": "a"}, "tr1", scorer_index=0)
    s.insert_eval_result("r1", "c1", "llm_judge", False, 0.1, {"rubric": "b"}, "tr1", scorer_index=1)
    rows = s.eval_results("r1")
    assert len(rows) == 2
    assert {r.detail["rubric"] for r in rows} == {"a", "b"}


def test_latest_eval_run_filters_by_label_and_time(tmp_path):
    s = make_store(tmp_path)
    s.insert_run("old", "eval", "repo-rag", "2026-08-27T00:00:00+00:00", None, {})
    s.insert_run("other", "eval", "applypilot", "2026-08-27T12:00:00+00:00", None, {})
    prev = s.latest_eval_run("repo-rag", before="2026-08-28T00:00:00+00:00")
    assert prev.id == "old"


def test_recent_traces_cost_excludes_judge_spans(tmp_path):
    # N4: `lens traces` and report.html disagreed on a trace's cost because only
    # report.py excluded judge-span spend. recent_traces now matches it.
    s = make_store(tmp_path)
    s.insert_run("r1", "eval", "x", "2026-08-28T00:00:00+00:00", None, {})
    s.insert_span(_span(id="root", cost_usd=0.01))
    s.insert_span(_span(id="judge", parent_span_id="root", cost_usd=0.05,
                        attributes={"lens.is_judge": True}))
    heads = s.recent_traces(10)
    assert abs(heads[0].cost_usd - 0.01) < 1e-9


def test_recent_traces_picks_case_root_not_judge_root(tmp_path):
    # N3: a case trace can have two parentless spans (the case root, and a judge
    # span force-attached to the same trace_id after the case span closes) —
    # `LIMIT 1` with no ordering/filter picked whichever row SQLite returned first.
    s = make_store(tmp_path)
    s.insert_run("r1", "eval", "x", "2026-08-28T00:00:00+00:00", None, {})
    s.insert_span(_span(id="case-root", parent_span_id=None, name="agent_loop",
                        started_at="2026-08-28T00:00:00+00:00"))
    s.insert_span(_span(id="judge-root", trace_id="tr1", parent_span_id=None,
                        name="llm_judge", started_at="2026-08-28T00:00:05+00:00",
                        attributes={"lens.is_judge": True}))
    heads = s.recent_traces(10)
    assert heads[0].name == "agent_loop"


def test_insert_eval_result_does_not_raise_on_db_error(tmp_path):
    # N7: insert_span/finalize_run already degrade gracefully on a DB error;
    # insert_eval_result was the one writer that didn't.
    s = make_store(tmp_path)
    s.insert_run("r1", "eval", "x", "2026-08-28T00:00:00+00:00", None, {})
    s._conn.close()
    s.insert_eval_result("r1", "c1", "contains", True, 1.0, {}, "tr1")  # must not raise


def test_dump_truncation_never_exceeds_limit_even_with_heavy_escaping(tmp_path, monkeypatch):
    # N5: a fixed preview slice could re-escape past LENS_MAX_PAYLOAD (quotes/
    # backslashes double on re-encoding) — the soft bound is now a hard one.
    monkeypatch.setenv("LENS_MAX_PAYLOAD", "100")
    from lens.store import _dump
    pathological = json.dumps("\\" * 500)  # worst case: every char re-escapes
    out = _dump(pathological)
    assert len(out) <= 100
    json.loads(out)  # still valid JSON
