'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Scan2CADViewerLifecycle = api;
})(typeof window === 'object' ? window : globalThis, function () {
  function attachViewerLifecycle(canvas, redraw, onContextLost, onContextRestored, windowObject = window) {
    const resizeObserver = typeof windowObject.ResizeObserver === 'function'
      ? new windowObject.ResizeObserver(() => redraw()) : null;
    if (resizeObserver) resizeObserver.observe(canvas);
    windowObject.addEventListener('resize', redraw);

    const handleContextLost = event => {
      event.preventDefault();
      onContextLost?.();
    };
    const handleContextRestored = () => onContextRestored?.();
    canvas.addEventListener('webglcontextlost', handleContextLost);
    canvas.addEventListener('webglcontextrestored', handleContextRestored);

    return () => {
      resizeObserver?.disconnect();
      windowObject.removeEventListener('resize', redraw);
      canvas.removeEventListener('webglcontextlost', handleContextLost);
      canvas.removeEventListener('webglcontextrestored', handleContextRestored);
    };
  }

  return { attachViewerLifecycle };
});
