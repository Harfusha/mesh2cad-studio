(() => {
type Point3 = [number, number, number];
type Segment3 = [Point3, Point3];
type GeometryEvidence = {
  observed_regions: { point_count?: number; triangle_count?: number }[];
  inferred_regions: unknown[];
  unknown_regions: unknown[];
  completed_regions: unknown[];
};

interface Dependencies {
  overlay: SVGSVGElement | null;
  coverageDetails: HTMLElement | null;
  coverageCounts: HTMLElement | null;
  coverageNote: HTMLElement | null;
  getLayerVisible(): boolean;
  getUnknownRegionCount(): number;
  getUnknownRegions(): readonly unknown[];
  getObservedOpenBoundaries(): readonly { edge_count: number }[];
  getEvidence(): GeometryEvidence | null;
  hasGeometry(): boolean;
  getViewport(): { width: number; height: number };
  boxEdges(region: unknown): Segment3[];
  project(point: Point3, width: number, height: number): readonly [number, number, number];
  createElement(name: 'g' | 'title' | 'line'): SVGElement;
  bindText(element: Element, message: string | (() => string)): void;
  translate(key: string, values?: Record<string, number | string>): string;
}

interface Controller { render(): void }

function create(dependencies: Dependencies): Controller {
  let displayedEvidence: GeometryEvidence | null = null;
  let coverageNoteKey = '';
  return {
    render(): void {
      const overlay = dependencies.overlay;
      if (!overlay) return;
      overlay.replaceChildren();
      const evidence = dependencies.getEvidence();
      const boundaries = dependencies.getObservedOpenBoundaries();
      const regions = dependencies.getUnknownRegions();
      const visible = Boolean(dependencies.getLayerVisible()
        && (dependencies.getUnknownRegionCount() || boundaries.length || evidence)
        && dependencies.hasGeometry());
      const details = dependencies.coverageDetails;
      if (details && details.hidden === visible) details.hidden = !visible;
      if (!visible) {
        overlay.classList.remove('is-visible');
        return;
      }
      const viewport = dependencies.getViewport();
      const width = viewport.width || 960;
      const height = viewport.height || 330;
      overlay.setAttribute('viewBox', `0 0 ${width} ${height}`);
      overlay.classList.add('is-visible');
      const counts = dependencies.coverageCounts;
      if (counts && displayedEvidence !== evidence) {
        displayedEvidence = evidence;
        counts.hidden = !evidence;
        if (evidence) {
          const observedPoints = evidence.observed_regions.reduce((sum, region) => sum + (region.point_count || 0), 0);
          const observedTriangles = evidence.observed_regions.reduce((sum, region) => sum + (region.triangle_count || 0), 0);
          dependencies.bindText(counts, () => dependencies.translate(
            'viewer.renderUnknownRegions.observed.estimated.unknown.occluded.undetermined.added', {
              p1: observedPoints
                ? dependencies.translate('app.describeIntake.points', { p1: observedPoints })
                : dependencies.translate('app.uploadScanFile.triangles', { p1: observedTriangles }),
              p2: evidence.inferred_regions.length,
              p3: evidence.unknown_regions.length,
              p4: evidence.completed_regions.length,
            },
          ));
        }
      }
      const noteKey = boundaries.length
        ? 'viewer.renderUnknownRegions.edges.mark.the.end.of.the.observed.scan'
        : regions.length
          ? 'viewer.renderUnknownRegions.approximate.boundary.of.an.area.without.reliable.data'
          : dependencies.getUnknownRegionCount()
            ? 'viewer.renderUnknownRegions.unknown.surface.its.boundary.has.not.been.determined'
            : '';
      const note = dependencies.coverageNote;
      if (note && coverageNoteKey !== noteKey) {
        coverageNoteKey = noteKey;
        note.hidden = !noteKey;
        if (noteKey) dependencies.bindText(note, noteKey);
      }
      for (const region of regions) {
        const group = dependencies.createElement('g');
        const title = dependencies.createElement('title');
        dependencies.bindText(title, () => dependencies.translate(
          'viewer.renderUnknownRegions.approximate.boundary.of.an.area.without.reliable.data',
        ));
        group.appendChild(title);
        for (const [start, end] of dependencies.boxEdges(region)) {
          const line = dependencies.createElement('line');
          const a = dependencies.project(start, width, height);
          const b = dependencies.project(end, width, height);
          line.setAttribute('x1', `${a[0]}`); line.setAttribute('y1', `${a[1]}`);
          line.setAttribute('x2', `${b[0]}`); line.setAttribute('y2', `${b[1]}`);
          group.appendChild(line);
        }
        overlay.appendChild(group);
      }
      for (const boundary of boundaries) {
        const group = dependencies.createElement('g');
        const title = dependencies.createElement('title');
        dependencies.bindText(title, () => dependencies.translate(
          'viewer.renderUnknownRegions.observed.scan.boundary.edges.the.surface.beyond.the',
          { p1: boundary.edge_count },
        ));
        group.appendChild(title);
        for (const [start, end] of dependencies.boxEdges(boundary)) {
          const line = dependencies.createElement('line');
          const a = dependencies.project(start, width, height);
          const b = dependencies.project(end, width, height);
          line.setAttribute('x1', `${a[0]}`); line.setAttribute('y1', `${a[1]}`);
          line.setAttribute('x2', `${b[0]}`); line.setAttribute('y2', `${b[1]}`);
          line.setAttribute('stroke', '#38bdf8');
          line.setAttribute('stroke-dasharray', '4 3');
          line.setAttribute('stroke-width', '1.5');
          group.appendChild(line);
        }
        overlay.appendChild(group);
      }
    },
  };
}

const root = globalThis as typeof globalThis & {
  Scan2CADViewerUnknownRegions?: { create: typeof create };
};
root.Scan2CADViewerUnknownRegions = { create };
})();
