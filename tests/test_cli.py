from lens.cli import main, _render_traces
from lens.store import Store, SpanRow

def _seed(db):
    s = Store(db)
    s.insert_run("r1", "live", "x", "2026-08-28T00:00:00+00:00", None, {})
    s.insert_span(SpanRow(
        id="root", run_id="r1", trace_id="tr1", parent_span_id=None, name="agent_loop",
        kind="function", started_at="2026-08-28T00:00:00+00:00",
        ended_at="2026-08-28T00:00:02+00:00", duration_ms=2000.0, status="ok", error=None,
        model=None, input_tokens=None, output_tokens=None, cost_usd=None,
        attributes={}, input=None, output=None))
    s.insert_span(SpanRow(
        id="llm", run_id="r1", trace_id="tr1", parent_span_id="root", name="chat.completions.create",
        kind="llm", started_at="2026-08-28T00:00:00+00:00", ended_at="2026-08-28T00:00:01+00:00",
        duration_ms=1000.0, status="ok", error=None, model="gpt-4o-mini",
        input_tokens=10, output_tokens=5, cost_usd=0.0001, attributes={}, input=None, output=None))

def test_traces_command_runs(tmp_path, capsys):
    db = str(tmp_path / "t.db"); _seed(db)
    rc = main(["traces", "--db", db])
    assert rc == 0
    out = capsys.readouterr().out
    assert "agent_loop" in out

def test_show_command_runs(tmp_path, capsys):
    db = str(tmp_path / "t.db"); _seed(db)
    rc = main(["show", "tr1", "--db", db])
    assert rc == 0
    out = capsys.readouterr().out
    assert "chat.completions.create" in out
    assert main(["show", "tr", "--db", db]) == 0
    assert main(["show", "missing", "--db", db]) == 1

def test_render_traces_returns_table(tmp_path):
    db = str(tmp_path / "t.db"); _seed(db)
    table = _render_traces(Store(db).recent_traces(10))
    assert table.row_count == 1

def test_eval_end_to_end(tmp_path, capsys):
    (tmp_path / "spec.py").write_text(
        "from lens.eval.scorers import contains\n"
        "def target(x):\n    return 'contains Snapcart here'\n"
        "scorers = [contains()]\n"
        "label = 'demo'\n")
    (tmp_path / "data.yaml").write_text("- id: c1\n  input: q\n  expected: Snapcart\n")
    db = str(tmp_path / "t.db")
    rc = main(["eval", str(tmp_path / "spec.py"), "--dataset", str(tmp_path / "data.yaml"), "--db", db])
    assert rc == 0
    assert "report:" in capsys.readouterr().out


def test_diff_gate(tmp_path):
    db = str(tmp_path / "eval.db")
    store = Store(db)
    for run in ("before", "after", "empty"):
        store.insert_run(run, "eval", "demo", "2026-01-01", None, {})
        if run != "empty":
            store.insert_eval_result(run, "math", "contains", run == "before", 0, {}, None)
    args = ["diff", "after", "before", "--db", db]
    assert main(args) == 0
    assert main(args + ["--fail-on-regression"]) == 1
    for run, code in [("before", 0), ("empty", 2), ("unknown", 2)]:
        assert main(["diff", run, "before", "--db", db, "--fail-on-regression"]) == code
