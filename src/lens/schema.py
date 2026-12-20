"""OpenTelemetry GenAI semantic-convention attribute names (names only, no OTel dep)."""
from typing import Literal

GEN_AI_SYSTEM = "gen_ai.system"
GEN_AI_REQUEST_MODEL = "gen_ai.request.model"
GEN_AI_RESPONSE_MODEL = "gen_ai.response.model"
GEN_AI_USAGE_INPUT = "gen_ai.usage.input_tokens"
GEN_AI_USAGE_OUTPUT = "gen_ai.usage.output_tokens"
ATTR_IS_JUDGE = "lens.is_judge"

SpanKind = Literal["llm", "tool", "retrieval", "function"]
RunKind = Literal["live", "eval"]
