# Flake Court: submission text (Winter Hacks)

Paste each section into the matching form field. Everything below is filled in.

## Project name

Flake Court

## One-line pitch

Finds code that will break at New Year, and proves the fix works, so the on-call engineer can enjoy the holiday.

## Description (~150 words)

Some code works all year, then fails around January 1. January 1, 2027 is in ISO week 53 of 2026, so careless code prints "2027 week 53", a week that does not exist. Tests pass in December, so nobody notices until the pager goes off on New Year's Eve.

Flake Court runs one test 100 times side by side, changing the date, timezone, test order and random seed each time, and shows a green and red grid. It then names the condition behind the failures in plain words: "When the date is Dec 27 to Jan 1: 12 of 27 runs failed. Otherwise: 0 of 73."

A fix agent built with Strands Agents (AWS open source) reads the code, tries candidate fixes against the failing conditions, and suggests the smallest one that works. Flake Court then reruns the same 100 conditions with the fix and shows a second grid, all green. The agent can use a local open-source model through Ollama, so it runs on one PC with no cloud account.

## Who it's for

Developers and on-call engineers who want a quiet holiday. Run it before the break to find out which tests will fail at New Year, and why.

## Where AWS fits

- **Strands Agents (AWS open source)** is the fix agent. It has three tools (list files, read a file, `try_fix`) and only answers with a fix that passed its own check. The model is a local open-source model through Ollama, or Amazon Bedrock.
- **AWS SAM (AWS open source)**: `template.yaml` defines the whole cloud deployment.
- **AWS Step Functions**: a Map state fans out the 100 test runs in parallel, then calls the analysis step (cloud design; a thread pool does this locally).
- **AWS Lambda**: runs pytest once per condition, analyses results, serves the API, runs the fix agent (cloud design).
- **Amazon DynamoDB and Amazon S3**: store runs, results, fixes and full test logs (cloud design).
- **Amazon API Gateway and AWS Amplify Hosting**: serve the API and the React site (cloud design).
- **Amazon Bedrock**: the optional cloud model for the fix agent.
- The demo runs locally with Strands Agents. The AWS deployment is in the repo as the cloud design, not deployed (no AWS account).

## Tech stack

Strands Agents, Ollama with Qwen2.5-Coder (open source), Amazon Bedrock (optional), AWS SAM, AWS Lambda, AWS Step Functions, Amazon DynamoDB, Amazon S3, Amazon API Gateway, AWS Amplify Hosting, Python 3.11+, pytest, freezegun, pydantic, React, Vite.

## How to run (3 commands)

Needs Python 3.11+, Node 20+ and [Ollama](https://ollama.com). Full steps are in the README.

```powershell
pip install -r backend/requirements.txt "strands-agents[ollama]"; ollama pull qwen2.5-coder:7b
cd frontend; npm install; npm run build; cd ..
python backend/local_server.py --ollama
```

Then open http://localhost:8000. No AI available? Use `python backend/local_server.py --offline` (built-in fix for the festive-shop demo only).

Tested on a laptop with a 4 GB RTX 3050 using `qwen2.5-coder:7b`: the local agent fixed all four demo bugs (date, timezone, test order and random seed) in 40 to 100 seconds each, and all 100 conditions passed when rerun with each fix. The timezone fix needed one thing: the agent is told how Flake Court fakes the clock (freezegun's tz_offset), so it uses `datetime.now()` instead of working out an offset by hand. If no try passes its check, Flake Court says so instead of showing an unchecked fix.

## Demo video (YouTube, under 3 minutes, public or unlisted)

**Title:** Flake Court: finds the code that will break at New Year, and proves the fix

**Description:**

```
Flake Court runs one test 100 times (different date, timezone, test order and random seed), shows which condition makes it fail, and a Strands Agents fix agent suggests a fix and proves it by rerunning the same 100 conditions.

Built for Winter Hacks (WeMakeDevs x AWS Builder Center).

Where AWS fits: Strands Agents (AWS open source) is the fix agent, running a local open-source model (Qwen2.5-Coder via Ollama) or Amazon Bedrock. AWS SAM, Lambda, Step Functions, DynamoDB, S3, API Gateway and Amplify make up the cloud design in the repo.

Code: https://github.com/raghuram1233/flake-court

Chapters:
0:00 The New Year bug
0:17 Who it's for
0:30 100 runs, one grid
0:55 The cause in plain words
1:03 The AI fix (Strands Agents + local open-source model)
1:32 Proof: all 100 runs pass
1:38 A timezone bug
1:56 Where AWS fits
```

The video must show where AWS fits (for example the Strands Agents code and the SAM template / architecture).

## Links to paste in the form

- Repo: https://github.com/raghuram1233/flake-court
- Video: https://youtu.be/TLCp1KnhVTY

## Final checklist

- [x] Public repo pushed (https://github.com/raghuram1233/flake-court), with README, WRITEUP, LICENSE
- [x] Demo video under 3 minutes, shows where AWS fits, uploaded to YouTube (public or unlisted)
- [x] Video link reachable signed out (checked with an anonymous request)
- [ ] Student verification on AWS Builder Center done
- [ ] Form submitted before midnight IST tonight
