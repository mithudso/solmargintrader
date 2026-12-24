/** Install before loading the extension: every new target starts paused. */
export async function isolateTargets(browser, { onEvent = () => {}, preparePage } = {}) {
  let failure = null;
  const sessions = new Map();
  const readyWorkers = new Map();
  const readyPages = new Map();
  const assertHealthy = () => { if (failure) throw failure; };
  // Wait for the automatic attachment. A second manual attachment can
  // return while interception is still being installed on the first.
  function pageSession(targetId) {
    assertHealthy();
    for (const [id, target] of readyPages) if (target === targetId) return id;
    return null;
  }
  const settings = { autoAttach: true, waitForDebuggerOnStart: true, flatten: true };
  const off = browser.on(message => {
    if (message.method === 'Target.detachedFromTarget') {
      sessions.delete(message.params.sessionId);
      readyWorkers.delete(message.params.sessionId);
      readyPages.delete(message.params.sessionId);
    }
    if (message.method !== 'Target.attachedToTarget') { onEvent(message, browser); return; }
    const { sessionId, targetInfo } = message.params;
    let stage;
    const setup = (method, params = {}) => {
      stage = method;
      return browser.call(method, params, sessionId);
    };
    const task = (async () => {
      await setup('Network.enable');
      await setup('Network.setBlockedURLs', { urls: ['ws://*', 'wss://*'] });
      await setup('Fetch.enable', { patterns: [{ urlPattern: 'http://*' }, { urlPattern: 'https://*' }] });
      await setup('Runtime.enable');
      if (['page', 'iframe'].includes(targetInfo.type)) {
        await setup('Target.setAutoAttach', settings);
        stage = 'preparePage';
        if (preparePage) await preparePage(sessionId, browser);
      }
      await setup('Runtime.runIfWaitingForDebugger');
      if (targetInfo.type === 'page' && targetInfo.targetId && sessions.has(sessionId)) {
        readyPages.set(sessionId, targetInfo.targetId);
      }
      if (targetInfo.type === 'service_worker' && sessions.has(sessionId)) {
        readyWorkers.set(sessionId, targetInfo.targetId);
      }
    })().catch(async error => {
      // Chrome may drop a duplicate worker session before replying to its first
      // command. Only an attached, fully isolated session for that exact worker
      // can account for this stale timeout. All other setup failures are fatal.
      if (targetInfo.type === 'service_worker' && targetInfo.targetId && !sessions.has(sessionId) &&
          error?.message?.startsWith('Network.enable: timed out after ') &&
          [...readyWorkers.values()].includes(targetInfo.targetId)) return;
      const kind = ['page', 'iframe', 'worker', 'service_worker'].includes(targetInfo.type) ? targetInfo.type : 'other';
      failure ??= new Error('Target isolation setup failed for ' + kind + ' during ' + stage);
      await browser.close();
    });
    sessions.set(sessionId, task);
  });
  await browser.call('Target.setAutoAttach', settings);
  return { off, sessions, assertHealthy, pageSession };
}
