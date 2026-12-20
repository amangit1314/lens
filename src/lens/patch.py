from __future__ import annotations

import functools
import logging

from .schema import (
    GEN_AI_REQUEST_MODEL,
    GEN_AI_RESPONSE_MODEL,
    GEN_AI_SYSTEM,
)
from .trace import span

_log = logging.getLogger("lens")
_SENTINEL = "_lens_patched"


def _wrap(orig, *, system: str, span_name: str, extract, is_async: bool):
    if getattr(orig, _SENTINEL, False):
        return orig, False

    if is_async:
        @functools.wraps(orig)
        async def wrapper(self, *args, **kwargs):
            with span(span_name, kind="llm") as sp:
                sp.set_attribute(GEN_AI_SYSTEM, system)
                _record_request(sp, kwargs)
                resp = await orig(self, *args, **kwargs)
                _record_response(sp, resp, extract)
                return resp
    else:
        @functools.wraps(orig)
        def wrapper(self, *args, **kwargs):
            with span(span_name, kind="llm") as sp:
                sp.set_attribute(GEN_AI_SYSTEM, system)
                _record_request(sp, kwargs)
                resp = orig(self, *args, **kwargs)
                _record_response(sp, resp, extract)
                return resp

    setattr(wrapper, _SENTINEL, True)
    return wrapper, True


def _record_request(sp, kwargs) -> None:
    model = kwargs.get("model")
    if model:
        sp.set_model(model)
        sp.set_attribute(GEN_AI_REQUEST_MODEL, model)
    # "messages" (OpenAI/Anthropic/Groq shape) or "contents" (Gemini's
    # generate_content) — whichever this SDK's call actually uses.
    msgs = kwargs.get("messages")
    if msgs is None:
        msgs = kwargs.get("contents")
    if msgs is not None:
        sp.set_input(msgs)


def _record_response(sp, resp, extract) -> None:
    try:
        text, in_tok, out_tok, resp_model = extract(resp)
        if resp_model:
            sp.set_attribute(GEN_AI_RESPONSE_MODEL, resp_model)
        sp.set_usage(in_tok, out_tok)
        sp.set_output(text)
    except Exception as e:  # streaming / unexpected shape — never raise
        _log.warning("lens: could not read LLM response: %r", e)


def _openai_extract(resp):
    usage = getattr(resp, "usage", None)
    in_tok = getattr(usage, "prompt_tokens", None) if usage else None
    out_tok = getattr(usage, "completion_tokens", None) if usage else None
    text = None
    choices = getattr(resp, "choices", None)
    if choices:
        text = getattr(getattr(choices[0], "message", None), "content", None)
    return text, in_tok, out_tok, getattr(resp, "model", None)


def _anthropic_extract(resp):
    usage = getattr(resp, "usage", None)
    in_tok = getattr(usage, "input_tokens", None) if usage else None
    out_tok = getattr(usage, "output_tokens", None) if usage else None
    text = None
    content = getattr(resp, "content", None)
    if content:
        text = getattr(content[0], "text", None)
    return text, in_tok, out_tok, getattr(resp, "model", None)


def _gemini_extract(resp):
    usage = getattr(resp, "usage_metadata", None)
    in_tok = getattr(usage, "prompt_token_count", None) if usage else None
    out_tok = getattr(usage, "candidates_token_count", None) if usage else None
    text = getattr(resp, "text", None)  # convenience property on GenerateContentResponse
    return text, in_tok, out_tok, getattr(resp, "model_version", None)


def instrument_openai() -> bool:
    try:
        from openai.resources.chat import completions as c
    except Exception:
        _log.info("lens: openai not installed; skipping instrument_openai()")
        return False
    patched_any = False
    for cls_name in ("Completions", "AsyncCompletions"):
        cls = getattr(c, cls_name, None)
        if cls is None:
            continue
        new, did = _wrap(cls.create, system="openai", span_name="chat.completions.create",
                         extract=_openai_extract, is_async=cls_name.startswith("Async"))
        if did:
            cls.create = new
            patched_any = True
    return patched_any


def instrument_groq() -> bool:
    # Groq's Python SDK is its own package (`groq`), not a re-export of `openai`'s
    # classes — instrument_openai() patches openai.resources.chat.completions,
    # which shares zero classes with groq's client and would silently do nothing
    # for a Groq-only app. Its response shape (usage.prompt_tokens/
    # completion_tokens, choices[0].message.content, .model) is identical to
    # OpenAI's, so _openai_extract works unmodified.
    try:
        from groq.resources.chat import completions as c
    except Exception:
        _log.info("lens: groq not installed; skipping instrument_groq()")
        return False
    patched_any = False
    for cls_name in ("Completions", "AsyncCompletions"):
        cls = getattr(c, cls_name, None)
        if cls is None:
            continue
        new, did = _wrap(cls.create, system="groq", span_name="chat.completions.create",
                         extract=_openai_extract, is_async=cls_name.startswith("Async"))
        if did:
            cls.create = new
            patched_any = True
    return patched_any


def instrument_gemini() -> bool:
    # google-genai (current SDK, `pip install google-genai`) — not the older,
    # deprecated google-generativeai package. Verified against an actual install
    # (2026-09-20): Models.generate_content(self, *, model, contents, config=None)
    # -> GenerateContentResponse, with a .text convenience property and
    # .usage_metadata.{prompt_token_count,candidates_token_count}. No streaming
    # variant is patched here (generate_content_stream is a separate method).
    try:
        from google.genai import models as m
    except Exception:
        _log.info("lens: google-genai not installed; skipping instrument_gemini()")
        return False
    patched_any = False
    for cls_name in ("Models", "AsyncModels"):
        cls = getattr(m, cls_name, None)
        if cls is None:
            continue
        new, did = _wrap(cls.generate_content, system="gemini",
                         span_name="models.generate_content", extract=_gemini_extract,
                         is_async=cls_name.startswith("Async"))
        if did:
            cls.generate_content = new
            patched_any = True
    return patched_any


def instrument_anthropic() -> bool:
    try:
        from anthropic.resources import messages as m
    except Exception:
        _log.info("lens: anthropic not installed; skipping instrument_anthropic()")
        return False
    patched_any = False
    for cls_name in ("Messages", "AsyncMessages"):
        cls = getattr(m, cls_name, None)
        if cls is None:
            continue
        new, did = _wrap(cls.create, system="anthropic", span_name="messages.create",
                         extract=_anthropic_extract, is_async=cls_name.startswith("Async"))
        if did:
            cls.create = new
            patched_any = True
    return patched_any
