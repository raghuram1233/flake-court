'use strict';
// Records the Flake Court demo with Playwright (headless, 1280x720, injected cursor + subtitle bar).
// Scenes are held for the length of their narration clip (clips.json from tts.ps1).
// Writes <WORK>/raw.webm and <WORK>/timeline.json (scene start times + ranges to cut, in ms of raw video).
//
// Env: BASE_URL (default http://localhost:8010), WORK (work dir with tts/clips.json),
//      DEMO_MODE=offline|ollama (default offline), FIX_TIMEOUT_MS (default 480000).
// Flag: --rehearse  (no video, no narration holds: checks every selector and the full flow)
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE_URL = process.env.BASE_URL || 'http://localhost:8010';
const MODE = process.env.DEMO_MODE || 'offline';
const WORK = process.env.WORK || path.join(__dirname, '..', '.demo-work');
const REHEARSAL = process.argv.includes('--rehearse');
const FIX_TIMEOUT = Number(process.env.FIX_TIMEOUT_MS || (MODE === 'ollama' ? 480000 : 180000));
const RUN_TIMEOUT = 300000;

const clips = REHEARSAL ? [] : JSON.parse(fs.readFileSync(path.join(WORK, 'tts', 'clips.json'), 'utf8').replace(/^﻿/, ''));
const clipById = Object.fromEntries((Array.isArray(clips) ? clips : [clips]).map((c) => [c.id, c]));

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let t0 = Date.now();
const now = () => Date.now() - t0;
const timeline = { scenes: [], cuts: [], marks: {} };
const log = (...a) => console.log(`[${(now() / 1000).toFixed(1)}s]`, ...a);

// ---------- overlays ----------
async function injectOverlays(page) {
  await page.evaluate(() => {
    if (document.getElementById('demo-cursor')) return;
    const cursor = document.createElement('div');
    cursor.id = 'demo-cursor';
    cursor.innerHTML = `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M5 3L19 12L12 13L9 20L5 3Z" fill="white" stroke="black" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
    cursor.style.cssText = 'position:fixed;z-index:1000001;pointer-events:none;width:26px;height:26px;left:640px;top:360px;' +
      'transition:left 0.08s, top 0.08s;filter:drop-shadow(1px 1px 2px rgba(0,0,0,0.5));';
    document.body.appendChild(cursor);
    document.addEventListener('mousemove', (e) => {
      cursor.style.left = e.clientX + 'px';
      cursor.style.top = e.clientY + 'px';
    });
    const bar = document.createElement('div');
    bar.id = 'demo-subtitle';
    bar.style.cssText = 'position:fixed;bottom:18px;left:50%;transform:translateX(-50%);z-index:1000000;width:max-content;max-width:1120px;' +
      'text-align:center;padding:10px 22px;border-radius:10px;background:rgba(0,0,0,0.82);color:#fff;' +
      'font-family:"Segoe UI",system-ui,sans-serif;font-size:21px;line-height:1.35;font-weight:500;' +
      'transition:opacity 0.25s;pointer-events:none;opacity:0;';
    document.body.appendChild(bar);
    window.__subs = (parts) => {
      clearTimeout(window.__subT);
      let i = 0;
      const step = () => {
        if (i >= parts.length) { bar.style.opacity = '0'; return; }
        bar.textContent = parts[i].t;
        bar.style.opacity = '1';
        window.__subT = setTimeout(step, parts[i++].ms);
      };
      step();
    };
  });
}

function splitSubs(text, totalMs) {
  let parts = text.split(/(?<=[.!?])\s+(?=[A-Z"])/);
  // keep each caption short enough for two lines
  parts = parts.flatMap((p) => {
    if (p.length <= 180) return [p];
    const out = [];
    let cur = '';
    for (const w of p.split(/(?<=,)\s+/)) {
      if (cur && (cur + ' ' + w).length > 120) { out.push(cur); cur = w; } else cur = cur ? cur + ' ' + w : w;
    }
    if (cur) out.push(cur);
    return out;
  });
  const chars = parts.reduce((s, p) => s + p.length + 8, 0);
  return parts.map((t) => ({ t, ms: Math.round(((t.length + 8) / chars) * totalMs) }));
}

// Start a narrated scene: logs its start, runs subtitles in the page, and returns a promise
// that resolves when the narration (plus a short gap) is over.
async function scene(page, id, gap = 500) {
  const c = clipById[id];
  const start = now();
  if (REHEARSAL || !c) {
    log('SCENE', id, REHEARSAL ? '(rehearsal)' : 'NO CLIP');
    return sleep(REHEARSAL ? 300 : 0);
  }
  timeline.scenes.push({ id, start, ms: c.ms });
  log('SCENE', id, `${c.ms} ms`);
  await page.evaluate((parts) => window.__subs(parts), splitSubs(c.text, c.ms));
  return sleep(Math.max(0, c.ms + gap - (now() - start)));
}

// Wait for something slow; if the wait is long, mark the middle of it to be cut from the video.
async function waitCut(label, fn, keep = 1500) {
  const a = now();
  await fn();
  const b = now();
  if (b - a > 2 * keep + 1000) timeline.cuts.push([a + keep, b - keep, label]);
  log('WAITED', label, `${((b - a) / 1000).toFixed(1)}s`);
}

// ---------- cursor helpers (from ecc:ui-demo) ----------
let mouse = { x: 640, y: 360 };
async function moveTo(page, el, label) {
  const box = await el.boundingBox();
  if (!box) throw new Error(`no box for "${label}"`);
  const x = box.x + box.width / 2;
  const y = box.y + box.height / 2;
  const steps = Math.max(8, Math.round(Math.hypot(x - mouse.x, y - mouse.y) / 25));
  await page.mouse.move(x, y, { steps });
  mouse = { x, y };
  await page.waitForTimeout(REHEARSAL ? 50 : 350);
}
async function ensureVisible(page, locator, label) {
  const el = typeof locator === 'string' ? page.locator(locator).first() : locator;
  if (!(await el.isVisible().catch(() => false))) {
    const found = await page.evaluate(() => Array.from(document.querySelectorAll('button, select, h2, h3'))
      .filter((e) => e.offsetParent !== null).map((e) => `${e.tagName} "${e.textContent.trim().slice(0, 40)}"`).join('\n  '));
    throw new Error(`REHEARSAL FAIL: "${label}" not visible\n  Visible:\n  ${found}`);
  }
  log('OK', label);
  return el;
}
async function moveAndClick(page, locator, label, post = 800) {
  const el = await ensureVisible(page, locator, label);
  await el.scrollIntoViewIfNeeded();
  await moveTo(page, el, label);
  await el.click();
  await page.waitForTimeout(REHEARSAL ? 100 : post);
}
async function moveAndSelect(page, locator, value, label) {
  const el = await ensureVisible(page, locator, label);
  await moveTo(page, el, label);
  await el.click().catch(() => {});
  await page.keyboard.press('Escape').catch(() => {});
  await page.waitForTimeout(REHEARSAL ? 50 : 300);
  await el.selectOption(value);
  await page.waitForTimeout(REHEARSAL ? 50 : 700);
}
async function smoothScrollTo(page, selector, offset = 20, ms = 1100) {
  await page.evaluate(({ selector, offset }) => {
    const el = document.querySelector(selector);
    if (!el) return;
    const y = el.getBoundingClientRect().top + window.scrollY - offset;
    window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
  }, { selector, offset });
  await page.waitForTimeout(REHEARSAL ? 200 : ms);
}
async function smoothScrollTop(page, ms = 1000) {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
  await page.waitForTimeout(REHEARSAL ? 200 : ms);
}
async function panRed(page, gridIndex = 0, max = 7) {
  const sq = page.locator('.grid-card').nth(gridIndex).locator('.sq.fail');
  const n = Math.min(await sq.count(), max);
  for (let i = 0; i < n; i++) {
    const el = sq.nth(i);
    await moveTo(page, el, `red square ${i}`);
    await page.waitForTimeout(REHEARSAL ? 30 : 250);
  }
  return n;
}

// ---------- title / end cards (full-screen overlays in the app page) ----------
async function card(page, html) {
  await page.evaluate((html) => {
    let el = document.getElementById('demo-card');
    if (!el) {
      el = document.createElement('div');
      el.id = 'demo-card';
      el.style.cssText = 'position:fixed;inset:0;z-index:999990;display:flex;align-items:center;justify-content:center;' +
        'background:radial-gradient(1200px 700px at 50% -120px,#1c3463,#0b1426 70%);color:#e8eefb;' +
        'font-family:"Segoe UI",system-ui,sans-serif;transition:opacity 0.6s;opacity:0;';
      document.body.appendChild(el);
      requestAnimationFrame(() => (el.style.opacity = '1'));
      const c = document.getElementById('demo-cursor');
      if (c) c.style.opacity = '0';
    }
    el.innerHTML = `<div style="max-width:1040px;padding:0 60px 70px;width:100%">${html}</div>`;
  }, html);
}
async function hideCard(page) {
  await page.evaluate(() => {
    const el = document.getElementById('demo-card');
    if (!el) return;
    el.style.opacity = '0';
    setTimeout(() => el.remove(), 700);
    const c = document.getElementById('demo-cursor');
    if (c) c.style.opacity = '1';
  });
  await page.waitForTimeout(REHEARSAL ? 100 : 700);
}
const ICE = '#8fd3ff', MUTED = '#93a4c4', RED = '#ef4f4f', GREEN = '#2fbf71';
const TITLE_HTML = `
  <div style="font-size:64px;font-weight:700;letter-spacing:-1px"><span style="color:${ICE}">❄</span> Flake Court</div>
  <div style="font-size:30px;margin-top:10px;color:#e8eefb">Find the code that breaks at New Year, and prove the fix.</div>
  <div style="margin-top:44px;font-family:Consolas,monospace;font-size:24px;background:#08101f;border:1px solid #223559;border-radius:12px;padding:22px 26px;line-height:1.7">
    <div style="color:${MUTED}"># Jan 1, 2027 is in ISO week 53 of <b style="color:#e8eefb">2026</b></div>
    <div>f"{d.year} week {d.isocalendar()[1]}" &nbsp;→&nbsp; <span style="color:${RED}">"2027 week 53"</span></div>
    <div style="color:${MUTED}"># a week that does not exist: the test fails on Jan 1</div>
  </div>`;
const WHO_HTML = `
  <div style="font-size:40px;font-weight:700"><span style="color:${ICE}">❄</span> The problem</div>
  <div style="margin-top:26px;font-size:30px;line-height:1.6">
    <div>✅ Tests pass every day in December.</div>
    <div>🔥 <span style="color:${RED}">January 1st:</span> they fail. The on-call engineer finds out on New Year's Eve.</div>
  </div>
  <div style="margin-top:40px;font-size:26px;color:${MUTED}">For <span style="color:#e8eefb">developers and on-call engineers</span>: run Flake Court before the holiday break.</div>`;
const svc = (name, what) => `<div style="background:#13203a;border:1px solid #223559;border-radius:12px;padding:12px 16px">
  <div style="font-weight:700;color:${ICE};font-size:21px">${name}</div><div style="color:${MUTED};font-size:17px;margin-top:3px">${what}</div></div>`;
const AWS_HTML = `
  <div style="font-size:42px;font-weight:700">Where AWS fits</div>
  <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-top:22px">
    ${svc('Strands Agents', 'AWS open source: the fix agent')}
    ${svc('Amazon Bedrock', 'or an open-source model via Ollama')}
    ${svc('AWS Step Functions', 'Map state: 100 runs in parallel')}
    ${svc('AWS Lambda', 'runs pytest once per condition')}
    ${svc('Amazon DynamoDB + S3', 'results, analysis, full test logs')}
    ${svc('API Gateway + Amplify', 'the API and the React site')}
  </div>
  <div style="margin-top:22px;font-size:22px;line-height:1.5">Defined with <b style="color:${ICE}">AWS SAM</b> in one <code style="background:#08101f;padding:2px 8px;border-radius:6px;font-size:21px;color:#e8eefb">template.yaml</code>
  &nbsp;·&nbsp; also runs fully locally, no AWS account needed</div>`;
const END_HTML = `
  <div style="text-align:center">
    <div style="font-size:72px;font-weight:700"><span style="color:${ICE}">❄</span> Flake Court</div>
    <div style="font-size:32px;margin-top:16px">Find it <span style="color:${GREEN}">before</span> New Year, not <span style="color:${RED}">on</span> it.</div>
    <div style="font-size:20px;margin-top:40px;color:${MUTED}">Winter Hacks · WeMakeDevs × AWS Builder Center</div>
  </div>`;

// ---------- the flow ----------
async function runAndWait(page, label) {
  await page.waitForFunction(() => /\d+ failed|all \d+ passed/.test(document.querySelector('.grid-card .muted')?.textContent || ''),
    null, { timeout: RUN_TIMEOUT, polling: 250 });
  await page.locator('p.verdict').first().waitFor({ timeout: 60000 });
  log('DONE', label, await page.locator('.grid-card .muted').first().textContent());
}

async function flow(page) {
  await page.goto(BASE_URL, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => document.querySelectorAll('select')[0]?.options.length > 0);
  await injectOverlays(page);

  // 1. Title card
  await card(page, TITLE_HTML);
  await page.waitForTimeout(REHEARSAL ? 100 : 700);
  timeline.marks.start = now();
  let s = await scene(page, 'title');
  await s;
  await card(page, WHO_HTML);
  s = scene(page, 'who', 300);
  await s;
  await hideCard(page);

  // 2. Pick festive-shop and run it
  s = scene(page, 'pick');
  await moveAndSelect(page, 'select >> nth=0', 'festive-shop', 'Project select');
  await moveAndSelect(page, 'select >> nth=1', 'tests', 'Test select');
  await moveAndClick(page, 'button.primary:has-text("Run it 100 times")', 'Run button', 300);
  await s;

  s = scene(page, 'grid');
  await page.locator('.grid-card').first().waitFor();
  await smoothScrollTo(page, '.grids', 12);
  await s;
  await waitCut('festive-shop run', () => runAndWait(page, 'festive-shop'));
  await page.waitForTimeout(REHEARSAL ? 0 : 600);

  // 3. Pan over red squares, open one
  s = scene(page, 'red');
  await panRed(page, 0, 6);
  // prefer a failure on Jan 1 for the log
  const fails = page.locator('.grid-card').first().locator('.sq.fail');
  let pick = fails.first();
  for (let i = 0; i < (await fails.count()); i++) {
    const t = await fails.nth(i).getAttribute('title');
    if (/-01-01 /.test(t || '')) { pick = fails.nth(i); break; }
  }
  await moveAndClick(page, pick, 'a red square', 1500);
  await s;

  // 4. Verdict
  s = scene(page, 'verdict');
  await smoothScrollTo(page, 'p.verdict', 70);
  const verdict = await page.locator('p.verdict').first().textContent();
  log('VERDICT', verdict);
  timeline.marks.verdict1 = verdict;
  const v = await page.locator('p.verdict').first().boundingBox();
  if (v) { await page.mouse.move(v.x + 20, v.y + v.height / 2, { steps: 15 }); await page.mouse.move(v.x + Math.min(v.width, 900), v.y + v.height / 2, { steps: 40 }); }
  await s;

  // 5. Fix
  const fixBtn = 'button.primary:has-text("Suggest a fix and prove it")';
  s = scene(page, 'fix');
  await smoothScrollTo(page, 'p.verdict', 70, 200);
  await page.locator(fixBtn).scrollIntoViewIfNeeded();
  await page.waitForTimeout(REHEARSAL ? 0 : 800);
  await moveAndClick(page, fixBtn, 'Fix button', 500);
  await s;
  const fixT = now();
  await waitCut('fix', async () => {
    await page.waitForFunction(() => document.querySelector('pre.diff') || /Fix failed/.test(document.body.innerText),
      null, { timeout: FIX_TIMEOUT, polling: 500 });
  });
  if (await page.locator('text=Fix failed').count()) throw new Error('fix failed: ' + (await page.locator('.error').first().textContent()));
  timeline.marks.fixSeconds = (now() - fixT) / 1000;
  log('FIX MODE', await page.locator('.badge').first().textContent());

  s = scene(page, 'diff');
  await smoothScrollTo(page, 'pre.diff', 140);
  const add = page.locator('pre.diff .add').first();
  if (await add.count()) await moveTo(page, add, 'added line');
  await s;

  // 6. Proof: the second grid
  await smoothScrollTo(page, '.grids', 12, 900);
  await waitCut('fix rerun', async () => {
    await page.waitForFunction(() => document.querySelector('p.proof'), null, { timeout: RUN_TIMEOUT, polling: 250 });
  });
  s = scene(page, 'proof');
  const second = page.locator('.grid-card').nth(1);
  await page.waitForTimeout(REHEARSAL ? 0 : 1200);
  await moveTo(page, second.locator('.sq').nth(44), 'second grid');
  await page.waitForTimeout(REHEARSAL ? 0 : 1800);
  await smoothScrollTo(page, 'p.proof', 330);
  timeline.marks.proof = await page.locator('p.proof').textContent();
  log('PROOF', timeline.marks.proof);
  await s;

  // 7. Second example: holiday-planner timezone test (verdict only, no fix)
  s = scene(page, 'tz');
  await smoothScrollTop(page, 900);
  await moveAndSelect(page, 'select >> nth=0', 'holiday-planner', 'Project select');
  await moveAndSelect(page, 'select >> nth=1', 'tests/test_gifts.py::test_receipt_shows_local_date', 'Test select');
  await moveAndClick(page, 'button.primary:has-text("Run it 100 times")', 'Run button', 300);
  await page.locator('.grid-card').first().waitFor();
  await smoothScrollTo(page, '.grids', 12);
  await s;
  await waitCut('holiday-planner run', () => runAndWait(page, 'holiday-planner'));
  await page.waitForTimeout(REHEARSAL ? 0 : 800);
  s = scene(page, 'tzverdict');
  await panRed(page, 0, 4);
  await smoothScrollTo(page, 'p.verdict', 70);
  const verdict2 = await page.locator('p.verdict').first().textContent();
  log('VERDICT 2', verdict2);
  timeline.marks.verdict2 = verdict2;
  const v2 = await page.locator('p.verdict').first().boundingBox();
  if (v2) await page.mouse.move(v2.x + Math.min(v2.width, 900), v2.y + v2.height / 2, { steps: 40 });
  await s;

  // 8. Where AWS fits + end card
  await card(page, AWS_HTML);
  await page.waitForTimeout(REHEARSAL ? 0 : 400);
  s = scene(page, 'aws', 400);
  await s;
  await card(page, END_HTML);
  s = scene(page, 'end', 1500);
  await s;
  timeline.marks.end = now();
}

(async () => {
  fs.mkdirSync(WORK, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    ...(REHEARSAL ? {} : { recordVideo: { dir: path.join(WORK, 'video'), size: { width: 1280, height: 720 } } }),
  });
  const page = await context.newPage();
  t0 = Date.now();
  let ok = true;
  try {
    await flow(page);
    if (REHEARSAL) await page.screenshot({ path: path.join(WORK, 'rehearsal-end.png') });
  } catch (e) {
    ok = false;
    console.error('DEMO ERROR:', e.message);
    await page.screenshot({ path: path.join(WORK, 'error.png') }).catch(() => {});
  } finally {
    timeline.marks.videoEnd = now();
    await context.close();
    if (!REHEARSAL) {
      const src = await page.video().path();
      fs.copyFileSync(src, path.join(WORK, 'raw.webm'));
      fs.writeFileSync(path.join(WORK, 'timeline.json'), JSON.stringify(timeline, null, 2));
      console.log('Video:', path.join(WORK, 'raw.webm'));
    }
    await browser.close();
    console.log(ok ? (REHEARSAL ? 'REHEARSAL PASSED' : 'RECORDING DONE') : 'FAILED');
    process.exit(ok ? 0 : 1);
  }
})();
