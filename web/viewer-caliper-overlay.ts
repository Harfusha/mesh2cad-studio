(() => {
type Point3 = [number, number, number];
type Measurement = { p1: Point3; p2: Point3; distance: number };

interface Dependencies {
  overlay: SVGSVGElement | null;
  getViewport(): { width: number; height: number };
  isActive(): boolean;
  getPoints(): readonly { point: Point3 }[];
  getMeasurement(): Measurement | null;
  project(point: Point3, width: number, height: number): [number, number];
  createElement(name: 'circle' | 'line' | 'rect' | 'text'): SVGElement;
  bindText(element: Element | null, render: () => string): unknown;
  translate(key: string): string;
}

interface Controller { render(): void }

function create(dependencies: Dependencies): Controller {
  const set = (target: SVGElement, values: Record<string, string>): void => {
    for (const [name, value] of Object.entries(values)) target.setAttribute(name, value);
  };

  return {
    render(): void {
      const overlay = dependencies.overlay;
      if (!overlay) return;
      const viewport = dependencies.getViewport();
      const width = viewport.width || 960;
      const height = viewport.height || 330;
      overlay.setAttribute('viewBox', `0 0 ${width} ${height}`);
      overlay.replaceChildren();
      const points = dependencies.getPoints();
      const measurement = dependencies.getMeasurement();
      if (!dependencies.isActive() && !measurement) {
        overlay.classList.remove('is-visible');
        return;
      }
      overlay.classList.add('is-visible');

      if (points.length === 1) {
        const point = points[0]?.point;
        if (!point) return;
        const [x, y] = dependencies.project(point, width, height);
        if (!Number.isFinite(x) || !Number.isFinite(y)) return;
        const ring = dependencies.createElement('circle');
        set(ring, { cx: String(x), cy: String(y), r: '8', fill: 'none', stroke: '#38bdf8', 'stroke-width': '2', 'stroke-dasharray': '3 2' });
        overlay.appendChild(ring);
        const dot = dependencies.createElement('circle');
        set(dot, { cx: String(x), cy: String(y), r: '4', fill: '#38bdf8' });
        overlay.appendChild(dot);
        const label = dependencies.createElement('text');
        set(label, { x: String(x + 12), y: String(y - 8), fill: '#38bdf8', 'font-size': '11', 'font-weight': 'bold' });
        dependencies.bindText(label, () => dependencies.translate('copy.point.1'));
        overlay.appendChild(label);
        return;
      }

      if (!measurement) return;
      const [x1, y1] = dependencies.project(measurement.p1, width, height);
      const [x2, y2] = dependencies.project(measurement.p2, width, height);
      if (![x1, y1, x2, y2].every(Number.isFinite)) return;
      const line = dependencies.createElement('line');
      set(line, { x1: String(x1), y1: String(y1), x2: String(x2), y2: String(y2), stroke: '#38bdf8', 'stroke-width': '2', 'stroke-dasharray': '4 2' });
      overlay.appendChild(line);
      for (const [x, y] of [[x1, y1], [x2, y2]]) {
        const dot = dependencies.createElement('circle');
        set(dot, { cx: String(x), cy: String(y), r: '4', fill: '#38bdf8' });
        overlay.appendChild(dot);
      }
      const middleX = (x1 + x2) / 2;
      const middleY = (y1 + y2) / 2;
      const label = `${measurement.distance.toFixed(2)} mm`;
      const badge = dependencies.createElement('rect');
      set(badge, {
        x: String(middleX - (label.length * 7 + 14) / 2), y: String(middleY - 18),
        width: String(label.length * 7 + 14), height: '18', rx: '4',
        fill: 'rgba(15,23,42,0.9)', stroke: '#38bdf8', 'stroke-width': '1',
      });
      overlay.appendChild(badge);
      const text = dependencies.createElement('text');
      set(text, { x: String(middleX), y: String(middleY - 5), fill: '#f8fafc', 'font-size': '11', 'font-weight': 'bold', 'text-anchor': 'middle' });
      dependencies.bindText(text, () => label);
      overlay.appendChild(text);
    },
  };
}

const root = globalThis as typeof globalThis & { Scan2CADViewerCaliperOverlay?: { create: typeof create } };
root.Scan2CADViewerCaliperOverlay = { create };
})();
