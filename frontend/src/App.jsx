import { useEffect, useRef, useState } from "react";
import { getProjects, getRun, requestFix, startRun } from "./api.js";

const fmtOffset = (h) => (h === 0 ? "UTC" : `UTC${h > 0 ? "+" : ""}${h}`);

function localTime(cond) {
  const t = new Date(cond.now + "Z");
  t.setTime(t.getTime() + cond.tz_offset * 3600 * 1000);
  return t.toISOString().slice(0, 16).replace("T", " ");
}

// Poll a run until it (and, if asked, its fix) settles.
function useRun(id) {
  const [run, setRun] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!id) return setRun(null);
    let stop = false;
    let timer;
    let failures = 0;
    const tick = async () => {
      try {
        const r = await getRun(id);
        if (stop) return;
        failures = 0;
        setRun(r);
        setError("");
        const busy = r.status !== "done" || r.fix_status === "working";
        timer = setTimeout(tick, busy ? 1500 : 5000);
      } catch (e) {
        if (!stop) {
          // a busy API can drop one poll; only show an error if it keeps failing
          if (++failures >= 3) setError(e.message);
          timer = setTimeout(tick, 3000);
        }
      }
    };
    tick();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [id]);
  return [run, error, setRun];
}

function Grid({ run, title, onPick, picked }) {
  const total = run?.total ?? 100;
  const byIndex = new Map((run?.results ?? []).map((r) => [r.index, r]));
  const failed = (run?.results ?? []).filter((r) => !r.passed).length;
  const done = run?.results?.length ?? 0;
  return (
    <div className="grid-card">
      <div className="grid-head">
        <h3>{title}</h3>
        <span className="muted">
          {done < total ? `${done}/${total} runs…` : failed ? `${failed} failed · ${total - failed} passed` : `all ${total} passed`}
        </span>
      </div>
      <div className="grid">
        {Array.from({ length: total }, (_, i) => {
          const r = byIndex.get(i);
          const cls = !r ? "sq pending" : r.passed ? "sq pass" : "sq fail";
          const tip = r
            ? `#${i + 1} ${r.passed ? "PASS" : "FAIL"}\nlocal time ${localTime(r.condition)} (${fmtOffset(r.condition.tz_offset)})\norder ${r.condition.order} · seed ${r.condition.seed}`
            : `#${i + 1} running…`;
          return (
            <button
              key={i}
              className={cls + (picked?.index === i && picked?.run === run?.run_id ? " picked" : "")}
              title={tip}
              aria-label={tip}
              disabled={!r}
              onClick={() => onPick?.({ run: run.run_id, index: i, result: r })}
            />
          );
        })}
      </div>
    </div>
  );
}

function Verdict({ analysis }) {
  if (!analysis) return null;
  return (
    <section className="card">
      <h2>Verdict</h2>
      <p className="verdict">{analysis.verdict}</p>
      {analysis.failed > 0 && analysis.failed < analysis.total && (
        <>
          <p className="muted small">How much of the failure pattern each condition explains:</p>
          <div className="factors">
            {analysis.factors.map((f) => (
              <div key={f.factor} className={"factor" + (f.factor === analysis.cause ? " cause" : "")}>
                <span className="factor-name">{f.label}</span>
                <span className="bar">
                  <span style={{ width: `${Math.round(f.explained * 100)}%` }} />
                </span>
                <span className="pct">{Math.round(f.explained * 100)}%</span>
                {f.split && <span className="when muted small">best split: {f.split.when}</span>}
              </div>
            ))}
          </div>
          {analysis.failing_tests && (
            <p className="muted small">
              Failing tests:{" "}
              {Object.entries(analysis.failing_tests).map(([t, n]) => (
                <code key={t}>
                  {t} ×{n}{" "}
                </code>
              ))}
            </p>
          )}
        </>
      )}
    </section>
  );
}

// Small line diff (LCS) for one file.
function diffLines(a, b) {
  const x = a.split("\n");
  const y = b.split("\n");
  const m = x.length;
  const n = y.length;
  const L = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--)
    for (let j = n - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = [];
  let i = 0;
  let j = 0;
  while (i < m || j < n) {
    if (i < m && j < n && x[i] === y[j]) out.push({ t: " ", s: x[i++], k: j++ });
    else if (i < m && (j === n || L[i + 1][j] >= L[i][j + 1])) out.push({ t: "-", s: x[i++] });
    else out.push({ t: "+", s: y[j++] });
  }
  // keep changed lines with 2 lines of context
  const keep = new Set();
  out.forEach((l, idx) => {
    if (l.t !== " ") for (let d = -2; d <= 2; d++) keep.add(idx + d);
  });
  return out.filter((_, idx) => keep.has(idx));
}

function fixLabel(mode) {
  if (mode === "bedrock") return "AI · Amazon Bedrock + Strands Agents";
  if (mode?.startsWith("ollama:")) return `AI · Strands Agents + ${mode.slice(7)} (open-source, on this PC)`;
  return mode;
}

function FixPanel({ fix }) {
  return (
    <section className="card">
      <h2>
        Suggested fix <span className={"badge" + (fix.mode === "bedrock" || fix.mode?.startsWith("ollama:") ? "" : " warn")}>{fixLabel(fix.mode)}</span>
      </h2>
      <p>{fix.explanation}</p>
      <pre className="diff">
        <div className="diff-file">{fix.path}</div>
        {diffLines(fix.original ?? "", fix.content).map((l, i) => (
          <div key={i} className={l.t === "+" ? "add" : l.t === "-" ? "del" : ""}>
            {l.t} {l.s}
          </div>
        ))}
      </pre>
    </section>
  );
}

export default function App() {
  const [projects, setProjects] = useState([]);
  const [project, setProject] = useState("");
  const [target, setTarget] = useState("tests");
  const [runId, setRunId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [picked, setPicked] = useState(null);
  const [run, runErr, setRun] = useRun(runId);
  const [fixRun] = useRun(run?.fix_run_id);
  const logRef = useRef(null);

  useEffect(() => {
    getProjects()
      .then((p) => {
        setProjects(p);
        if (p[0]) setProject(p[0].name);
      })
      .catch((e) => setErr(`Can't reach the API: ${e.message}`));
  }, []);

  useEffect(() => {
    if (picked) logRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [picked]);

  const targets = projects.find((p) => p.name === project)?.targets ?? ["tests"];

  async function go() {
    setBusy(true);
    setErr("");
    setPicked(null);
    try {
      const { run_id } = await startRun(project, target);
      setRun(null);
      setRunId(run_id);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function fixIt() {
    setErr("");
    try {
      await requestFix(run.run_id);
      setRun({ ...run, fix_status: "working", fix_error: null });
    } catch (e) {
      setErr(e.message);
    }
  }

  const running = run && run.status !== "done";
  const canFix = run?.status === "done" && run.analysis?.failed > 0 && run.fix_status !== "working" && !run.fix_run_id;

  return (
    <div className="page">
      <div className="snow" aria-hidden="true" />
      <header>
        <h1>
          <span className="flake">❄</span> Flake Court
        </h1>
        <p className="tagline">
          Finds code that will break at New Year, and proves the fix works, so the on-call engineer can enjoy the holiday.
        </p>
      </header>

      <section className="card controls">
        <label>
          Project
          <select value={project} onChange={(e) => (setProject(e.target.value), setTarget("tests"))}>
            {projects.map((p) => (
              <option key={p.name}>{p.name}</option>
            ))}
          </select>
        </label>
        <label className="grow">
          Test
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            {targets.map((t) => (
              <option key={t} value={t}>
                {t === "tests" ? "All tests" : t}
              </option>
            ))}
          </select>
        </label>
        <button className="primary" onClick={go} disabled={!project || busy || running}>
          {running ? "Running…" : "Run it 100 times"}
        </button>
        <p className="muted small full">
          Each run changes the date, timezone, test order and random seed. On AWS, Step Functions runs all 100 at once on Lambda.
        </p>
      </section>

      {(err || runErr) && <p className="error">{err || runErr}</p>}

      {run && (
        <section className="grids">
          <Grid run={run} title="Before" onPick={setPicked} picked={picked} />
          {(run.fix_run_id || fixRun) && <Grid run={fixRun} title="After fix (same 100 conditions)" onPick={setPicked} picked={picked} />}
        </section>
      )}

      {picked?.result && (
        <section className="card" ref={logRef}>
          <h2>
            Run #{picked.index + 1}: <span className={picked.result.passed ? "ok" : "bad"}>{picked.result.passed ? "passed" : "failed"}</span>
          </h2>
          <p className="muted small">
            Code saw {localTime(picked.result.condition)} ({fmtOffset(picked.result.condition.tz_offset)}) · order {picked.result.condition.order} · seed{" "}
            {picked.result.condition.seed} · {picked.result.duration_ms} ms
          </p>
          <pre className="log">{picked.result.log}</pre>
        </section>
      )}

      <Verdict analysis={run?.analysis} />

      {run?.status === "done" && run.analysis?.failed > 0 && (canFix || run.fix_status === "working" || run.fix_status === "error") && (
        <section className="card">
          {run.fix_status === "working" ? (
            <p className="working">
              <span className="spinner" /> The agent is reading the code and testing fixes against the failing conditions…
            </p>
          ) : canFix ? (
            <button className="primary" onClick={fixIt}>
              Suggest a fix and prove it
            </button>
          ) : null}
          {run.fix_status === "error" && <p className="error">Fix failed: {run.fix_error}</p>}
        </section>
      )}

      {run?.fix && <FixPanel fix={run.fix} />}
      {fixRun?.analysis && (
        <p className={"proof " + (fixRun.analysis.failed ? "bad" : "ok")}>
          {fixRun.analysis.failed
            ? `After the fix, ${fixRun.analysis.failed} of ${fixRun.analysis.total} runs still fail.`
            : `Proven: with the fix, all ${fixRun.analysis.total} runs pass under the same conditions that failed before.`}
        </p>
      )}

      <footer className="muted small">Built for Winter Hacks · AWS Lambda · Step Functions · DynamoDB · S3 · Bedrock · Strands Agents · API Gateway · Amplify</footer>
    </div>
  );
}
