(() => {
type Point3 = [number, number, number];
type Description = string | (() => string) | null | undefined;

interface ViewerEvidencePreviewDependencies {
  status: Element | null;
  setProposalPoints: (points: Point3[]) => void;
  setUncertaintyPoints: (points: Point3[]) => void;
  bindText: (element: Element | null, render: () => string) => void;
  translate: (key: string, values?: Record<string, string | number>) => string;
  localizedError: (message: () => string) => Error;
  draw: () => void;
}

interface ViewerEvidencePreviewApi {
  setProposalPreview: (value: unknown, description?: Description) => void;
  setUncertaintyPreview: (value: unknown) => void;
  setBoundaryPreview: (value: unknown) => void;
}

const root = globalThis as typeof globalThis & { Scan2CADViewerEvidence?: { createPreviewController: typeof createPreviewController } };

function parsePoints(value: unknown, overBudgetKey: string, invalidPointKey: string, deps: ViewerEvidencePreviewDependencies): Point3[] {
  if (!Array.isArray(value) || value.length > 5000) throw deps.localizedError(() => deps.translate(overBudgetKey));
  return value.map((point: unknown) => {
    if (!Array.isArray(point) || point.length !== 3 || !point.every((coordinate: unknown) =>
      typeof coordinate === 'number' && Number.isFinite(coordinate))) {
      throw deps.localizedError(() => deps.translate(invalidPointKey));
    }
    return point as Point3;
  });
}

function createPreviewController(deps: ViewerEvidencePreviewDependencies): ViewerEvidencePreviewApi {
  function setProposalPreview(value: unknown, description?: Description): void {
    const points = parsePoints(value, 'viewer.setProposalPreview.invalid.proposal.preview',
      'viewer.setProposalPreview.invalid.proposal.points', deps);
    deps.setProposalPoints(points);
    deps.setUncertaintyPoints([]);
    const renderDescription = (): string => typeof description === 'function' ? description() : description || '';
    if (points.length > 0) {
      deps.bindText(deps.status, () => renderDescription() || deps.translate(
        'viewer.setProposalPreview.proposal.in.orange.displayed.points.original.scan.in', { p1: points.length },
      ));
    } else if (description) {
      deps.bindText(deps.status, renderDescription);
    }
    deps.draw();
  }

  function setUncertaintyPreview(value: unknown): void {
    const points = parsePoints(value, 'viewer.setUncertaintyPreview.invalid.uncertain.boundary.points',
      'viewer.setUncertaintyPreview.invalid.uncertain.boundary.points', deps).map(point => [...point] as Point3);
    deps.setUncertaintyPoints(points);
    deps.draw();
  }

  function setBoundaryPreview(value: unknown): void {
    const points = parsePoints(value, 'viewer.setProposalPreview.invalid.proposal.preview',
      'viewer.setProposalPreview.invalid.proposal.points', deps);
    deps.setProposalPoints(points);
    deps.setUncertaintyPoints([]);
    deps.bindText(deps.status, () => deps.translate(points.length
      ? 'viewer.setBoundaryPreview.orange.points.show.some.open.scan.edges.occluded'
      : 'viewer.setBoundaryPreview.open.edges.are.unavailable.in.the.preview'));
    deps.draw();
  }

  return { setProposalPreview, setUncertaintyPreview, setBoundaryPreview };
}

root.Scan2CADViewerEvidence = { createPreviewController };
})();
