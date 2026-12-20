from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..schema import ATTR_IS_JUDGE
from ..store import EvalResultRow, Store
from ..trace import (
    configure,
    current_trace_id,
    get_tracer,
    set_eval_trace_id,
    span,
)
from .dataset import Case
from .scorers import ScoreContext, ScoreResult
from .spec import EvalSpec


@dataclass
class RunSummary:
    run_id: str
    label: str
    total: int
    passed: int
    pass_rate: float
    results: list[EvalResultRow]
    db_path: Path


def run_eval(spec: EvalSpec, dataset: list[Case], *, db_path: str | None = None) -> RunSummary:
    tracer = configure(db_path) if db_path else get_tracer()
    store = tracer.store
    run_id = tracer.start_run("eval", spec.label)

    passed_cases = 0
    for case in dataset:
        trace_id = None
        output = ""
        target_failed = False
        try:
            with span(f"case:{case.id}", kind="function") as case_span:
                trace_id = current_trace_id()
                case_span.set_input(case.input)
                output = spec.target(case.input)
                case_span.set_output(output)
        except Exception:
            target_failed = True

        total_ms, total_cost = _rollup(store, trace_id)
        ctx = ScoreContext(case=case, output=output or "",
                           trace_total_ms=total_ms, trace_total_cost=total_cost)

        case_passed = True
        # Attach judge/scorer spans to the case trace even though the case span
        # has already closed (scorers run after it exits).
        token = set_eval_trace_id(trace_id)
        try:
            for idx, scorer in enumerate(spec.scorers):
                try:
                    if target_failed:
                        res = ScoreResult(getattr(scorer, "name", "scorer"), False, 0.0,
                                          {"error": "target failed"})
                    else:
                        res = scorer(ctx)
                except Exception as e:  # a scorer must never abort the run
                    res = ScoreResult(getattr(scorer, "name", "scorer"), False, 0.0,
                                      {"error": repr(e)})
                store.insert_eval_result(run_id, case.id, res.scorer, res.passed,
                                         res.score, res.detail, trace_id, scorer_index=idx)
                case_passed = case_passed and res.passed
        finally:
            set_eval_trace_id(None, token)
        if case_passed and spec.scorers:
            passed_cases += 1

    tracer.finalize_run()
    results = store.eval_results(run_id)
    total = len(dataset)
    return RunSummary(
        run_id=run_id, label=spec.label, total=total, passed=passed_cases,
        pass_rate=(passed_cases / total) if total else 0.0,
        results=results, db_path=store.path,
    )


def _rollup(store: Store, trace_id: str | None) -> tuple[float | None, float | None]:
    if not trace_id:
        return None, None
    try:
        spans = store.spans_for_trace(trace_id)
    except Exception:  # scoring must never abort the run over a bad span read
        return None, None
    if not spans:
        return None, None
    root = next((s for s in spans if s.parent_span_id is None), spans[0])
    total_ms = root.duration_ms
    total_cost = sum(
        (s.cost_usd or 0.0) for s in spans if s.attributes.get(ATTR_IS_JUDGE) is not True
    )
    return total_ms, total_cost
