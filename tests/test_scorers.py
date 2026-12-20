import pytest
from lens.eval.dataset import Case
from lens.eval.scorers import (
    ScoreContext, contains, regex, json_schema, latency_under, cost_under, llm_judge,
)
from lens.eval.judge import StubJudge, set_judge, JudgeResult

def ctx(output, expected=None, ms=None, cost=None, meta=None):
    return ScoreContext(
        case=Case(id="c", input="q", expected=expected, metadata=meta or {}),
        output=output, trace_total_ms=ms, trace_total_cost=cost)

def test_contains_pass_fail():
    assert contains()(ctx("the answer is Snapcart", expected="Snapcart")).passed
    assert not contains()(ctx("nope", expected="Snapcart")).passed

def test_contains_missing_field():
    r = contains()(ctx("anything", expected=None))
    assert not r.passed and "expected" in r.detail["reason"]

def test_regex():
    assert regex(r"\d{3}")(ctx("abc123")).passed

def test_json_schema():
    sc = {"type": "object", "required": ["ok"]}
    assert json_schema(sc)(ctx('{"ok": true}')).passed
    assert not json_schema(sc)(ctx("not json")).passed

def test_latency_and_cost():
    assert latency_under(1000)(ctx("x", ms=800)).passed
    assert not latency_under(1000)(ctx("x", ms=1200)).passed
    assert cost_under(0.01)(ctx("x", cost=0.005)).passed

def test_llm_judge_uses_judge():
    set_judge(StubJudge(JudgeResult(score=0.9, passed=True, reasoning="grounded")))
    r = llm_judge("must be grounded")(ctx("some answer"))
    assert r.passed and r.score == 0.9 and "grounded" in r.detail["reasoning"]

def test_scorer_names():
    assert contains().name == "contains"
    assert llm_judge("x").name == "llm_judge"
