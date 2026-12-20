/** Install or verify the frozen, local Classic paper fits. No network or account access. */
import { randomUUID } from 'node:crypto';
import { constants, link, lstat, open, readFile, unlink } from 'node:fs/promises';
import { readBundle } from '../src/1000x/reversal-study.js';

const destination = new URL('../src/1000x/reversal-models.local.json', import.meta.url);
const usage = 'Usage: node reversal-model.mjs <prior-results.json> <joint-models.json> | --check\n' +
  'Example: node reversal-model.mjs --check\nInstall beside the extension or verify the existing local paper fit.';
const unsafe = 'The installed fit must be a private regular file owned by this user (mode 0600).';

async function verifyInstalled() {
  const before = await lstat(destination);
  if (!before.isFile()) throw new Error(unsafe);
  const file = await open(destination, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const info = await file.stat();
    if (!info.isFile() || info.dev !== before.dev || info.ino !== before.ino ||
        (info.mode & 0o077) || (process.getuid && info.uid !== process.getuid())) throw new Error(unsafe);
    try { await readBundle(await file.readFile(), 'BTC'); }
    catch { throw new Error('Installed fit could not be verified. Preserve the existing file and check the study outputs.'); }
  } finally {
    await file.close();
  }
}

async function install(first, second) {
  let bytes;
  try {
    const { models: prior } = JSON.parse(await readFile(first, 'utf8'));
    const models = JSON.parse(await readFile(second, 'utf8'));
    bytes = Buffer.from(JSON.stringify({ prior, models }));
    await readBundle(bytes, 'BTC');
  } catch {
    // JSON parse errors can expose fragments of the private input.
    throw new Error('Cannot verify the frozen fit. Supply the original prior results and joint models in that order.');
  }

  // A repeated installation needs no disk space or write permission. The
  // caller still verifies the installed bytes, even when another installer won.
  try { await lstat(destination); return; }
  catch (error) { if (error.code !== 'ENOENT') throw error; }

  // Keep partial data out of the extension's watched path. A hard link publishes
  // the complete inode atomically and never replaces an existing installation.
  const pending = new URL(`.reversal-${randomUUID()}.local.json`, destination);
  const file = await open(pending, 'wx', 0o600);
  try {
    try {
      await file.writeFile(bytes);
      await file.sync();
    } finally {
      await file.close();
    }
    try { await link(pending, destination); }
    catch (error) { if (error.code !== 'EEXIST') throw error; }
  } finally {
    await unlink(pending);
  }
}

async function main(args) {
  if (args.length === 1 && args[0] === '--help') return console.log(usage);
  if (args.length === 2 && args.every(s => s && !s.startsWith('--'))) await install(...args);
  else if (args.length !== 1 || args[0] !== '--check') throw new Error(usage);
  await verifyInstalled();
  console.log('Verified local Classic paper forecasts for BTC, ETH, SOL and ZEC at 3 s and 6 s.');
}

try { await main(process.argv.slice(2)); }
catch (error) {
  console.error(error.code === 'ENOENT' ? 'No installed fit. Supply both study outputs to install it.' :
    error.code ? `Local fit operation failed (${error.code}). Check directory access and available space.` : error.message);
  process.exitCode = 1;
}
