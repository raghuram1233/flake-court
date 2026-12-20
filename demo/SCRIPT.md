# Flake Court demo video: script

Final video: `demo/flake-court-demo.mp4` (1280x720, H.264 + AAC, about 2:35). Narration text: `narration.json` (`text` = subtitles and what the neural voice reads; `say` = spelled-out text for the Windows voice).

| # | Scene (narration id) | On screen |
|---|---|---|
| 1 | `title` | Title card: "Flake Court: find the code that breaks at New Year, and prove the fix", with the "2027 week 53" example |
| 2 | `who` | The problem: tests pass in December and fail on Jan 1. Who it is for: developers and on-call engineers |
| 3 | `pick` | The app: pick festive-shop, All tests, click "Run it 100 times" |
| 4 | `grid` | The 10x10 grid fills (the waiting is cut) |
| 5 | `red` | Cursor pans over red squares, then opens a Jan 1 failure and its pytest log |
| 6 | `verdict` | Verdict: "Cause: date. When the date is Dec 2x to Jan 1: N of M runs failed. Otherwise: 0 of K", plus factor bars |
| 7 | `fix` | Click "Suggest a fix and prove it" (offline mode: badge "offline (not AI)") |
| 8 | `diff` | Fix explanation and diff in shop/orders.py |
| 9 | `proof` | Before/after grids side by side, the second all green, then "Proven: ... all 100 runs pass" |
| 10 | `tz` | holiday-planner, test_receipt_shows_local_date, run 100 times |
| 11 | `tzverdict` | Verdict: "Cause: timezone. When the local date differs from the UTC date ..." (its fix is not run) |
| 12 | `aws` | "Where AWS fits" card: Strands Agents, Bedrock or Ollama, Step Functions, Lambda, DynamoDB + S3, API Gateway + Amplify, AWS SAM |
| 13 | `end` | End card: "Find it before New Year, not on it." |

The verdict numbers change from run to run because the 100 conditions are random. The narration avoids quoting them.

## Re-record

Needs a tools folder with `npm i playwright ffmpeg-static` and `npx playwright install chromium` (default: `demo\.tools`, or set `TOOLS_DIR`). Set it up with `cd demo; mkdir .tools; cd .tools; npm init -y; npm i playwright ffmpeg-static; npx playwright install chromium`. The script starts and stops its own app server on port 8010 (`DEMO_PORT`), so the port must be free.

```powershell
# offline fix (default) -> demo\flake-court-demo.mp4
powershell -ExecutionPolicy Bypass -File demo\make-demo.ps1

# AI fix through Ollama (server started with --ollama; waits up to 8 min for the fix and cuts the wait)
# -> demo\flake-court-demo-ollama.mp4
$env:DEMO_MODE = "ollama"; $env:OLLAMA_MODEL = "qwen3:4b"   # model optional
powershell -ExecutionPolicy Bypass -File demo\make-demo.ps1

# check every selector and the whole flow without recording
powershell -ExecutionPolicy Bypass -File demo\make-demo.ps1 -Rehearse
```

Files: `tts_edge.py` (one WAV per scene, natural neural voice via edge-tts, the default: `pip install edge-tts`, needs internet; `DEMO_VOICE`, `DEMO_RATE` e.g. `+5%`), `tts.ps1` (offline fallback with Windows TTS: set `DEMO_TTS=windows`), `record.cjs` (Playwright recording, logs scene start times and the waits to cut), `build.cjs` (cuts the waits, mixes narration at the logged offsets, encodes MP4), `make-demo.ps1` (runs all of it). Other options: `DEMO_VOICE`, `DEMO_RATE`, `FIX_TIMEOUT_MS`.
