#!/usr/bin/env node
/**
 * Record the live dashboard for the demo video.
 *
 * Each clip opens the dashboard in a fresh 1920x1080 Playwright context with
 * video recording on, starts one or more scripted scenes through the backend
 * simulator, waits until the dashboard reports the scene finished, and stops.
 * The scene pace is chosen so the clip runs about as long as its narration
 * (from audio/durations.json).
 *
 * Output: clips/<name>.webm, clips/<name>.mp4 and clips/manifest.json with the
 * clip durations and the on-screen boxes of the main panels.
 *
 * Usage: node record_clips.mjs [--only cod-shield,silent-buyer] [--test]
 * Needs the backend on :8000 and the built frontend on :4173 (`npm run build`, then
 * `npm run preview`). Set KAVACH_UI_URL to record another URL.
 */
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CLIPS = path.join(HERE, 'clips');
const API = 'http://127.0.0.1:8000/api/v1/dashboard';
// The production build (`npm run preview`) records more smoothly than the dev server.
const UI = process.env.KAVACH_UI_URL ?? 'http://127.0.0.1:4173/';
const PLAYWRIGHT =
  process.env.PLAYWRIGHT_MODULE ??
  path.join(process.env.APPDATA ?? '', 'npm/node_modules/@playwright/mcp/node_modules/playwright/index.mjs');

const LEAD_IN_S = 1.6;
const TAIL_S = 1.8;

// Seconds of scripted pauses per scene at pace 1 (see backend/app/routers/simulator.py),
// including the 1.2 s gap the runner adds after each scene.
const SCENE_BASE_S = {
  'cod-shield': 8.0,
  'silent-buyer': 9.0,
  'ndr-rescue': 8.2,
  'resolve-deliver': 7.4,
  guardrails: 7.2,
};

const CLIP_SPECS = [
  { name: 'cod-shield', slide: 5, tab: 'journey', scenes: ['cod-shield'], reset: true },
  { name: 'silent-buyer', slide: 6, tab: 'journey', scenes: ['silent-buyer'] },
  { name: 'ndr-rescue', slide: 7, tab: 'journey', scenes: ['ndr-rescue', 'resolve-deliver'] },
  { name: 'guardrails', slide: 8, tab: 'control-tower', scenes: ['guardrails'] },
];

const args = process.argv.slice(2);
const only = (() => {
  const i = args.indexOf('--only');
  return i >= 0 ? new Set(args[i + 1].split(',')) : null;
})();
const testMode = args.includes('--test');

function narrationSeconds(slideId) {
  const file = path.join(HERE, 'audio', 'durations.json');
  if (!existsSync(file)) return null;
  const data = JSON.parse(readFileSync(file, 'utf8'));
  const slide = data.slides.find((s) => Number(s.id) === slideId);
  return slide ? Number(slide.duration_seconds) : null;
}

function paceFor(spec) {
  const base = spec.scenes.reduce((sum, s) => sum + SCENE_BASE_S[s], 0);
  const narration = narrationSeconds(spec.slide);
  if (!narration) return 1.5;
  // The slide adds ~0.6 s of padding; the clip may run a little longer than the voice.
  const target = narration + 0.6 - LEAD_IN_S - TAIL_S;
  return Math.min(6, Math.max(0.6, Number((target / base).toFixed(2))));
}

async function post(url) {
  const res = await fetch(url, { method: 'POST' });
  if (!res.ok) throw new Error(`${url} -> ${res.status} ${await res.text()}`);
  return res.json();
}

async function waitForDemoFlag(page, value, timeoutMs) {
  await page.waitForFunction(
    (v) => document.querySelector('[data-demo-running]')?.getAttribute('data-demo-running') === v,
    value,
    { timeout: timeoutMs },
  );
}

async function panelBoxes(page) {
  return page.evaluate(() => {
    const out = {};
    for (const el of document.querySelectorAll('[data-shot]')) {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) out[el.getAttribute('data-shot')] = [r.x, r.y, r.width, r.height].map(Math.round);
    }
    return out;
  });
}

function toMp4(webm, mp4, startSeconds) {
  // Constant 30 fps H.264 so PowerPoint can embed and export it.
  execFileSync('ffmpeg', [
    '-y', '-loglevel', 'error', '-ss', startSeconds.toFixed(2), '-i', webm,
    '-vf', 'fps=30,scale=1920:1080:flags=lanczos,format=yuv420p',
    '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', '-tune', 'stillimage', '-an',
    '-movflags', '+faststart', mp4,
  ]);
}

function probeSeconds(file) {
  const out = execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', file]);
  return Number(String(out).trim());
}

async function main() {
  const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href);
  mkdirSync(CLIPS, { recursive: true });
  const manifestPath = path.join(CLIPS, 'manifest.json');
  const manifest = existsSync(manifestPath) ? JSON.parse(readFileSync(manifestPath, 'utf8')) : {};
  const browser = await chromium.launch({ headless: true });

  try {
    const specs = testMode
      ? [{ name: 'test', slide: 0, tab: 'journey', scenes: [], reset: false }]
      : CLIP_SPECS.filter((s) => !only || only.has(s.name));

    for (const spec of specs) {
      const pace = testMode ? 1 : paceFor(spec);
      const tmpDir = path.join(CLIPS, `_raw_${spec.name}`);
      rmSync(tmpDir, { recursive: true, force: true });
      mkdirSync(tmpDir, { recursive: true });

      if (spec.reset) await post(`${API}/reset`);

      const context = await browser.newContext({
        viewport: { width: 1920, height: 1080 },
        deviceScaleFactor: 1,
        reducedMotion: 'no-preference',
        recordVideo: { dir: tmpDir, size: { width: 1920, height: 1080 } },
      });
      const page = await context.newPage();
      const started = Date.now();
      await page.goto(`${UI}?tab=${spec.tab}&present=1`, { waitUntil: 'domcontentloaded' });
      await page.locator('text="Live"').first().waitFor({ timeout: 15000 }); // SSE connected
      await page.waitForTimeout(400); // first state snapshot paints
      // Everything before this point is page load; it is trimmed from the clip.
      const readyAt = (Date.now() - started) / 1000;
      await page.waitForTimeout(LEAD_IN_S * 1000);

      const sceneStarts = [];
      for (const scene of spec.scenes) {
        sceneStarts.push({ scene, wall: (Date.now() - started) / 1000 });
        await post(`${API}/simulate/scene/${scene}?pace=${pace}`);
        await waitForDemoFlag(page, 'true', 15000);
        await waitForDemoFlag(page, 'false', 180000);
      }
      if (testMode) await page.waitForTimeout(4000);
      await page.waitForTimeout(TAIL_S * 1000);
      const boxes = await panelBoxes(page);
      const wallSeconds = (Date.now() - started) / 1000;

      await context.close(); // flushes the video file
      const webm = readdirSync(tmpDir).find((f) => f.endsWith('.webm'));
      if (!webm) throw new Error(`No video recorded for ${spec.name}`);
      const webmOut = path.join(CLIPS, `${spec.name}.webm`);
      rmSync(webmOut, { force: true });
      renameSync(path.join(tmpDir, webm), webmOut);
      rmSync(tmpDir, { recursive: true, force: true });

      const mp4Out = path.join(CLIPS, `${spec.name}.mp4`);
      // The video can start a few seconds after the page was created (first paint), so its
      // timeline lags the wall clock. Map wall seconds to video seconds before trimming.
      const latency = Math.max(0, wallSeconds - probeSeconds(webmOut));
      const trim = Math.max(0, readyAt - latency - 0.1);
      toMp4(webmOut, mp4Out, trim);
      const seconds = probeSeconds(mp4Out);
      manifest[spec.name] = {
        slide: spec.slide, pace, seconds, trimmedSeconds: trim, wallSeconds, scenes: spec.scenes, tab: spec.tab, boxes,
        // When each scene was started, in clip seconds; the deck times its highlights from these.
        sceneStarts: sceneStarts.map((s) => ({ scene: s.scene, at: Number((s.wall - latency - trim).toFixed(2)) })),
        latencySeconds: Number(latency.toFixed(2)),
      };
      console.log(`${spec.name}: pace ${pace}, ${seconds.toFixed(1)}s clip`);
    }
  } finally {
    await browser.close();
  }
  writeFileSync(manifestPath, JSON.stringify(manifest, null, 2));
  console.log(`Saved ${manifestPath}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
