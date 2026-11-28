#!/usr/bin/env node
/**
 * Fills gaps in the recorder's archive from a second machine's short-lived
 * recording, and writes down how the two compared. Reads and writes files only:
 * it opens no connection to a venue. With --pull it first runs rsync to bring
 * the local copy of the second recording up to date.
 *
 *   node tools/market-recorder-fill.mjs --from ~/.local/state/solmargintrader/market-standby --pull 5080:CoinTradingStandby/
 *
 * FILL_USAGE in lib/market-recorder-fill.mjs says what is taken and what is not.
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { FILL_USAGE, checkFolders, fill, parseFillArgs } from './lib/market-recorder-fill.mjs';
import { startWatchdog } from './lib/market-recorder-run.mjs';

const PULL_TIMEOUT_MS = 300_000;
const REFUSED = ['ENOFOLDER', 'ENOTSTANDBY', 'ENOTARCHIVE', 'EBADHOST', 'EOVERLAP'];

let options;
try { options = parseFillArgs(process.argv.slice(2)); } catch (error) { console.error(`${error.message}\n\n${FILL_USAGE}`); process.exit(2); }
if (options.help) { console.log(FILL_USAGE); process.exit(0); }
// A network disk that hangs would hold this run, and every later one, for good. The watchdog ends it instead.
const watchdog = startWatchdog();
await watchdog.ready;

let pulled = null;
// A dry run writes nothing, so it copies nothing either: it looks at the copy as it is.
if (options.pull && !options.dryRun) {
  let fresh;
  // Before anything is copied: the copy deletes what its source no longer has, so its target must be a short-lived
  // copy this tool made (or nothing yet), and never the archive or a folder around it.
  try { fresh = checkFolders(options.from, options.into).fresh; }
  catch (error) { console.error(error.message); process.exit(REFUSED.includes(error.code) ? 2 : 1); }
  // The copy is this machine's own folder, so it may be created. The archive never is.
  mkdirSync(options.from, { recursive: true });
  // --delete keeps the copy as short-lived as its source. Not on the first copy into an empty folder: until the
  // other machine's marker has arrived, nothing shows that the source is a short-lived recording at all.
  const args = ['-a', ...(fresh ? [] : ['--delete']), '--timeout=60', '-e', 'ssh -o BatchMode=yes -o ConnectTimeout=15', '--', options.pull, `${options.from}/`];
  const run = spawnSync('rsync', args, { stdio: ['ignore', 'ignore', 'pipe'], timeout: PULL_TIMEOUT_MS, encoding: 'utf8' });
  pulled = run.status === 0;
  // The other machine being away is not the end of this run: hours already copied are still looked at, but none is
  // marked as done, because the copy may be missing files.
  if (!pulled) console.error(`Could not copy from ${options.pull} (${String(run.error?.message ?? run.stderr ?? '').trim().split('\n').at(-1) || `rsync exit ${run.status}`}). Using the copy as it is.`);
  if (!existsSync(join(options.from, '_recorder', 'standby'))) {
    console.error(`${options.pull} is not a short-lived recording: no _recorder/standby marker came with it. Start the recorder there with --keep-hours.`);
    process.exit(pulled ? 2 : 3);
  }
}

try {
  const result = fill({ from: options.from, into: options.into, host: options.host, dryRun: options.dryRun, complete: pulled !== false, log: text => console.error(text) });
  const brief = result.hours.map(hour => ({ hour: hour.hour, added: hour.added, files: hour.files, refused: hour.refused,
    gaps: Object.fromEntries(Object.entries(hour.windows).map(([venue, list]) => [venue, list.length])), oracle: hour.compare.oracle, trades: hour.compare.trades,
    unreadable: hour.unreadable.length, ...(hour.notFilled ? { notFilled: hour.notFilled, skewMs: hour.skewMs } : {}) }));
  console.log(JSON.stringify({ from: options.from, into: options.into, host: result.host, pulled, dryRun: options.dryRun, hours: brief, skipped: result.skipped }, null, 1));
  watchdog.stop();
  // A copy that failed is a run that did not do its job, even though it changed nothing wrongly.
  process.exit(pulled === false ? 3 : 0);
} catch (error) {
  console.error(error.message);
  process.exit(REFUSED.includes(error.code) ? 2 : error.code === 'ELOCKED' ? 3 : 1);
}
