"""Model pricing in USD per 1M tokens (input, output). Extend as needed."""
import logging

_log = logging.getLogger("lens")

# (input_per_1m, output_per_1m)
MODEL_PRICING: dict[str, tuple[float, float]] = {
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "o3-mini": (1.10, 4.40),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "claude-sonnet-4": (3.00, 15.00),
    # Groq OSS models — free tier, priced 0 so cost rolls up as 0 not null
    "openai/gpt-oss-120b": (0.0, 0.0),
    "openai/gpt-oss-20b": (0.0, 0.0),
    "llama-3.3-70b-versatile": (0.0, 0.0),
}

_warned: set[str] = set()


def cost_usd(model: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    if input_tokens is None or output_tokens is None:
        return None
    price = MODEL_PRICING.get(model)
    if price is None:
        if model not in _warned:
            _log.warning("lens: no pricing for model %r; cost will be null", model)
            _warned.add(model)
        return None
    in_rate, out_rate = price
    return round(input_tokens / 1_000_000 * in_rate + output_tokens / 1_000_000 * out_rate, 6)
