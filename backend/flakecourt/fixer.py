"""Suggest a small fix with a Strands agent, on a local Ollama model or Amazon Bedrock.

The agent can read the project's files and try a candidate fix: `try_fix`
reruns the tests under the conditions that failed (plus a few that passed)
and reports back, so the agent only answers with a fix it has checked.
"""

import os
import re
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, Field

from . import runner

DEBUG = os.environ.get("FLAKE_DEBUG") == "1"


def _log(*a):
    if DEBUG:
        import sys, time
        print(time.strftime("%H:%M:%S"), "[fixer]", *a, file=sys.stderr, flush=True)

SYSTEM_PROMPT = """You fix flaky tests. A test passes most of the time but fails under
certain conditions (date, timezone, test order or random seed). You are told which
condition causes the failures. Find the bug in the application code (not the tests),
make the smallest change that fixes it, and check it with try_fix before answering.
Never weaken or delete a test. Keep the rest of the file exactly as it is.
Use only the Python standard library: no new packages (no pytz, no dateutil).
How the conditions are applied: the clock is frozen with freezegun, and the
timezone is the user's local timezone, given as freezegun's tz_offset. So the
user's local time is exactly what datetime.now() and date.today() return, and
datetime.utcnow() is UTC. Code that reads a timezone some other way
(astimezone(), time.localtime(), utcoffset()) sees the machine's real timezone,
not the simulated one."""


class Fix(BaseModel):
    path: str = Field(description="Project-relative path of the file you changed")
    explanation: str = Field(description="Two or three plain sentences: what the bug was and what you changed")


def _debug_stream(**kw):
    import sys
    if "data" in kw:
        sys.stderr.write(kw["data"]); sys.stderr.flush()
    elif kw.get("current_tool_use", {}).get("name") and kw.get("event", {}).get("contentBlockStart"):
        _log("model calls tool", kw["current_tool_use"]["name"])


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

    root = runner.project_dir(project)
    conds = _sample(results)
    best: dict = {}
    if os.environ.get("FLAKE_AI") == "ollama":
        return _guided_fix(project, target, results, analysis, conds)

    @tool
    def list_files() -> list[str]:
        """List the Python files in the project."""
        _log("list_files")
        return sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*.py"))

    @tool
    def read_file(path: str) -> str:
        """Read one file from the project.

        Args:
            path: Project-relative path, e.g. shop/orders.py
        """
        _log("read_file", path)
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
        _log("try_fix", path, f"{ok}/{len(out)} passed", f"{len(new_content)} chars")
        if ok == len(out):
            best.update(patch)
        lines = [f"{ok}/{len(out)} runs passed."]
        for c, r in zip(conds, out):
            if not r["passed"]:
                lines.append(f"FAILED under {c}: {r['log'][-800:]}")
        return "\n".join(lines)

    model, mode = _model()
    agent = Agent(
        model=model,
        tools=[list_files, read_file, try_fix],
        system_prompt=SYSTEM_PROMPT,
        structured_output_model=Fix,
        callback_handler=_debug_stream if DEBUG else None,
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
        "mode": mode,
    }


GUIDED_FORMAT = """Answer in exactly this format and nothing else:
FILE: <project-relative path of the one application file you changed>
```python
<the complete corrected file, every line kept as it was (docstring and comments too) except the lines you fix>
```
WHY: <two or three plain sentences: what the bug was and what you changed>"""


def _guided_fix(project: str, target: str, results: list[dict], analysis: dict, conds: list[dict]) -> dict:
    """Fix loop for small local models, which are unreliable at picking tools
    themselves: hand the model the code and the failure, let it answer with a
    corrected file, check that file under the failing conditions, and send any
    failure back. Like the tool agent, it only returns a fix that passed."""
    from strands import Agent

    root = runner.project_dir(project)
    files = {
        str(p.relative_to(root)).replace("\\", "/"): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*.py"))
        if p.stat().st_size and "__pycache__" not in p.parts
    }
    app = {k: v for k, v in files.items() if not k.startswith("tests/")}
    tests = {k: v for k, v in files.items() if k.startswith("tests/")}
    show = lambda fs: "\n\n".join(f"### {k}\n```python\n{v}```" for k, v in fs.items())
    failing = next(r for r in results if not r["passed"])

    model, mode = _model()
    new_agent = lambda: Agent(model=model, system_prompt=SYSTEM_PROMPT,
                              callback_handler=_debug_stream if DEBUG else None)
    agent = new_agent()
    NT = "/no_think\n" if "qwen3" in mode else ""  # qwen3's switch to skip its reasoning
    message = first = (
        NT +
        f"Project: {project}. Test target: {target}.\n"
        f"Analysis: {analysis.get('verdict')}\n"
        f"Failing tests: {analysis.get('failing_tests')}\n"
        f"One failure, under {failing['condition']}:\n{failing['log'][-1200:]}\n\n"
        f"Application files (fix the bug here):\n{show(app)}\n\n"
        f"Test files (never change these):\n{show(tests)}\n\n{GUIDED_FORMAT}"
    )
    last = ""
    for attempt in range(1, 5):
        try:
            text = re.sub(r"<think>.*?</think>", "", str(agent(message)), flags=re.S)
        except Exception as e:  # e.g. the reply ran past max_tokens: start over, asking for brevity
            if "MaxTokens" not in type(e).__name__:
                raise
            _log(f"attempt {attempt}: reply too long")
            last = "the reply was too long"
            agent, message = new_agent(), first + "\nBe brief: no reasoning, just the answer."
            continue
        m_file = re.search(r"FILE:\s*`?([\w./-]+\.py)`?", text)
        m_code = re.search(r"```(?:python)?\n(.*?)```", text, flags=re.S)
        m_why = re.search(r"WHY:\s*(.+)", text, flags=re.S)
        if not (m_file and m_code) or m_file[1] not in app:
            _log(f"attempt {attempt}: answer not in the expected format")
            last = "the answer was not in the expected format"
            message = NT + f"That answer was not in the expected format. {GUIDED_FORMAT}"
            continue
        patch = {"path": m_file[1], "content": m_code[1]}
        dropped = _dropped_docstring(app[patch["path"]], patch["content"])
        if dropped:
            _log(f"attempt {attempt}: dropped the module docstring")
            last = "it deleted lines it did not need to change"
            message = (NT + f"Your file deleted the docstring at the top of {patch['path']}. Keep every line you do "
                       f"not need to change, starting with:\n{dropped}\nChange only the line that causes the failure. "
                       + GUIDED_FORMAT)
            continue
        if _code_only(patch["content"]) == _code_only(app[patch["path"]]):
            _log(f"attempt {attempt}: no code changed")
            last = "it changed no code"
            message = (NT + f"You changed only comments: the code in {patch['path']} is exactly as before, "
                       "so the bug is still there. Change the line that causes the failure. " + GUIDED_FORMAT)
            continue
        out = _check(project, target, conds, patch)
        ok = sum(r["passed"] for r in out)
        _log(f"attempt {attempt}: {patch['path']} {ok}/{len(out)} passed")
        if ok == len(out):
            why = (m_why[1].strip() if m_why else "").split("\n\n")[0].strip()
            return {**patch, "explanation": why or "See the change below.",
                    "checked_on": len(conds), "mode": mode}
        bad = next(r for r in out if not r["passed"])
        last = f"{ok}/{len(out)} runs passed"
        message = (NT + f"That fix failed the check: {ok}/{len(out)} runs passed. "
                   f"A failure:\n{bad['log'][-1000:]}\nTry again. {GUIDED_FORMAT}")
    raise RuntimeError(f"The local model did not find a fix that passed its own check ({last}).")


def _dropped_docstring(original: str, new: str) -> str:
    """The original module docstring's first line if the new file lost it, else ''."""
    first = original.lstrip().splitlines()[0] if original.strip() else ""
    if first.startswith(('"""', "'''")) and first.strip() not in (ln.strip() for ln in new.splitlines()):
        return first
    return ""


def _code_only(src: str) -> list[str]:
    """The file's code lines without comments or blank lines, to spot a 'fix' that changed nothing."""
    return [ln.split("#")[0].rstrip() for ln in src.splitlines() if ln.split("#")[0].strip()]


def _model():
    """The model behind the agent: a local open-source model through Ollama
    (FLAKE_AI=ollama, no cloud account needed) or Amazon Bedrock (default)."""
    if os.environ.get("FLAKE_AI") == "ollama":
        from strands.models.ollama import OllamaModel

        model_id = os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:7b")
        model = OllamaModel(
            os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"),
            model_id=model_id,
            temperature=0.2,
            max_tokens=2500,
            keep_alive="30m",
            # A small context keeps the model on a 4 GB laptop GPU; the demo files are tiny.
            options={"num_ctx": int(os.environ.get("OLLAMA_NUM_CTX", "8192"))},
            # Skip the long "thinking" phase of reasoning models such as qwen3: much faster.
            additional_args={"think": os.environ.get("OLLAMA_THINK") == "1"},
        )
        return model, f"ollama:{model_id}"

    from strands.models import BedrockModel

    kwargs = {
        "region_name": os.environ.get("BEDROCK_REGION") or None,
        # Some accounts (e.g. new Free plan ones) allow Converse but not ConverseStream.
        "streaming": os.environ.get("BEDROCK_STREAMING", "1") != "0",
    }
    if os.environ.get("BEDROCK_MODEL_ID"):
        kwargs["model_id"] = os.environ["BEDROCK_MODEL_ID"]
    return BedrockModel(**kwargs), "bedrock"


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
