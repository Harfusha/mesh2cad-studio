export interface CadInspectionActionsDependencies {
  projectId(): string | undefined;
  api(path: string, method?: string, body?: unknown): Promise<unknown>;
  editor(): HTMLInputElement | HTMLTextAreaElement | null;
  codeDetails(): HTMLDetailsElement | null;
  status(): HTMLElement | null;
  sectionDetails(): HTMLDetailsElement | null;
  sectionPerimeter(): HTMLElement | null;
  sectionEntities(): HTMLElement | null;
  sectionCode(): HTMLInputElement | HTMLTextAreaElement | null;
  showSvg(svg: string): void;
  bindText(element: Element | null, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  report(render: () => string): void;
  errorMessage(error: unknown): string;
}

type DataRecord = Record<string, unknown>;

function record(value: unknown): DataRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as DataRecord
    : null;
}

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

export function createCadInspectionActions(deps: CadInspectionActionsDependencies) {
  async function detectSymmetry(): Promise<void> {
    const projectId = deps.projectId();
    if (!projectId) {
      deps.report(() => deps.translate('app.module.select.or.create.a.project.first'));
      return;
    }
    deps.bindText(deps.status(), () => deps.translate('app.module.detecting.axial.mirror.symmetry.and.circular.hole.patterns'));
    try {
      const result = record(await deps.api(`/projects/${projectId}/cad/symmetry-detect`, 'POST', {
        tolerance_mm: 0.5,
      }));
      if (!result) throw new TypeError('Symmetry response must be an object.');
      const script = result['cadquery_script'];
      const editor = deps.editor();
      if (typeof script === 'string' && script && editor) {
        editor.value = script;
        const details = deps.codeDetails();
        if (details) details.open = true;
      }
      const pattern = record(result['pattern']);
      const symmetry = record(result['symmetry']);
      let message: () => string = () => deps.translate('app.module.general.geometry.with.no.pronounced.symmetry');
      if (pattern?.['is_pattern'] === true && finite(pattern['count'])
        && finite(pattern['pitch_circle_diameter_mm']) && finite(pattern['missing_instances_count'])) {
        const count = pattern['count'];
        const pitchCircleDiameter = pattern['pitch_circle_diameter_mm'];
        const missingInstances = pattern['missing_instances_count'];
        message = () => deps.translate('app.module.found.a.circular.pattern.of.holes.pcd.mm', {
          p1: count,
          p2: pitchCircleDiameter,
          p3: missingInstances,
        });
      } else if (symmetry?.['is_symmetric'] === true && typeof symmetry['plane_name'] === 'string'
        && finite(symmetry['confidence'])) {
        const planeName = symmetry['plane_name'];
        const confidence = symmetry['confidence'];
        message = () => deps.translate('app.module.found.mirror.plane.confidence', {
          p1: planeName,
          p2: Math.round(confidence * 100),
        });
      }
      deps.bindText(deps.status(), () => message() + deps.translate('app.module.code.updated.click.build.in.3d'));
      deps.report(message);
    } catch (error: unknown) {
      deps.bindText(deps.status(), () => deps.translate('copy.symmetry.detection.failed', { p1: deps.errorMessage(error) }));
      deps.report(() => deps.translate('copy.symmetry.error', { p1: deps.errorMessage(error) }));
    }
  }

  async function extractSection(): Promise<void> {
    const projectId = deps.projectId();
    if (!projectId) {
      deps.report(() => deps.translate('app.module.select.a.project.with.a.generated.cad.model'));
      return;
    }
    try {
      const result = record(await deps.api(`/projects/${projectId}/cad/section-slice`, 'POST', {
        normal: [0, 0, 1], offset_d: 0,
      }));
      if (!result || !finite(result['total_perimeter_mm']) || !finite(result['line_count'])
        || !finite(result['arc_count'])) throw new TypeError('Section response is invalid.');
      const details = deps.sectionDetails();
      if (details) {
        details.hidden = false;
        details.open = true;
        details.scrollIntoView({ behavior: 'smooth' });
      }
      if (typeof result['svg_data'] === 'string' && result['svg_data']) deps.showSvg(result['svg_data']);
      const perimeter = result['total_perimeter_mm'];
      const lines = result['line_count'];
      const arcs = result['arc_count'];
      deps.bindText(deps.sectionPerimeter(), () => `${perimeter} mm`);
      deps.bindText(deps.sectionEntities(), () => deps.translate('app.module.lines.arcs', { p1: lines, p2: arcs }));
      if (typeof result['cadquery_sketch'] === 'string' && result['cadquery_sketch']) {
        const code = deps.sectionCode();
        if (code) code.value = result['cadquery_sketch'];
      }
      deps.report(() => deps.translate('app.module.2d.section.extracted.and.vectorized.lines.arcs', { p1: lines, p2: arcs }));
    } catch (error: unknown) {
      deps.report(() => deps.translate('app.module.2d.section.failed', { p1: deps.errorMessage(error) }));
    }
  }

  return { detectSymmetry, extractSection };
}
