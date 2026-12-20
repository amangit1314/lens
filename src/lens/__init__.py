"""lens — local LLM observability and eval harness."""
from .patch import instrument_anthropic, instrument_gemini, instrument_groq, instrument_openai
from .trace import (
    Tracer,
    configure,
    current_span,
    current_trace_id,
    get_tracer,
    span,
    trace,
)

__version__ = "0.1.0"
__all__ = [
    "Tracer", "configure", "current_span", "current_trace_id",
    "get_tracer", "span", "trace", "instrument_openai", "instrument_anthropic",
    "instrument_groq", "instrument_gemini", "__version__",
]
