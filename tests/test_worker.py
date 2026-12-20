import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor

import pytest

import lens


def worker(db, context, job):
    lens.configure(db)
    with lens.span(job, parent_context=context) as sp:
        with lens.span("child", parent_context=context) as child:
            assert child.parent_span_id == sp.id
        return os.getpid(), sp.trace_id


def test_two_worker_jobs(tmp_path):
    db = str(tmp_path / "worker.db")
    store = lens.configure(db).store
    jobs = []
    with ProcessPoolExecutor(2, mp_context=multiprocessing.get_context("spawn")) as pool:
        for job in ("first", "second"):
            with lens.span("submit") as root:
                jobs.append((job, root, pool.submit(worker, db, lens.trace_context(), job)))
        assert lens.trace_context() is None
        assert jobs[0][1].trace_id != jobs[1][1].trace_id
        for job, root, future in jobs:
            pid, trace_id = future.result(timeout=30)
            assert pid != os.getpid() and trace_id == root.trace_id
            tree, = store.span_tree(trace_id)
            child, = tree.children
            assert child.name == job and child.parent_span_id == root.id
            assert child.children[0].name == "child"


@pytest.mark.parametrize("context", [None, {}, "bad", "0"*32 + ":" + "1"*32,
                                     "1"*32 + ":" + "g"*32])
def test_invalid_context_starts_root(tmp_path, context):
    lens.configure(str(tmp_path / "worker.db"))
    with lens.span("worker", parent_context=context) as sp:
        assert sp.parent_span_id is None and len(sp.trace_id) == 32
