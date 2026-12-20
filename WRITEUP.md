# Flake Court: writeup

## The problem

Some code works all year and breaks around January 1. January 1, 2027 is in ISO week 53 of 2026, so code that pairs the calendar year with the ISO week prints "2027 week 53", a week that does not exist. Timezones make it worse: 10 PM on December 31 in London is already New Year in India. These bugs hide because the tests pass every day they are run in December. The person who finds them is the on-call engineer, on New Year's Eve.

**Who it is for:** developers and on-call engineers who want a quiet holiday. Run Flake Court before the break and find out which tests will fail at New Year, and why.

## What we built

You pick a project and a test. Flake Court runs it 100 times, each time with a different date, timezone, test order and random seed, and shows a grid of 100 squares: green for a pass, red for a failure. It then works out which condition causes the failures, in plain words: *"When the date is Dec 27 to Jan 1: 12 of 27 runs failed. Otherwise: 0 of 73."* An AI agent reads the code, tries fixes against the conditions that failed, and suggests the smallest one that passes. Flake Court then reruns the same 100 conditions with the fix and shows a second grid beside the first, all green. That is the proof.

The main demo is a small festive gift shop with a real New Year bug in its "delivery week" label. A second demo, a holiday planner, has three more bugs, one for each of the other conditions: a receipt printed with the UTC date instead of the customer's (timezone), a gift list that leaks between tests (test order), and a secret santa draw that can pair someone with themselves (random seed). Flake Court names the right cause for each.

## Open source and local first

Our team has no AWS account, so Flake Court runs fully on one PC. The 100 test runs use a thread pool, and the fix agent is **Strands Agents** (AWS open source) driving a **local open-source model, Qwen2.5-Coder through Ollama**. No cloud account, no API key, and no code leaves the machine. Start it with `python backend/local_server.py --ollama`. The site labels each fix with the model that wrote it, for example "AI · Strands Agents + qwen2.5-coder:7b (open-source, on this PC)".

There are two other modes. `--offline` uses a built-in fix for the festive-shop bug only and is labelled "offline (not AI)". With no flag, the agent uses Amazon Bedrock instead.

Tested on a laptop with a 4 GB RTX 3050 using `qwen2.5-coder:7b`: the local agent fixed all four demo bugs (date, timezone, test order and random seed) in 40 to 100 seconds each, and all 100 conditions passed when rerun with each fix. The timezone fix needed one thing: the agent is told how Flake Court fakes the clock (freezegun's tz_offset), so it uses `datetime.now()` instead of working out an offset by hand. If no try passes its check, Flake Court says so instead of showing an unchecked fix.

The cloud version stays in the repo as the deployable design: `template.yaml` defines it with AWS SAM. The grids, the cause analysis and the proof rerun work the same locally and on AWS. Only the fix step needs an AI model.

## Where AWS fits

- **Strands Agents** (AWS open source) is the fix agent in every AI mode, local or cloud. It has three tools: list files, read a file, and `try_fix`, which reruns the tests with a candidate fix under the failing conditions. It only answers with a fix that passed its own check. Locally its model comes from Ollama. In the cloud it uses Amazon Bedrock.
- **AWS SAM** (AWS open source) defines the cloud deployment in one `template.yaml`.
- **AWS Step Functions** fans the 100 runs out in parallel with a Map state, then calls the analysis step (cloud design; locally a thread pool does this).
- **AWS Lambda** runs pytest once per condition, analyses the results, serves the API and runs the fix agent (cloud design).
- **Amazon DynamoDB** stores runs, results, the analysis and the fix; **Amazon S3** stores every full test log (cloud design; locally an in-memory store does this).
- **Amazon API Gateway** serves the API; **AWS Amplify Hosting** serves the React site (cloud design).
- **Amazon Bedrock** is the optional cloud model for the fix agent.

Everything marked cloud design is in the repo and was not deployed for the demo, because we have no AWS account. The demo runs locally.

## AI tools used

- **Strands Agents** with **Qwen2.5-Coder (via Ollama)**, an open-source model running on the user's own PC, is part of the product: it suggests the fixes. Amazon Bedrock is the optional cloud alternative.
- **Claude Code** (Anthropic) helped write the code and documentation.

## What's next

More bug types (daylight-saving changes, leap days), and running against any public GitHub repository, not only the bundled demo.
