from __future__ import annotations

import argparse
import json

from rich.console import Console
from rich.table import Table
from rich.tree import Tree

from .store import Store

_console = Console()


def _render_traces(headers) -> Table:
    t = Table(title="Recent traces")
    for col in ("trace", "name", "spans", "dur ms", "cost $", "status"):
        t.add_column(col)
    for h in headers:
        t.add_row(
            h.trace_id[:8], h.name, str(h.span_count),
            f"{h.duration_ms:.0f}" if h.duration_ms is not None else "-",
            f"{h.cost_usd:.4f}" if h.cost_usd is not None else "-",
            h.status or "-",
        )
    return t


def _render_tree(nodes, full: bool) -> Tree:
    root = Tree("trace")

    def add(parent, node):
        label = f"[bold]{node.name}[/] ({node.kind})"
        if node.duration_ms is not None:
            label += f"  {node.duration_ms:.0f}ms"
        if node.model:
            label += f"  {node.model}"
        if node.input_tokens is not None:
            label += f"  {node.input_tokens}->{node.output_tokens} tok"
        if node.cost_usd is not None:
            label += f"  ${node.cost_usd:.4f}"
        if node.status == "error":
            label += f"  [red]ERROR {node.error}[/]"
        branch = parent.add(label)
        if full:
            if node.input is not None:
                branch.add(f"input: {json.dumps(node.input, default=str)[:2000]}")
            if node.output is not None:
                branch.add(f"output: {json.dumps(node.output, default=str)[:2000]}")
        for child in node.children:
            add(branch, child)

    for n in nodes:
        add(root, n)
    return root


def _cmd_traces(args) -> int:
    store = Store(args.db or Store.resolve_path())
    _console.print(_render_traces(store.recent_traces(args.limit)))
    return 0


def _cmd_show(args) -> int:
    store = Store(args.db or Store.resolve_path())
    trace_id = store.resolve_trace_id(args.trace_id)
    nodes = store.span_tree(trace_id) if trace_id else []
    if not nodes:
        _console.print(f"[red]unknown or ambiguous trace ID[/]")
        return 1
    _console.print(_render_tree(nodes, args.full))
    return 0


def _cmd_eval(args) -> int:
    from .eval.spec import load_spec
    from .eval.dataset import load_dataset
    from .eval.runner import run_eval
    from .eval.report import render_report

    spec = load_spec(args.spec)
    dataset = load_dataset(args.dataset)
    summary = run_eval(spec, dataset, db_path=args.db)
    _console.print(f"[bold]{summary.label}[/]  {summary.passed}/{summary.total} "
                   f"({summary.pass_rate:.0%})")
    store = Store(summary.db_path)
    _console.print(f"run: {summary.run_id}")
    path = render_report(summary.run_id, store=store)
    _console.print(f"report: {path}")
    return 0 if summary.passed == summary.total else 1


def _cmd_report(args) -> int:
    from .eval.report import render_report
    store = Store(args.db or Store.resolve_path())
    path = render_report(args.run_id, store=store)
    _console.print(f"report: {path}")
    return 0


def _cmd_diff(args) -> int:
    from .eval.report import diff_runs
    store = Store(args.db or Store.resolve_path())
    current = store.get_run(args.current)
    previous = store.get_run(args.previous)
    if not current or not previous or current.kind != "eval" or previous.kind != "eval":
        _console.print("Expected two full eval run IDs")
        return 2
    if args.fail_on_regression:
        def cases(run):
            return {(r.case_id, r.scorer, r.scorer_index) for r in store.eval_results(run.id)}

        baseline = cases(previous)
        if not baseline or current.label != previous.label or cases(current) != baseline:
            _console.print("Cannot compare runs with missing or different cases, scorers or labels")
            return 2
    d = diff_runs(args.current, args.previous, store=store)
    _console.print(f"regressed: [{'red' if d.regressed else 'green'}]{d.regressed}[/]")
    _console.print(f"newly failing: {d.newly_failing or 'none'}")
    _console.print(f"newly passing: {d.newly_passing or 'none'}")
    if d.score_deltas:
        _console.print("judge score deltas (±0.1):")
        for k, v in d.score_deltas.items():
            _console.print(f"  {k}: {v:+.2f}")
    if d.latency_deltas:
        _console.print("latency deltas (±20%):")
        for k, v in d.latency_deltas.items():
            _console.print(f"  {k}: {v * 100:+.0f}%")
    if d.cost_deltas:
        _console.print("cost deltas (±20%):")
        for k, v in d.cost_deltas.items():
            _console.print(f"  {k}: {v * 100:+.0f}%")
    return int(args.fail_on_regression and d.regressed)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lens")
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("traces")
    t.add_argument("--limit", type=int, default=20)
    t.add_argument("--db", default=None)
    t.set_defaults(func=_cmd_traces)

    s = sub.add_parser("show")
    s.add_argument("trace_id")
    s.add_argument("--db", default=None)
    s.add_argument("--full", action="store_true")
    s.set_defaults(func=_cmd_show)

    e = sub.add_parser("eval")
    e.add_argument("spec")
    e.add_argument("--dataset", required=True)
    e.add_argument("--db", default=None)
    e.set_defaults(func=_cmd_eval)

    r = sub.add_parser("report")
    r.add_argument("run_id")
    r.add_argument("--db", default=None)
    r.set_defaults(func=_cmd_report)

    d = sub.add_parser("diff")
    d.add_argument("current")
    d.add_argument("previous")
    d.add_argument("--fail-on-regression", action="store_true")
    d.add_argument("--db", default=None)
    d.set_defaults(func=_cmd_diff)

    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
