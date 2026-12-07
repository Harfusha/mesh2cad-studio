(() => {
type Point3 = [number, number, number];
type Axis = { origin: Point3; direction: Point3; gizmo: 'line' | 'cross'; directions: [Point3, Point3] | null };

interface Dependencies {
  hasSymmetryHeatmap(): boolean;
  clearSymmetryHeatmap(): void;
  setAxisGizmo(axis: Axis): void;
  getAxisGizmo(): Axis | null;
  setAxisOrigin(origin: Point3): void;
  getCamera(): { extent: number; yaw: number; pitch: number };
  getViewport(): { width: number; height: number };
  projectDepth(origin: Point3): number;
  getLayerVisible(): boolean;
  hasGeometry(): boolean;
  getExtent(): number;
  buildSegments(origin: Point3, direction: Point3, gizmo: Axis['gizmo'], radius: number, directions: Axis['directions']): [Point3, Point3][];
  projectToCanvas(point: Point3, width: number, height: number): [number, number];
  createSvgLine(): Element;
  axisHandle: Element | null;
  axisOverlay: Element | null;
  axisSegments: Element;
  localizedError(message: () => string): Error;
  translate(key: string): string;
  bindAttribute(element: Element | null, name: string, render: () => unknown): unknown;
  draw(): void;
}

interface Controller { set(data: unknown, onMove: unknown): void; clear(): void; render(): void }

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isPoint(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3
    && value.every(item => typeof item === 'number' && Number.isFinite(item));
}

function copyPoint(point: Point3): Point3 { return [...point]; }

function localizedText(value: unknown, fallback: () => string): () => string {
  const render = typeof value === 'function' ? value as () => unknown : () => value;
  return () => {
    const text = render();
    return typeof text === 'string' && text ? text : fallback();
  };
}

function create(dependencies: Dependencies): Controller {
  let axisMove: ((origin: Point3) => void) | null = null;
  let pointer: { id: number; x: number; y: number } | null = null;
  const moveFromPointer = (dx: number, dy: number): void => {
    const axis = dependencies.getAxisGizmo();
    if (!axis) return;
    const { extent, yaw, pitch } = dependencies.getCamera();
    const { width, height } = dependencies.getViewport();
    const depth = dependencies.projectDepth(axis.origin);
    const scaleX = extent * depth / (2 * (width || 960));
    const scaleY = extent * depth / (2 * (height || 330));
    const right: Point3 = [Math.cos(yaw), 0, -Math.sin(yaw)];
    const up: Point3 = [Math.sin(yaw) * Math.sin(pitch), Math.cos(pitch), -Math.cos(yaw) * Math.sin(pitch)];
    const origin: Point3 = [
      axis.origin[0] + right[0] * dx * scaleX - up[0] * dy * scaleY,
      axis.origin[1] + right[1] * dx * scaleX - up[1] * dy * scaleY,
      axis.origin[2] + right[2] * dx * scaleX - up[2] * dy * scaleY,
    ];
    dependencies.setAxisOrigin(origin);
    axisMove?.([...origin]);
    dependencies.draw();
  };

  if (dependencies.axisOverlay && dependencies.axisHandle) {
    const handle = dependencies.axisHandle;
    handle.addEventListener('pointerdown', event => {
      const pointerEvent = event as PointerEvent;
      pointerEvent.preventDefault();
      pointerEvent.stopPropagation();
      pointer = { id: pointerEvent.pointerId, x: pointerEvent.clientX, y: pointerEvent.clientY };
      handle.setPointerCapture(pointerEvent.pointerId);
    });
    handle.addEventListener('pointermove', event => {
      const pointerEvent = event as PointerEvent;
      if (!pointer || pointer.id !== pointerEvent.pointerId) return;
      const dx = pointerEvent.clientX - pointer.x;
      const dy = pointerEvent.clientY - pointer.y;
      pointer = { id: pointerEvent.pointerId, x: pointerEvent.clientX, y: pointerEvent.clientY };
      moveFromPointer(dx, dy);
    });
    const stopDrag = (event: Event): void => {
      const pointerEvent = event as PointerEvent;
      if (pointer?.id === pointerEvent.pointerId) pointer = null;
    };
    handle.addEventListener('pointerup', stopDrag);
    handle.addEventListener('pointercancel', stopDrag);
    handle.addEventListener('keydown', event => {
      const keyboardEvent = event as KeyboardEvent;
      if (!dependencies.getAxisGizmo() || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(keyboardEvent.key)) return;
      keyboardEvent.preventDefault();
      moveFromPointer(keyboardEvent.key === 'ArrowRight' ? 5 : keyboardEvent.key === 'ArrowLeft' ? -5 : 0,
        keyboardEvent.key === 'ArrowDown' ? 5 : keyboardEvent.key === 'ArrowUp' ? -5 : 0);
    });
  }

  return {
    set(value: unknown, move: unknown): void {
      const data = isRecord(value) ? value : {};
      const origin = data['origin'];
      const direction = data['direction'];
      const gizmo = data['gizmo'];
      if (!isPoint(origin) || !isPoint(direction) || (gizmo !== 'line' && gizmo !== 'cross')) {
        throw dependencies.localizedError(() => dependencies.translate('viewer.setAxisGizmo.invalid.symmetry.axis'));
      }
      const directionsValue = data['directions'];
      if (directionsValue !== undefined && (!Array.isArray(directionsValue) || directionsValue.length !== 2
        || !directionsValue.every(isPoint))) {
        throw dependencies.localizedError(() => dependencies.translate('viewer.setAxisGizmo.invalid.cross.directions'));
      }
      if (dependencies.hasSymmetryHeatmap()) dependencies.clearSymmetryHeatmap();
      const directions = directionsValue as [Point3, Point3] | undefined;
      const axis: Axis = {
        origin: copyPoint(origin), direction: copyPoint(direction), gizmo,
        directions: directions ? [copyPoint(directions[0]), copyPoint(directions[1])] : null,
      };
      const onMove = typeof move === 'function' ? move as (origin: Point3) => void : null;
      axisMove = onMove;
      dependencies.setAxisGizmo(axis);
      dependencies.bindAttribute(dependencies.axisHandle, 'aria-label', localizedText(
        data['label'], () => dependencies.translate('viewer.setAxisGizmo.drag.the.symmetry.axis.center'),
      ));
      dependencies.bindAttribute(dependencies.axisOverlay, 'aria-label', localizedText(
        data['description'], () => dependencies.translate('viewer.setAxisGizmo.adjustable.symmetry.axis.in.the.scan.preview'),
      ));
      dependencies.draw();
    },
    clear(): void { axisMove = null; },
    render(): void {
      const overlay = dependencies.axisOverlay;
      const axis = dependencies.getAxisGizmo();
      if (!overlay) return;
      if (!dependencies.getLayerVisible() || !axis || !dependencies.hasGeometry()) {
        overlay.classList.remove('is-visible');
        return;
      }
      const viewport = dependencies.getViewport();
      const width = viewport.width || 960;
      const height = viewport.height || 330;
      overlay.setAttribute('viewBox', `0 0 ${width} ${height}`);
      overlay.classList.add('is-visible');
      dependencies.axisSegments.replaceChildren();
      const radius = Math.max(dependencies.getExtent() * 0.34, 1e-6);
      const segments = dependencies.buildSegments(axis.origin, axis.direction, axis.gizmo, radius, axis.directions);
      for (const [start, end] of segments) {
        const line = dependencies.createSvgLine();
        const a = dependencies.projectToCanvas(start, width, height);
        const b = dependencies.projectToCanvas(end, width, height);
        line.setAttribute('x1', String(a[0]));
        line.setAttribute('y1', String(a[1]));
        line.setAttribute('x2', String(b[0]));
        line.setAttribute('y2', String(b[1]));
        dependencies.axisSegments.appendChild(line);
      }
      const center = dependencies.projectToCanvas(axis.origin, width, height);
      dependencies.axisHandle?.setAttribute('cx', String(center[0]));
      dependencies.axisHandle?.setAttribute('cy', String(center[1]));
    },
  };
}

const root = globalThis as typeof globalThis & { Scan2CADViewerAxisGizmo?: { create: typeof create } };
root.Scan2CADViewerAxisGizmo = { create };
})();
