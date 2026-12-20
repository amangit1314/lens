from __future__ import annotations

import asyncio
import atexit
import contextvars
import functools
import inspect
import logging
import re
import subprocess
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from .pricing import cost_usd
from .store import SpanRow, Store

_log = logging.getLogger("lens")

_current_span: contextvars.ContextVar["Span | None"] = contextvars.ContextVar("lens_span", default=None)
_eval_trace_id: contextvars.ContextVar["str | None"] = contextvars.ContextVar("lens_eval_trace", default=None)
_tracer: "Tracer | None" = None
_tracer_broken = False


def set_eval_trace_id(value: str | None, token=None):
    """Force new root spans onto a given trace_id (eval scorers run after the
    case span closes). Returns a token; pass it back with value=None to reset."""
    if token is not None:
        _eval_trace_id.reset(token)
        return None
    return _eval_trace_id.set(value)


class _NullSpan:
    """No-op span used when the store can't be opened — keeps the host app alive."""
    trace_id = None

    def __init__(self):
        self.attributes: dict = {}

    def set_attribute(self, *a, **k): ...
    def set_model(self, *a, **k): ...
    def set_usage(self, *a, **k): ...
    def set_input(self, *a, **k): ...
    def set_output(self, *a, **k): ...


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _git_sha() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL, text=True
        ).strip()
    except Exception:
        return None


class Span:
    def __init__(self, tracer: "Tracer", name: str, kind: str, parent: "Span | None",
                 attributes: dict | None, trace_id: str | None = None):
        self.tracer = tracer
        self.id = uuid.uuid4().hex
        self.name = name
        self.kind = kind
        self.parent_span_id = parent.id if parent else None
        self.trace_id = parent.trace_id if parent else (trace_id or uuid.uuid4().hex)
        self.attributes = dict(attributes or {})
        self.started_at = _now()
        self.ended_at: str | None = None
        self.status = "ok"
        self.error: str | None = None
        self.model: str | None = None
        self.input_tokens: int | None = None
        self.output_tokens: int | None = None
        self.input: object | None = None
        self.output: object | None = None

    def set_attribute(self, k: str, v) -> None:
        self.attributes[k] = v

    def set_model(self, model: str) -> None:
        self.model = model

    def set_usage(self, input_tokens: int | None, output_tokens: int | None) -> None:
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens

    def set_input(self, obj) -> None:
        self.input = obj

    def set_output(self, obj) -> None:
        self.output = obj

    def _finish(self) -> None:
        self.ended_at = _now()
        start = datetime.fromisoformat(self.started_at)
        dur_ms = (datetime.fromisoformat(self.ended_at) - start).total_seconds() * 1000
        row = SpanRow(
            id=self.id, run_id=self.tracer.current_run_id, trace_id=self.trace_id,
            parent_span_id=self.parent_span_id, name=self.name, kind=self.kind,
            started_at=self.started_at, ended_at=self.ended_at, duration_ms=dur_ms,
            status=self.status, error=self.error, model=self.model,
            input_tokens=self.input_tokens, output_tokens=self.output_tokens,
            cost_usd=cost_usd(self.model, self.input_tokens, self.output_tokens) if self.model else None,
            attributes=self.attributes, input=self.input, output=self.output,
        )
        self.tracer.store.insert_span(row)


class Tracer:
    def __init__(self, db_path: str | None = None):
        self.store = Store(Store.resolve_path(db_path))
        self.current_run_id: str | None = None
        self._run_finalized = False

    def start_run(self, kind: str = "live", label: str | None = None) -> str:
        run_id = uuid.uuid4().hex
        self.store.insert_run(run_id, kind, label, _now(), _git_sha(), {})
        self.current_run_id = run_id
        self._run_finalized = False
        return run_id

    def _ensure_run(self) -> None:
        if self.current_run_id is None:
            self.start_run("live", None)

    def finalize_run(self) -> None:
        if self.current_run_id and not self._run_finalized:
            self.store.finalize_run(self.current_run_id, _now())
            self._run_finalized = True


def get_tracer() -> Tracer:
    global _tracer
    if _tracer is None:
        _tracer = Tracer()
        atexit.register(_tracer.finalize_run)
    return _tracer


def _try_get_tracer() -> "Tracer | None":
    """Return a ready tracer, or None if the store can't be opened. Never raises."""
    global _tracer_broken
    if _tracer_broken:
        return None
    try:
        tracer = get_tracer()
        tracer._ensure_run()
        return tracer
    except Exception as e:
        _tracer_broken = True
        _log.warning("lens: tracing disabled — could not open store: %r", e)
        return None


def configure(db_path: str) -> Tracer:
    """Reset the process tracer to a new DB path. Used by tests and the CLI."""
    global _tracer, _tracer_broken
    _tracer_broken = False
    _tracer = Tracer(db_path)
    atexit.register(_tracer.finalize_run)
    return _tracer


def current_span() -> Span | None:
    return _current_span.get()


def current_trace_id() -> str | None:
    sp = _current_span.get()
    return sp.trace_id if sp else None


def trace_context() -> str | None:
    """Return only the two IDs needed by a trusted worker."""
    parent = current_span()
    return f"{parent.trace_id}:{parent.id}" if parent else None


@contextmanager
def span(name: str, kind: str = "function", *, attributes: dict | None = None,
         parent_context: str | None = None):
    tracer = _try_get_tracer()
    if tracer is None:
        yield _NullSpan()
        return
    parent = _current_span.get()
    sp = Span(tracer, name, kind, parent, attributes,
              trace_id=None if parent else _eval_trace_id.get())
    if parent is None and _eval_trace_id.get() is None and isinstance(parent_context, str):
        if re.fullmatch(r"[0-9a-f]{32}:[0-9a-f]{32}", parent_context):
            trace_id, parent_id = parent_context.split(":")
            if int(trace_id, 16) and int(parent_id, 16):
                sp.trace_id, sp.parent_span_id = trace_id, parent_id
    token = _current_span.set(sp)
    try:
        yield sp
    except (asyncio.CancelledError, GeneratorExit):
        sp.status = "cancelled"
        raise
    except Exception as e:
        sp.status = "error"
        if tracer.store.capture:
            try:
                sp.error = repr(e)
            except Exception:
                sp.error = type(e).__name__
        raise
    finally:
        _current_span.reset(token)
        try:
            sp._finish()
        except Exception as exc:
            _log.warning("lens: failed to finish span %s (%s)", sp.id, type(exc).__name__)


def trace(fn=None, *, name: str | None = None, kind: str = "function"):
    def decorate(func):
        span_name = name or func.__qualname__
        if inspect.iscoroutinefunction(func):
            @functools.wraps(func)
            async def awrap(*a, **kw):
                with span(span_name, kind):
                    return await func(*a, **kw)
            return awrap

        @functools.wraps(func)
        def wrap(*a, **kw):
            with span(span_name, kind):
                return func(*a, **kw)
        return wrap

    return decorate if fn is None else decorate(fn)
