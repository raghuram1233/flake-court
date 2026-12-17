# â„ Flake Court

**Finds code that will break at New Year, and proves the fix works, so the on-call engineer can enjoy the holiday.**

Built for **Winter Hacks** (WeMakeDevs Ã— AWS Builder Center, Dec 17â€“20, 2026).

Some code works all year, then fails around January 1. Example: January 1, 2027 is in ISO week 53 of 2026. Careless code prints "2027 week 53", a week that does not exist. The tests pass in December, so nobody notices until the pager goes off on New Year's Eve.

Flake Court:

1. You pick a project and a test.
2. It runs the test **100 times on AWS Lambda, side by side** (AWS Step Functions), each time changing the **date, timezone, test order and random seed**.
3. It shows a 10Ã—10 grid: green for a pass, red for a failure.
4. It works out **which condition causes the failures**, e.g. "When the date is Dec 27 to Jan 1: 12 of 27 runs failed. Otherwise: 0 of 73."
5. An **AI agent (Strands Agents on Amazon Bedrock)** reads the code, tries fixes against the failing conditions, and suggests the smallest one that works.
6. It **reruns the same 100 conditions with the fix** and shows a second grid beside the first, all green.

## Architecture

```
React site (AWS Amplify Hosting)
        â”‚  HTTPS
        â–¼
API Gateway (HTTP API) â”€â”€â–º Lambda: api
                              â”‚ start execution            â”‚ async invoke
                              â–¼                            â–¼
                 Step Functions state machine        Lambda: fix
                 â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”        Strands Agents + Amazon Bedrock
                 â”‚ Map (100 in parallel)    â”‚        tools: list_files, read_file, try_fix
                 â”‚   â””â–º Lambda: run_test    â”‚        â””â–º starts a new run with the patch
                 â”‚ Lambda: analyze          â”‚
                 â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                              â”‚
                 DynamoDB (runs + results)    S3 (full pytest logs)
```

| AWS service | What it does here |
|---|---|
| **AWS Lambda** | Runs pytest once per condition (`run_test`), works out the cause (`analyze`), serves the API (`api`), runs the fix agent (`fix`) |
| **AWS Step Functions** | Map state fans out the 100 runs in parallel, then calls `analyze` |
| **Amazon DynamoDB** | Run metadata, every result, the analysis and the fix |
| **Amazon S3** | Full log of every test run (kept 30 days) |
| **Amazon Bedrock** + **Strands Agents** (AWS open source) | The fix agent: reads code, tests candidate fixes with a `try_fix` tool, answers only with a fix it has checked |
| **Amazon API Gateway** | HTTP API for the website |
| **AWS Amplify Hosting** | Hosts the React site |
| **AWS SAM** (AWS open source) | Infrastructure as code: `template.yaml` |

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

## Repository layout

```
template.yaml                     AWS SAM: Lambda, Step Functions, DynamoDB, S3, API Gateway, Bedrock permissions
backend/
  handlers.py                     Lambda entry points
  local_server.py                 Same API on your own machine (for development)
  flakecourt/
    conditions.py                 The 100 conditions (60% near a New Year)
    pytest_plugin.py              Applies one condition to a pytest session
    runner.py                     Runs pytest once in a temp copy, optionally with a patch
    analysis.py                   Finds the cause
    fixer.py                      Strands agent on Bedrock (+ an offline stand-in for local demos)
    service.py, store.py          Shared logic; in-memory or DynamoDB + S3 storage
  projects/festive-shop/          Demo 1: a festive gift shop with the New Year bug (cause: date)
  projects/holiday-planner/       Demo 2: three more bugs, one per condition (see below)
  tests/                          Unit tests for the analysis
frontend/                         React + Vite site
```

## Run it locally

Needs Python 3.13 and Node 20+.

```powershell
pip install -r backend/requirements.txt
cd frontend; npm install; npm run build; cd ..
python backend/local_server.py --offline
```

Open http://localhost:8000. `--offline` replaces the AI with a built-in fix for the festive-shop bug only, and the site labels it **"offline (not AI)"**; the holiday-planner bugs need Bedrock to be fixed. Without `--offline`, the fix uses Bedrock and needs AWS credentials with Bedrock model access.

For frontend development: run the local server, then `cd frontend; npm run dev` (Vite proxies the API).

> On Windows PCs with Smart App Control, Rollup's native binary may be blocked; `package.json` already overrides it with `@rollup/wasm-node`.

## Deploy to AWS

Needs the [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) and an AWS account (Free Tier is enough for the demo; set a budget alert first).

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

4. Host it on **AWS Amplify**: Amplify console â†’ *Create new app* â†’ *Deploy without Git* â†’ upload a zip of `frontend/dist`. (Or connect the GitHub repo with app root `frontend`, build command `npm run build`, output `dist`, and env var `VITE_API_URL`.)

New AWS accounts can run only 10 Lambdas at once. The `MaxParallel` parameter (default 8) keeps test runs below that so the API stays responsive. Ask for a higher "Concurrent executions" quota in Service Quotas, then redeploy with e.g. `--parameter-overrides MaxParallel=100`.

## Cost

Per 100-run check: about 100 Lambda invocations of ~1â€“2 s at 1 GB, ~200 DynamoDB writes, 100 small S3 objects, one Step Functions execution with ~200 state transitions, all within Free Tier for a demo. The fix agent makes a handful of Bedrock calls per fix.

## AI tools used

- **Claude Code** (Anthropic, Claude Opus 5.5) helped write the code and docs.
- **Amazon Bedrock** (Anthropic Claude, via Strands Agents) is part of the product: it suggests the fixes.

## Credits and licenses

- [pytest](https://pytest.org) (MIT), [freezegun](https://github.com/spulec/freezegun) (Apache-2.0), [Strands Agents](https://github.com/strands-agents/sdk-python) (Apache-2.0), [pydantic](https://github.com/pydantic/pydantic) (MIT), [React](https://react.dev) (MIT), [Vite](https://vite.dev) (MIT).
- Flake Court itself: MIT, see `LICENSE`.
