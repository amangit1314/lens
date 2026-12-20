from __future__ import annotations

import html
from dataclasses import dataclass, field
from pathlib import Path

from ..schema import ATTR_IS_JUDGE
from ..store import Store

_LAT_COST_THRESHOLD = 0.20  # ±20% per spec


@dataclass
class RunDiff:
    previous_run_id: str | None
    newly_failing: list[str] = field(default_factory=list)
    newly_passing: list[str] = field(default_factory=list)
    score_deltas: dict[str, float] = field(default_factory=dict)
    latency_deltas: dict[str, float] = field(default_factory=dict)  # fractional, +0.3 == +30%
    cost_deltas: dict[str, float] = field(default_factory=dict)
    regressed: bool = False


def _case_pass_map(store: Store, run_id: str) -> dict[str, bool]:
    out: dict[str, bool] = {}
    for r in store.eval_results(run_id):
        out[r.case_id] = out.get(r.case_id, True) and r.passed
    return out


def _judge_scores(store: Store, run_id: str) -> dict[str, float]:
    return {r.case_id: r.score for r in store.eval_results(run_id)
            if r.scorer == "llm_judge" and r.score is not None}


def _case_traces(store: Store, run_id: str) -> dict[str, str]:
    return {r.case_id: r.trace_id for r in store.eval_results(run_id) if r.trace_id}


def _case_metrics(store: Store, run_id: str) -> dict[str, dict]:
    """Per-case latency (ms), cost (usd), tokens, io preview, models, span tree."""
    out: dict[str, dict] = {}
    for case_id, tid in _case_traces(store, run_id).items():
        try:
            spans = store.spans_for_trace(tid)
        except Exception:
            spans = []
        root = next((s for s in spans if s.parent_span_id is None), spans[0] if spans else None)
        non_judge = [s for s in spans if s.attributes.get(ATTR_IS_JUDGE) is not True]
        cost = sum((s.cost_usd or 0.0) for s in non_judge)
        tokens = sum((s.input_tokens or 0) + (s.output_tokens or 0) for s in non_judge)
        first_in = next((s.input for s in non_judge if s.input is not None), None)
        last_out = next((s.output for s in reversed(non_judge) if s.output is not None), None)
        models = sorted({s.model for s in non_judge if s.model})
        out[case_id] = {
            "trace_id": tid,
            "latency_ms": root.duration_ms if root else None,
            "cost": cost,
            "tokens": tokens,
            "input": first_in,
            "output": last_out,
            "models": models,
        }
    return out


def _rel_delta(cur: float, prev: float) -> float | None:
    if prev == 0:
        return None if cur == 0 else 1.0
    return (cur - prev) / prev


def diff_runs(current: str, previous: str | None, *, store: Store) -> RunDiff:
    if not previous:
        return RunDiff(previous_run_id=None)
    cur = _case_pass_map(store, current)
    prev = _case_pass_map(store, previous)
    newly_failing = sorted(c for c in cur if prev.get(c) and not cur[c])
    newly_passing = sorted(c for c in cur if c in prev and not prev[c] and cur[c])

    cur_s, prev_s = _judge_scores(store, current), _judge_scores(store, previous)
    deltas = {}
    for c in cur_s:
        if c in prev_s and abs(cur_s[c] - prev_s[c]) >= 0.1:
            deltas[c] = round(cur_s[c] - prev_s[c], 4)

    cur_m, prev_m = _case_metrics(store, current), _case_metrics(store, previous)
    lat_deltas, cost_deltas = {}, {}
    for c in cur_m:
        if c not in prev_m:
            continue
        cl, pl = cur_m[c]["latency_ms"], prev_m[c]["latency_ms"]
        if cl is not None and pl is not None:
            d = _rel_delta(cl, pl)
            if d is not None and abs(d) >= _LAT_COST_THRESHOLD:
                lat_deltas[c] = round(d, 4)
        d = _rel_delta(cur_m[c]["cost"], prev_m[c]["cost"])
        if d is not None and abs(d) >= _LAT_COST_THRESHOLD:
            cost_deltas[c] = round(d, 4)

    regressed = (
        bool(newly_failing)
        or any(v < 0 for v in deltas.values())
        or any(v > 0 for v in lat_deltas.values())
        or any(v > 0 for v in cost_deltas.values())
    )
    return RunDiff(
        previous_run_id=previous, newly_failing=newly_failing, newly_passing=newly_passing,
        score_deltas=deltas, latency_deltas=lat_deltas, cost_deltas=cost_deltas,
        regressed=regressed,
    )


_STYLE = """
body{font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;margin:2rem;color:#1a1a1a}
.tiles{display:flex;gap:1rem;flex-wrap:wrap;margin:1rem 0}
.tile{border:1px solid #ddd;border-radius:8px;padding:1rem 1.25rem;min-width:120px}
.tile b{display:block;font-size:1.6rem}
table{border-collapse:collapse;width:100%;margin-top:1rem}
th,td{border:1px solid #ddd;padding:.4rem .6rem;text-align:left;vertical-align:top}
.pass{color:#0a7d28;font-weight:600}.fail{color:#c0264a;font-weight:600}
.regress{background:#fdecef}
.diff{margin-top:1.5rem;padding:1rem;border:1px solid #ddd;border-radius:8px}
pre{white-space:pre-wrap;word-break:break-word;margin:.3rem 0;font:12px/1.4 ui-monospace,Menlo,monospace}
details{margin:.2rem 0}summary{cursor:pointer}
ul.tree{list-style:none;padding-left:1rem;margin:.3rem 0}
"""


def _pctl(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def _short(obj, n: int = 400) -> str:
    import json as _json
    if obj is None:
        return ""
    s = obj if isinstance(obj, str) else _json.dumps(obj, default=str, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + " …"


def _io_cell(obj) -> str:
    if obj is None:
        return "<td></td>"
    full = _short(obj, 100_000)
    preview = _short(obj, 300)
    if full == preview:
        return f"<td><pre>{html.escape(preview)}</pre></td>"
    return (f"<td><details><summary><pre>{html.escape(preview)}</pre></summary>"
            f"<pre>{html.escape(full)}</pre></details></td>")


def _tree_html(nodes) -> str:
    if not nodes:
        return "<i>no spans</i>"
    parts = ["<ul class='tree'>"]
    for n in nodes:
        bits = [f"<b>{html.escape(n.name)}</b> ({html.escape(n.kind)})"]
        if n.duration_ms is not None:
            bits.append(f"{n.duration_ms:.0f}ms")
        if n.model:
            bits.append(html.escape(n.model))
        if n.input_tokens is not None:
            bits.append(f"{n.input_tokens}&rarr;{n.output_tokens} tok")
        if n.cost_usd is not None:
            bits.append(f"${n.cost_usd:.4f}")
        if n.status == "error":
            bits.append(f"<span class='fail'>ERROR {html.escape(n.error or '')}</span>")
        parts.append(f"<li>{' · '.join(bits)}{_tree_html(n.children)}</li>")
    parts.append("</ul>")
    return "".join(parts)


def render_report(run_id: str, *, store: Store, out_path: Path | None = None) -> Path:
    run = store.get_run(run_id)
    if run is None:
        raise ValueError(f"no run {run_id}")
    results = store.eval_results(run_id)
    case_ids = sorted({r.case_id for r in results})
    passes = _case_pass_map(store, run_id)
    passed = sum(1 for c in case_ids if passes.get(c))
    total = len(case_ids)

    metrics = _case_metrics(store, run_id)
    latencies = [m["latency_ms"] for m in metrics.values() if m["latency_ms"] is not None]
    costs = sum(m["cost"] for m in metrics.values())
    tokens = sum(m["tokens"] for m in metrics.values())
    models = sorted({mdl for m in metrics.values() for mdl in m["models"]})

    prev = store.latest_eval_run(run.label, before=run.started_at)
    diff = diff_runs(run_id, prev.id if prev else None, store=store)

    by_case: dict[str, list] = {}
    for r in results:
        by_case.setdefault(r.case_id, []).append(r)

    rows_html = ""
    for c in case_ids:
        badges = " ".join(
            f'<span class="{"pass" if r.passed else "fail"}">{html.escape(r.scorer)}'
            f'{"" if r.score is None else f" {r.score:.2f}"}</span>'
            for r in by_case[c]
        )
        m = metrics.get(c, {})
        try:
            tree = store.span_tree(m["trace_id"]) if m.get("trace_id") else []
        except Exception:
            tree = []
        tree_cell = (f"<details><summary>span tree "
                     f"({m.get('latency_ms') or 0:.0f}ms · ${m.get('cost', 0):.4f})</summary>"
                     f"{_tree_html(tree)}</details>")
        cls = ' class="regress"' if c in diff.newly_failing else ""
        rows_html += (
            f"<tr{cls}><td>{html.escape(c)}</td>"
            f"{_io_cell(m.get('input'))}{_io_cell(m.get('output'))}"
            f"<td>{badges}</td><td>{tree_cell}</td></tr>"
        )

    diff_html = "<p>No previous run with this label.</p>"
    if diff.previous_run_id:
        def _pct_list(d: dict[str, float]) -> str:
            return ", ".join(f"{html.escape(k)} {v * 100:+.0f}%" for k, v in d.items()) or "none"
        diff_html = (
            f"<p>vs <code>{diff.previous_run_id[:8]}</code> — "
            f"<b>{'REGRESSED' if diff.regressed else 'no regressions'}</b></p>"
            f"<p>Newly failing: {', '.join(map(html.escape, diff.newly_failing)) or 'none'}</p>"
            f"<p>Newly passing: {', '.join(map(html.escape, diff.newly_passing)) or 'none'}</p>"
            f"<p>Judge score deltas (&plusmn;0.1): "
            f"{', '.join(f'{html.escape(k)} {v:+.2f}' for k, v in diff.score_deltas.items()) or 'none'}</p>"
            f"<p>Latency deltas (&plusmn;20%): {_pct_list(diff.latency_deltas)}</p>"
            f"<p>Cost deltas (&plusmn;20%): {_pct_list(diff.cost_deltas)}</p>"
        )

    pass_rate = round(100 * passed / total) if total else 0
    models_line = html.escape(", ".join(models)) if models else "n/a"
    doc = f"""<!doctype html><html><head><meta charset="utf-8">
<title>lens report — {html.escape(run.label or run_id)}</title><style>{_STYLE}</style></head>
<body>
<h1>lens eval — {html.escape(run.label or "")}</h1>
<p>run <code>{run_id[:8]}</code> · git <code>{html.escape(run.git_sha or "n/a")}</code>
· {html.escape(run.started_at)} · models: <code>{models_line}</code></p>
<div class="tiles">
  <div class="tile"><b>{pass_rate}%</b>pass rate</div>
  <div class="tile"><b>{passed}/{total}</b>cases</div>
  <div class="tile"><b>{_pctl(latencies, 0.5):.0f}ms</b>p50 latency</div>
  <div class="tile"><b>{_pctl(latencies, 0.95):.0f}ms</b>p95 latency</div>
  <div class="tile"><b>${costs:.4f}</b>total cost</div>
  <div class="tile"><b>{tokens}</b>tokens</div>
</div>
<div class="diff"><h2>Diff vs previous</h2>{diff_html}</div>
<table><thead><tr><th>case</th><th>input</th><th>output</th><th>scorers</th><th>trace</th></tr></thead>
<tbody>{rows_html}</tbody></table>
</body></html>"""

    out = out_path or (store.path.parent / f"report-{run_id[:8]}.html")
    out.write_text(doc)
    return out
