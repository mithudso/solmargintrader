#!/usr/bin/env node
// Local-only front end for the standalone folknor/pine-tools release.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';

const version = '0.5.0';
const digest = '9d2da5994ea4f5fc06a44a310ec867993e6b32d3036457f60d23ed07e15c3f87';
const url = `https://github.com/folknor/pine-tools/releases/download/v${version}/pine-lint`;
const cli = join(homedir(), '.local', 'share', 'solmargintrader', 'pine-tools', version, 'pine-lint');
const usage = 'Usage: pine-lint FILE | - | --install | --version | --self-test';

function verify(bytes) {
  if (createHash('sha256').update(bytes).digest('hex') !== digest) {
    throw new Error('Pine linter checksum mismatch. Refusing to execute.');
  }
}

async function install() {
  const response = await fetch(url, { signal: AbortSignal.timeout(30000) });
  if (!response.ok) throw new Error(`Download failed (HTTP ${response.status})`);
  const bytes = Buffer.from(await response.arrayBuffer());
  verify(bytes);
  mkdirSync(dirname(cli), { recursive: true, mode: 0o700 });
  writeFileSync(cli, bytes, { flag: 'wx', mode: 0o600 });
}

// Never forward arbitrary options (in particular --tv) or grant access to
// import paths named inside a script. The child sees the source on stdin.
function run(asset, input) {
  const args = ['--permission', `--allow-fs-read=${asset}`, asset];
  if (input === undefined) args.push('--version');
  else args.push('--human', '-');
  const result = spawnSync(process.execPath, args, {
    input, encoding: 'utf8', env: {}, timeout: 30000, maxBuffer: 8 * 1024 * 1024,
  });
  if (result.error) throw result.error;
  if (result.status !== 0 && !(result.status === 1 && result.stdout.includes(': error:'))) {
    throw new Error(result.stderr.trim() || 'Linter failed without a diagnostic.');
  }
  return result;
}

function selfTest(asset) {
  const prefix = '// Sample\n//@version=6\nindicator("Check")\n';
  const cases = [
    ['plot(ta.sma(close, 10))', 0, ': clean'],
    ['plot(close', 1, ': error:'],
    ['int n = "ten"\nplot(n)', 1, ': error:'],
    ['plot(ta.smmaTypo(close, 9))', 1, ': error:'],
    ['plot(close > open ? ta.sma(close, 10) : 0)', 0, ': warning:'],
  ];
  for (const [body, status, marker] of cases) {
    const result = run(asset, prefix + body + '\n');
    if (result.status !== status || !result.stdout.includes(marker)) {
      throw new Error(`Unexpected lint result for ${body}`);
    }
  }
  console.log(`${cases.length} offline checks passed`);
}

async function main(args) {
  const [arg] = args;
  if (args.length === 1 && ['--help', '-h'].includes(arg)) {
    console.log(usage);
    return;
  }
  const actions = ['--install', '--version', '--self-test', '-'];
  if (args.length !== 1 || (arg.startsWith('-') && !actions.includes(arg))) {
    throw new Error(usage);
  }
  if (!process.allowedNodeEnvironmentFlags.has('--allow-net')) {
    throw new Error('Use Node.js with network permission controls (tested on Node 26).');
  }
  if (!existsSync(cli)) {
    if (arg !== '--install') throw new Error('Install first with --install.');
    await install();
  }
  // Resolve symlinked home directories before the child restricts reads to one file.
  const asset = realpathSync(cli);
  verify(readFileSync(asset));
  if (arg === '--install' || arg === '--version') {
    process.stdout.write(run(asset).stdout);
  } else if (arg === '--self-test') {
    selfTest(asset);
  } else {
    const result = run(asset, readFileSync(arg === '-' ? 0 : arg));
    process.stdout.write(result.stdout);
    process.exitCode = result.status;
  }
}

main(process.argv.slice(2)).catch(error => {
  console.error(`pine-lint: ${error.message}`);
  process.exitCode = 2;
});
