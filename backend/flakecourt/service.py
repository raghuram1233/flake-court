"""The app's logic, shared by the local server and the AWS Lambda handlers.

`launch(run_id, conditions)` starts the test runs: on AWS it starts a Step
Functions execution (one Lambda per run, side by side); locally it uses threads.
"""

import time
import uuid
from typing import Callable

from . import analysis, conditions, fixer, runner

Launch = Callable[[str, list[dict]], None]


def start_run(store, launch: Launch, project: str, target: str, n: int = 100,
              conds: list[dict] | None = None, patch: dict | None = None, parent: str | None = None) -> dict:
    projects = {p["name"]: p for p in runner.list_projects()}
    if project not in projects or target not in projects[project]["targets"]:
        raise ValueError("unknown project or test target")
    conds = conds or conditions.generate(max(1, min(int(n), 200)))
    meta = {
        "run_id": uuid.uuid4().hex[:12],
        "project": project,
        "target": target,
        "status": "running",
        "total": len(conds),
        "created_at": time.time(),
        "parent_run_id": parent,
        "patch": patch,
    }
    store.create_run(meta)
    launch(meta["run_id"], conds)
    return meta


def execute_one(store, run_id: str, index: int, cond: dict) -> dict:
    meta = store.get_meta(run_id)
    r = runner.run_one(meta["project"], meta["target"], cond, meta.get("patch"))
    result = {
        "index": index,
        "condition": cond,
        "passed": r["passed"],
        "failed_tests": r["failed_tests"],
        "duration_ms": r["duration_ms"],
        "log": r["log"][-1500:],
    }
    store.put_result(run_id, result, r["log"])
    return {"index": index, "passed": r["passed"]}


def finish(store, run_id: str) -> dict:
    a = analysis.analyze(store.get_results(run_id))
    store.update_run(run_id, status="done", analysis=a, finished_at=time.time())
    return a


def get_run(store, run_id: str) -> dict | None:
    meta = store.get_meta(run_id)
    if not meta:
        return None
    results = store.get_results(run_id)
    meta["results"] = results
    meta["done"] = len(results)
    if meta.get("patch"):
        meta["patch"] = {"path": meta["patch"]["path"]}  # content is shown via the parent's fix
    return meta


def do_fix(store, launch: Launch, run_id: str):
    """Ask the agent for a fix, then rerun the same conditions with it applied."""
    meta = store.get_meta(run_id)
    try:
        if meta.get("status") != "done":
            raise RuntimeError("wait for the run to finish first")
        results = store.get_results(run_id)
        if all(r["passed"] for r in results):
            raise RuntimeError("nothing to fix: every run passed")
        fix = fixer.suggest_fix(meta["project"], meta["target"], results, meta["analysis"])
        fix["original"] = runner.safe_path(runner.project_dir(meta["project"]), fix["path"]).read_text(encoding="utf-8")
        child = start_run(
            store, launch, meta["project"], meta["target"],
            conds=[r["condition"] for r in results],
            patch={"path": fix["path"], "content": fix["content"]},
            parent=run_id,
        )
        store.update_run(run_id, fix=fix, fix_run_id=child["run_id"], fix_status="done")
    except Exception as e:  # shown to the user in the UI
        store.update_run(run_id, fix_status="error", fix_error=f"{type(e).__name__}: {e}")
