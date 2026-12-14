'use strict';
/*
 * DesignFlow headless browser runner.
 *
 * Isolation guarantees (enforced in code, not by instruction):
 *  - Playwright's bundled Chromium only, always `headless: true`; never `channel`, never a persistent profile,
 *    never connectOverCDP, and a refusal for executable paths that point at an installed personal browser.
 *  - Every test uses a fresh, isolated BrowserContext; top-level navigation off the local preview origin is blocked.
 *  - Input (mouse/keyboard/wheel) is synthetic CDP input inside the headless page. Nothing touches the desktop.
 *
 * Usage: node capture.cjs <input.json> <outDir>      |  node capture.cjs --probe
 */
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

let jpeg = null;
try { jpeg = require('jpeg-js'); } catch { /* optional: pixel diffs disabled */ }

const PERSONAL_BROWSER = /(Microsoft[\\/]Edge|Google[\\/]Chrome[\\/]Application|Applications[\\/]Google Chrome|BraveSoftware|Mozilla Firefox|Opera)/i;
const LAUNCH_ARGS = ['--no-first-run', '--no-default-browser-check', '--disable-extensions', '--mute-audio',
  '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--hide-scrollbars'];

async function launch(executablePath) {
  if (executablePath && PERSONAL_BROWSER.test(executablePath)) {
    throw new Error('Refusing to launch an installed personal browser: ' + executablePath);
  }
  const opts = { headless: true, args: LAUNCH_ARGS };
  if (executablePath) opts.executablePath = executablePath;
  return chromium.launch(opts);
}

if (process.argv[2] === '--probe') {
  (async () => {
    const b = await launch(process.env.DESIGNFLOW_CHROMIUM || undefined);
    const ctx = await b.newContext();
    const p = await ctx.newPage();
    await p.setContent('<p>ok</p>');
    const ua = await p.evaluate(() => navigator.userAgent);
    console.log(`headless Chromium ${b.version()} OK (${/HeadlessChrome/.test(ua) ? 'HeadlessChrome UA' : 'headless'})`);
    await b.close();
  })().catch(e => { console.error(String(e)); process.exit(1); });
  return;
}

const cfg = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const OUT = process.argv[3];
fs.mkdirSync(OUT, { recursive: true });
const BASE = new URL(cfg.baseUrl);
if (!['localhost', '127.0.0.1'].includes(BASE.hostname)) throw new Error('baseUrl must be local');
const AXE_PATH = require.resolve('axe-core/axe.min.js');
const T = { nav: 45000, step: 6000, settle: cfg.settleMs || 1500 };

const R = {
  environment: { headless: true, isolatedContexts: true },
  pages: [], keyboard: null, anchors: [], disclosures: [], expanders: [], reducedMotion: [], webglFallback: [],
  motion: null, scenarios: [], lighthouse: null, screenshots: [], failures: [], reviewImages: [],
  limitations: [
    'Chromium only (Playwright headless). Not a real mobile device or other browser engines.',
    'WebGL runs on SwiftShader software rendering in headless mode: frame timings are indicative, not GPU-representative.',
    'Focus visibility is a heuristic (outline/box-shadow on :focus-visible) plus focus screenshots.',
    'axe-core automates a subset of WCAG checks; it does not establish conformance.',
  ],
};

const vpByName = Object.fromEntries((cfg.viewports || []).map(v => [v.name, v]));
const VP = n => vpByName[n] || { name: n, ...({ desktop: { width: 1440, height: 900 }, tablet: { width: 768, height: 1024 }, mobile: { width: 390, height: 844 } }[n] || { width: 1440, height: 900 }) };

// -------------------------------------------------------------------------------------------- helpers
const INIT_SCRIPT = (noWebGL) => `(() => {
  const orig = HTMLCanvasElement.prototype.getContext;
  window.__dfContexts = [];
  HTMLCanvasElement.prototype.getContext = function(type, ...rest) {
    const t = String(type).toLowerCase();
    window.__dfContexts.push(t);
    if (${noWebGL ? 'true' : 'false'} && /webgl/.test(t)) return null;
    return orig.call(this, type, ...rest);
  };
  if (${noWebGL ? 'true' : 'false'} && window.OffscreenCanvas) {
    const o = OffscreenCanvas.prototype.getContext;
    OffscreenCanvas.prototype.getContext = function(type, ...rest) { return /webgl/i.test(String(type)) ? null : o.call(this, type, ...rest); };
  }
})();`;

let shotSeq = 0;
async function shot(page, name, meta, options = {}) {
  const file = `${String(++shotSeq).padStart(3, '0')}-${name}.jpg`.replace(/[^A-Za-z0-9._-]/g, '_');
  try {
    await page.screenshot({ path: path.join(OUT, file), type: 'jpeg', quality: 72, ...options });
    R.screenshots.push({ file, ...meta });
    return file;
  } catch (e) {
    R.failures.push({ where: `screenshot ${name}`, error: String(e).slice(0, 300) });
    return null;
  }
}

async function newContext(vp, { reducedMotion = false, noWebGL = false, video = false } = {}) {
  const opts = {
    viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1,
    reducedMotion: reducedMotion ? 'reduce' : 'no-preference', serviceWorkers: 'block',
  };
  if (vp.name === 'mobile') Object.assign(opts, { isMobile: true, hasTouch: true });
  if (video) opts.recordVideo = { dir: path.join(OUT, 'video'), size: { width: Math.min(vp.width, 1280), height: Math.round(Math.min(vp.width, 1280) * vp.height / vp.width) } };
  const ctx = await browser.newContext(opts);
  await ctx.addInitScript(INIT_SCRIPT(noWebGL));
  await ctx.route('**/*', route => {
    const req = route.request();
    try {
      const u = new URL(req.url());
      if (req.isNavigationRequest() && /^https?:$/.test(u.protocol) && u.origin !== BASE.origin) {
        R.failures.push({ where: 'navigation guard', error: 'blocked off-origin navigation to ' + u.origin });
        return route.abort('blockedbyclient');
      }
    } catch { /* non-URL requests */ }
    return route.continue();
  });
  return ctx;
}

function sinks(page) {
  const s = { console: [], pageErrors: [], network: [] };
  page.on('console', m => { if (m.type() === 'error') s.console.push(m.text().slice(0, 300)); });
  page.on('pageerror', e => s.pageErrors.push(String(e).slice(0, 300)));
  page.on('requestfailed', r => s.network.push(`${r.method()} ${r.url().slice(0, 200)}: ${r.failure()?.errorText}`));
  page.on('response', r => { if (r.status() >= 400) s.network.push(`HTTP ${r.status()} ${r.url().slice(0, 200)}`); });
  return s;
}

async function open(page, route) {
  const url = new URL(route, BASE).href;
  const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: T.nav });
  await page.waitForLoadState('load', { timeout: T.nav }).catch(() => {});
  await page.evaluate(() => (document.fonts ? document.fonts.ready.then(() => true) : true)).catch(() => {});
  await page.waitForTimeout(T.settle);
  return resp;
}

async function scrollFrac(page, f, wait = 700) {
  await page.evaluate(p => window.scrollTo(0, (document.documentElement.scrollHeight - innerHeight) * p), f);
  await page.waitForTimeout(wait);
}

function decode(buf) {
  if (!jpeg) return null;
  try { return jpeg.decode(buf, { useTArray: true, formatAsRGBA: false }); } catch { return null; }
}
function diffRatio(a, b) {
  const A = decode(a), B = decode(b);
  if (!A || !B || A.width !== B.width || A.height !== B.height) return null;
  let changed = 0; const n = A.width * A.height;
  for (let i = 0; i < A.data.length; i += 3) {
    if (Math.abs(A.data[i] - B.data[i]) + Math.abs(A.data[i + 1] - B.data[i + 1]) + Math.abs(A.data[i + 2] - B.data[i + 2]) > 36) changed++;
  }
  return +(changed / n).toFixed(4);
}
const grab = page => page.screenshot({ type: 'jpeg', quality: 60 });

function stats(deltas) {
  if (!deltas.length) return null;
  const s = [...deltas].sort((a, b) => a - b);
  const q = p => +s[Math.min(s.length - 1, Math.floor(p * s.length))].toFixed(1);
  return { frames: deltas.length, p50_ms: q(0.5), p95_ms: q(0.95), max_ms: +s[s.length - 1].toFixed(1),
    long_frames_over_50ms: deltas.filter(d => d > 50).length, approx_fps: +(1000 / (deltas.reduce((a, b) => a + b, 0) / deltas.length)).toFixed(1) };
}

async function contactSheet(frames, name, meta) {
  if (!frames.length) return null;
  const page = await browser.newPage({ viewport: { width: 1600, height: 100 } });
  const cols = Math.min(4, frames.length);
  const html = `<body style="margin:0;background:#111;color:#eee;font:14px sans-serif;display:grid;grid-template-columns:repeat(${cols},1fr);gap:6px;padding:6px">` +
    frames.map(f => `<figure style="margin:0"><img style="width:100%;display:block" src="data:image/jpeg;base64,${f.buf.toString('base64')}"><figcaption>${f.label}</figcaption></figure>`).join('') + '</body>';
  await page.setContent(html);
  await page.waitForTimeout(200);
  const file = await shot(page, name, meta, { fullPage: true });
  await page.close();
  return file;
}

const until = async (fn, timeout = T.step) => {
  const end = Date.now() + timeout; let last;
  while (Date.now() < end) { try { last = await fn(); if (last === true) return true; } catch (e) { last = e; } await new Promise(r => setTimeout(r, 120)); }
  return last;
};

// -------------------------------------------------------------------------------------------- modules
const PAGE_PROBE = () => {
  const vw = innerWidth, vh = innerHeight;
  const sel = el => el.id ? `#${el.id}` : el.tagName.toLowerCase() + (el.classList.length ? '.' + [...el.classList].slice(0, 2).join('.') : '');
  const visible = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0; };
  const all = [...document.body.querySelectorAll('*')];
  const overflow = all.filter(el => { const r = el.getBoundingClientRect(); return r.right > vw + 1 && r.width > 0 && getComputedStyle(el).position !== 'fixed'; }).slice(0, 8).map(el => ({ el: sel(el), right: Math.round(el.getBoundingClientRect().right) }));
  const clipped = all.filter(el => el.children.length === 0 && el.textContent.trim() && el.scrollWidth > el.clientWidth + 1 && ['hidden', 'clip'].includes(getComputedStyle(el).overflowX)).slice(0, 8).map(sel);
  const small = all.filter(el => el.children.length === 0 && el.textContent.trim().length > 2 && visible(el) && parseFloat(getComputedStyle(el).fontSize) < 12).slice(0, 8).map(el => ({ el: sel(el), px: parseFloat(getComputedStyle(el).fontSize), text: el.textContent.trim().slice(0, 40) }));
  const targets = [...document.querySelectorAll('a[href],button,summary,input,select,textarea,[role=button]')].filter(visible)
    .map(el => ({ el: sel(el), w: Math.round(el.getBoundingClientRect().width), h: Math.round(el.getBoundingClientRect().height), name: (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 40) }))
    .filter(t => t.w < 44 || t.h < 44).slice(0, 12);
  const headings = [...document.querySelectorAll('h1,h2,h3,h4')].map(h => ({ level: +h.tagName[1], text: h.textContent.trim().slice(0, 80) }));
  const landmarks = ['header', 'nav', 'main', 'footer', '[role=main]', '[role=navigation]'].reduce((a, s) => (a[s] = document.querySelectorAll(s).length, a), {});
  return {
    title: document.title, lang: document.documentElement.lang, docWidth: document.documentElement.scrollWidth, viewportWidth: vw,
    docHeight: document.documentElement.scrollHeight, viewportHeight: vh, horizontalOverflow: document.documentElement.scrollWidth > vw + 1,
    overflowingElements: overflow, clippedText: clipped, smallText: small, smallTouchTargets: targets, headings, landmarks,
    canvases: document.querySelectorAll('canvas').length, videos: document.querySelectorAll('video').length,
    contexts: [...new Set(window.__dfContexts || [])], textLength: document.body.innerText.trim().length,
  };
};

async function runAxe(page) {
  await page.addScriptTag({ path: AXE_PATH });
  const res = await page.evaluate(async () => {
    const r = await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }, resultTypes: ['violations', 'incomplete'] });
    return { violations: r.violations.map(v => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length, targets: v.nodes.slice(0, 5).map(n => n.target.join(' ')) })),
      incomplete: r.incomplete.map(v => ({ id: v.id, nodes: v.nodes.length })) };
  });
  return res;
}

async function analyzePage(route, vp, { full, axe, motionPage }) {
  const ctx = await newContext(vp);
  const page = await ctx.newPage();
  const s = sinks(page);
  const entry = { route, viewport: vp.name, width: vp.width, height: vp.height };
  try {
    const resp = await open(page, route);
    entry.status = resp ? resp.status() : null;
    if (!resp || resp.status() >= 400) throw new Error(`HTTP ${entry.status} for ${route}`);
    const hash = new URL(route, BASE).hash;
    const top = route === '/' || route.startsWith('/?') || !hash;
    await shot(page, `${vp.name}-${hash ? hash.slice(1) : 'top'}`, { kind: hash ? 'anchor' : 'top', route, viewport: vp.name, priority: top ? (vp.name === 'tablet' ? 2 : 1) : 2 });
    Object.assign(entry, await page.evaluate(PAGE_PROBE));
    if (hash) {
      entry.anchorTarget = await page.evaluate(h => { const el = document.querySelector(h); if (!el) return { found: false }; const r = el.getBoundingClientRect(); return { found: true, top: Math.round(r.top), inViewport: r.top < innerHeight && r.bottom > 0 }; }, hash);
    }
    if (full) {
      const tall = entry.docHeight > entry.viewportHeight * 4 || motionPage;
      if (!tall) {
        await scrollFrac(page, 0, 300);
        await shot(page, `${vp.name}-fullpage`, { kind: 'fullpage', route, viewport: vp.name, priority: 2 }, { fullPage: true });
      } else {
        const marks = motionPage ? [0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1] : [0.33, 0.66, 1];
        for (const f of marks) {
          await scrollFrac(page, f);
          await shot(page, `${vp.name}-scroll-${Math.round(f * 100)}`, { kind: 'checkpoint', route, viewport: vp.name, scroll: f, priority: vp.name === 'desktop' ? 2 : 3 });
        }
        await scrollFrac(page, 0);
      }
      entry.afterScroll = await page.evaluate(() => ({ docWidth: document.documentElement.scrollWidth, horizontalOverflow: document.documentElement.scrollWidth > innerWidth + 1 }));
    }
    if (axe) entry.axe = await runAxe(page).catch(e => ({ error: String(e).slice(0, 300) }));
  } catch (e) {
    entry.error = String(e).slice(0, 400);
    R.failures.push({ where: `page ${route} @${vp.name}`, error: entry.error });
  }
  Object.assign(entry, s);
  R.pages.push(entry);
  await ctx.close();
}

async function keyboardModule(route) {
  const vp = VP('desktop');
  const ctx = await newContext(vp);
  const page = await ctx.newPage();
  const out = { route, stops: [], focusScreenshots: [], trapped: false, invisibleFocus: [] };
  try {
    await open(page, route);
    await page.evaluate(() => { document.activeElement && document.activeElement.blur && document.activeElement.blur(); window.scrollTo(0, 0); });
    const seen = new Map(); let shots = 0;
    for (let i = 0; i < (cfg.maxTabs || 40); i++) {
      await page.keyboard.press('Tab');
      await page.waitForTimeout(250);
      const f = await page.evaluate(() => {
        const el = document.activeElement;
        if (!el || el === document.body) return null;
        const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
        const fv = el.matches(':focus-visible');
        const ring = (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) || (cs.boxShadow && cs.boxShadow !== 'none');
        const id = el.id ? '#' + el.id : el.tagName.toLowerCase() + (el.getAttribute('href') ? `[href="${el.getAttribute('href')}"]` : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
        return { tag: el.tagName.toLowerCase(), id, name: (el.getAttribute('aria-label') || el.innerText || el.value || '').trim().slice(0, 60),
          rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
          inViewport: r.bottom > 0 && r.top < innerHeight && r.width > 0, focusVisible: fv && !!ring,
          outline: `${cs.outlineStyle} ${cs.outlineWidth} ${cs.outlineColor}`, boxShadow: cs.boxShadow.slice(0, 60), scrollY: Math.round(scrollY) };
      });
      if (!f) { out.stops.push({ i, tag: 'body' }); break; }
      const n = (seen.get(f.id) || 0) + 1; seen.set(f.id, n);
      out.stops.push({ i, ...f });
      if (!f.focusVisible || !f.inViewport) out.invisibleFocus.push({ i, id: f.id, name: f.name, inViewport: f.inViewport, focusVisible: f.focusVisible });
      if ((shots < 6 || !f.focusVisible) && f.inViewport && shots < 10) {
        const pad = 24; const clip = { x: Math.max(0, f.rect.x - pad), y: Math.max(0, f.rect.y - pad), width: Math.min(vp.width, f.rect.w + pad * 2), height: Math.min(vp.height, f.rect.h + pad * 2) };
        if (clip.width > 4 && clip.height > 4 && clip.y + clip.height <= vp.height) {
          const file = await shot(page, `focus-${i}`, { kind: 'focus', route, viewport: 'desktop', note: `${f.id} focusVisible=${f.focusVisible}`, priority: f.focusVisible ? 3 : 2 }, { clip });
          if (file) out.focusScreenshots.push(file);
          shots++;
        }
      }
      if (n >= 2 && i > 2 && out.stops.length > 3 && out.stops[0].id === f.id) break; // cycled
      if (n >= 3) { out.trapped = true; break; }
    }
  } catch (e) { out.error = String(e).slice(0, 300); R.failures.push({ where: 'keyboard', error: out.error }); }
  R.keyboard = out;
  await ctx.close();
}

async function activationModule(route) {
  const vp = VP('desktop');
  const ctx = await newContext(vp);
  const page = await ctx.newPage();
  try {
    await open(page, route);
    const anchors = await page.evaluate(() => [...new Set([...document.querySelectorAll('a[href^="#"]')].map(a => a.getAttribute('href')).filter(h => h.length > 1))].slice(0, 8));
    for (const href of anchors) {
      const rec = { href };
      try {
        await open(page, route);
        const loc = page.locator(`a[href="${href}"]`).first();
        await loc.focus({ timeout: T.step });
        await page.keyboard.press('Enter');
        await page.waitForTimeout(1400);
        Object.assign(rec, await page.evaluate(h => { const el = document.querySelector(h); const r = el ? el.getBoundingClientRect() : null; return { hash: location.hash, targetFound: !!el, targetTop: r ? Math.round(r.top) : null, targetInViewport: r ? r.top < innerHeight * 0.6 && r.bottom > 0 : false }; }, href));
        rec.ok = rec.targetFound && rec.targetInViewport;
      } catch (e) { rec.ok = false; rec.error = String(e).slice(0, 200); }
      R.anchors.push(rec);
    }
    await open(page, route);
    const sums = await page.locator('details > summary').count();
    for (let i = 0; i < Math.min(sums, 6); i++) {
      const rec = { index: i };
      try {
        const s = page.locator('details > summary').nth(i);
        rec.label = (await s.innerText()).trim().slice(0, 60);
        const before = await s.evaluate(el => el.parentElement.open);
        await s.focus(); await page.keyboard.press('Enter'); await page.waitForTimeout(450);
        const after = await s.evaluate(el => el.parentElement.open);
        rec.before = before; rec.afterEnter = after; rec.ok = before !== after;
        const group = await s.evaluate(el => el.parentElement.getAttribute('name'));
        if (group) rec.exclusiveGroup = await page.evaluate(n => [...document.querySelectorAll(`details[name="${n}"]`)].filter(d => d.open).length, group);
        if (i === 1 && rec.ok) await shot(page, 'disclosure-keyboard', { kind: 'interaction', route, viewport: 'desktop', note: `Enter on summary "${rec.label}"`, priority: 2 });
      } catch (e) { rec.ok = false; rec.error = String(e).slice(0, 200); }
      R.disclosures.push(rec);
    }
    const exps = await page.locator('button[aria-expanded],[role=button][aria-expanded]').count();
    for (let i = 0; i < Math.min(exps, 4); i++) {
      const rec = { index: i };
      try {
        const b = page.locator('button[aria-expanded],[role=button][aria-expanded]').nth(i);
        rec.label = ((await b.getAttribute('aria-label')) || (await b.innerText())).trim().slice(0, 60);
        const before = await b.getAttribute('aria-expanded');
        await b.focus(); await page.keyboard.press('Enter'); await page.waitForTimeout(400);
        const after = await b.getAttribute('aria-expanded');
        rec.ok = before !== after; rec.before = before; rec.after = after;
        await page.keyboard.press('Enter');
      } catch (e) { rec.ok = false; rec.error = String(e).slice(0, 200); }
      R.expanders.push(rec);
    }
  } catch (e) { R.failures.push({ where: 'activation', error: String(e).slice(0, 300) }); }
  await ctx.close();
}

async function reducedMotionModule(route, names) {
  for (const n of names) {
    const vp = VP(n);
    const ctx = await newContext(vp, { reducedMotion: true });
    const page = await ctx.newPage();
    const s = sinks(page);
    const rec = { route, viewport: n };
    try {
      await open(page, route);
      rec.matches = await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
      rec.runningAnimations = await page.evaluate(() => document.getAnimations ? document.getAnimations().filter(a => a.playState === 'running').length : null);
      const a = await grab(page); await page.waitForTimeout(1200); const b = await grab(page);
      rec.idlePixelChange = diffRatio(a, b);
      await shot(page, `reduced-${n}-top`, { kind: 'reduced-motion', route, viewport: n, priority: n === 'desktop' ? 2 : 3 });
      for (const f of [0.5, 1]) { await scrollFrac(page, f); await shot(page, `reduced-${n}-scroll-${f * 100}`, { kind: 'reduced-motion', route, viewport: n, scroll: f, priority: 3 }); }
      rec.layout = await page.evaluate(() => ({ docHeight: document.documentElement.scrollHeight, horizontalOverflow: document.documentElement.scrollWidth > innerWidth + 1 }));
    } catch (e) { rec.error = String(e).slice(0, 300); R.failures.push({ where: `reduced motion @${n}`, error: rec.error }); }
    Object.assign(rec, s);
    R.reducedMotion.push(rec);
    await ctx.close();
  }
}

async function webglFallbackModule(route, names) {
  for (const n of names) {
    const vp = VP(n);
    const ctx = await newContext(vp, { noWebGL: true });
    const page = await ctx.newPage();
    const s = sinks(page);
    const rec = { route, viewport: n, webglDisabled: true };
    try {
      await open(page, route);
      rec.textLength = await page.evaluate(() => document.body.innerText.trim().length);
      await shot(page, `nowebgl-${n}-top`, { kind: 'webgl-fallback', route, viewport: n, priority: n === 'desktop' ? 2 : 3 });
      for (const f of [0.5, 1]) { await scrollFrac(page, f); await shot(page, `nowebgl-${n}-scroll-${f * 100}`, { kind: 'webgl-fallback', route, viewport: n, scroll: f, priority: 3 }); }
    } catch (e) { rec.error = String(e).slice(0, 300); R.failures.push({ where: `webgl fallback @${n}`, error: rec.error }); }
    Object.assign(rec, s);
    R.webglFallback.push(rec);
    await ctx.close();
  }
}

async function motionModule(route) {
  const vp = VP('desktop');
  const M = { route, viewport: 'desktop', phases: {} };
  let ctx, page;
  try {
    ctx = await newContext(vp, { video: cfg.video !== false });
    page = await ctx.newPage();
  } catch (e) {
    if (ctx) await ctx.close().catch(() => {});
    M.videoUnavailable = String(e.message || e).split('\n')[0].slice(0, 160);
    R.limitations.push('Motion video not recorded (Playwright ffmpeg missing: `npx playwright install ffmpeg` in C:\\tools\\designflow\\browser). Image sequences are still captured.');
    ctx = await newContext(vp);
    page = await ctx.newPage();
  }
  const s = sinks(page);
  const cdp = await ctx.newCDPSession(page).catch(() => null);
  const metrics = async () => { if (!cdp) return null; try { await cdp.send('Performance.enable'); const m = await cdp.send('Performance.getMetrics'); return Object.fromEntries(m.metrics.filter(x => /^(TaskDuration|ScriptDuration|LayoutDuration|RecalcStyleDuration|JSHeapUsedSize|LayoutCount)$/.test(x.name)).map(x => [x.name, +x.value.toFixed(3)])); } catch { return null; } };
  try {
    await open(page, route);
    M.webgl = await page.evaluate(() => { try { const c = document.createElement('canvas'); const gl = c.getContext('webgl'); if (!gl) return { available: false }; const d = gl.getExtension('WEBGL_debug_renderer_info'); return { available: true, renderer: d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER) }; } catch (e) { return { available: false, error: String(e) }; } });
    R.environment.webgl = M.webgl;
    await page.evaluate(() => {
      window.__df = { t: [], y: [] };
      const loop = (ts) => { window.__df.t.push(ts); window.__df.y.push(Math.round(scrollY)); window.__dfRaf = requestAnimationFrame(loop); };
      window.__dfRaf = requestAnimationFrame(loop);
    });
    const take = async () => page.evaluate(() => { const t = window.__df.t, y = window.__df.y; window.__df = { t: [], y: [] }; return { t, y }; });
    const deltas = t => t.slice(1).map((v, i) => v - t[i]);
    const m0 = await metrics();
    // idle
    const idle = [];
    await take();
    for (let i = 0; i < 6; i++) { idle.push({ buf: await grab(page), label: `idle ${i * 300}ms` }); await page.waitForTimeout(300); }
    let tr = await take();
    M.phases.idle = { frames: stats(deltas(tr.t)), pixelChangeBetweenFrames: idle.slice(1).map((f, i) => diffRatio(idle[i].buf, f.buf)) };
    M.sheets = {};
    M.sheets.idle = await contactSheet(idle, 'motion-idle', { kind: 'motion-sequence', route, viewport: 'desktop', note: 'idle frames 300ms apart', priority: 1 });
    await page.mouse.move(vp.width / 2, vp.height / 2);
    const maxY = await page.evaluate(() => document.documentElement.scrollHeight - innerHeight);
    const sweep = async (dir, delta, pause, label, maxSteps) => {
      const frames = []; await take();
      const every = Math.max(1, Math.round(maxSteps / 8));
      for (let i = 0; i < maxSteps; i++) {
        await page.mouse.wheel(0, dir * delta);
        await page.waitForTimeout(pause);
        if (i % every === 0 && frames.length < 8) frames.push({ buf: await grab(page), label: `${label} step ${i}` });
        const y = await page.evaluate(() => scrollY);
        if ((dir > 0 && y >= maxY - 2) || (dir < 0 && y <= 1)) break;
      }
      await page.waitForTimeout(1200);
      frames.push({ buf: await grab(page), label: `${label} settled` });
      const t = await take();
      const ys = t.y; let jumps = 0, reversals = 0;
      for (let i = 1; i < ys.length; i++) { if (Math.abs(ys[i] - ys[i - 1]) > 600) jumps++; if (i > 1 && Math.sign(ys[i] - ys[i - 1]) === -dir && Math.abs(ys[i] - ys[i - 1]) > 2) reversals++; }
      return { frames, result: { frameTiming: stats(deltas(t.t)), startY: ys[0], endY: ys[ys.length - 1], largeJumps: jumps, directionReversals: reversals } };
    };
    const steps = Math.min(240, Math.ceil(maxY / 120) + 10);
    let r = await sweep(1, 120, 60, 'forward', steps); M.phases.forward = r.result;
    M.sheets.forward = await contactSheet(r.frames, 'motion-forward', { kind: 'motion-sequence', route, viewport: 'desktop', note: 'normal forward wheel scroll', priority: 1 });
    r = await sweep(-1, 120, 60, 'reverse', steps); M.phases.reverse = r.result;
    M.sheets.reverse = await contactSheet(r.frames, 'motion-reverse', { kind: 'motion-sequence', route, viewport: 'desktop', note: 'normal reverse wheel scroll', priority: 2 });
    const start = await grab(page);
    r = await sweep(1, 1400, 16, 'fast forward', 30); M.phases.fastForward = r.result;
    M.sheets.fastForward = await contactSheet(r.frames, 'motion-fast-forward', { kind: 'motion-sequence', route, viewport: 'desktop', note: 'fast forward wheel', priority: 2 });
    r = await sweep(-1, 1400, 16, 'fast reverse', 30); M.phases.fastReverse = r.result;
    M.sheets.fastReverse = await contactSheet(r.frames, 'motion-fast-reverse', { kind: 'motion-sequence', route, viewport: 'desktop', note: 'fast reverse wheel back to top', priority: 1 });
    M.returnToStartPixelChange = diffRatio(start, await grab(page));
    M.performance = { before: m0, after: await metrics() };
    await page.evaluate(() => cancelAnimationFrame(window.__dfRaf));
  } catch (e) { M.error = String(e).slice(0, 300); R.failures.push({ where: 'motion', error: M.error }); }
  M.console = s.console; M.pageErrors = s.pageErrors;
  const video = page.video();
  await ctx.close();
  if (video) { try { const p = await video.path(); const dest = path.join(OUT, 'motion-desktop.webm'); fs.renameSync(p, dest); M.video = path.basename(dest); } catch { /* optional */ } }
  R.motion = M;
}

async function step(page, st, vp, scen) {
  const loc = () => page.locator(st.selector).first();
  const n = parseFloat(st.value);
  switch (st.action) {
    case 'goto': await open(page, st.value); return;
    case 'click': await loc().click({ timeout: T.step }); await page.waitForTimeout(300); return;
    case 'press': if (st.selector) await loc().press(st.value, { timeout: T.step }); else await page.keyboard.press(st.value); await page.waitForTimeout(300); return;
    case 'type': await loc().fill(st.value, { timeout: T.step }); return;
    case 'hover': await loc().hover({ timeout: T.step }); await page.waitForTimeout(300); return;
    case 'focus': await loc().focus({ timeout: T.step }); return;
    case 'scroll_to': await loc().scrollIntoViewIfNeeded({ timeout: T.step }); await page.waitForTimeout(700); return;
    case 'scroll_by': await page.mouse.move(vp.width / 2, vp.height / 2); await page.mouse.wheel(0, isNaN(n) ? 600 : n); await page.waitForTimeout(900); return;
    case 'scroll_fraction': await scrollFrac(page, Math.max(0, Math.min(1, isNaN(n) ? 0 : n))); return;
    case 'wait': await page.waitForTimeout(Math.min(10000, isNaN(n) ? 500 : n)); return;
    case 'wait_for': await loc().waitFor({ state: 'visible', timeout: T.step }); return;
    case 'expect_visible': if (await until(() => loc().isVisible()) !== true) throw new Error('not visible'); return;
    case 'expect_hidden': if (await until(async () => !(await loc().isVisible())) !== true) throw new Error('still visible'); return;
    case 'expect_text': if (await until(async () => ((await loc().innerText()) || '').includes(st.value)) !== true) throw new Error(`text "${st.value}" not found`); return;
    case 'expect_attribute': {
      const [name, ...rest] = st.value.split('='); const want = rest.length ? rest.join('=') : null;
      const ok = await until(async () => { const v = await loc().getAttribute(name); return want === null ? v !== null : v === want; });
      if (ok !== true) throw new Error(`attribute ${st.value} not satisfied (got ${await loc().getAttribute(name).catch(() => 'n/a')})`); return;
    }
    case 'expect_focus': if (await until(() => loc().evaluate(el => el === document.activeElement)) !== true) throw new Error('element not focused'); return;
    case 'expect_in_viewport': {
      const ok = await until(async () => { const b = await loc().boundingBox(); return !!b && b.y < vp.height && b.y + b.height > 0 && b.x < vp.width && b.x + b.width > 0; });
      if (ok !== true) throw new Error('element not in viewport'); return;
    }
    case 'expect_hash': if (await until(async () => (await page.evaluate(() => location.hash)) === st.value) !== true) throw new Error(`hash is ${await page.evaluate(() => location.hash)}`); return;
    case 'screenshot': await shot(page, `scenario-${scen.id}-${st.value || 'shot'}`, { kind: 'scenario', route: scen.route, viewport: vp.name, note: `${scen.id}: ${st.value}`, priority: 2 }); return;
    default: throw new Error('unknown action ' + st.action);
  }
}

async function scenarioModule(scen) {
  const vp = VP(scen.viewport);
  const ctx = await newContext(vp, { reducedMotion: scen.reduced_motion });
  const page = await ctx.newPage();
  const s = sinks(page);
  const rec = { id: scen.id, source: scen.source, description: scen.description, viewport: vp.name, reducedMotion: !!scen.reduced_motion, steps: [], passed: true };
  try {
    await open(page, scen.route);
    for (const st of scen.steps) {
      const t0 = Date.now();
      try { await step(page, st, vp, scen); rec.steps.push({ ...st, ok: true, ms: Date.now() - t0 }); }
      catch (e) {
        rec.steps.push({ ...st, ok: false, error: String(e.message || e).slice(0, 240), ms: Date.now() - t0 });
        rec.passed = false;
        rec.failureShot = await shot(page, `scenario-${scen.id}-FAILED`, { kind: 'scenario-failure', route: scen.route, viewport: vp.name, note: `${scen.id} failed at ${st.action} ${st.selector}`, priority: 1 });
        break;
      }
    }
  } catch (e) { rec.passed = false; rec.error = String(e).slice(0, 300); }
  rec.console = s.console; rec.pageErrors = s.pageErrors;
  R.scenarios.push(rec);
  await ctx.close();
}

function pickReviewImages() {
  const max = cfg.maxReviewImages || 20;
  const sorted = R.screenshots.map((s, i) => ({ s, i })).sort((a, b) => (a.s.priority || 3) - (b.s.priority || 3) || a.i - b.i);
  R.reviewImages = sorted.slice(0, max).map(x => x.s.file);
}

let browser;
(async () => {
  const started = Date.now();
  browser = await launch(cfg.executablePath || process.env.DESIGNFLOW_CHROMIUM || undefined);
  R.environment.browser = `Chromium ${browser.version()} (headless, Playwright ${require('playwright/package.json').version})`;
  try {
    const paths = [...new Set(cfg.routes.map(r => new URL(r, BASE).pathname))];
    const hashRoutes = cfg.routes.filter(r => new URL(r, BASE).hash);
    const motionPage = !!cfg.motionTrace;
    for (const p of paths) {
      for (const vp of cfg.viewports) {
        await analyzePage(p, vp, { full: true, axe: cfg.axe && vp.name !== 'tablet', motionPage });
      }
    }
    for (const r of hashRoutes) for (const n of ['desktop', 'mobile']) if (vpByName[n]) await analyzePage(r, VP(n), { full: false, axe: false });
    const main = paths[0] || '/';
    if (cfg.keyboard) { await keyboardModule(main); await activationModule(main); }
    const usedWebGL = R.pages.some(p => (p.contexts || []).some(c => /webgl/.test(c)));
    R.environment.pageUsesWebGL = usedWebGL;
    if (cfg.reducedMotion) await reducedMotionModule(main, ['desktop', 'mobile']);
    if (cfg.webglFallback === 'on' || (cfg.webglFallback === 'auto' && usedWebGL)) await webglFallbackModule(main, ['desktop', 'mobile']);
    if (cfg.motionTrace) await motionModule(main);
    for (const sc of cfg.scenarios || []) await scenarioModule(sc);
  } finally {
    await browser.close();
  }
  if (!jpeg) R.limitations.push('jpeg-js unavailable: pixel-change measurements skipped.');
  for (const sc of R.scenarios) if (!sc.passed) R.failures.push({ where: `scenario ${sc.id}`, error: (sc.steps.find(s => !s.ok) || {}).error || sc.error });
  pickReviewImages();
  R.environment.durationSec = Math.round((Date.now() - started) / 1000);
  R.summary = {
    pages: R.pages.length, pageErrors: R.pages.reduce((a, p) => a + (p.pageErrors || []).length, 0),
    consoleErrors: R.pages.reduce((a, p) => a + (p.console || []).length, 0),
    axeViolations: R.pages.reduce((a, p) => a + ((p.axe && p.axe.violations) || []).length, 0),
    horizontalOverflow: R.pages.filter(p => p.horizontalOverflow || (p.afterScroll && p.afterScroll.horizontalOverflow)).map(p => `${p.route}@${p.viewport}`),
    scenariosFailed: R.scenarios.filter(s => !s.passed).map(s => s.id),
    anchorsFailed: R.anchors.filter(a => !a.ok).map(a => a.href),
    disclosuresFailed: R.disclosures.filter(d => !d.ok).length,
    invisibleFocusStops: R.keyboard ? R.keyboard.invisibleFocus.length : null,
  };
  fs.writeFileSync(path.join(OUT, 'browser.json'), JSON.stringify(R, null, 2));
})().catch(e => {
  R.fatal = String(e && e.stack || e).slice(0, 1000);
  try { fs.writeFileSync(path.join(OUT, 'browser.json'), JSON.stringify(R, null, 2)); } catch { /* ignore */ }
  console.error(R.fatal);
  process.exit(1);
});
