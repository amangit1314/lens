from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .schema import ATTR_IS_JUDGE

_log = logging.getLogger("lens")

_DDL = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT,
    started_at TEXT NOT NULL, ended_at TEXT, git_sha TEXT, meta_json TEXT
);
CREATE TABLE IF NOT EXISTS spans (
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, trace_id TEXT NOT NULL,
    parent_span_id TEXT, name TEXT NOT NULL, kind TEXT NOT NULL,
    started_at TEXT NOT NULL, ended_at TEXT, duration_ms REAL,
    status TEXT, error TEXT, model TEXT,
    input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL,
    attributes_json TEXT, input_json TEXT, output_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id);
CREATE INDEX IF NOT EXISTS idx_spans_run ON spans(run_id);
CREATE TABLE IF NOT EXISTS eval_results (
    run_id TEXT NOT NULL, case_id TEXT NOT NULL, scorer TEXT NOT NULL,
    scorer_index INTEGER NOT NULL DEFAULT 0,
    passed INTEGER NOT NULL, score REAL, detail_json TEXT, trace_id TEXT,
    PRIMARY KEY (run_id, case_id, scorer, scorer_index)
);
"""


@dataclass
class SpanRow:
    id: str
    run_id: str
    trace_id: str
    parent_span_id: str | None
    name: str
    kind: str
    started_at: str
    ended_at: str | None
    duration_ms: float | None
    status: str | None
    error: str | None
    model: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    attributes: dict
    input: object | None
    output: object | None


@dataclass
class SpanNode(SpanRow):
    children: list["SpanNode"] = field(default_factory=list)


@dataclass
class TraceHeader:
    trace_id: str
    name: str
    span_count: int
    duration_ms: float | None
    cost_usd: float | None
    status: str | None
    started_at: str


@dataclass
class RunRow:
    id: str
    kind: str
    label: str | None
    started_at: str
    ended_at: str | None
    git_sha: str | None
    meta: dict


@dataclass
class EvalResultRow:
    run_id: str
    case_id: str
    scorer: str
    passed: bool
    score: float | None
    detail: dict
    trace_id: str | None
    scorer_index: int = 0


class Store:
    def __init__(self, db_path: str | Path):
        self.capture = os.getenv("LENS_CAPTURE_PAYLOADS", "1") == "1"
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False + a write lock: threaded host apps (Flask/FastAPI
        # sync routes, Celery, ThreadPoolExecutor) share one connection safely.
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_DDL)
        self._migrate()
        self._conn.commit()

    def _migrate(self) -> None:
        cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(eval_results)")}
        if "scorer_index" not in cols:
            self._conn.execute(
                "ALTER TABLE eval_results ADD COLUMN scorer_index INTEGER NOT NULL DEFAULT 0"
            )

    @staticmethod
    def resolve_path(explicit: str | None = None) -> Path:
        if explicit:
            return Path(explicit)
        env = os.environ.get("LENS_DB")
        if env:
            return Path(env)
        return Path.cwd() / ".lens" / "traces.db"

    # ---- writers ----
    def insert_run(self, id, kind, label, started_at, git_sha, meta) -> None:
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?)",
                    (id, kind, label, started_at, None, git_sha, json.dumps(meta or {}) if self.capture else "{}"),
                )
                self._conn.commit()
        except sqlite3.Error as e:  # never break the host app
            _log.warning("lens: failed to insert run %s: %r", id, e)

    def finalize_run(self, id, ended_at) -> None:
        try:
            with self._lock:
                self._conn.execute("UPDATE runs SET ended_at=? WHERE id=?", (ended_at, id))
                self._conn.commit()
        except sqlite3.Error as e:
            _log.warning("lens: failed to finalize run %s: %r", id, e)

    def insert_span(self, r: SpanRow) -> None:
        attrs = r.attributes or {}
        if not self.capture:
            attrs = {ATTR_IS_JUDGE: True} if attrs.get(ATTR_IS_JUDGE) is True else {}
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT INTO spans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        r.id, r.run_id, r.trace_id, r.parent_span_id, r.name, r.kind,
                        r.started_at, r.ended_at, r.duration_ms, r.status, r.error if self.capture else None, r.model,
                        r.input_tokens, r.output_tokens, r.cost_usd,
                        json.dumps(attrs),
                        _dump(r.input) if self.capture else None,
                        _dump(r.output) if self.capture else None,
                    ),
                )
                self._conn.commit()
        except sqlite3.IntegrityError:
            _log.warning("lens: duplicate span id %s skipped", r.id)

    def insert_eval_result(self, run_id, case_id, scorer, passed, score, detail,
                           trace_id, scorer_index: int = 0) -> None:
        try:
            with self._lock:
                self._conn.execute(
                    "INSERT OR REPLACE INTO eval_results "
                    "(run_id, case_id, scorer, scorer_index, passed, score, detail_json, trace_id) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (run_id, case_id, scorer, int(scorer_index), int(passed), score,
                     json.dumps(detail or {}) if self.capture else "{}", trace_id),
                )
                self._conn.commit()
        except sqlite3.Error as e:
            _log.warning(
                "lens: failed to persist eval result %s/%s/%s: %r",
                run_id, case_id, scorer, e,
            )

    # ---- readers ----
    def get_run(self, run_id) -> RunRow | None:
        row = self._conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return _run_row(row) if row else None

    def spans_for_trace(self, trace_id) -> list[SpanRow]:
        rows = self._conn.execute(
            "SELECT * FROM spans WHERE trace_id=? ORDER BY started_at", (trace_id,)
        ).fetchall()
        return [_span_row(r) for r in rows]

    def resolve_trace_id(self, prefix: str) -> str | None:
        rows = self._conn.execute(
            "SELECT DISTINCT trace_id FROM spans WHERE substr(trace_id, 1, ?) = ? LIMIT 2",
            (len(prefix), prefix),
        ).fetchall()
        return rows[0][0] if len(rows) == 1 else None

    def span_tree(self, trace_id) -> list[SpanNode]:
        nodes = {r.id: SpanNode(**{**r.__dict__}) for r in map(_to_node, self.spans_for_trace(trace_id))}
        roots: list[SpanNode] = []
        for n in nodes.values():
            parent = nodes.get(n.parent_span_id) if n.parent_span_id else None
            (parent.children if parent else roots).append(n)
        return roots

    def recent_traces(self, limit: int) -> list[TraceHeader]:
        # cost_usd excludes judge spans (json_extract on ATTR_IS_JUDGE), matching
        # the convention eval/report.py and eval/runner.py already use for their
        # cost figures — previously this summed every span's cost unconditionally,
        # so `lens traces` and report.html disagreed on the same trace's cost.
        rows = self._conn.execute(
            """
            SELECT trace_id,
                   MIN(started_at) AS started_at,
                   COUNT(*) AS span_count,
                   SUM(CASE WHEN json_extract(attributes_json, '$."lens.is_judge"') IS 1
                            THEN 0 ELSE COALESCE(cost_usd, 0) END) AS cost_usd
            FROM spans GROUP BY trace_id
            ORDER BY started_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            # A case trace can have two parentless rows: the case's own root span,
            # and a judge span force-attached to the same trace_id after the case
            # span closes (see trace.py's _eval_trace_id). Without excluding the
            # judge row and ordering deterministically, `LIMIT 1` picked whichever
            # row SQLite happened to return first — name/duration/status for
            # eval-case rows were incidental. Exclude the judge row and take the
            # earliest (the case root always starts before its judge span).
            root = self._conn.execute(
                """
                SELECT name, duration_ms, status FROM spans
                WHERE trace_id=? AND parent_span_id IS NULL
                  AND json_extract(attributes_json, '$."lens.is_judge"') IS NOT 1
                ORDER BY started_at ASC LIMIT 1
                """,
                (r["trace_id"],),
            ).fetchone()
            out.append(TraceHeader(
                trace_id=r["trace_id"], name=root["name"] if root else "?",
                span_count=r["span_count"],
                duration_ms=root["duration_ms"] if root else None,
                cost_usd=r["cost_usd"], status=root["status"] if root else None,
                started_at=r["started_at"],
            ))
        return out

    def eval_results(self, run_id) -> list[EvalResultRow]:
        rows = self._conn.execute(
            "SELECT * FROM eval_results WHERE run_id=? ORDER BY case_id, scorer_index", (run_id,)
        ).fetchall()
        return [
            EvalResultRow(
                run_id=r["run_id"], case_id=r["case_id"], scorer=r["scorer"],
                passed=bool(r["passed"]), score=r["score"],
                detail=json.loads(r["detail_json"] or "{}"), trace_id=r["trace_id"],
                scorer_index=r["scorer_index"],
            )
            for r in rows
        ]

    def latest_eval_run(self, label, before: str) -> RunRow | None:
        row = self._conn.execute(
            "SELECT * FROM runs WHERE kind='eval' AND label=? AND started_at<? ORDER BY started_at DESC LIMIT 1",
            (label, before),
        ).fetchone()
        return _run_row(row) if row else None


def _dump(v) -> str | None:
    if v is None:
        return None
    try:
        s = json.dumps(v, default=str)
    except (TypeError, ValueError):
        s = json.dumps(str(v))
    limit = int(os.environ.get("LENS_MAX_PAYLOAD", "8192"))
    if len(s) <= limit:
        return s
    # Never store a mid-token JSON fragment: wrap the preview so the column
    # always holds valid JSON that _span_row can load back. A fixed
    # s[:limit] slice can't guarantee the final wrapped JSON stays under
    # `limit` — re-escaping quotes/backslashes/control chars in the slice can
    # grow it — so shrink and retry until it actually fits (converges in a
    # handful of iterations; each retry removes at least the prior overshoot).
    preview_len = limit
    while True:
        wrapped = json.dumps({"_lens_truncated": True, "preview": s[:preview_len]})
        overshoot = len(wrapped) - limit
        if overshoot <= 0 or preview_len <= 0:
            return wrapped
        preview_len = max(0, preview_len - overshoot)


def _load_payload(raw: str | None):
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        # Tolerate any legacy/corrupt row — a reader must never raise.
        return raw


def _run_row(row) -> RunRow:
    return RunRow(
        id=row["id"], kind=row["kind"], label=row["label"], started_at=row["started_at"],
        ended_at=row["ended_at"], git_sha=row["git_sha"],
        meta=json.loads(row["meta_json"] or "{}"),
    )


def _span_row(row) -> SpanRow:
    return SpanRow(
        id=row["id"], run_id=row["run_id"], trace_id=row["trace_id"],
        parent_span_id=row["parent_span_id"], name=row["name"], kind=row["kind"],
        started_at=row["started_at"], ended_at=row["ended_at"], duration_ms=row["duration_ms"],
        status=row["status"], error=row["error"], model=row["model"],
        input_tokens=row["input_tokens"], output_tokens=row["output_tokens"],
        cost_usd=row["cost_usd"], attributes=json.loads(row["attributes_json"] or "{}"),
        input=_load_payload(row["input_json"]),
        output=_load_payload(row["output_json"]),
    )


def _to_node(r: SpanRow) -> SpanRow:
    return r
