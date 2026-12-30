/** One read-only host request for all coins. Never stall an exit on a feed,
 * fetch a link, or send position/account information to the news service. */
export function createNewsReader(runtime, clock = Date.now) {
  let next = 0, inflight = false, snapshot = null;
  return () => {
    const now = clock();
    if (now < next - 15000) snapshot = null;
    if (!inflight && (now >= next || now < next - 15000)) {
      next = now + 15000;
      inflight = true;
      let timeout;
      const expired = new Promise(resolve => { timeout = setTimeout(() => resolve(null), 2000); });
      const read = Promise.resolve().then(() => runtime.sendNativeMessage(
        'com.mitchhudson.solmargintrader_news', { read: 'position-news-v1' }));
      void Promise.race([read, expired]).then(
        value => { snapshot = value; },
        () => { snapshot = null; },
      ).finally(() => { clearTimeout(timeout); inflight = false; });
    }
    return snapshot;
  };
}

export const readPositionNews = createNewsReader(globalThis.chrome?.runtime);

// Unpacked pages can refresh while the previous worker is still protecting
// a position. Only offer a review the loaded extension can execute.
export function newsAvailable() {
  const version = globalThis.chrome?.runtime?.getManifest?.()?.version;
  if (!version) return false;
  const [major, minor] = version.split('.').map(Number);
  return major > 0 || (major === 0 && minor >= 75);
}
