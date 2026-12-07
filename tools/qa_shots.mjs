// Batch screenshots + console/error capture over one headless Chrome (CDP).
// Usage: node tools/qa_shots.mjs shots.json
// shots.json: [{ "url": "index.html?shot=1&plan=1&h=1400", "out": "shots/qa/x.png", "wait": 9000, "w":1600, "h":1000 }]
import { spawn } from 'node:child_process';
import { writeFile, mkdir } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const listFile = process.argv[2];
if (!listFile) { console.error('usage: node tools/qa_shots.mjs shots.json'); process.exit(2); }
const shots = JSON.parse(readFileSync(listFile, 'utf8'));
// SITE_ROOT：场景工程根目录（默认本仓库根目录）
const root = process.env.SITE_ROOT
  ? resolve(process.env.SITE_ROOT)
  : resolve(dirname(fileURLToPath(import.meta.url)), '..');
// CHROME_BIN：Chrome/Chromium 可执行文件
const chromeBin = process.env.CHROME_BIN || 'google-chrome';
const port = Number(process.env.CDP_PORT || 9555);
const profile = `/tmp/chrome-qa-${port}-${Date.now()}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const chrome = spawn(chromeBin, [
  '--headless=new', '--no-sandbox', '--disable-dev-shm-usage',
  '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows',
  '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
  `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  '--window-size=1600,1000', 'about:blank',
], { stdio: ['ignore', 'ignore', 'ignore'] });

async function waitDebugger() {
  for (let i = 0; i < 200; i++) {
    try { const r = await fetch(`http://127.0.0.1:${port}/json/version`); if (r.ok) return; } catch {}
    await sleep(100);
  }
  throw new Error('DevTools not ready');
}

await waitDebugger();
let targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
let target = targets.find((t) => t.type === 'page');
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });

let seq = 0; const pending = new Map(); let logs = [];
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { const { resolve, reject } = pending.get(m.id); pending.delete(m.id); m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result); return; }
  if (m.method === 'Runtime.consoleAPICalled') {
    const txt = m.params.args.map((a) => a.value ?? a.description ?? '').join(' ');
    if (!/WebGL|GPU stall/.test(txt)) logs.push(`[console.${m.params.type}] ${txt}`);
  }
  if (m.method === 'Runtime.exceptionThrown') logs.push(`[exception] ${m.params.exceptionDetails.text} ${m.params.exceptionDetails.exception?.description ?? ''}`);
  if (m.method === 'Log.entryAdded' && m.params.entry.level !== 'verbose') logs.push(`[log.${m.params.entry.level}] ${m.params.entry.text}`);
};
function send(method, params = {}) {
  const id = ++seq; ws.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}

await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable');
await send('Network.enable'); await send('Network.setCacheDisabled', { cacheDisabled: true });

for (const [i, s] of shots.entries()) {
  logs = [];
  const [pth, qs] = s.url.split('?');
  const url = s.url.startsWith('http')
    ? s.url
    : pathToFileURL(resolve(root, pth)).href + (qs ? '?' + qs : '');
  await send('Emulation.setDeviceMetricsOverride', { width: s.w || 1600, height: s.h || 1000, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: 'about:blank' });
  await sleep(300);
  const bust = url + (url.includes('?') ? '&' : '?') + '_ts=' + Date.now();
  await send('Page.navigate', { url: bust });
  await sleep(s.wait ?? 9000);
  if (s.eval) {
    const r = await send('Runtime.evaluate', { expression: s.eval, returnByValue: true, awaitPromise: true });
    console.log(`[${i}] eval:`, JSON.stringify(r.result?.value));
    await sleep(s.evalWait ?? 1500);
  }
  const out = resolve(root, s.out);
  await mkdir(dirname(out), { recursive: true });
  const shot = await send('Page.captureScreenshot', { format: 'png' });
  await writeFile(out, Buffer.from(shot.data, 'base64'));
  console.log(`[${i}] ${s.out}  ${(shot.data.length * 0.75 / 1024).toFixed(0)}KB`);
  for (const line of logs.slice(0, 20)) console.log('   ', line);
}

ws.close(); chrome.kill('SIGTERM'); await sleep(200); process.exit(0);
