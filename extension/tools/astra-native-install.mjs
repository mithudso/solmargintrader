#!/usr/bin/env node
/** Register one unpacked Chrome extension. The installed copy survives worktree cleanup. */
import { createHash, randomUUID } from 'node:crypto';
import { lstat, mkdir, readFile, rename, unlink, writeFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { realpathSync } from 'node:fs';
import { HOST } from './astra-native-host.mjs';

async function atomic(file, data, mode) {
  const tmp = file + '.' + randomUUID();
  try {
    await writeFile(tmp, data, { mode, flag: 'wx' });
    await rename(tmp, file);
  } finally {
    await unlink(tmp).catch(error => { if (error.code !== 'ENOENT') throw error; });
  }
}

export async function installAstra(extensionId, directory) {
  if (!['darwin', 'linux'].includes(process.platform)) throw new Error('macOS or Linux required.');
  if (!/^[a-p]{32}$/.test(extensionId)) throw new Error('Supply the 32-letter Chrome extension ID.');
  directory ??= join(homedir(), process.platform === 'darwin'
    ? 'Library/Application Support/Google/Chrome' : '.config/google-chrome', 'NativeMessagingHosts');
  const origin = 'chrome-extension://' + extensionId + '/';
  const source = await readFile(new URL('./astra-native-host.mjs', import.meta.url));
  const revision = createHash('sha256').update(source).update(origin).update(process.execPath).digest('hex');
  const root = join(directory, HOST);
  const runtime = join(root, revision);
  for (const dir of [root, runtime]) {
    await mkdir(dir, { recursive: true, mode: 0o700 });
    const stat = await lstat(dir);
    if (!stat.isDirectory() || stat.uid !== process.getuid() || (stat.mode & 0o077)) {
      throw new Error('Astra native runtime must be a private directory.');
    }
  }
  const host = join(runtime, 'astra-native-host.mjs');
  const launcher = join(runtime, 'launch');
  const quote = s => "'" + s.replaceAll("'", "'\\''") + "'";
  await atomic(host, source, 0o600);
  await atomic(launcher, '#!/bin/sh\nexec ' + [process.execPath, host, origin].map(quote).join(' ') + ' "$@"\n', 0o700);
  const manifestPath = join(directory, HOST + '.json');
  const manifest = { name: HOST, description: 'SolMarginTrader Astra advisory', path: launcher,
    type: 'stdio', allowed_origins: [origin] };
  await atomic(manifestPath, JSON.stringify(manifest, null, 2) + '\n', 0o600);
  return { manifestPath, launcher, host, origin };
}

if (process.argv[1] && process.argv[1] !== '-' && pathToFileURL(realpathSync(process.argv[1])).href === import.meta.url) {
  installAstra(process.argv[2]).then(result => console.log(JSON.stringify(result, null, 2))).catch(error => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
