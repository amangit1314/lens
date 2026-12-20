from pathlib import Path
import pytest
from lens.store import Store, SpanRow
from lens.eval.report import render_report, diff_runs

def _seed_run(s: Store, run_id, label, started, results):
    s.insert_run(run_id, "eval", label, started, "sha1", {})
    s.finalize_run(run_id, started)
    for i, row in enumerate(results):
        case_id, scorer, passed, score = row
        s.insert_eval_result(run_id, case_id, scorer, passed, score, {},
                             f"tr-{run_id}-{case_id}", scorer_index=i)

def _seed_span(s, run_id, trace_id, *, dur_ms, cost=0.0, model="gpt-4o-mini",
               output="the model said hello", name="case"):
    s.insert_span(SpanRow(
        id=f"{trace_id}-root", run_id=run_id, trace_id=trace_id, parent_span_id=None,
        name=name, kind="function", started_at="2026-08-28T00:00:00+00:00",
        ended_at="2026-08-28T00:00:01+00:00", duration_ms=dur_ms, status="ok", error=None,
        model=model, input_tokens=10, output_tokens=5, cost_usd=cost,
        attributes={}, input=[{"role": "user", "content": "hi there"}], output=output))

def test_render_report_is_self_contained(tmp_path):
    s = Store(tmp_path / "t.db")
    _seed_run(s, "r1", "demo", "2026-08-28T00:00:00+00:00", [
        ("c1", "contains", True, 1.0), ("c1", "llm_judge", True, 0.9),
        ("c2", "contains", False, 0.0),
    ])
    _seed_span(s, "r1", "tr-r1-c1", dur_ms=120.0, cost=0.002, output="c1 model output text")
    _seed_span(s, "r1", "tr-r1-c2", dur_ms=90.0, cost=0.001, output="c2 model output text")
    out = render_report("r1", store=s, out_path=tmp_path / "report.html")
    html = out.read_text()
    assert "<style>" in html
    assert "src=\"http" not in html and "href=\"http" not in html  # no external assets
    assert "demo" in html
    assert "<b>50%</b>pass rate" in html  # real pass-rate tile, not the p50 literal
    assert "c1 model output text" in html  # per-case output rendered
    assert "models: <code>gpt-4o-mini</code>" in html  # header model list


def test_report_shows_latency_and_cost_deltas(tmp_path):
    s = Store(tmp_path / "t.db")
    _seed_run(s, "old", "demo", "2026-08-27T00:00:00+00:00", [("c1", "contains", True, 1.0)])
    _seed_span(s, "old", "tr-old-c1", dur_ms=100.0, cost=0.001)
    _seed_run(s, "new", "demo", "2026-08-28T00:00:00+00:00", [("c1", "contains", True, 1.0)])
    _seed_span(s, "new", "tr-new-c1", dur_ms=200.0, cost=0.003)  # +100% latency, +200% cost

    d = diff_runs("new", "old", store=s)
    assert d.latency_deltas["c1"] == pytest.approx(1.0)
    assert d.cost_deltas["c1"] == pytest.approx(2.0)
    assert d.regressed is True

    html = render_report("new", store=s, out_path=tmp_path / "r.html").read_text()
    assert "Latency deltas" in html and "c1 +100%" in html
    assert "Cost deltas" in html and "c1 +200%" in html

def test_diff_detects_regression(tmp_path):
    s = Store(tmp_path / "t.db")
    _seed_run(s, "old", "demo", "2026-08-27T00:00:00+00:00", [
        ("c1", "contains", True, 1.0), ("c2", "contains", True, 1.0)])
    _seed_run(s, "new", "demo", "2026-08-28T00:00:00+00:00", [
        ("c1", "contains", True, 1.0), ("c2", "contains", False, 0.0)])
    d = diff_runs("new", "old", store=s)
    assert d.newly_failing == ["c2"]
    assert d.regressed is True

def test_diff_score_delta(tmp_path):
    s = Store(tmp_path / "t.db")
    _seed_run(s, "old", "demo", "2026-08-27T00:00:00+00:00", [("c1", "llm_judge", True, 0.9)])
    _seed_run(s, "new", "demo", "2026-08-28T00:00:00+00:00", [("c1", "llm_judge", True, 0.5)])
    d = diff_runs("new", "old", store=s)
    assert d.score_deltas["c1"] == pytest.approx(-0.4)


def test_diff_escapes_case_ids(tmp_path):
    store = Store(tmp_path / "t.db")
    for run, passed in [("a", True), ("b", False)]:
        _seed_run(store, run, "demo", run, [("<tag>", "llm_judge", passed, float(passed))])
    report = render_report("b", store=store, out_path=tmp_path / "report.html").read_text()
    assert "Newly failing: &lt;tag&gt;" in report
    assert "<tag>" not in report
