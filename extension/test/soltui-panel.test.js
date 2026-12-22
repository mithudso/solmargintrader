import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import { coerceField, buildParams, commandNames } from '../src/ui/soltui-panel.js';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');

test('coerceField converts by declared type and skips empty optional fields', () => {
  assert.deepEqual(coerceField({ name: 'n', type: 'number' }, ' 2.5 '), { value: 2.5 });
  assert.deepEqual(coerceField({ name: 's', type: 'string' }, ' hi '), { value: 'hi' });
  assert.deepEqual(coerceField({ name: 'j', type: 'json' }, '{"a":[1]}'), { value: { a: [1] } });
  assert.deepEqual(coerceField({ name: 'b', type: 'bool' }, true), { value: true });
  assert.deepEqual(coerceField({ name: 'b', type: 'bool' }, false), { value: false });
  assert.deepEqual(coerceField({ name: 's', type: 'string' }, ''), { skip: true });
  assert.deepEqual(coerceField({ name: 's', type: 'string', required: true }, '  '), { error: 's is required' });
  assert.match(coerceField({ name: 'n', type: 'number' }, 'abc').error, /must be a number/);
  assert.match(coerceField({ name: 'n', type: 'number' }, 'Infinity').error, /must be a number/);
  assert.match(coerceField({ name: 'j', type: 'json' }, '{bad').error, /valid JSON/);
});

test('buildParams collects params and reports every problem', () => {
  const command = { params: [{ name: 'a', type: 'string', required: true }, { name: 'n', type: 'number' }, { name: 'j', type: 'json' }] };
  assert.deepEqual(buildParams(command, { a: 'x', n: '3', j: '' }), { params: { a: 'x', n: 3 }, errors: [] });
  assert.deepEqual(buildParams(command, { a: '', n: 'q', j: '{' }).errors.length, 3);
});

test('confirm is sent only when the box was ticked, and a declared confirm field cannot bypass it', () => {
  const command = { params: [{ name: 'confirm', type: 'bool' }] };
  assert.deepEqual(buildParams(command, { confirm: true }).params, {}, 'a stray confirm value is ignored');
  assert.deepEqual(buildParams(command, {}, { confirmed: true }).params, { confirm: true });
  assert.deepEqual(buildParams(command, {}, { confirmed: false }).params, {});
  assert.deepEqual(buildParams(command, {}, { confirmed: 'yes' }).params, {}, 'only a real true counts');
});

test('only names from the listing are sendable', () => {
  const names = commandNames([{ name: 'a.b' }, { name: 'c.d' }]);
  assert.equal(names.has('a.b'), true);
  assert.equal(names.has('rm'), false);
  assert.equal(commandNames(undefined).size, 0);
});

test('the panel renders results with textContent only, never innerHTML', async () => {
  const source = await readFile(join(ROOT, 'src', 'ui', 'soltui-panel.js'), 'utf8');
  assert.ok(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(/.test(source), 'KNOW-407: soltui output must never be parsed as markup');
  assert.match(source, /result\.textContent = /);
});

test('the dashboard loads the panel and has its mount points', async () => {
  const html = await readFile(join(ROOT, 'src', 'ui', 'dashboard.html'), 'utf8');
  for (const id of ['soltuiCommand', 'soltuiReload', 'soltuiStatus', 'soltuiDescribe', 'soltuiForm', 'soltuiResult']) {
    assert.match(html, new RegExp(`id="${id}"`), id);
  }
  const dashboard = await readFile(join(ROOT, 'src', 'ui', 'dashboard.js'), 'utf8');
  assert.match(dashboard, /mountSoltuiPanel/);
});

test('the manifest asks for exactly the permissions and hosts it uses, and widens nothing else', async () => {
  const manifest = JSON.parse(await readFile(join(ROOT, 'manifest.json'), 'utf8'));
  // notifications: the alert scan (src/bg/service-worker.js runAlertScan).
  assert.deepEqual(manifest.permissions, ['storage', 'alarms', 'nativeMessaging', 'notifications']);
  assert.deepEqual(manifest.host_permissions, [
    'https://api.jup.ag/*', 'https://lite-api.jup.ag/*', 'https://tx.jup.ag/*',
    // Read-only market data (src/market): Base and Solana JSON-RPC, DefiLlama prices and yields.
    'https://mainnet.base.org/*', 'https://base-rpc.publicnode.com/*', 'https://api.mainnet-beta.solana.com/*',
    'https://coins.llama.fi/*', 'https://yields.llama.fi/*',
    // The 1000x window only reads the public market catalog and oracle candles/stream.
    'https://yolo-api.jup.ag/*', 'https://perps-api.jup.ag/*', 'https://api.gum.ag/app/perps/*',
  ]);
  assert.deepEqual(manifest.content_scripts, [{
    matches: ['https://jup.ag/*'],
    js: ['src/1000x/page-bridge.js', 'src/1000x/perps-bridge.js', 'src/1000x/perps-live-content.js',
      'src/1000x/monitor-live-content.js', 'src/1000x/content.js'],
    run_at: 'document_idle',
  }]);
  // The page bridges and live execution scripts must stay private to the extension.
  assert.ok(!manifest.web_accessible_resources.some(group =>
    group.resources.some(path => /scalp|page-bridge|perps-bridge|exit-guard|monitor-live|perps-live-content/.test(path))));
  assert.deepEqual(manifest.web_accessible_resources[0].matches, ['https://jup.ag/*']);
  assert.ok(manifest.web_accessible_resources[0].resources.every(path => path.startsWith('src/1000x/') || path === 'src/perps/panel.html' || path.startsWith('vendor/lightweight-charts/')));
  assert.equal(manifest.content_security_policy.extension_pages, "script-src 'self'; object-src 'self'; base-uri 'none'; frame-src https://www.tradingview-widget.com");
  assert.equal(manifest.externally_connectable, undefined, 'no other page or extension may message this one');
  assert.equal(manifest.background.service_worker, 'src/bg/service-worker.js');
});

test('src/core stays free of chrome.* and node:* even with the soltui bridge', async () => {
  const files = ['soltui.js', 'autoreload.js', 'commands.js', 'engine.js', 'alerts.js'].map((f) => join('core', f))
    .concat(['net.js', 'evm.js', 'tokens.js', 'holdings.js', 'pools.js', 'quote.js'].map((f) => join('market', f)));
  for (const file of files) {
    const source = await readFile(join(ROOT, 'src', file), 'utf8');
    assert.ok(!/\bchrome\./.test(source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/.*$/gm, '')), `${file} reaches chrome.*`);
    assert.ok(!/from 'node:/.test(source), `${file} imports node:*`);
  }
});

test('dashboard forms can disable saved booleans and preserve document whitespace', () => {
  const c = { params: [{ name: 'enabled', type: 'bool' }, { name: 'text', type: 'string', required: true }] };
  assert.deepEqual(buildParams(c, { enabled: 'false', text: '  hello\n\n' }).params, { enabled: false, text: '  hello\n\n' });
  assert.deepEqual(buildParams(c, { enabled: '', text: '' }).params, { text: '' });
  assert.deepEqual(coerceField({ name: 'text', type: 'string' }, ''), { skip: true }, 'untouched optional text remains omitted');
  assert.match(coerceField({ name: 'b', type: 'bool', required: true }, '').error, /required/);
});

test('workspace routing covers every actual TUI command and retains unknown tools', async () => {
  const { filterCommands, workspaceFor, WORKSPACES } = await import('../src/ui/workspace-model.js');
  const source = await readFile(join(ROOT, '..', 'soltui', 'commands.py'), 'utf8');
  const names = [...source.matchAll(/@command\(\s*["']([a-z0-9_.]+)["']/g)].map((m) => m[1]);
  assert.ok(names.length > 100, 'must inspect the actual registry source');
  const listing = names.map((name) => ({ name, describe: name }));
  for (const name of names) assert.ok(filterCommands(listing, workspaceFor(name)).some((c) => c.name === name), name);
  assert.ok(WORKSPACES.some((w) => w.id === 'money'));
  assert.deepEqual(filterCommands([{ name: 'new.tool', describe: 'Future functionality' }], 'all', 'future').map((c) => c.name), ['new.tool']);
  assert.equal(workspaceFor('liquidity.resume'), 'archive');
});

test('structured results preserve source groups, numeric series and safe CSV', async () => {
  const { resultTables, rowsToCsv, seriesFromRows, valuesFromRow } = await import('../src/ui/workspace-model.js');
  const tables = resultTables({ sections: [{ source: 'paper', rows: [{ net_pct: 5 }] }, { source: 'wallet', rows: [{ net_pct: 3 }] }] });
  assert.deepEqual(tables.filter((t) => t.path.endsWith('.rows')).map((t) => t.rows[0].net_pct), [5, 3]);
  assert.match(rowsToCsv([{ name: '=IMPORTXML(1)', n: -2, text: 'a,"b\n' }]), /'=IMPORTXML/);
  assert.match(rowsToCsv([{ n: -2 }]), /"-2"/);
  assert.deepEqual(seriesFromRows([{ timestamp: 2, price: 4 }, { timestamp: 1, price: null }, { timestamp: 1, price: 2 }]), [{ x: 1000, y: 2 }, { x: 2000, y: 4 }]);
  assert.deepEqual(valuesFromRow({ params: [{ name: 'preview_id' }, { name: 'confirm' }, { name: 'skip_confirm' }] }, { preview_id: 'x', confirm: true, skip_confirm: true }), { preview_id: 'x' });
});
