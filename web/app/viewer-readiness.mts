type ViewerReadyTarget<Viewer extends object> = Pick<EventTarget, 'addEventListener' | 'removeEventListener'> & {
  scan2cadViewer?: Viewer | undefined;
};

export function waitForViewer<Viewer extends object>(
  target: ViewerReadyTarget<Viewer>,
  timeoutMs = 10_000,
): Promise<Viewer> {
  const viewer = target.scan2cadViewer;
  if (viewer) return Promise.resolve(viewer);

  return new Promise((resolve, reject) => {
    let timeout: ReturnType<typeof setTimeout>;
    const cleanup = (): void => {
      target.removeEventListener('scan2cad:viewer-ready', onReady);
      clearTimeout(timeout);
    };
    const onReady = (): void => {
      const readyViewer = target.scan2cadViewer;
      cleanup();
      if (readyViewer) resolve(readyViewer);
      else reject(new Error('Viewer signaled readiness without exposing its API.'));
    };

    target.addEventListener('scan2cad:viewer-ready', onReady, { once: true });
    timeout = setTimeout(() => {
      cleanup();
      reject(new Error('Viewer did not become ready in time.'));
    }, timeoutMs);
  });
}
