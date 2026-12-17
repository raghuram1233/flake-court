"""Run a project's tests once under one condition."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from . import conditions

BACKEND_ROOT = Path(__file__).resolve().parent.parent
PROJECTS_DIR = BACKEND_ROOT / "projects"


def list_projects() -> list[dict]:
    """Each project folder, with the targets you can pick: the whole suite or one file."""
    out = []
    for p in sorted(PROJECTS_DIR.iterdir()):
        if not p.is_dir():
            continue
        tests = sorted(str(f.relative_to(p)).replace("\\", "/") for f in (p / "tests").glob("test_*.py"))
        names = []
        for f in tests:
            names += [f"{f}::{m}" for m in re.findall(r"^def (test_\w+)", (p / f).read_text(), re.M)]
        out.append({"name": p.name, "targets": ["tests"] + tests + names})
    return out


def project_dir(name: str) -> Path:
    path = (PROJECTS_DIR / name).resolve()
    if path.parent != PROJECTS_DIR.resolve() or not path.is_dir():
        raise ValueError(f"unknown project: {name}")
    return path


def safe_path(root: Path, rel: str) -> Path:
    path = (root / rel).resolve()
    if root.resolve() not in path.parents:
        raise ValueError(f"path outside project: {rel}")
    return path


def run_one(project: str, target: str, cond: dict, patch: dict | None = None, timeout: int = 60) -> dict:
    """Copy the project to a temp folder, apply the patch if any, run pytest
    under the condition. Returns {passed, failed_tests, log, duration_ms}."""
    if target.startswith("-"):
        raise ValueError("bad target")
    src = project_dir(project)
    with tempfile.TemporaryDirectory(prefix="flake-") as tmp:
        work = Path(tmp) / "p"
        shutil.copytree(src, work, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        if patch:
            safe_path(work, patch["path"]).write_text(patch["content"], encoding="utf-8")
        junit = Path(tmp) / "junit.xml"
        env = {
            **os.environ,
            **conditions.to_env(cond),
            "PYTHONPATH": os.pathsep.join([str(BACKEND_ROOT), str(work)] + sys.path),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "flakecourt.pytest_plugin",
               "-p", "no:cacheprovider", f"--junitxml={junit}", target]
        t0 = time.monotonic()
        try:
            proc = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=timeout)
            log, code = proc.stdout + proc.stderr, proc.returncode
        except subprocess.TimeoutExpired as e:
            log, code = f"timed out after {timeout}s\n{e.stdout or ''}", -1
        duration = int((time.monotonic() - t0) * 1000)
        failed = _failed_tests(junit)
    return {
        "passed": code == 0,
        "failed_tests": failed,
        "log": log[-4000:],
        "duration_ms": duration,
    }


def _failed_tests(junit: Path) -> list[str]:
    if not junit.exists():
        return []
    failed = []
    for case in ET.parse(junit).iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            failed.append(case.get("name", "?"))
    return failed
