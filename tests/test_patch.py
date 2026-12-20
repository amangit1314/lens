import asyncio
import functools
import sys
import time
import types
import pytest
from lens import configure
from lens.trace import get_tracer
from lens.store import Store


class _Usage:
    prompt_tokens = 12
    completion_tokens = 8


class _Msg:
    content = "hello world"


class _Choice:
    message = _Msg()


class _Resp:
    usage = _Usage()
    choices = [_Choice()]
    model = "gpt-4o-mini"


def _install_fake_openai(monkeypatch):
    mod = types.ModuleType("openai")
    res = types.ModuleType("openai.resources")
    chat = types.ModuleType("openai.resources.chat")
    comp = types.ModuleType("openai.resources.chat.completions")

    class Completions:
        def create(self, **kwargs):
            return _Resp()

    class AsyncCompletions:
        async def create(self, **kwargs):
            return _Resp()

    comp.Completions = Completions
    comp.AsyncCompletions = AsyncCompletions
    chat.completions = comp
    res.chat = chat
    mod.resources = res
    for name, m in {
        "openai": mod, "openai.resources": res,
        "openai.resources.chat": chat, "openai.resources.chat.completions": comp,
    }.items():
        monkeypatch.setitem(sys.modules, name, m)
    return Completions


@pytest.fixture(autouse=True)
def fresh(tmp_path):
    configure(str(tmp_path / "t.db"))
    yield
    get_tracer().finalize_run()


def test_openai_call_creates_llm_span(tmp_path, monkeypatch):
    Completions = _install_fake_openai(monkeypatch)
    from lens.patch import instrument_openai
    assert instrument_openai() is True
    assert instrument_openai() is False  # idempotent

    Completions().create(model="gpt-4o-mini", messages=[{"role": "user", "content": "hi"}])

    s = Store(tmp_path / "t.db")
    heads = s.recent_traces(10)
    assert heads[0].name == "chat.completions.create"
    span = s.spans_for_trace(heads[0].trace_id)[0]
    assert span.kind == "llm"
    assert span.model == "gpt-4o-mini"
    assert span.input_tokens == 12
    assert span.output_tokens == 8
    assert span.cost_usd is not None
    assert span.attributes["gen_ai.system"] == "openai"


def _install_fake_groq(monkeypatch):
    """Mirrors _install_fake_openai but under the `groq` package name — groq ships
    its own client classes, not a re-export of openai's, so instrument_groq() has
    to patch a separate module path even though the response shape matches."""
    mod = types.ModuleType("groq")
    res = types.ModuleType("groq.resources")
    chat = types.ModuleType("groq.resources.chat")
    comp = types.ModuleType("groq.resources.chat.completions")

    class Completions:
        def create(self, **kwargs):
            return _Resp()

    class AsyncCompletions:
        async def create(self, **kwargs):
            return _Resp()

    comp.Completions = Completions
    comp.AsyncCompletions = AsyncCompletions
    chat.completions = comp
    res.chat = chat
    mod.resources = res
    for name, m in {
        "groq": mod, "groq.resources": res,
        "groq.resources.chat": chat, "groq.resources.chat.completions": comp,
    }.items():
        monkeypatch.setitem(sys.modules, name, m)
    return Completions


def test_groq_call_creates_llm_span(tmp_path, monkeypatch):
    Completions = _install_fake_groq(monkeypatch)
    from lens.patch import instrument_groq
    assert instrument_groq() is True
    assert instrument_groq() is False  # idempotent

    Completions().create(model="gpt-4o-mini", messages=[{"role": "user", "content": "hi"}])

    s = Store(tmp_path / "t.db")
    heads = s.recent_traces(10)
    assert heads[0].name == "chat.completions.create"
    span = s.spans_for_trace(heads[0].trace_id)[0]
    assert span.kind == "llm"
    assert span.input_tokens == 12
    assert span.output_tokens == 8
    assert span.attributes["gen_ai.system"] == "groq"


class _GeminiUsage:
    prompt_token_count = 20
    candidates_token_count = 15


class _GeminiResp:
    usage_metadata = _GeminiUsage()
    text = "hello from gemini"
    model_version = "gemini-2.0-flash"


def _install_fake_gemini(monkeypatch):
    """google.genai.models.{Models,AsyncModels}.generate_content — a distinct shape
    from the OpenAI-family SDKs (method name, keyword-only args, no .choices)."""
    genai_mod = types.ModuleType("google.genai")
    models_mod = types.ModuleType("google.genai.models")
    google_mod = types.ModuleType("google")

    class Models:
        def generate_content(self, *, model, contents, config=None):
            return _GeminiResp()

    class AsyncModels:
        async def generate_content(self, *, model, contents, config=None):
            return _GeminiResp()

    models_mod.Models = Models
    models_mod.AsyncModels = AsyncModels
    genai_mod.models = models_mod
    google_mod.genai = genai_mod
    for name, mod in {
        "google": google_mod, "google.genai": genai_mod,
        "google.genai.models": models_mod,
    }.items():
        monkeypatch.setitem(sys.modules, name, mod)
    return Models


def test_gemini_call_creates_llm_span(tmp_path, monkeypatch):
    Models = _install_fake_gemini(monkeypatch)
    from lens.patch import instrument_gemini
    assert instrument_gemini() is True
    assert instrument_gemini() is False  # idempotent

    Models().generate_content(model="gemini-2.0-flash", contents="hi")

    s = Store(tmp_path / "t.db")
    heads = s.recent_traces(10)
    assert heads[0].name == "models.generate_content"
    span = s.spans_for_trace(heads[0].trace_id)[0]
    assert span.kind == "llm"
    assert span.input_tokens == 20
    assert span.output_tokens == 15
    assert span.output == "hello from gemini"
    assert span.attributes["gen_ai.system"] == "gemini"
    assert span.input == "hi"  # captured via the "contents" fallback, not "messages"


def _install_fake_async_openai(monkeypatch, *, raises=False):
    """AsyncCompletions.create shaped like the real SDK: a sync def (functools.wraps
    -wrapped) that returns a coroutine."""
    mod = types.ModuleType("openai")
    res = types.ModuleType("openai.resources")
    chat = types.ModuleType("openai.resources.chat")
    comp = types.ModuleType("openai.resources.chat.completions")

    class Completions:
        def create(self, **kwargs):
            return _Resp()

    class AsyncCompletions:
        def create(self, **kwargs):
            async def _impl(**kw):
                await asyncio.sleep(0.05)
                if raises:
                    raise RuntimeError("async api down")
                return _Resp()

            @functools.wraps(_impl)
            def _required_args_wrapper(**kw):
                return _impl(**kw)

            return _required_args_wrapper(**kwargs)

    comp.Completions = Completions
    comp.AsyncCompletions = AsyncCompletions
    chat.completions = comp
    res.chat = chat
    mod.resources = res
    for name, m in {
        "openai": mod, "openai.resources": res,
        "openai.resources.chat": chat, "openai.resources.chat.completions": comp,
    }.items():
        monkeypatch.setitem(sys.modules, name, m)
    return AsyncCompletions


def test_async_openai_span_closes_after_await(tmp_path, monkeypatch):
    AsyncCompletions = _install_fake_async_openai(monkeypatch)
    from lens.patch import instrument_openai
    assert instrument_openai() is True

    async def go():
        return await AsyncCompletions().create(
            model="gpt-4o-mini", messages=[{"role": "user", "content": "hi"}])

    t0 = time.monotonic()
    asyncio.run(go())
    elapsed_ms = (time.monotonic() - t0) * 1000

    s = Store(tmp_path / "t.db")
    span = s.spans_for_trace(s.recent_traces(1)[0].trace_id)[0]
    assert span.duration_ms >= 45  # real latency, not the 0.06ms of the sync-branch bug
    assert span.duration_ms <= elapsed_ms + 20
    assert span.input_tokens == 12 and span.output_tokens == 8
    assert span.cost_usd is not None
    assert span.status == "ok"


def test_async_openai_error_recorded_on_span(tmp_path, monkeypatch):
    AsyncCompletions = _install_fake_async_openai(monkeypatch, raises=True)
    from lens.patch import instrument_openai
    instrument_openai()

    async def go():
        await AsyncCompletions().create(model="gpt-4o-mini", messages=[])

    with pytest.raises(RuntimeError):
        asyncio.run(go())

    s = Store(tmp_path / "t.db")
    span = s.spans_for_trace(s.recent_traces(1)[0].trace_id)[0]
    assert span.status == "error"
    assert "async api down" in span.error


def test_openai_error_path(tmp_path, monkeypatch):
    _install_fake_openai(monkeypatch)
    import openai
    def boom(self, **kw):
        raise RuntimeError("api down")
    monkeypatch.setattr(openai.resources.chat.completions.Completions, "create", boom, raising=True)
    from lens.patch import instrument_openai
    instrument_openai()
    with pytest.raises(RuntimeError):
        openai.resources.chat.completions.Completions().create(model="gpt-4o-mini", messages=[])
    s = Store(tmp_path / "t.db")
    span = s.spans_for_trace(s.recent_traces(1)[0].trace_id)[0]
    assert span.status == "error"
    assert "api down" in span.error


@pytest.mark.parametrize("provider", ["anthropic", "openai", "groq", "gemini"])
def test_installed_sdk_patch_paths(provider):
    import subprocess
    pytest.importorskip("google.genai" if provider == "gemini" else provider)
    subprocess.run([sys.executable, "-c",
                    f"from lens import instrument_{provider} as patch; assert patch(); assert not patch()"],
                   check=True)
