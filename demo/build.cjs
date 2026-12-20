'use strict';
// Cuts the waiting out of the raw recording and mixes the narration clips in at their scene offsets.
// Env: WORK (dir with raw.webm, timeline.json, tts/clips.json), OUT (final mp4 path).
const { execFileSync } = require('child_process');
const path = require('path');
const fs = require('fs');
const ffmpeg = require('ffmpeg-static');

const WORK = process.env.WORK;
const OUT = process.env.OUT || path.join(__dirname, 'flake-court-demo.mp4');
const tl = JSON.parse(fs.readFileSync(path.join(WORK, 'timeline.json'), 'utf8'));
const clipsRaw = JSON.parse(fs.readFileSync(path.join(WORK, 'tts', 'clips.json'), 'utf8').replace(/^﻿/, ''));
const clips = Object.fromEntries((Array.isArray(clipsRaw) ? clipsRaw : [clipsRaw]).map((c) => [c.id, c]));

const from = Math.max(0, tl.marks.start - 200);
const to = tl.marks.end;
const cuts = tl.cuts.filter(([a, b]) => b > from && a < to).sort((x, y) => x[0] - y[0]);

// kept segments of the raw video
const segs = [];
let cur = from;
for (const [a, b] of cuts) {
  if (a > cur) segs.push([cur, a]);
  cur = Math.max(cur, b);
}
if (to > cur) segs.push([cur, to]);

// raw time -> output time
const mapT = (t) => {
  let out = t - from;
  for (const [a, b] of cuts) if (b <= t) out -= b - a;
  return Math.max(0, out);
};

const s = (ms) => (ms / 1000).toFixed(3);
const parts = [];
segs.forEach(([a, b], i) => parts.push(`[0:v]trim=start=${s(a)}:end=${s(b)},setpts=PTS-STARTPTS[v${i}]`));
parts.push(`${segs.map((_, i) => `[v${i}]`).join('')}concat=n=${segs.length}:v=1:a=0,fps=30,format=yuv420p[v]`);

const inputs = ['-i', path.join(WORK, 'raw.webm')];
const scenes = tl.scenes.filter((sc) => clips[sc.id]);
scenes.forEach((sc, i) => {
  inputs.push('-i', clips[sc.id].wav);
  const d = Math.round(mapT(sc.start));
  parts.push(`[${i + 1}:a]aresample=48000,adelay=${d}|${d}[a${i}]`);
  console.log(`${sc.id.padEnd(10)} at ${(d / 1000).toFixed(1)}s`);
});
parts.push(`${scenes.map((_, i) => `[a${i}]`).join('')}amix=inputs=${scenes.length}:normalize=0:dropout_transition=0,apad,volume=1.6[a]`);

const total = segs.reduce((n, [a, b]) => n + (b - a), 0);
console.log('cuts:', cuts.map(([a, b, l]) => `${l} ${(a / 1000).toFixed(1)}-${(b / 1000).toFixed(1)}s`).join('; ') || 'none');
console.log('output length:', (total / 1000).toFixed(1), 's');

const filter = path.join(WORK, 'filter.txt');
fs.writeFileSync(filter, parts.join(';\n'));
execFileSync(ffmpeg, ['-y', ...inputs, '-filter_complex_script', filter, '-map', '[v]', '-map', '[a]',
  '-t', s(total), '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-c:a', 'aac', '-b:a', '160k',
  '-ac', '2', '-movflags', '+faststart', OUT], { stdio: ['ignore', 'inherit', 'inherit'] });
console.log('Wrote', OUT);
