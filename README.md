# ❄ Flake Court

**Finds code that will break at New Year, and proves the fix works, so the on-call engineer can enjoy the holiday.**

Built for **Winter Hacks** (WeMakeDevs × AWS Builder Center, Dec 17–20, 2026).

**Demo video (2:25):** https://youtu.be/TLCp1KnhVTY

![The same test run 100 times: 9 runs fail around New Year. With the AI's fix, the same 100 conditions all pass.](docs/before-after.png)

## Quick start (Windows, no cloud account)

```powershell
git clone https://github.com/raghuram1233/flake-court
cd flake-court
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

It checks for Python 3.11+, Node 20+ and [Ollama](https://ollama.com/download), installs what the project needs, downloads the open-source model `qwen2.5-coder:7b` (about 5 GB, first run only), builds the site and opens http://localhost:8000. Pick **festive-shop**, click **Run it 100 times**, then **Suggest a fix and prove it**. No Ollama? Run `.\start.ps1 -Offline` for the built-in demo fix (not AI).

Some code works all year, then fails around January 1. Example: January 1, 2027 is in ISO week 53 of 2026. Careless code prints "2027 week 53", a week that does not exist. The tests pass in December, so nobody notices until the pager goes off on New Year's Eve.

Flake Court:

1. You pick a project and a test.
2. It runs the test **100 times, side by side**, each time changing the **date, timezone, test order and random seed**. On your PC it uses a thread pool. On AWS it uses Lambda and Step Functions.
3. It shows a 10×10 grid: green for a pass, red for a failure.
4. It works out **which condition causes the failures**, e.g. "When the date is Dec 27 to Jan 1: 12 of 27 runs failed. Otherwise: 0 of 73."

   ![Verdict: cause is the date, with how much each condition explains](docs/verdict.png)
5. An **AI agent (Strands Agents, AWS open source)** reads the code, tries fixes against the failing conditions, and suggests the smallest one that works. The model is a **local open-source model through Ollama**, or Amazon Bedrock.

   ![The AI's fix: use the ISO year with the ISO week](docs/fix.png)
6. It **reruns the same 100 conditions with the fix** and shows a second grid beside the first, all green.

## Architecture

The design is the same everywhere: a React site, an API, a fan-out of 100 test runs, an analysis step, and a fix agent. The primary way to run it is on your own PC. The AWS deployment is the cloud design and stays in the repo.

**On your PC (primary):**

```
React site  ──►  backend/local_server.py (Python, same API as the cloud)
                    │ thread pool: 100 pytest runs         │ fix agent
                    ▼                                      ▼
              analysis.py                    Strands Agents + Ollama (Qwen2.5-Coder, open source)
              in-memory store                tools: list_files, read_file, try_fix
```

**On AWS (cloud design, `template.yaml`):**

```
React site (AWS Amplify Hosting)
        │  HTTPS
        ▼
API Gateway (HTTP API) ──► Lambda: api
                              │ start execution            │ async invoke
                              ▼                            ▼
                 Step Functions state machine        Lambda: fix
                 ┌──────────────────────────┐        Strands Agents + Amazon Bedrock
                 │ Map (100 in parallel)    │        tools: list_files, read_file, try_fix
                 │   └► Lambda: run_test    │        └► starts a new run with the patch
                 │ Lambda: analyze          │
                 └──────────────────────────┘
                              │
                 DynamoDB (runs + results)    S3 (full pytest logs)
```

| Part | Where | What it does here |
|---|---|---|
| **Strands Agents** (AWS open source) + a local open-source model via **Ollama**, or **Amazon Bedrock** | Local or AWS | The fix agent: reads code, tests candidate fixes with a `try_fix` tool, answers only with a fix it has checked |
| **AWS SAM** (AWS open source) | AWS | Infrastructure as code: `template.yaml` |
| **AWS Lambda** | AWS | Runs pytest once per condition (`run_test`), works out the cause (`analyze`), serves the API (`api`), runs the fix agent (`fix`) |
| **AWS Step Functions** | AWS | Map state fans out the 100 runs in parallel, then calls `analyze` |
| **Amazon DynamoDB** | AWS | Run metadata, every result, the analysis and the fix |
| **Amazon S3** | AWS | Full log of every test run (kept 30 days) |
| **Amazon API Gateway** | AWS | HTTP API for the website |
| **AWS Amplify Hosting** | AWS | Hosts the React site |

### How a condition is applied

`backend/flakecourt/pytest_plugin.py` is a pytest plugin loaded with `-p flakecourt.pytest_plugin`. It reads the condition from environment variables and uses [freezegun](https://github.com/spulec/freezegun) to freeze the clock (UTC time plus timezone offset), seeds `random`, and reorders the collected tests. The project under test needs no changes.

### How the cause is found

For each factor (date, timezone, test order, seed), `analysis.py` searches for the yes/no question that best separates passes from failures, scored by information gain:

- **date:** every window of days around New Year ("the date is Dec 28 to Jan 1")
- **timezone:** groups of offsets, and "the local date differs from the UTC date"
- **test order, seed:** groups of values ("random seed is 0, 2, 3, 5 or 6")

The factor that explains the most is the cause. Unit tests: `backend/tests/test_analysis.py`.

### Demo projects

Pick the test in the site's **Test** menu:

| Project | Test | Bug | Flake Court's verdict (example run) |
|---|---|---|---|
| festive-shop | All tests | Calendar year paired with ISO week: "2027 week 53" | Cause: date. When the date is Dec 28 to Jan 1: 9 of 18 failed. Otherwise: 0 of 82. |
| holiday-planner | `tests/test_gifts.py::test_receipt_shows_local_date` | Receipt uses the UTC date, not the customer's | Cause: timezone. When the local date differs from the UTC date: 14 of 14 failed. Otherwise: 0 of 86. |
| holiday-planner | `tests/test_gift_list.py` | Mutable default argument shared by every gift list | Cause: test order. When test order is default or shuffle-1: 51 of 51 failed. Otherwise: 0 of 49. |
| holiday-planner | `tests/test_gifts.py::test_secret_santa_nobody_draws_themselves` | Plain shuffle can pair someone with themselves | Cause: random seed. When random seed is 0, 2, 3, 5 or 6: 61 of 61 failed. Otherwise: 0 of 39. |

The grids and verdicts above do not need AI. Only the fix step does.

## Repository layout

```
template.yaml                     AWS SAM: Lambda, Step Functions, DynamoDB, S3, API Gateway, Bedrock permissions
backend/
  handlers.py                     Lambda entry points
  local_server.py                 The same API on your own machine (the primary way to run it)
  flakecourt/
    conditions.py                 The 100 conditions (60% near a New Year)
    pytest_plugin.py              Applies one condition to a pytest session
    runner.py                     Runs pytest once in a temp copy, optionally with a patch
    analysis.py                   Finds the cause
    fixer.py                      Strands agent on Ollama or Bedrock (+ an offline stand-in)
    service.py, store.py          Shared logic; in-memory or DynamoDB + S3 storage
  projects/festive-shop/          Demo 1: a festive gift shop with the New Year bug (cause: date)
  projects/holiday-planner/       Demo 2: three more bugs, one per condition (see above)
  tests/                          Unit tests for the analysis
frontend/                         React + Vite site
```

## Run it locally

No AWS account is needed. Prerequisites: Python 3.11 or newer (3.11 is verified to work), Node 20+, and [Ollama](https://ollama.com) for the AI fix.

### Option 1: AI fix with a local open-source model (Ollama)

```powershell
pip install -r backend/requirements.txt "strands-agents[ollama]"
ollama pull qwen2.5-coder:7b
cd frontend; npm install; npm run build; cd ..
python backend/local_server.py --ollama
```

Open http://localhost:8000. The fix agent is Strands Agents running `qwen2.5-coder:7b` on your own PC. The site labels these fixes "AI · Strands Agents + qwen2.5-coder:7b (open-source, on this PC)".

To use another model, pull it and name it: `ollama pull qwen2.5-coder:14b`, then `python backend/local_server.py --ollama qwen2.5-coder:14b`. The default, `qwen2.5-coder:7b`, runs on a 4 GB laptop GPU (partly on the CPU). Smaller models (qwen2.5-coder:3b, qwen3:4b) were too weak in our tests: they repeated the bug or never answered in the expected format.

Optional environment variables:

| Variable | Default | What it does |
|---|---|---|
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Where Ollama is listening |
| `OLLAMA_NUM_CTX` | `8192` | Context size. A small one keeps the model on a small GPU |
| `OLLAMA_THINK` | off | Set to `1` to turn on the model's thinking mode (slower) |
| `FLAKE_DEBUG` | off | Set to `1` to log the agent's steps and replies |

A small local model is unreliable at choosing tools by itself, so in Ollama mode the agent works in a guided loop: it gets the code and one failure log in its prompt, answers with a corrected file, and Flake Court checks that file under the failing conditions, sending any failure back, for up to 4 tries. With Bedrock the agent uses its tools (list_files, read_file, try_fix) on its own. Either way it only returns a fix that passed its own check.

Tested on a laptop with a 4 GB RTX 3050 using `qwen2.5-coder:7b`: the local agent fixed all four demo bugs (date, timezone, test order and random seed) in 40 to 100 seconds each, and all 100 conditions passed when rerun with each fix. The timezone fix needed one thing: the agent is told how Flake Court fakes the clock (freezegun's tz_offset), so it uses `datetime.now()` instead of working out an offset by hand. If no try passes its check, Flake Court says so instead of showing an unchecked fix.

### Option 2: no AI (offline fallback)

```powershell
pip install -r backend/requirements.txt
cd frontend; npm install; npm run build; cd ..
python backend/local_server.py --offline
```

`--offline` replaces the AI with a built-in fix for the festive-shop bug only, and the site labels it **"offline (not AI)"**. The holiday-planner bugs need an AI model to be fixed. The grids and the cause analysis work the same in every mode.

### Option 3 (optional): Amazon Bedrock

Run `python backend/local_server.py` with no flag. The fix uses Amazon Bedrock and needs AWS credentials with Bedrock model access. Optional environment variables: `BEDROCK_MODEL_ID`, `BEDROCK_REGION`, `BEDROCK_STREAMING=0` (for accounts that allow Converse but not ConverseStream).

### Frontend development

Run the local server, then `cd frontend; npm run dev` (Vite proxies the API).

> On Windows PCs with Smart App Control, Rollup's native binary may be blocked; `package.json` already overrides it with `@rollup/wasm-node`.

## Deploy to AWS (optional cloud design)

Flake Court also runs fully on AWS. The template is in the repo, but the local setup above is the primary way to try it. Needs the [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) and an AWS account (Free Tier is enough for the demo; set a budget alert first).

1. In the Bedrock console, make sure your account can use an Anthropic Claude model in your region.
2. Build and deploy the backend:

   ```powershell
   sam build --use-container
   sam deploy --guided
   ```

   Leave `BedrockModelId` empty to use the Strands Agents default model, or set a model / inference profile id available in your region. Note the `ApiUrl` output.
3. Build the site against it:

   ```powershell
   cd frontend
   "VITE_API_URL=https://xxxx.execute-api.<region>.amazonaws.com" | Out-File -Encoding utf8 .env.production
   npm run build
   ```

4. Host it on **AWS Amplify**: Amplify console → *Create new app* → *Deploy without Git* → upload a zip of `frontend/dist`. (Or connect the GitHub repo with app root `frontend`, build command `npm run build`, output `dist`, and env var `VITE_API_URL`.)

New AWS accounts can run only 10 Lambdas at once. The `MaxParallel` parameter (default 8) keeps test runs below that so the API stays responsive. Ask for a higher "Concurrent executions" quota in Service Quotas, then redeploy with e.g. `--parameter-overrides MaxParallel=100`.

## Cost

Locally: free. Ollama and the model run on your PC.

On AWS, per 100-run check: about 100 Lambda invocations of ~1–2 s at 1 GB, ~200 DynamoDB writes, 100 small S3 objects, one Step Functions execution with ~200 state transitions, all within Free Tier for a demo. The fix agent makes a handful of Bedrock calls per fix.

## AI tools used

- **Strands Agents** (AWS open source) with a local open-source model, **Qwen2.5-Coder through Ollama** (default `qwen2.5-coder:7b`), is part of the product: it suggests the fixes. Amazon Bedrock is the optional cloud model.
- **Claude Code** (Anthropic) helped write the code and docs.

## Credits and licenses

- [pytest](https://pytest.org) (MIT), [freezegun](https://github.com/spulec/freezegun) (Apache-2.0), [Strands Agents](https://github.com/strands-agents/sdk-python) (Apache-2.0), [Ollama](https://ollama.com) (MIT), [Qwen2.5-Coder](https://github.com/QwenLM/Qwen2.5-Coder) (Apache-2.0), [pydantic](https://github.com/pydantic/pydantic) (MIT), [React](https://react.dev) (MIT), [Vite](https://vite.dev) (MIT).
- Flake Court itself: MIT, see `LICENSE`.
