# Flake Court: writeup

## The problem

Some code works all year and breaks around January 1. January 1, 2027 is in ISO week 53 of 2026, so code that pairs the calendar year with the ISO week prints "2027 week 53", a week that does not exist. Timezones make it worse: 10 PM on December 31 in London is already New Year in India. These bugs hide because the tests pass every day they are run in December. The person who finds them is the on-call engineer, on New Year's Eve.

**Who it is for:** developers and on-call engineers who want a quiet holiday. Run Flake Court before the break and find out which tests will fail at New Year, and why.

## What we built

You pick a project and a test. Flake Court runs it 100 times, each time with a different date, timezone, test order and random seed, and shows a grid of 100 squares: green for a pass, red for a failure. It then works out which condition causes the failures, in plain words: *"When the date is Dec 27 to Jan 1: 12 of 27 runs failed. Otherwise: 0 of 73."* An AI agent reads the code, tries fixes against the conditions that failed, and suggests the smallest one that passes. Flake Court then reruns the same 100 conditions with the fix and shows a second grid beside the first, all green. That is the proof.

The main demo is a small festive gift shop with a real New Year bug in its "delivery week" label. A second demo, a holiday planner, has three more bugs, one for each of the other conditions: a receipt printed with the UTC date instead of the customer's (timezone), a gift list that leaks between tests (test order), and a secret santa draw that can pair someone with themselves (random seed). Flake Court names the right cause for each.

## Where AWS fits

- **AWS Step Functions** fans the 100 runs out in parallel with a Map state, then calls the analysis step.
- **AWS Lambda** runs pytest once per condition, analyses the results, serves the API and runs the fix agent.
- **Amazon DynamoDB** stores runs, results, the analysis and the fix; **Amazon S3** stores every full test log.
- **Amazon Bedrock** with **Strands Agents** (AWS open source) powers the fix agent. It has three tools: list files, read a file, and `try_fix`, which reruns the tests with a candidate fix under the failing conditions. It only answers with a fix that passed its own check.
- **Amazon API Gateway** serves the API; **AWS Amplify Hosting** serves the React site.
- **AWS SAM** (AWS open source) defines all of it in one `template.yaml`.

## AI tools used

- Claude Code (Anthropic, Claude Opus 5.5) helped write the code and documentation.
- Amazon Bedrock (Anthropic Claude via Strands Agents) is part of the product.

## What's next

More bug types (daylight-saving changes, leap days), and running against any public GitHub repository, not only the bundled demo.
