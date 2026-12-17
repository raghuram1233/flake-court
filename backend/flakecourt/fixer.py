"""Suggest a small fix with a Strands agent on Amazon Bedrock.

The agent can read the project's files and try a candidate fix: `try_fix`
reruns the tests under the conditions that failed (plus a few that passed)
and reports back, so the agent only answers with a fix it has checked.
"""

import os
import re
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, Field

from . import runner

SYSTEM_PROMPT = """You fix flaky tests. A test passes most of the time but fails under
certain conditions (date, timezone, test order or random seed). You are told which
condition causes the failures. Find the bug in the application code (not the tests),
make the smallest change that fixes it, and check it with try_fix before answering.
Never weaken or delete a test. Keep the rest of the file exactly as it is."""


class Fix(BaseModel):
    path: str = Field(description="Project-relative path of the file you changed")
    explanation: str = Field(description="Two or three plain sentences: what the bug was and what you changed")


def _sample(results: list[dict], k_fail: int = 5, k_pass: int = 3) -> list[dict]:
    fails = [r["condition"] for r in results if not r["passed"]]
    passes = [r["condition"] for r in results if r["passed"]]
    return fails[:k_fail] + passes[:k_pass]


def _check(project: str, target: str, conds: list[dict], patch: dict) -> list[dict]:
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(lambda c: runner.run_one(project, target, c, patch), conds))


def suggest_fix(project: str, target: str, results: list[dict], analysis: dict) -> dict:
    """Return {path, content, explanation, checked_on, mode}."""
    if os.environ.get("FLAKE_OFFLINE_FIX") == "1":
        return _offline_fix(project, target, results)

    from strands import Agent, tool
    from strands.models import BedrockModel

    root = runner.project_dir(project)
    conds = _sample(results)
    best: dict = {}

    @tool
    def list_files() -> list[str]:
        """List the Python files in the project."""
        return sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*.py"))

    @tool
    def read_file(path: str) -> str:
        """Read one file from the project.

        Args:
            path: Project-relative path, e.g. shop/orders.py
        """
        return runner.safe_path(root, path).read_text(encoding="utf-8")

    @tool
    def try_fix(path: str, new_content: str) -> str:
        """Replace one file with new_content and rerun the tests under the failing
        conditions and a few passing ones. Returns a pass/fail report.

        Args:
            path: Project-relative path of the file to replace
            new_content: The complete new file content
        """
        patch = {"path": path, "content": new_content}
        out = _check(project, target, conds, patch)
        ok = sum(r["passed"] for r in out)
        if ok == len(out):
            best.update(patch)
        lines = [f"{ok}/{len(out)} runs passed."]
        for c, r in zip(conds, out):
            if not r["passed"]:
                lines.append(f"FAILED under {c}: {r['log'][-800:]}")
        return "\n".join(lines)

    model_kwargs = {
        "region_name": os.environ.get("BEDROCK_REGION") or None,
        # Some accounts (e.g. new Free plan ones) allow Converse but not ConverseStream.
        "streaming": os.environ.get("BEDROCK_STREAMING", "1") != "0",
    }
    if os.environ.get("BEDROCK_MODEL_ID"):
        model_kwargs["model_id"] = os.environ["BEDROCK_MODEL_ID"]
    agent = Agent(
        model=BedrockModel(**model_kwargs),
        tools=[list_files, read_file, try_fix],
        system_prompt=SYSTEM_PROMPT,
        structured_output_model=Fix,
        callback_handler=None,
    )
    failing = [r for r in results if not r["passed"]][:3]
    prompt = (
        f"Project: {project}. Test target: {target}.\n"
        f"Analysis: {analysis.get('verdict')}\n"
        f"Failing tests: {analysis.get('failing_tests')}\n\n"
        + "\n\n".join(f"Failed under {r['condition']}:\n{r['log'][-1500:]}" for r in failing)
        + "\n\nFind the bug, fix it, confirm with try_fix, then answer."
    )
    result = agent(prompt)
    fix: Fix = result.structured_output
    if not best:
        raise RuntimeError("The agent did not find a fix that passed its own check.")
    return {
        "path": best["path"],
        "content": best["content"],
        "explanation": fix.explanation,
        "checked_on": len(conds),
        "mode": "bedrock",
    }


def _offline_fix(project: str, target: str, results: list[dict]) -> dict:
    """Offline stand-in for local demos without AWS: NOT AI. It only knows the
    festive-shop bug (calendar year paired with ISO week)."""
    path = "shop/orders.py"
    src = runner.safe_path(runner.project_dir(project), path).read_text(encoding="utf-8")
    new = re.sub(r"\{d\.year\} week \{d\.isocalendar\(\)\[1\]\}",
                 "{d.isocalendar().year} week {d.isocalendar().week}", src)
    if new == src:
        raise RuntimeError("Offline mode only knows the festive-shop bug; set up Bedrock for real fixes.")
    new = new.replace(
        "    # BUG: mixes the calendar year with the ISO week number.\n"
        "    # Jan 1, 2027 is in ISO week 53 of 2026, so this prints \"2027 week 53\".\n",
        "    # Use the ISO year with the ISO week: Jan 1, 2027 is \"2026 week 53\".\n",
    )
    conds = _sample(results)
    out = _check(project, target, conds, {"path": path, "content": new})
    return {
        "path": path,
        "content": new,
        "explanation": "The label paired the calendar year with the ISO week number. Around New Year "
        "they disagree (Jan 1, 2027 is in ISO week 53 of 2026). The fix uses the ISO year with the ISO week.",
        "checked_on": len(conds),
        "checked_passed": sum(r["passed"] for r in out),
        "mode": "offline (not AI)",
    }
