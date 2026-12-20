import test from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { chmod, copyFile, lstat, mkdir, mkdtemp, readFile, readdir, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const execute = promisify(execFile);
const expected = '{"prior":{"risk":1},"models":{"joint":2}}';

// Exercise the real CLI and filesystem without accessing the operator's fits.
// Only the digest reader is replaced. The actual pin has its own study tests.
async function fixture(t) {
  const root = await mkdtemp(join(tmpdir(), 'classic-paper-fit-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const folder = join(root, 'src', '1000x'), output = join(folder, 'reversal-models.local.json');
  const cli = join(root, 'tools', 'reversal-model.mjs');
  await mkdir(folder, { recursive: true });
  await mkdir(join(root, 'tools'));
  await copyFile(new URL('../tools/reversal-model.mjs', import.meta.url), cli);
  await writeFile(join(root, 'package.json'), '{"type":"module"}');
  await writeFile(join(folder, 'reversal-study.js'), `
    export async function readBundle(bytes) {
      if (bytes.toString() !== ${JSON.stringify(expected)}) throw Error("Wrong model bundle");
    }
  `);
  await writeFile(join(root, 'prior.json'), '{"models":{"risk":1}}');
  await writeFile(join(root, 'joint.json'), '{"joint":2}');
  const run = (...args) => execute(process.execPath, [cli, ...args], { cwd: root, timeout: 6000 });
  return { root, folder, output, cli, run, install: () => run('prior.json', 'joint.json') };
}

test('installers publish identical private bytes once and preserve a valid prior install', async t => {
  const { run, install, folder, output } = await fixture(t);
  await Promise.all([install(), install()]);
  assert.equal(await readFile(output, 'utf8'), expected);
  const before = await lstat(output);
  assert.equal(before.mode & 0o777, 0o600);
  assert.equal(before.nlink, 1);
  await install();
  assert.equal((await lstat(output)).ino, before.ino);
  assert.match((await run('--check')).stdout, /Verified/);
  assert.deepEqual((await readdir(folder)).sort(), ['reversal-models.local.json', 'reversal-study.js']);
});

test('CLI refuses shared files and symlinks even when their bytes match', async t => {
  const { root, output, run, install } = await fixture(t);
  const other = join(root, 'linked.json');
  await writeFile(other, expected, { mode: 0o600 });
  await symlink(other, output);
  for (const action of [install, () => run('--check')]) await assert.rejects(action(), /private regular file/);
  assert.equal((await lstat(output)).isSymbolicLink(), true);
  await rm(output);
  await writeFile(output, expected);
  await chmod(output, 0o644);
  for (const action of [install, () => run('--check')]) await assert.rejects(action(), /private regular file/);
  assert.equal((await lstat(output)).mode & 0o777, 0o644);
  assert.equal(await readFile(other, 'utf8'), expected);
});

test('rejected inputs and interrupted prior installations never overwrite existing data', async t => {
  const { root, output, run, install } = await fixture(t);
  await writeFile(join(root, 'bad.json'), 'private-source-content');
  await assert.rejects(run('bad.json', 'joint.json'), error =>
    error.code === 1 && !error.stderr.includes('private-source-content'));
  await assert.rejects(run('prior.json', 'prior.json'), /verified fit|frozen fit/i);
  await assert.rejects(lstat(output), { code: 'ENOENT' });
  await writeFile(output, 'partial', { mode: 0o600 });
  await assert.rejects(install(), /existing|installed/i);
  assert.equal(await readFile(output, 'utf8'), 'partial');
});

test('publication failure leaves no destination or partial staging file', async t => {
  const { root, folder, output, cli, install } = await fixture(t);
  // Only the child loses the no-replace link operation, after staging completes.
  const preload = `
    import fs from 'node:fs/promises';
    import { syncBuiltinESMExports } from 'node:module';
    fs.link = async src => {
      if (await fs.readFile(src,'utf8') !== ${JSON.stringify(expected)}) process.exit(2);
      throw Object.assign(new Error('publication failed'), { code: 'EIO' });
    };
    syncBuiltinESMExports();
  `;
  const cmd = [`--import=data:text/javascript,${encodeURIComponent(preload)}`, cli, 'prior.json', 'joint.json'];
  await assert.rejects(execute(process.execPath, cmd, { cwd: root, timeout: 6000 }), { code: 1 });
  assert.deepEqual(await readdir(folder), ['reversal-study.js']);
  await install();
  assert.equal(await readFile(output, 'utf8'), expected);
});

test('help is offline and invalid command lines fail before reading files', async t => {
  const { run, folder } = await fixture(t);
  assert.match((await run('--help')).stdout, /Usage:.*--check/s);
  for (const args of [[], ['--check', 'joint.json'], ['prior.json', 'joint.json', 'third']]) {
    await assert.rejects(run(...args), error => error.code === 1 && error.stderr.includes('Usage:'));
  }
  assert.deepEqual(await readdir(folder), ['reversal-study.js']);
});
