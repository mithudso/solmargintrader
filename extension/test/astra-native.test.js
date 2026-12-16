import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, rm, mkdir, readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { installAstra } from '../tools/astra-native-install.mjs';
import { askAstra, parseAdvice } from '../tools/astra-native-host.mjs';

const metrics = { price: 100, eligible: 0, entryBlocked: 1 };
const response = { side: 'WAIT', bias: 'UP', reason: 'The estimated move may not cover costs and fill delay.' };
const message = obj => JSON.stringify({ type: 'item.completed', item: { type: 'agent_message', text: JSON.stringify(obj) } });
const complete = '{"type":"turn.completed"}';
const success = [message(response), complete].join('\n');

test('Astra never echoes free-form output or accepts tool events, fallback or unfinished turns', () => {
  assert.deepEqual(parseAdvice(success, metrics), { ok: true, ...response });
  for (const bias of ['UP', 'DOWN', 'MIXED', 'UNKNOWN']) {
    const row = { ...response, bias };
    assert.deepEqual(parseAdvice([message(row), complete].join('\n'), metrics), { ok: true, ...row });
  }
  const loss = { ...response, reason: 'The matching replay lost money after costs.' };
  const losses = [message(loss), complete].join('\n');
  assert.deepEqual(parseAdvice(losses, { priorTrades: 123, priorNetPct: -1 }), { ok: true, ...loss });
  assert.equal(parseAdvice(losses, { priorTrades: 0, priorNetPct: -1 }).ok, false);
  assert.equal(parseAdvice(losses, { priorTrades: 123, priorNetPct: 1 }).ok, false);
  for (const events of [
    [message(response)], [message({ ...response, side: 'SHORT' }), complete],
    [message({ ...response, bias: undefined }), complete],
    [message({ ...response, bias: 'LONG' }), complete],
    [message({ ...response, note: 'private' }), complete],
    [message({ ...response, reason: 'unexpected provider data' }), complete],
    ['{"type":"item.started","item":{"type":"command_execution"}}', success],
    ['{"type":"item.completed","item":{"type":"error","message":"model fallback"}}', success],
    ['{"type":"error","message":"provider data"}', success],
  ]) {
    const result = parseAdvice(events.join('\n'), metrics);
    assert.equal(result.ok, false);
    assert.doesNotMatch(result.error, /provider data/);
  }
});

test('Astra rejects non-numeric, private, oversized and malformed inputs', async () => {
  for (const snapshot of [
    null, { market: 'SOL', metrics, wallet: 'private' }, { market: 'SOL wallet', metrics },
    ...[{ price: Infinity }, { vote0: 'text' }, { userId: 1 }, { wallet: 5 }, {}, { price: 1e27 },
      Object.fromEntries(Array.from({ length: 257 }, (_, i) => ['slope' + i, i]))]
      .map(metrics => ({ market: 'SOL', metrics })),
  ]) assert.equal((await askAstra(snapshot)).error, 'Invalid scalper snapshot.');
});

test('installed host verifies origin, Chrome frame, catalog and isolated provider options', async t => {
  const home = await mkdtemp(join(tmpdir(), 'smt-astra-test-'));
  t.after(() => rm(home, { recursive: true, force: true }));
  const dir = join(home, "Chrome user one's hosts");
  await assert.rejects(installAstra('bad', dir));
  const { origin, launcher, manifestPath, host } = await installAstra('a'.repeat(32), dir);
  assert.deepEqual(JSON.parse(await readFile(manifestPath)).allowed_origins, [origin]);
  assert.deepEqual(await readFile(host), await readFile(new URL('../tools/astra-native-host.mjs', import.meta.url)));
  const frame = obj => {
    const body = Buffer.from(JSON.stringify(obj));
    return Buffer.concat([Buffer.from(new Uint32Array([body.length]).buffer), body]);
  };
  const snapshot = { market: 'SOL', metrics: { ...metrics, forecast60: 1, weight4: null, shape5: -1 } };
  const request = frame({ op: 'ask', snapshot });
  const launch = (input, caller = origin) => spawnSync(launcher, [caller], { input, timeout: 5_000, env: { HOME: home } });
  assert.equal(launch(request, 'chrome-extension://' + 'b'.repeat(32) + '/').status, 1);
  const reply = input => {
    const { status, stdout } = launch(input);
    assert.equal(status, 0);
    assert.deepEqual(stdout.subarray(0, 4), Buffer.from(new Uint32Array([stdout.length - 4]).buffer));
    return JSON.parse(stdout.subarray(4));
  };
  assert.equal(reply(frame({ op: 'trade', snapshot })).ok, false);
  assert.equal(reply(Buffer.from([255, 255, 255, 255])).ok, false);
  assert.equal(reply(request).ok, false);
  await mkdir(join(home, '.local/bin'), { recursive: true });
  await mkdir(join(home, '.codex'));
  const catalog = join(home, '.codex/models_cache.json');
  const model = { slug: 'gpt-6.2-astra', supported_reasoning_levels: [{ effort: 'max' }] };
  const save = id => writeFile(catalog, JSON.stringify({ models: [{ ...model, service_tiers: [{ id }] }] }));
  await writeFile(join(home, '.local/bin/codex'), '#!' + process.execPath + '\n' + `
    const input = require('node:fs').readFileSync(0, 'utf8');
    const args = process.argv.slice(2);
    if (input !== ${JSON.stringify(JSON.stringify(snapshot))}) process.exit(1);
    for (const opt of ['gpt-6.2-astra', 'model_reasoning_effort="max"', 'service_tier="ultrafast"',
      'read-only', '--ephemeral', '--ignore-user-config', 'web_search="disabled"']) {
      if (!args.includes(opt)) process.exit(1);
    }
    for (const opt of ['shell_tool','multi_agent','apps','plugins','hooks']) {
      if (args[args.indexOf(opt) - 1] !== '--disable') process.exit(1);
    }
    console.log(${JSON.stringify(success)});
  `, { mode: 0o700 });
  await save('priority');
  assert.equal(reply(request).ok, false);
  await save('ultrafast');
  assert.deepEqual(reply(request), { ok: true, ...response });
});
