// Chrome can detach a document before pagehide. Even looking up a method
// or calling a promise-returning API can then throw synchronously.
export function extensionConnected() {
  try { return Boolean(globalThis.chrome?.runtime?.id); }
  catch { return false; }
}

export function versionLabel() {
  try {
    const version = globalThis.chrome?.runtime?.getManifest?.()?.version;
    if (version) return 'v' + version;
  } catch { /* An update invalidated this document. */ }
  return 'Extension unavailable';
}

// Start writes immediately, including during unload. Callers handle both
// synchronous invalidation and asynchronous failure through one rejection.
export async function readLocal(key) { return chrome.storage.local.get(key); }
export async function writeLocal(values) { return chrome.storage.local.set(values); }
export async function removeWatch(key) { return chrome.storage.session.remove(key); }
