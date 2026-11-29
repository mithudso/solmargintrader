#!/usr/bin/env node
/**
 * Read-only probe for "blocked by CORS policy" errors on the scalp window's public reads.
 *
 * yolo-api.jup.ag sends no Access-Control-Allow-Origin header: extension pages read it only because the manifest's
 * host permission exempts them from CORS. This loads the unpacked extension into Chrome for Testing with real network,
 * opens the scalp window on a coin, makes N reads of the public positions list from that page, and reports each status
 * and any CORS error Chrome logs. It presses nothing and is never attached to a Jupiter tab.
 *
 *   node tools/1000x-cors-probe.mjs [--coin ZEC] [--reads 30]      (CHROME=<binary> to choose the build)
 *
 * Exit 0 when every read came back and nothing was blocked; 1 otherwise; 2 when no browser can be started.
 */
import { launch, findChromeForTesting, sleep } from '../e2e/lib/cdp.mjs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(`--${name}`); return i >= 0 ? args[i + 1] : fallback; };
const coin = /^[A-Z0-9]{2,10}$/.test(opt('coin', 'ZEC')) ? opt('coin', 'ZEC') : 'ZEC';
const reads = Math.min(300, Math.max(1, Number.parseInt(opt('reads', '30'), 10) || 30));
const extension = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

let browser;
try { browser = await launch({ chrome: process.env.CHROME || findChromeForTesting(), extension }); }
catch (error) { console.error(`no usable browser: ${error.message}`); process.exit(2); }
const logs = [];
browser.on(message => {
  if (message.method === 'Log.entryAdded') logs.push(message.params.entry.text);
  if (message.method === 'Runtime.exceptionThrown') logs.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
});
try {
  const { targetId } = await browser.call('Target.createTarget', { url: `chrome-extension://${browser.extensionId}/src/1000x/scalp.html#market=${coin}` });
  const session = await browser.attach(targetId);
  await browser.call('Log.enable', {}, session);
  await browser.call('Runtime.enable', {}, session);
  await sleep(3000);
  const tally = {};
  for (let i = 0; i < reads; i++) {
    const result = await browser.evaluate(session, `fetch('https://yolo-api.jup.ag/positions', { cache: 'no-store', credentials: 'omit' })
      .then(r => r.status + (r.redirected ? ' redirected' : '')).catch(e => 'failed: ' + e.message)`);
    tally[result] = (tally[result] ?? 0) + 1;
    await sleep(1000);
  }
  const crowd = await browser.evaluate(session, `document.getElementById('crowd-text')?.textContent ?? null`);
  const blocked = logs.filter(text => /CORS|Access-Control/.test(text));
  console.log(JSON.stringify({ browser: browser.version, coin, tally, crowd, blocked: blocked.length, logs: [...new Set(logs)].slice(0, 10) }, null, 1));
  process.exitCode = blocked.length || Object.keys(tally).some(key => key !== '200') ? 1 : 0;
} finally {
  await browser.close();
}
