/** Install the two frozen paper fits locally, or verify the installed copy.
 * No trading records, market archives, credentials or public downloads. */
import { readFile, writeFile } from 'node:fs/promises';
import { readBundle } from '../src/1000x/reversal-study.js';

const path = new URL('../src/1000x/reversal-models.local.json', import.meta.url);
const [first, second, extra] = process.argv.slice(2);
if (first === '--check' && !second) {
  await readBundle(await readFile(path), 'BTC');
} else {
  if (!first || !second || extra) throw new Error('Supply prior results and joint models, or --check');
  const { models: prior } = JSON.parse(await readFile(first, 'utf8'));
  const models = JSON.parse(await readFile(second, 'utf8'));
  const bytes = Buffer.from(JSON.stringify({ prior, models }));
  await readBundle(bytes, 'BTC');
  try {
    await writeFile(path, bytes, { mode: 0o600, flag: 'wx' });
  } catch (error) {
    if (error.code !== 'EEXIST') throw error;
  }
  await readBundle(await readFile(path), 'BTC');
}
console.log('Verified local Classic paper forecasts for BTC, ETH, SOL and ZEC at 3 s and 6 s.');
