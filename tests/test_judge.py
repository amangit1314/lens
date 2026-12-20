import json
import pytest
from lens.eval.judge import JudgeResult, StubJudge, GroqJudge, set_judge, get_judge
from lens import configure
from lens.trace import get_tracer
from lens.store import Store

@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    configure(str(tmp_path / "t.db"))
    monkeypatch.delenv("LENS_JUDGE", raising=False)
    yield
    get_tracer().finalize_run()

def test_stub_judge():
    j = StubJudge(JudgeResult(0.5, False, "meh"))
    assert j.score(input="a", output="b", rubric="c").passed is False

def test_set_get_judge():
    j = StubJudge(JudgeResult(1.0, True, "ok"))
    set_judge(j)
    assert get_judge() is j

def test_lens_judge_stub_env(monkeypatch):
    monkeypatch.setenv("LENS_JUDGE", "stub")
    set_judge(None)  # force re-resolution
    assert get_judge().score(input="x", output="y", rubric="z").passed is True

def test_groq_judge_survives_api_error(tmp_path, monkeypatch):
    class _Client:
        def __init__(self, **kw): self.chat = self
        @property
        def completions(self): return self
        def create(self, **kw): raise RuntimeError("groq 429 rate limit")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr("openai.OpenAI", _Client)
    r = GroqJudge().score(input="q", output="a", rubric="grounded")  # must not raise
    assert r.passed is False and r.score == 0.0
    assert "429" in r.reasoning
    s = Store(tmp_path / "t.db")
    span = s.spans_for_trace(s.recent_traces(1)[0].trace_id)[0]
    assert span.status == "error"


def test_groq_judge_missing_key_is_not_bare_keyerror(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    r = GroqJudge().score(input="q", output="a", rubric="x")
    assert r.passed is False
    assert "LENS_JUDGE=stub" in r.reasoning


def test_groq_judge_parses_json(tmp_path, monkeypatch):
    class _Msg:
        content = json.dumps({"score": 0.8, "passed": True, "reasoning": "grounded"})
    class _Choice:
        message = _Msg()
    class _Resp:
        choices = [_Choice()]
        usage = type("U", (), {"prompt_tokens": 5, "completion_tokens": 3})()
        model = "openai/gpt-oss-120b"
    class _Client:
        def __init__(self, **kw): self.chat = self
        @property
        def completions(self): return self
        def create(self, **kw): return _Resp()
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr("openai.OpenAI", _Client)
    j = GroqJudge()
    r = j.score(input="q", output="a", rubric="must be grounded")
    assert r.score == 0.8 and r.passed and "grounded" in r.reasoning
    # judge span recorded and flagged
    s = Store(tmp_path / "t.db")
    span = s.spans_for_trace(s.recent_traces(1)[0].trace_id)[0]
    assert span.attributes.get("lens.is_judge") is True
