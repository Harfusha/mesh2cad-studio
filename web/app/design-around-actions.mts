import type { DesignProposal } from './design-proposal.mjs';

interface ProjectRef { id: string }
interface AssetRef { asset_id: string; calibrated: boolean }
export interface DesignProposalRef extends DesignProposal {
  design_proposal_id: string;
  revision?: number;
  collision_result?: string;
  suggested_mounting_points: readonly { x_mm: number; y_mm: number }[];
  [key: string]: unknown;
}
interface BuildResult {
  revision: number;
  validation?: { step_reimport?: boolean; solid_count?: number };
  artifacts: unknown;
}
interface ExportRecord { artifacts: unknown }

export interface DesignAroundActionsDependencies {
  project(): ProjectRef | null | undefined;
  asset(): AssetRef | null | undefined;
  proposal(): DesignProposalRef | null | undefined;
  revision(): number;
  generation(): number;
  invalidate(): void;
  value(id: string): string;
  checked(id: string): boolean;
  setChecked(id: string, value: boolean): void;
  setValidation(render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  localizedError(render: () => string): Error;
  api(path: string, method?: 'GET' | 'POST', body?: unknown): Promise<unknown>;
  updateRevision(revision: number): void;
  renderProposal(proposal: DesignProposalRef): void;
  report(render: () => string): void;
  showDownloads(artifacts: unknown, target: string): void;
}

function finitePositive(value: string): number | null {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

export function createDesignAroundActions(dependencies: DesignAroundActionsDependencies) {
  const { translate, localizedError } = dependencies;

  function parseProposal(value: unknown): DesignProposalRef {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) {
      throw new TypeError('Design proposal response must be an object.');
    }
    const proposal = value as Record<string, unknown>;
    const points = proposal['suggested_mounting_points'];
    if (typeof proposal['design_proposal_id'] !== 'string' || proposal['design_proposal_id'].length === 0
      || !Array.isArray(points) || !points.every(point => typeof point === 'object' && point !== null
        && !Array.isArray(point) && typeof (point as Record<string, unknown>)['x_mm'] === 'number'
        && Number.isFinite((point as Record<string, unknown>)['x_mm'])
        && typeof (point as Record<string, unknown>)['y_mm'] === 'number'
        && Number.isFinite((point as Record<string, unknown>)['y_mm']))) {
      throw new TypeError('Design proposal response is missing required fields.');
    }
    return value as DesignProposalRef;
  }

  function parseProposalResponse(value: unknown): DesignProposalRef & { revision: number } {
    const proposal = parseProposal(value);
    if (typeof proposal.revision !== 'number' || !Number.isSafeInteger(proposal.revision) || proposal.revision < 0) {
      throw new TypeError('Design proposal response is missing its revision.');
    }
    return proposal as DesignProposalRef & { revision: number };
  }

  function parseProposals(value: unknown): DesignProposalRef[] {
    if (!Array.isArray(value)) throw new TypeError('Saved design proposals response must be an array.');
    return value.map(parseProposal);
  }

  function parseBuildResult(value: unknown): BuildResult {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) {
      throw new TypeError('Design build response must be an object.');
    }
    const result = value as Record<string, unknown>;
    if (typeof result['revision'] !== 'number' || !Number.isSafeInteger(result['revision']) || result['revision'] < 0
      || !Object.hasOwn(result, 'artifacts')) {
      throw new TypeError('Design build response is missing required fields.');
    }
    const validation = result['validation'];
    if (validation !== undefined && validation !== null
      && (typeof validation !== 'object' || Array.isArray(validation))) {
      throw new TypeError('Design build validation response is invalid.');
    }
    return value as BuildResult;
  }

  function parseExports(value: unknown): ExportRecord[] {
    if (!Array.isArray(value) || !value.every(item => typeof item === 'object' && item !== null
      && !Array.isArray(item) && Object.hasOwn(item, 'artifacts'))) {
      throw new TypeError('Saved design exports response is invalid.');
    }
    return value as ExportRecord[];
  }

  async function propose(): Promise<void> {
    const asset = dependencies.asset();
    if (!asset?.calibrated) throw localizedError(() => translate('app.module.a.calibrated.scan.is.required'));
    if (!dependencies.checked('da-frame-confirm')) {
      throw localizedError(() => translate('app.module.confirm.the.part.local.orientation.first'));
    }
    let forbidden: unknown;
    try {
      forbidden = JSON.parse(dependencies.value('da-forbidden'));
    } catch {
      throw localizedError(() => translate('app.module.excluded.regions.are.not.valid.json'));
    }
    if (!Array.isArray(forbidden)) {
      throw localizedError(() => translate('app.module.excluded.regions.must.be.a.json.array'));
    }
    const dimensions = ['da-clearance', 'da-wall', 'da-height', 'da-hole', 'da-travel'] as const;
    const parsed = dimensions.map(id => finitePositive(dependencies.value(id)));
    if (parsed.some(value => value === null)) {
      throw localizedError(() => translate('app.module.dimensions.must.be.valid.positive.numbers'));
    }
    const [clearance, wall, height, hole, travel] = parsed;
    if (clearance === undefined || wall === undefined || height === undefined || hole === undefined || travel === undefined) {
      throw new Error('Validated design dimensions were unexpectedly missing.');
    }

    dependencies.invalidate();
    const generation = dependencies.generation();
    const projectId = dependencies.project()?.id;
    if (!projectId) throw localizedError(() => translate('app.revision.create.or.open.a.project'));
    const assetId = asset.asset_id;
    const proposal = parseProposalResponse(await dependencies.api(`/projects/${projectId}/design-around/propose`, 'POST', {
      expected_revision: dependencies.revision(), asset_id: assetId, reference_frame_confirmed: true,
      clearance_mm: clearance, wall_mm: wall, guard_height_mm: height, hole_diameter_mm: hole,
      assembly_travel_mm: travel, assembly_direction: 'APPROACH_NEG_Z', forbidden_volumes: forbidden,
    }));
    if (dependencies.project()?.id !== projectId) return;
    dependencies.updateRevision(proposal.revision);
    if (generation !== dependencies.generation() || dependencies.asset()?.asset_id !== assetId) {
      dependencies.report(() => translate('app.module.settings.changed.during.processing.preview.the.proposal.again'));
      return;
    }
    dependencies.renderProposal(proposal);
    dependencies.setChecked('da-frame-confirm', false);
    dependencies.report(() => proposal.collision_result === 'POSSIBLE_COLLISION'
      ? translate('app.module.the.proposal.warns.of.a.possible.collision.no')
      : translate('app.module.the.proposal.is.ready.for.review.no.frame'));
  }

  async function loadProposal(): Promise<void> {
    dependencies.invalidate();
    const projectId = dependencies.project()?.id;
    const assetId = dependencies.asset()?.asset_id;
    if (!projectId || !assetId) throw localizedError(() => translate('app.revision.create.or.open.a.project'));
    const generation = dependencies.generation();
    const proposals = parseProposals(await dependencies.api(`/projects/${projectId}/design-around/proposals?asset_id=${assetId}`));
    if (dependencies.project()?.id !== projectId || dependencies.asset()?.asset_id !== assetId
      || generation !== dependencies.generation()) return;
    const proposal = proposals[0];
    if (!proposal) throw localizedError(() => translate('app.module.no.frame.proposal.is.saved.for.this.scan'));
    dependencies.renderProposal(proposal);
    dependencies.report(() => translate('app.module.saved.protective.frame.proposal.loaded'));
  }

  async function build(): Promise<void> {
    const proposal = dependencies.proposal();
    if (!proposal || !dependencies.checked('da-build-confirm') || !dependencies.checked('da-unknown-ack')) {
      throw localizedError(() => translate('app.module.confirm.both.the.mounting.points.and.unknown.regions'));
    }
    if (proposal.collision_result === 'POSSIBLE_COLLISION') {
      throw localizedError(() => translate('app.module.an.assembly.path.collision.prevents.cad.creation'));
    }
    const lines = dependencies.value('da-mounts').trim().split(/\r?\n/).filter(line => line.trim());
    if (lines.length !== 4) {
      throw localizedError(() => translate('app.module.four.explicitly.confirmed.mounting.points.are.required'));
    }
    const points = lines.map((line, index) => {
      const xy = line.split(',').map(Number);
      const x = xy[0];
      const y = xy[1];
      if (xy.length !== 2 || x === undefined || y === undefined || !Number.isFinite(x) || !Number.isFinite(y)) {
        throw localizedError(() => translate('app.module.invalid.mounting.point.on.row') + (index + 1));
      }
      return { x_mm: x, y_mm: y };
    });
    const projectId = dependencies.project()?.id;
    const asset = dependencies.asset();
    if (!projectId || !asset) throw localizedError(() => translate('app.revision.create.or.open.a.project'));
    const generation = dependencies.generation();
    const assetId = asset.asset_id;
    const result = parseBuildResult(await dependencies.api(`/projects/${projectId}/design-around/build`, 'POST', {
      expected_revision: dependencies.revision(), asset_id: assetId,
      design_proposal_id: proposal.design_proposal_id, mounting_points: points,
      user_confirmed: true, acknowledge_incomplete_scan: true,
    }));
    if (dependencies.project()?.id !== projectId) return;
    dependencies.updateRevision(result.revision);
    if (generation !== dependencies.generation() || dependencies.asset()?.asset_id !== assetId) {
      dependencies.report(() => translate('app.module.the.frame.was.created.from.the.previous.settings'));
      return;
    }
    dependencies.setChecked('da-build-confirm', false);
    dependencies.setChecked('da-unknown-ack', false);
    dependencies.setValidation(() => result.validation?.step_reimport && result.validation.solid_count === 1
      ? translate('app.module.the.step.file.was.reimported.and.contains.one')
      : translate('app.module.the.result.could.not.be.fully.verified.check'));
    dependencies.showDownloads(result.artifacts, 'da-downloads');
    dependencies.report(() => translate('app.module.frame.created.actual.clearance.and.assembly.must.be'));
  }

  async function loadExports(): Promise<void> {
    const projectId = dependencies.project()?.id;
    if (!projectId) throw localizedError(() => translate('app.revision.create.or.open.a.project'));
    const exports = parseExports(await dependencies.api(`/projects/${projectId}/design-around/candidates`));
    const latest = exports.at(-1);
    if (!latest) throw localizedError(() => translate('app.module.no.cad.frame.is.saved'));
    dependencies.showDownloads(latest.artifacts, 'da-downloads');
    dependencies.report(() => translate('app.module.loaded') + exports.length + translate('app.module.immutable.design.around.exports'));
  }

  return { propose, loadProposal, build, loadExports };
}
