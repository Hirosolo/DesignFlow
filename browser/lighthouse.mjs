// DesignFlow Lighthouse runner: Playwright's bundled Chromium, headless, throwaway profile (chrome-launcher temp dir).
// Usage: node lighthouse.mjs <url> <out.json> [chromiumPath]
import fs from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const [url, out, exe] = process.argv.slice(2);
const u = new URL(url);
if (!['localhost', '127.0.0.1'].includes(u.hostname)) throw new Error('Lighthouse only runs against the local preview');
const PERSONAL = /(Microsoft[\\/]Edge|Google[\\/]Chrome[\\/]Application|BraveSoftware|Mozilla Firefox)/i;
function playwrightChromium() {
  const full = require('playwright').chromium.executablePath();
  if (fs.existsSync(full)) return full;
  // Only the headless shell may be installed: look next to the expected chromium folder.
  const path = require('node:path');
  let root = path.dirname(full);
  while (root && !/chromium-\d+$/.test(path.basename(root)) && path.dirname(root) !== root) root = path.dirname(root);
  const base = path.dirname(root);
  for (const d of fs.existsSync(base) ? fs.readdirSync(base).filter(n => n.startsWith('chromium_headless_shell-')).sort().reverse() : []) {
    for (const rel of ['chrome-headless-shell-win64/chrome-headless-shell.exe', 'chrome-headless-shell-linux64/chrome-headless-shell',
      'chrome-linux/headless_shell', 'chrome-headless-shell-mac-arm64/chrome-headless-shell', 'chrome-headless-shell-mac-x64/chrome-headless-shell']) {
      const p = path.join(base, d, rel);
      if (fs.existsSync(p)) return p;
    }
  }
  throw new Error('Playwright Chromium not installed: run `npx playwright install chromium` in C:\\tools\\designflow\\browser');
}
const chromePath = exe || process.env.DESIGNFLOW_CHROMIUM || playwrightChromium();
if (PERSONAL.test(chromePath)) throw new Error('Refusing to run Lighthouse in a personal browser: ' + chromePath);

const { default: lighthouse } = await import('lighthouse');
const chromeLauncher = await import('chrome-launcher');
const chrome = await chromeLauncher.launch({
  chromePath,
  chromeFlags: ['--headless=new', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--mute-audio',
    '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
    ...(process.platform === 'linux' && process.getuid && process.getuid() === 0 ? ['--no-sandbox'] : [])],
  logLevel: 'silent',
});
try {
  const res = await lighthouse(url, { port: chrome.port, output: 'json', logLevel: 'error',
    onlyCategories: ['performance', 'accessibility', 'best-practices'], formFactor: 'desktop',
    screenEmulation: { mobile: false, width: 1440, height: 900, deviceScaleFactor: 1, disabled: false },
    throttlingMethod: 'simulate' });
  const lhr = res.lhr;
  const pick = id => lhr.audits[id] ? { value: lhr.audits[id].numericValue ?? null, display: lhr.audits[id].displayValue ?? null, score: lhr.audits[id].score } : null;
  const summary = {
    url, lighthouseVersion: lhr.lighthouseVersion, mode: 'headless desktop, simulated throttling',
    scores: Object.fromEntries(Object.entries(lhr.categories).map(([k, v]) => [k, v.score])),
    metrics: Object.fromEntries(['first-contentful-paint', 'largest-contentful-paint', 'total-blocking-time', 'cumulative-layout-shift',
      'speed-index', 'interactive', 'total-byte-weight', 'mainthread-work-breakdown', 'bootup-time'].map(id => [id, pick(id)])),
    failedAudits: Object.values(lhr.audits).filter(a => a.score !== null && a.score < 0.9 && a.scoreDisplayMode !== 'informative')
      .slice(0, 20).map(a => ({ id: a.id, title: a.title, score: a.score, display: a.displayValue || null })),
    runtimeError: lhr.runtimeError || null,
    limitations: ['Headless Chromium with software WebGL; scores are indicative and not equal to field data.'],
  };
  fs.writeFileSync(out, JSON.stringify(summary, null, 2));
} finally {
  await chrome.kill();
}
