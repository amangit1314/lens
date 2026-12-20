import pytest
from lens.eval.dataset import Case
from lens.eval.spec import EvalSpec
from lens.eval.scorers import contains, llm_judge
from lens.eval.judge import set_judge, StubJudge, JudgeResult
from lens.eval.runner import run_eval
from lens.store import Store
from lens import span
from pathlib import Path

def test_run_eval_scores_and_persists(tmp_path):
    set_judge(StubJudge(JudgeResult(1.0, True, "ok")))
    db = str(tmp_path / "t.db")

    def target(x: str) -> str:
        with span("retrieval", kind="retrieval"):
            pass
        return "answer mentions Snapcart"

    spec = EvalSpec(target=target, scorers=[contains(), llm_judge("grounded")],
                    label="demo", path=Path("demo.py"))
    cases = [
        Case(id="c1", input="q1", expected="Snapcart"),
        Case(id="c2", input="q2", expected="Verse"),  # contains() will fail
    ]
    summary = run_eval(spec, cases, db_path=db)
    assert summary.total == 2
    assert summary.passed == 1
    assert summary.pass_rate == 0.5

    s = Store(db)
    rows = s.eval_results(summary.run_id)
    # 2 cases x 2 scorers = 4 rows
    assert len(rows) == 4
    c1 = {r.scorer: r for r in rows if r.case_id == "c1"}
    assert c1["contains"].passed and c1["llm_judge"].passed
    # case span captures input/output so the report can show them
    case_span = next(sp for sp in s.spans_for_trace(c1["contains"].trace_id)
                     if sp.name == "case:c1")
    assert case_span.input == "q1"
    assert case_span.output == "answer mentions Snapcart"

def test_target_exception_is_isolated(tmp_path):
    set_judge(StubJudge(JudgeResult(1.0, True, "ok")))
    def target(x): raise RuntimeError("boom")
    spec = EvalSpec(target=target, scorers=[contains()], label="demo", path=Path("d.py"))
    summary = run_eval(spec, [Case(id="c", input="q", expected="x")], db_path=str(tmp_path/"t.db"))
    assert summary.passed == 0
    assert summary.total == 1

class _SpanJudge:
    """Judge that emits a real costed span flagged is_judge (like GroqJudge)."""
    def score(self, *, input, output, rubric):
        from lens.trace import span as _span
        from lens.schema import ATTR_IS_JUDGE
        with _span("judge", kind="llm") as sp:
            sp.set_attribute(ATTR_IS_JUDGE, True)
            sp.set_model("gpt-4o")
            sp.set_usage(1_000_000, 0)  # $2.50
            sp.set_output({"score": 1.0, "passed": True, "reasoning": "ok"})  # like GroqJudge
        return JudgeResult(1.0, True, "ok")


def test_two_judge_rubrics_both_persist(tmp_path):
    set_judge(StubJudge(JudgeResult(0.2, False, "meh")))
    spec = EvalSpec(target=lambda x: "out",
                    scorers=[llm_judge("rubric a"), llm_judge("rubric b")],
                    label="d", path=Path("d.py"))
    summary = run_eval(spec, [Case(id="c1", input="q")], db_path=str(tmp_path / "t.db"))
    rows = [r for r in Store(str(tmp_path / "t.db")).eval_results(summary.run_id)
            if r.case_id == "c1"]
    assert len(rows) == 2
    assert {r.detail["rubric"] for r in rows} == {"rubric a", "rubric b"}


def test_scorer_exception_does_not_abort_run(tmp_path):
    set_judge(StubJudge(JudgeResult(1.0, True, "ok")))

    def boom_scorer(ctx):
        raise RuntimeError("groq 429")
    boom_scorer.name = "boom"

    spec = EvalSpec(target=lambda x: "out", scorers=[boom_scorer, contains()],
                    label="d", path=Path("d.py"))
    cases = [Case(id="c1", input="q", expected="out"),
             Case(id="c2", input="q", expected="out")]
    summary = run_eval(spec, cases, db_path=str(tmp_path / "t.db"))
    assert summary.total == 2
    rows = {(r.case_id, r.scorer): r for r in Store(str(tmp_path / "t.db")).eval_results(summary.run_id)}
    assert rows[("c1", "boom")].passed is False
    assert "groq 429" in rows[("c1", "boom")].detail["error"]
    assert rows[("c2", "contains")].passed is True  # later cases still scored


def test_judge_span_shares_case_trace_and_excluded_from_rollup(tmp_path):
    from lens.eval.runner import _rollup
    set_judge(_SpanJudge())

    def target(x):
        with span("llm", kind="llm") as sp:
            sp.set_model("gpt-4o-mini")
            sp.set_usage(20, 5)  # ~cents
        return "out"

    spec = EvalSpec(target=target, scorers=[llm_judge("grounded")], label="d", path=Path("d.py"))
    summary = run_eval(spec, [Case(id="c1", input="q")], db_path=str(tmp_path / "t.db"))
    s = Store(str(tmp_path / "t.db"))
    tid = [r for r in s.eval_results(summary.run_id)][0].trace_id
    spans = s.spans_for_trace(tid)
    judge = next(sp for sp in spans if sp.name == "judge")
    assert judge.trace_id == tid  # shares the case trace, not an orphan root
    assert judge.cost_usd and judge.cost_usd > 2.0
    _ms, cost = _rollup(s, tid)
    assert cost < 0.01  # judge's $2.50 excluded by the is_judge filter


def test_judge_span_on_case_trace_but_excluded_from_case_metrics(tmp_path):
    """I4: judge span shares the case trace_id, but report metrics exclude its cost."""
    from lens.eval.report import _case_metrics
    set_judge(_SpanJudge())  # emits a costed, is_judge-flagged span

    def target(x):
        with span("llm", kind="llm") as sp:
            sp.set_model("gpt-4o")
            sp.set_usage(400_000, 0)  # $1.00 target cost
        return "model output"

    spec = EvalSpec(target=target, scorers=[llm_judge("g")], label="d", path=Path("d.py"))
    summary = run_eval(spec, [Case(id="c", input="q")], db_path=str(tmp_path / "t.db"))

    store = Store(str(tmp_path / "t.db"))
    metrics = _case_metrics(store, summary.run_id)["c"]
    trace_spans = store.spans_for_trace(metrics["trace_id"])
    kinds = [s.name for s in trace_spans]
    assert "judge" in kinds  # judge span landed on the case trace (I4)
    # metrics cost is the $1.00 target span only — deleting the is_judge filter breaks this
    assert metrics["cost"] == pytest.approx(1.0)
    assert metrics["output"] == "model output"  # N1: not the judge's reasoning


def test_private_eval_and_target_error(tmp_path, monkeypatch):
    from lens.eval.scorers import latency_under
    from lens.eval.report import render_report

    monkeypatch.setenv("LENS_CAPTURE_PAYLOADS", "0")

    def target(x):
        with span("provider", attributes={"custom": x}) as sp:
            sp.set_output(x)
            sp.set_usage(3, 5)
            raise ValueError(x)

    spec = EvalSpec(target, [latency_under(60000)], "private", Path("demo.py"))
    summary = run_eval(spec, [Case("case", "secret-text")], db_path=str(tmp_path/"t.db"))
    assert summary.passed == 0
    result = summary.results[0]
    assert not result.passed and result.detail == {}
    store = Store(summary.db_path)
    rows = store.spans_for_trace(result.trace_id)
    assert len(rows) == 2 and rows[1].output_tokens == 5
    assert all(r.error is r.input is r.output is None and r.attributes == {} for r in rows)
    monkeypatch.chdir(tmp_path)
    assert "secret-text" not in render_report(summary.run_id, store=store).read_text()
