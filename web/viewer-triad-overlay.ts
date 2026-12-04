(() => {
type Axis = { name: 'X' | 'Y' | 'Z'; color: string; dx: number; dy: number; depth: number };

interface Dependencies {
  overlay: SVGSVGElement | null;
  getViewport(): { width: number; height: number };
  getOrientation(): { yaw: number; pitch: number };
  createElement(name: 'circle' | 'line' | 'text'): SVGElement;
  bindText(element: Element | null, render: () => string): unknown;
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
      const { yaw, pitch } = dependencies.getOrientation();
      overlay.setAttribute('viewBox', `0 0 ${width} ${height}`);
      overlay.classList.add('is-visible');
      overlay.replaceChildren();

      const centerX = 45;
      const centerY = height - 45;
      const length = 28;
      const axes: Axis[] = [
        { name: 'X', color: '#ef4444', dx: Math.cos(yaw) * length, dy: -Math.sin(pitch) * Math.sin(yaw) * length, depth: Math.cos(pitch) * Math.sin(yaw) },
        { name: 'Y', color: '#22c55e', dx: 0, dy: -Math.cos(pitch) * length, depth: Math.sin(pitch) },
        { name: 'Z', color: '#38bdf8', dx: Math.sin(yaw) * length, dy: Math.sin(pitch) * Math.cos(yaw) * length, depth: Math.cos(pitch) * Math.cos(yaw) },
      ];
      axes.sort((left, right) => left.depth - right.depth);

      const center = dependencies.createElement('circle');
      set(center, { cx: String(centerX), cy: String(centerY), r: '3', fill: '#94a3b8' });
      overlay.appendChild(center);
      for (const axis of axes) {
        const x = centerX + axis.dx;
        const y = centerY + axis.dy;
        const line = dependencies.createElement('line');
        set(line, { x1: String(centerX), y1: String(centerY), x2: String(x), y2: String(y), stroke: axis.color, 'stroke-width': '2.5', 'stroke-linecap': 'round' });
        overlay.appendChild(line);
        const head = dependencies.createElement('circle');
        set(head, { cx: String(x), cy: String(y), r: '2.5', fill: axis.color });
        overlay.appendChild(head);
        const label = dependencies.createElement('text');
        set(label, { x: String(centerX + axis.dx * 1.35), y: String(centerY + axis.dy * 1.35 + 3), fill: axis.color, 'font-size': '10', 'font-weight': 'bold', 'text-anchor': 'middle' });
        dependencies.bindText(label, () => axis.name);
        overlay.appendChild(label);
      }
    },
  };
}

const root = globalThis as typeof globalThis & { Scan2CADViewerTriadOverlay?: { create: typeof create } };
root.Scan2CADViewerTriadOverlay = { create };
})();
