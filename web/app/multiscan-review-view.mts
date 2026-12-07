import { bindText, localizedError, t } from './i18n.mjs';

type RecordValue = Record<string, unknown>;
type TranslationValues = Readonly<Record<string, string | number>>;

export interface ActiveMultiscanReview {
  workflowId: string;
  revision: number;
  sources: unknown[];
  proposal: RecordValue;
  baselinePreview: unknown;
  showingBaseline: boolean;
}

export interface MultiscanReviewViewDependencies {
  document: Document;
  element(id: string): HTMLElement | null;
  intlLocale(): string;
  setWizardStep(step: number): void;
  current(): ActiveMultiscanReview | null;
  setCurrent(review: ActiveMultiscanReview): void;
  setPreview(preview: unknown): void;
  backendDetails(result: unknown, details?: HTMLDetailsElement): HTMLDetailsElement;
  report(render: () => string): void;
}

function record(value: unknown): RecordValue {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as RecordValue
    : {};
}

function records(value: unknown): RecordValue[] {
  return Array.isArray(value) ? value.map(record) : [];
}

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function required<T extends HTMLElement>(deps: MultiscanReviewViewDependencies, id: string): T {
  const element = deps.element(id);
  if (!element) throw new Error(`Studio element is missing: ${id}`);
  return element as T;
}

export function createMultiscanReviewRenderer(deps: MultiscanReviewViewDependencies): (value: unknown) => void {
  function renderAdjustmentControls(proposal: RecordValue): void {
    const host = required(deps, 'wizard-multiscan-adjust-controls');
    host.replaceChildren();
    const sources = records(proposal['sources']);
    const unresolved = new Set(Array.isArray(proposal['unresolved_asset_ids']) ? proposal['unresolved_asset_ids'] : []);
    const preview = record(proposal['preview']);
    const unit = () => preview['units'] === 'mm' ? 'mm' : t('copy.scan.units');
    const controls = [
      ['translation', ['x', 'y', 'z'], ['copy.x.translation', 'copy.y.translation', 'copy.z.translation']],
      ['rotation', ['x', 'y', 'z'], [
        'app.renderMultiscanAdjustmentControls.x.rotation',
        'app.renderMultiscanAdjustmentControls.y.rotation',
        'app.renderMultiscanAdjustmentControls.z.rotation',
      ]],
    ] as const;

    for (const source of sources.slice(1)) {
      const fieldset = deps.document.createElement('fieldset');
      fieldset.className = 'multiscan-adjust-fieldset';
      fieldset.dataset['assetId'] = typeof source['asset_id'] === 'string' ? source['asset_id'] : '';
      const legend = deps.document.createElement('legend');
      bindText(legend, () => typeof source['original_name'] === 'string' && source['original_name']
        ? source['original_name'] : t('app.renderMultiscanAdjustmentControls.another.scan'));
      fieldset.append(legend);
      if (unresolved.has(source['asset_id'])) {
        const acceptLabel = deps.document.createElement('label');
        acceptLabel.className = 'multiscan-accept-label';
        const accept = deps.document.createElement('input');
        accept.type = 'checkbox';
        accept.dataset['acceptCurrent'] = 'true';
        const acceptText = deps.document.createElement('span');
        bindText(acceptText, () => t('app.renderMultiscanAdjustmentControls.keep.the.proposed.position.of.this.scan'));
        acceptLabel.append(accept, acceptText);
        fieldset.append(acceptLabel);
      }
      const reset = deps.document.createElement('button');
      reset.type = 'button';
      bindText(reset, () => t('app.renderMultiscanAdjustmentControls.restore.proposed.position'));
      reset.dataset['resetMultiscanAsset'] = fieldset.dataset['assetId'] ?? '';
      fieldset.append(reset);
      const grid = deps.document.createElement('div');
      grid.className = 'multiscan-adjust-grid';
      for (const [kind, axes, labels] of controls) {
        axes.forEach((axis, index) => {
          const label = deps.document.createElement('label');
          bindText(label, () => `${t(labels[index] ?? '')} (${kind === 'translation' ? unit() : '°'})`);
          const input = deps.document.createElement('input');
          input.type = 'number';
          input.step = '0.1';
          input.value = '0';
          input.dataset['kind'] = kind;
          input.dataset['axis'] = axis;
          label.append(input);
          grid.append(label);
        });
      }
      fieldset.append(grid);
      host.append(fieldset);
    }
  }

  return value => {
    const proposal = record(value);
    const preview = record(proposal['preview']);
    if (proposal['status'] !== 'REVIEW_REQUIRED') {
      throw localizedError(() => t('app.renderMultiscanReview.the.alignment.proposal.is.no.longer.ready.for'));
    }
    if (preview['status'] !== 'PREVIEW_ONLY' || !Number.isInteger(proposal['revision'])) {
      throw localizedError(() => t('app.renderMultiscanReview.the.review.preview.could.not.be.restored.safely'));
    }
    const workflowId = proposal['workflow_id'] || proposal['id'];
    if (typeof workflowId !== 'string' || !workflowId) {
      throw localizedError(() => t('app.renderMultiscanReview.the.alignment.proposal.identifier.is.missing'));
    }

    deps.setWizardStep(1);
    const previous = deps.current();
    const baselinePreview = proposal['initial_preview'] || previous?.baselinePreview || preview;
    deps.setPreview(preview);
    const sources = records(proposal['sources']);
    const pairs = records(proposal['pairwise']);
    const review: ActiveMultiscanReview = {
      workflowId,
      revision: proposal['revision'] as number,
      sources: Array.isArray(proposal['sources']) ? proposal['sources'] : [],
      proposal,
      baselinePreview,
      showingBaseline: false,
    };
    deps.setCurrent(review);

    const names = new Map(sources.map(source => [source['asset_id'], source['original_name']] as const));
    const pairText = () => pairs.map(item => {
      const overlap = finite(item['overlap_fraction'])
        ? t('app.renderMultiscanReview.overlap', { p1: Math.round(item['overlap_fraction'] * 100) })
        : t('app.renderMultiscanReview.overlap.not.measured');
      const rms = finite(item['rms_mm_estimate'])
        ? t('copy.mm.deviation.estimated', { p1: item['rms_mm_estimate'].toFixed(2) })
        : finite(item['rms_source_units_estimate'])
          ? t('copy.scan.units.deviation.estimated', { p1: item['rms_source_units_estimate'].toFixed(3) })
          : t('app.renderMultiscanReview.deviation.unknown');
      const state = item['status'] === 'ALIGNED'
        ? t('app.renderMultiscanReview.automatic.alignment.proposal')
        : t('app.renderMultiscanReview.uncertain.alignment');
      const limits = record(item['limits']);
      const method = item['method'] === 'PCA_INITIALIZED_MUTUAL_NEAREST_NEIGHBOR_ICP'
        ? t('app.renderMultiscanReview.pca.mutual.nearest.points.icp')
        : t('app.renderMultiscanReview.method.unknown');
      const limitText = finite(limits['minimum_overlap_fraction']) && finite(limits['maximum_rms_fraction_of_pair_diagonal'])
        ? t('app.renderMultiscanReview.threshold.overlap.rms.of.the.pair.diagonal', {
          p1: Math.round(limits['minimum_overlap_fraction'] * 100),
          p2: (limits['maximum_rms_fraction_of_pair_diagonal'] * 100).toFixed(1),
        })
        : t('copy.registration.threshold.unavailable');
      const reference = names.get(item['reference_asset_id']);
      const moving = names.get(item['moving_asset_id']);
      return `${typeof reference === 'string' && reference ? reference : t('copy.scan.95c574')} ↔ ${typeof moving === 'string' && moving ? moving : t('copy.scan.95c574')}: ${state}, ${overlap}, ${rms}; ${method}; ${limitText}`;
    }).join(' · ');
    const confidence = proposal['confidence_estimate'];
    const certainty = finite(confidence)
      ? t('app.renderMultiscanReview.estimated.alignment.confidence', { p1: Math.round(confidence * 100) })
      : '';
    const sourceText = sources.map(source => source['original_name'])
      .filter((name): name is string => typeof name === 'string' && name.length > 0).join(', ');
    const translate = (key: string, values?: TranslationValues) => t(key, values);
    bindText(required(deps, 'wizard-multiscan-summary'), () => translate(
      'app.renderMultiscanReview.scans.this.is.a.point.preview.not.a',
      { p1: sources.length, p2: sourceText ? `: ${sourceText}` : '', p3: certainty },
    ));
    bindText(required(deps, 'wizard-multiscan-pairs'), () => pairText()
      || t('app.renderMultiscanReview.no.reliable.overlap.was.found.between.neighboring.views'));
    const surface = record(proposal['surface_mesh']);
    const faceCount = finite(surface['source_face_count']) ? surface['source_face_count'] : 0;
    const surfaceNote = surface['status'] === 'READY'
      ? t('app.renderMultiscanReview.all.scans.contain.a.surface.mesh.triangles.the', {
        p1: finite(surface['source_scan_count']) ? surface['source_scan_count'] : 0,
        p2: faceCount.toLocaleString(deps.intlLocale()),
      })
      : surface['status'] === 'MIXED_INPUTS'
        ? t('app.renderMultiscanReview.some.scans.contain.only.points.you.can.review')
        : t('app.renderMultiscanReview.the.scans.contain.points.without.a.triangle.mesh');
    bindText(required(deps, 'wizard-multiscan-unknown'), () => `${t('app.renderMultiscanReview.occluded.or.unscanned.surfaces.remain.unknown')} ${surfaceNote}`);
    const needsUserInput = proposal['needs_user_input'] === true || proposal['alignment_state'] === 'NEEDS_USER_INPUT';
    const question = required(deps, 'wizard-multiscan-question');
    bindText(question, () => needsUserInput ? t('workflow.alignUncertain') : '');
    question.hidden = !needsUserInput;
    let details = deps.element('multiscan-backend-details') as HTMLDetailsElement | null;
    if (!details) {
      details = deps.document.createElement('details');
      details.id = 'multiscan-backend-details';
      required(deps, 'wizard-multiscan-review').append(details);
    }
    deps.backendDetails(proposal, details);
    const adjust = required<HTMLDetailsElement>(deps, 'wizard-multiscan-adjust');
    adjust.hidden = sources.length < 2;
    adjust.open = needsUserInput;
    if (deps.element('wizard-multiscan-adjust-help')) {
      bindText(deps.element('wizard-multiscan-adjust-help'), () => t(
        'app.renderMultiscanReview.translation.uses.rotation.uses.degrees.edits.affect.only',
        { p1: preview['units'] === 'mm' ? 'mm' : t('app.renderMultiscanReview.scan.units') },
      ));
    }
    renderAdjustmentControls(proposal);
    const compare = required<HTMLButtonElement>(deps, 'wizard-multiscan-preview-toggle');
    compare.hidden = !baselinePreview || proposal['alignment_state'] !== 'USER_ADJUSTED';
    bindText(compare, () => t('app.renderMultiscanReview.compare.with.the.previous.position'));
    required<HTMLButtonElement>(deps, 'wizard-multiscan-confirm').disabled = needsUserInput;
    required(deps, 'wizard-multiscan-review').hidden = false;
    const progress = deps.element('wizard-upload-bar') as HTMLProgressElement | null;
    if (progress) progress.value = 100;
    if (deps.element('wizard-upload-percent')) bindText(deps.element('wizard-upload-percent'), () => '100%');
    deps.report(() => needsUserInput
      ? t('app.renderMultiscanReview.alignment.is.uncertain.adjust.positions.or.add.an')
      : t('app.renderMultiscanReview.review.the.preview.confirmation.creates.a.new.source'));
  };
}
