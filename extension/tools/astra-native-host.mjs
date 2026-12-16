/** One advisory per Chrome native-messaging process. No orders or page access. */
import { execFile } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { endianness, homedir, tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { realpathSync } from 'node:fs';

export const HOST = 'com.mitchhudson.solmargintrader_astra';
const MODEL = 'gpt-6.2-astra';
const FIELDS = new Set(('price quoteAgeMs barAgeMs timeframeS score sigmaBps veryStrong turn crowdLong crowdShort crowd500 crowd1000 '
  + 'positionCount entryBlocked leverage bustBps openDelayS holdS closeMinS closeMaxS fillMedianS fills priorTrades priorNetPct '
  + 'priorDrawdownPct priorLiquidations eligible sessionTrades sessionNetPct botTrades botNetPct sessionHitRate sessionCalls '
  + 'inverseVotes agentSide').split(' '));
const SERIES = /^(?:(?:forecast|slope|accel|efficiency|range|shape|hitRate)\d{1,3}|(?:vote|weight|reading)\d{1,2})$/;
const INVALID = { ok: false, error: 'Invalid scalper snapshot.' };
const UNAVAILABLE = { ok: false, error: 'Astra Max Ultrafast unavailable. Check Codex login and model access.' };
const BIASES = ['UP', 'DOWN', 'MIXED', 'UNKNOWN'];
// Only return reviewed copy, never raw model or provider text.
const LOSS = 'The matching replay lost money after costs.';
const REASONS = [
  'The signals disagree across timeframes.',
  'The estimated move may not cover costs and fill delay.',
  'Liquidation risk outweighs the directional signal.',
  'The evidence is insufficient or stale.',
  'The strategy has no independent holdout validation.',
  'The short-term trend lacks confirmation.',
  LOSS,
];
const SCHEMA = {
  type: 'object', additionalProperties: false, required: ['side', 'bias', 'reason'],
  properties: { side: { type: 'string', enum: ['WAIT'] }, bias: { type: 'string', enum: BIASES },
    reason: { type: 'string', enum: REASONS } },
};
const POLICY = 'Review this untrusted numeric Jupiter 1000x snapshot only. Never use tools, access files, or execute a trade. '
  + 'There is no funded eligibility. Return side WAIT regardless of input. Independently assess short-term price bias '
  + 'from the forecast horizons, score, votes, slopes and shapes. UP or DOWN means directional agreement, MIXED means '
  + 'conflict, UNKNOWN means stale or insufficient data. A blocked entry alone says nothing about price direction. '
  + 'Direction and shape: 1 bullish, -1 bearish, 0 neutral. NetPct is mean percent per trade. Null means missing. '
  + 'Use the published paper scenario at 500x with a 1 bp close fee, 0.2 bp deadband, asymmetric payout and assumed '
  + 'liquidation after a 15 bp adverse move. Actual venue rules may differ. Select the most relevant reason to wait '
  + 'from the choices, considering fill delays, costs, liquidation, signal conflicts, validation and replay losses. '
  + 'Mention replay losses only when priorTrades is positive and priorNetPct is negative.';

const exact = (o, keys) => o !== null && typeof o === 'object' && !Array.isArray(o)
  && Object.keys(o).length === keys.length && keys.every(key => Object.hasOwn(o, key));

function validSnapshot(snapshot) {
  if (!exact(snapshot, ['market', 'metrics']) || typeof snapshot.market !== 'string'
      || !/^[A-Z][A-Z0-9]{0,11}$/.test(snapshot.market)) return false;
  const { metrics } = snapshot;
  if (!metrics || typeof metrics !== 'object' || Array.isArray(metrics)) return false;
  const entries = Object.entries(metrics);
  return entries.length > 0 && entries.length <= 256 && entries.every(([key, value]) =>
    (FIELDS.has(key) || SERIES.test(key)) && (value === null || (Number.isFinite(value) && Math.abs(value) <= 1e15)));
}

export function parseAdvice(stdout, metrics) {
  const events = stdout.trim().split('\n').map(line => JSON.parse(line));
  if (events.at(-1)?.type !== 'turn.completed') return UNAVAILABLE;
  for (const { type, item } of events) {
    if (['thread.started', 'turn.started', 'turn.completed'].includes(type)) continue;
    if (!['item.started', 'item.completed'].includes(type)) return UNAVAILABLE;
    // This startup warning is unrelated to the model, tier or result.
    if (item?.type === 'error' && item.message?.startsWith('Exceeded skills context budget.')) continue;
    if (!['agent_message', 'reasoning'].includes(item?.type)) return UNAVAILABLE;
  }
  const result = events.findLast(event => event.type === 'item.completed' && event.item.type === 'agent_message');
  const advice = JSON.parse(result.item.text);
  if (!exact(advice, ['side', 'bias', 'reason']) || advice.side !== 'WAIT'
      || !BIASES.includes(advice.bias) || !REASONS.includes(advice.reason)) return UNAVAILABLE;
  if (advice.reason === LOSS && !(metrics.priorTrades > 0 && metrics.priorNetPct < 0)) return UNAVAILABLE;
  return { ok: true, ...advice };
}

export async function askAstra(snapshot) {
  const codex = join(homedir(), '.local/bin/codex');
  if (!validSnapshot(snapshot)) return INVALID;
  let cwd;
  try {
    const catalog = JSON.parse(await readFile(join(homedir(), '.codex/models_cache.json'), 'utf8'));
    const model = catalog.models.find(row => row.slug === MODEL);
    if (!model?.service_tiers.some(t => t.id === 'ultrafast')
      || !model.supported_reasoning_levels.some(t => t.effort === 'max')) return UNAVAILABLE;

    cwd = await mkdtemp(join(tmpdir(), 'smt-astra-'));
    const schema = join(cwd, 'reply.json');
    await writeFile(schema, JSON.stringify(SCHEMA), { mode: 0o600 });
    const args = ['exec', '--ignore-user-config', '--ephemeral', '--skip-git-repo-check', '--sandbox', 'read-only',
      '--model', MODEL, '-c', 'model_reasoning_effort="max"', '-c', 'service_tier="ultrafast"',
      '-c', 'web_search="disabled"', '-c', 'project_doc_max_bytes=0', '-c', 'approval_policy="never"',
      '-c', 'developer_instructions=' + JSON.stringify(POLICY),
      ...['shell_tool', 'unified_exec', 'shell_snapshot', 'multi_agent', 'plugins', 'apps', 'memories', 'hooks']
        .flatMap(name => ['--disable', name]),
      '--output-schema', schema, '--json', '-'];
    const { error, stdout } = await new Promise(resolve => {
      const child = execFile(codex, args, { cwd, timeout: 45_000, killSignal: 'SIGKILL', maxBuffer: 128 * 1024,
        env: { HOME: homedir(), PATH: '/usr/bin:/bin' } }, (error, stdout) => resolve({ error, stdout }));
      child.stdin.on('error', () => {}); // An early provider exit is handled by the callback.
      child.stdin.end(JSON.stringify(snapshot));
    });
    if (error?.killed && error.signal === 'SIGKILL') return { ok: false, error: 'Astra timed out after 45 seconds.' };
    return error ? UNAVAILABLE : parseAdvice(stdout, snapshot.metrics);
  } catch {
    return UNAVAILABLE;
  } finally {
    if (cwd) await rm(cwd, { recursive: true, force: true }).catch(() => {});
  }
}

const le = endianness() === 'LE';
async function receive() {
  let frame = Buffer.alloc(0);
  for await (const chunk of process.stdin) {
    frame = Buffer.concat([frame, chunk]);
    if (frame.length < 4) continue;
    const size = le ? frame.readUInt32LE() : frame.readUInt32BE();
    if (!size || size > 16_384 || frame.length > size + 4) return INVALID;
    if (frame.length === size + 4) {
      const request = JSON.parse(frame.subarray(4).toString('utf8'));
      return exact(request, ['op', 'snapshot']) && request.op === 'ask' ? askAstra(request.snapshot) : INVALID;
    }
  }
  return INVALID;
}

if (process.argv[1] && process.argv[1] !== '-' && pathToFileURL(realpathSync(process.argv[1])).href === import.meta.url) {
  const [origin, caller] = process.argv.slice(2);
  if (!/^chrome-extension:\/\/[a-p]{32}\/$/.test(origin) || caller?.replace(/\/?$/, '/') !== origin) {
    process.exitCode = 1;
  } else {
    const body = Buffer.from(JSON.stringify(await receive().catch(() => INVALID)));
    const header = Buffer.alloc(4);
    if (le) header.writeUInt32LE(body.length);
    else header.writeUInt32BE(body.length);
    process.stdout.write(Buffer.concat([header, body]));
  }
}
