(() => {
interface ViewerLifecycleApi {
  attachViewerLifecycle(
    canvas: HTMLCanvasElement,
    redraw: () => void,
    onContextLost?: (() => void) | null,
    onContextRestored?: (() => void) | null,
    windowObject?: Window,
  ): () => void;
}

const root = globalThis as typeof globalThis & { Scan2CADViewerLifecycle?: ViewerLifecycleApi };

function attachViewerLifecycle(
  canvas: HTMLCanvasElement,
  redraw: () => void,
  onContextLost?: (() => void) | null,
  onContextRestored?: (() => void) | null,
  windowObject: Window = window,
): () => void {
  const ResizeObserverConstructor = windowObject["ResizeObserver"];
  const resizeObserver = typeof ResizeObserverConstructor === "function"
    ? new ResizeObserverConstructor(() => redraw())
    : null;
  resizeObserver?.observe(canvas);
  windowObject.addEventListener("resize", redraw);

  const handleContextLost = (event: Event): void => {
    event.preventDefault();
    onContextLost?.();
  };
  const handleContextRestored = (): void => onContextRestored?.();
  canvas.addEventListener("webglcontextlost", handleContextLost);
  canvas.addEventListener("webglcontextrestored", handleContextRestored);

  return () => {
    resizeObserver?.disconnect();
    windowObject.removeEventListener("resize", redraw);
    canvas.removeEventListener("webglcontextlost", handleContextLost);
    canvas.removeEventListener("webglcontextrestored", handleContextRestored);
  };
}

root.Scan2CADViewerLifecycle = { attachViewerLifecycle };
})();
