from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import jsonschema

from .dataset import Case


@dataclass
class ScoreResult:
    scorer: str
    passed: bool
    score: float | None
    detail: dict = field(default_factory=dict)


@dataclass
class ScoreContext:
    case: Case
    output: str
    trace_total_ms: float | None = None
    trace_total_cost: float | None = None


def _named(name):
    def deco(fn):
        fn.name = name
        return fn
    return deco


def contains(field: str = "expected"):
    @_named("contains")
    def score(ctx: ScoreContext) -> ScoreResult:
        needle = getattr(ctx.case, field, None) or ctx.case.metadata.get(field)
        if not needle:
            return ScoreResult("contains", False, 0.0, {"reason": f"case has no '{field}'"})
        ok = str(needle).lower() in ctx.output.lower()
        return ScoreResult("contains", ok, 1.0 if ok else 0.0, {"needle": needle})
    return score


def regex(pattern: str):
    rx = re.compile(pattern)
    @_named("regex")
    def score(ctx: ScoreContext) -> ScoreResult:
        ok = rx.search(ctx.output) is not None
        return ScoreResult("regex", ok, 1.0 if ok else 0.0, {"pattern": pattern})
    return score


def json_schema(schema: dict):
    @_named("json_schema")
    def score(ctx: ScoreContext) -> ScoreResult:
        try:
            data = json.loads(ctx.output)
            jsonschema.validate(data, schema)
            return ScoreResult("json_schema", True, 1.0, {})
        except (json.JSONDecodeError, jsonschema.ValidationError) as e:
            return ScoreResult("json_schema", False, 0.0, {"error": str(e)})
    return score


def latency_under(ms: float):
    @_named("latency_under")
    def score(ctx: ScoreContext) -> ScoreResult:
        actual = ctx.trace_total_ms or 0.0
        ok = actual < ms
        return ScoreResult("latency_under", ok, 1.0 if ok else 0.0,
                           {"limit_ms": ms, "actual_ms": actual})
    return score


def cost_under(usd: float):
    @_named("cost_under")
    def score(ctx: ScoreContext) -> ScoreResult:
        actual = ctx.trace_total_cost or 0.0
        ok = actual < usd
        return ScoreResult("cost_under", ok, 1.0 if ok else 0.0,
                           {"limit_usd": usd, "actual_usd": actual})
    return score


def llm_judge(rubric: str):
    @_named("llm_judge")
    def score(ctx: ScoreContext) -> ScoreResult:
        from .judge import get_judge
        res = get_judge().score(input=ctx.case.input, output=ctx.output, rubric=rubric)
        if res.error:
            return ScoreResult("llm_judge", False, None, {"error": res.error})
        return ScoreResult("llm_judge", res.passed, res.score,
                           {"rubric": rubric, "reasoning": res.reasoning})
    return score
