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
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { COPY_SENTINEL, FILL_USAGE, checkFolders, fill, parseFillArgs } from './lib/market-recorder-fill.mjs';
import { startWatchdog } from './lib/market-recorder-run.mjs';

const REFUSED = ['ENOFOLDER', 'ENOTSTANDBY', 'ENOTARCHIVE', 'EBADHOST', 'EOVERLAP'];

let options;
try { options = parseFillArgs(process.argv.slice(2)); } catch (error) { console.error(`${error.message}\n\n${FILL_USAGE}`); process.exit(2); }
if (options.help) { console.log(FILL_USAGE); process.exit(0); }
// A network disk that hangs would hold this run, and every later one, for good. The watchdog ends it instead.
const watchdog = startWatchdog();
await watchdog.ready;

/**
 * Run rsync without blocking this process: the watchdog counts turns of the event loop, and a copy over a slow
 * link may take minutes. Resolves with whether it succeeded and, if not, why. Past the time limit rsync is ended.
 */
function copy(args, timeoutMs) {
  return new Promise(resolve => {
    const child = spawn('rsync', args, { stdio: ['ignore', 'ignore', 'pipe'] });
    let said = '', late = false, gone = false, settled = false;
    const settle = result => { if (!settled) { settled = true; resolve(result); } };
    child.stderr.on('data', chunk => { said = (said + chunk).slice(-2000); });
    const timer = setTimeout(() => {
      late = true;
      child.kill('SIGTERM');
      // rsync must be gone before this tool goes on: left alive, it would keep writing into the copy, and deleting
      // from it, while the copy is being read. It gets two seconds to end by itself, and is then ended.
      setTimeout(() => {
        if (!gone) child.kill('SIGKILL');
        // Not waited for any longer: something rsync started may hold its output open long after rsync has gone.
        child.stderr.destroy();
        settle({ ok: false, why: `no result within ${timeoutMs / 1000} seconds` });
      }, 2000);
    }, timeoutMs);
    child.on('error', error => { gone = true; clearTimeout(timer); settle({ ok: false, why: error.message }); });
    child.on('exit', () => { gone = true; });
    child.on('close', code => {
      clearTimeout(timer);
      // 24 is rsync's "some files vanished while they were being copied": usual on a recording that is being written,
      // where an hour's plain file becomes its compressed one. Such an hour has only just ended and is not looked at yet.
      settle({ ok: (code === 0 || code === 24) && !late, why: late ? `no result within ${timeoutMs / 1000} seconds` : said.trim().split('\n').at(-1) || `rsync exit ${code}` });
    });
  });
}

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
  // Marked as this tool's own before the first file arrives: a first copy that is cut off, before the other machine's
  // marker has come, can then be taken up again and need not be emptied by hand.
  if (fresh) writeFileSync(join(options.from, COPY_SENTINEL), 'A copy of a short-lived market recording, made by market-recorder-fill.\n');
  // --delete keeps the copy as short-lived as its source. Not on the first copy into an empty folder: until the
  // other machine's marker has arrived, nothing shows that the source is a short-lived recording at all.
  const args = ['-a', ...(fresh ? [] : ['--delete']), `--exclude=/${COPY_SENTINEL}`, '--timeout=60', '-e', 'ssh -o BatchMode=yes -o ConnectTimeout=15', '--', options.pull, `${options.from}/`];
  const done = await copy(args, options.pullTimeout * 1000);
  pulled = done.ok;
  // The other machine being away is not the end of this run: hours already copied are still looked at, but none is
  // marked as done, because the copy may be missing files.
  if (!pulled) console.error(`Could not copy from ${options.pull} (${done.why}). Using the copy as it is.`);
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
