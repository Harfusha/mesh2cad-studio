export interface StatisticalOutlierReviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  viewer(): {
    setProposalPreview?(points: unknown[], caption?: () => string): void;
    setFixtureComparison?(value: { display_points: readonly unknown[]; new_boundary_preview: readonly unknown[] }): void;
    showFixtureComparison?(mode: 'after'): void;
  } | null | undefined;
}

export interface LimitedCutPreviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number | null | undefined>): string;
  locale(): string;
  cleaningGuidance(): string;
  viewer(): {
    setUnknownRegions?(regions: unknown[]): void;
    setProposalPreview?(points: unknown[], caption?: () => string): void;
    setUncertaintyPreview?(points: unknown[]): void;
    setFixtureComparison?(preview: Record<string, unknown>): void;
  } | null | undefined;
}

export interface CleaningFailureSummaryDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number | null | undefined>): string;
  confidenceLabel(): string;
  viewer(): { setProposalPreview?(points: unknown[]): void } | null | undefined;
}

export interface ManualMeshReviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number | null | undefined>): string;
  locale(): string;
  confidenceLabel(): string;
  updateManualCutGizmo(): void;
  viewer(): {
    setProposalPreview?(points: unknown[], caption?: () => string): void;
    setUncertaintyPreview?(points: unknown[]): void;
    setFixtureComparison?(preview: Record<string, unknown>): void;
  } | null | undefined;
}

export interface FixtureRemovalReviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  appendText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number | null | undefined>): string;
  confidenceLabel(): string;
  unknownSummary(): string;
  fixtureMeshReviewLabel(mesh: unknown): string;
  clearMaskControls(): void;
  viewer(): {
    setProposalPreview?(points: unknown[]): void;
    setFixtureComparison?(preview: Record<string, unknown>): void;
  } | null | undefined;
}

export interface MirrorCrossReviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number | null | undefined>): string;
  locale(): string;
  confidenceLabel(): string;
  renderCrossProposal(result: Record<string, unknown>): void;
  viewer(): { setFixtureComparison?(preview: Record<string, unknown>): void } | null | undefined;
}

export interface MirrorPlaneReviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number | null | undefined>): string;
  confidenceLabel(): string;
  coordinateUnitLabel(): string;
  locale(): string;
  formatVector(value: unknown): string;
  unknownSummary(): string;
  setBasePlane(point: unknown, normal: unknown): void;
  setPlaneControl(axis: string, value: unknown): void;
  viewer(): {
    setProposalPreview?(points: unknown[]): void;
    setFixtureComparison?(preview: Record<string, unknown>): void;
  } | null | undefined;
}

export interface RotationalAxisReviewDependencies {
  element(id: string): HTMLElement | null;
  bindText(element: Element | null | undefined, text: () => string): void;
  appendText(element: Element | null | undefined, text: () => string): void;
  translate(key: string, values?: Record<string, string | number | null | undefined>): string;
  confidenceLabel(): string;
  coordinateUnitLabel(): string;
  locale(): string;
  formatVector(value: unknown): string;
  unknownSummary(): string;
  renderAxisProposal(result: Record<string, unknown>): void;
  viewer(): {
    setProposalPreview?(points: unknown[]): void;
    setFixtureComparison?(preview: Record<string, unknown>): void;
  } | null | undefined;
}

export function renderRotationalAxisReview(result: unknown, dependencies: RotationalAxisReviewDependencies): boolean {
  const data = record(result);
  const axis = record(data?.['axis']);
  if (!data || !axis) return false;
  const mesh = record(data['mesh_review']);
  const afterPreview = record(mesh?.['after_preview']);
  const ready = mesh?.['status'] === 'REVIEW_REQUIRED' && Boolean(afterPreview && mesh['mask_sha256']);
  const deviation = record(mesh?.['simplification_deviation']);
  const difference = deviation?.['max_mm'] ?? deviation?.['max_source_units'];
  const simplification = (): string => {
    if (!mesh || !deviation || typeof difference !== 'number' || !Number.isFinite(difference)) return '';
    return dependencies.translate('app.renderCleaningReview.the.mesh.was.simplified.from.faces.the.maximum', {
      p1: finiteCount(mesh['original_face_count']),
      p2: difference.toLocaleString(dependencies.locale(), { maximumSignificantDigits: 4 }),
      p3: deviation['max_mm'] !== undefined ? 'mm' : dependencies.translate('copy.scan.units'),
    });
  };
  const supportMessage = (): string => mesh?.['reason'] === 'FULL_RESOLUTION_SUPPORT_REQUIRED'
    ? dependencies.translate('app.renderCleaningReview.supporting.faces.cannot.be.verified.sufficiently.after.simplification')
    : '';
  const confidence = dependencies.confidenceLabel();
  dependencies.bindText(dependencies.element('clean-review'), () => ready
    ? dependencies.translate('app.renderCleaningReview.before.original.scan.after.estimated.added.faces.from', {
      p1: finiteCount(mesh?.['added_face_count']), p2: confidence, p3: simplification(),
    })
    : !data['repair_available']
      ? dependencies.translate('app.renderCleaningReview.an.axis.was.proposed.but.the.scan.shows', { p1: confidence })
        + dependencies.translate('app.renderCleaningReview.the.original.scan.is.preserved')
      : dependencies.translate('app.renderCleaningReview.before.original.scan.after.rotary.repair.proposal.axis', {
        p1: dependencies.formatVector(axis['origin']), p2: dependencies.coordinateUnitLabel(),
      }) + dependencies.translate('app.renderCleaningReview.direction.overall.four.part.match', {
        p1: dependencies.formatVector(axis['direction']),
        p2: Math.round(finiteCount(data['four_sector_similarity']) * 100),
      }) + dependencies.translate('app.renderCleaningReview.estimated.additions.points.not.a.measurement.orange.shows', {
        p1: finiteCount(data['added_count']), p2: arrayLength(data['added_preview']),
      }) + dependencies.translate('app.renderCleaningReview.unscanned.extent.this.proposal.cannot.create.cad.yet', {
        p1: confidence, p2: dependencies.unknownSummary(),
      }));
  dependencies.appendText(dependencies.element('clean-review'), supportMessage);
  const preview = ready && Array.isArray(mesh?.['added_preview'])
    ? mesh['added_preview']
    : Array.isArray(data['added_preview']) ? data['added_preview'] : [];
  dependencies.viewer()?.setProposalPreview?.(preview);
  dependencies.renderAxisProposal(data);
  const axisControls = dependencies.element('clean-axis-controls');
  if (axisControls) axisControls.hidden = false;
  const adjust = dependencies.element('clean-adjust');
  if (adjust) adjust.hidden = false;
  if (ready && afterPreview) {
    dependencies.viewer()?.setFixtureComparison?.(afterPreview);
    dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
      'app.renderCleaningReview.i.confirm.the.axis.and.proposed.added.faces',
    ));
    const comparison = dependencies.element('clean-comparison');
    if (comparison) comparison.hidden = false;
  }
  return true;
}

export function renderMirrorPlaneReview(result: unknown, dependencies: MirrorPlaneReviewDependencies): boolean {
  const data = record(result);
  const plane = record(data?.['plane']);
  if (!data || !plane) return false;
  const rawMesh = record(data['mesh_review']);
  const mesh = rawMesh && (rawMesh['status'] === 'PREVIEW_ONLY' || rawMesh['status'] === 'REVIEW_REQUIRED')
    ? rawMesh
    : null;
  const afterPreview = record(mesh?.['after_preview']);
  const ready = mesh?.['status'] === 'REVIEW_REQUIRED' && Boolean(afterPreview && mesh['mask_sha256']);
  const deviation = record(mesh?.['simplification_deviation']);
  const difference = deviation?.['max_mm'] ?? deviation?.['max_source_units'];
  const simplification = (): string => {
    if (typeof difference !== 'number' || !Number.isFinite(difference) || !mesh) return '';
    return dependencies.translate('app.renderCleaningReview.the.mesh.was.simplified.from.faces.estimated.maximum', {
      p1: finiteCount(mesh['original_face_count']),
      p2: difference.toLocaleString(dependencies.locale(), { maximumSignificantDigits: 4 }),
      p3: deviation?.['max_mm'] !== undefined ? 'mm' : dependencies.translate('copy.scan.units'),
    });
  };
  const originalSupport = (): string => {
    const ratio = mesh?.['original_support_ratio'];
    return deviation && typeof ratio === 'number' && Number.isFinite(ratio)
      ? dependencies.translate('app.renderCleaningReview.match.with.original.scan', { p1: Math.round(ratio * 100) })
      : '';
  };
  const overlap = finiteCount(mesh?.['original_overlap_face_count']);
  const originalOverlap = (): string => overlap > 0
    ? dependencies.translate('app.renderCleaningReview.faces.were.not.added.because.they.might.overlap', { p1: overlap })
    : '';
  const point = plane['point'];
  const normal = plane['normal'];
  dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
    'app.renderCleaningReview.before.original.scan.after.proposed.reflection.across.a',
    { p1: dependencies.coordinateUnitLabel(), p2: dependencies.formatVector(point) },
  ) + dependencies.translate('app.renderCleaningReview.normal.added.geometry.is.estimated.not.scanned.data', {
    p1: dependencies.formatVector(normal),
  }) + (mesh
    ? dependencies.translate('app.renderCleaningReview.proposed.faces.a.sample.is.shown.in.orange', {
      p1: finiteCount(mesh['added_face_count']), p2: Math.round(finiteCount(mesh['support_ratio']) * 100),
    })
    : dependencies.translate('app.renderCleaningReview.orange.shows.a.sample.of.points', {
      p1: arrayLength(data['added_preview']),
    })) + dependencies.translate('app.renderCleaningReview.unscanned.extent', {
    p1: mesh ? '' : `${dependencies.confidenceLabel()}. `,
    p2: dependencies.unknownSummary(),
  }) + (ready
    ? dependencies.translate('app.renderCleaningReview.reflection.adds.an.estimate.it.does.not.replace')
    : dependencies.translate('app.renderCleaningReview.this.proposal.cannot.create.cad.yet'))
    + originalSupport() + simplification() + originalOverlap()
    + (rawMesh?.['status'] === 'UNAVAILABLE'
      ? dependencies.translate('app.renderCleaningReview.the.face.preview.could.not.be.prepared.safely')
      : ''));
  const addedPreview = Array.isArray(mesh?.['added_preview'])
    ? mesh['added_preview']
    : Array.isArray(data['added_preview']) ? data['added_preview'] : [];
  dependencies.viewer()?.setProposalPreview?.(addedPreview);
  if (ready && afterPreview) {
    dependencies.viewer()?.setFixtureComparison?.(afterPreview);
    dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
      'app.renderCleaningReview.i.confirm.the.plane.and.additions.from.the',
    ));
    const comparison = dependencies.element('clean-comparison');
    if (comparison) comparison.hidden = false;
  }
  dependencies.setBasePlane(point, normal);
  const pointValues = Array.isArray(point) ? point : [];
  const normalValues = Array.isArray(normal) ? normal : [];
  ['px', 'py', 'pz'].forEach((axis, index) => dependencies.setPlaneControl(axis, pointValues[index]));
  ['nx', 'ny', 'nz'].forEach((axis, index) => dependencies.setPlaneControl(axis, normalValues[index]));
  const adjust = dependencies.element('clean-adjust');
  if (adjust) adjust.hidden = false;
  return true;
}

export function renderMirrorCrossReview(result: unknown, dependencies: MirrorCrossReviewDependencies): boolean {
  const data = record(result);
  if (data?.['kind'] !== 'MIRROR_CROSS' || !data['cross']) return false;
  const mesh = record(data['mesh_review']);
  const afterPreview = record(mesh?.['after_preview']);
  const ready = mesh?.['status'] === 'REVIEW_REQUIRED' && Boolean(afterPreview && mesh['mask_sha256']);
  const deviation = record(mesh?.['simplification_deviation']);
  const difference = deviation?.['max_mm'] ?? deviation?.['max_source_units'];
  const simplification = (): string => {
    if (typeof difference !== 'number' || !Number.isFinite(difference)) return '';
    return dependencies.translate('app.renderCleaningReview.the.mesh.was.simplified.from.faces.the.maximum', {
      p1: finiteCount(mesh?.['original_face_count']),
      p2: difference.toLocaleString(dependencies.locale(), { maximumSignificantDigits: 4 }),
      p3: deviation?.['max_mm'] !== undefined ? 'mm' : dependencies.translate('copy.scan.units'),
    });
  };
  dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
    'app.renderCleaningReview.four.part.comparison.using.two.perpendicular.mirror.planes',
    { p1: dependencies.confidenceLabel() },
  ) + (ready
    ? dependencies.translate('app.renderCleaningReview.before.original.scan.after.estimated.additional.faces.from', {
      p1: finiteCount(mesh?.['added_face_count']),
    })
    : dependencies.translate('app.renderCleaningReview.this.result.is.approximate.the.proposal.cannot.create')) + simplification());
  dependencies.renderCrossProposal(data);
  const axisControls = dependencies.element('clean-axis-controls');
  if (axisControls) axisControls.hidden = false;
  const adjust = dependencies.element('clean-adjust');
  if (adjust) adjust.hidden = false;
  if (ready && afterPreview) {
    dependencies.viewer()?.setFixtureComparison?.(afterPreview);
    dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
      'app.renderCleaningReview.i.confirm.both.planes.and.the.proposed.added',
    ));
    const comparison = dependencies.element('clean-comparison');
    if (comparison) comparison.hidden = false;
  }
  return true;
}

export function renderFixtureRemovalReview(result: unknown, dependencies: FixtureRemovalReviewDependencies): boolean {
  const data = record(result);
  if (data?.['kind'] !== 'FIXTURE_REMOVAL') return false;
  const mesh = record(data['mesh_review']);
  const afterPreview = record(mesh?.['after_preview']);
  dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
    'app.renderCleaningReview.create.a.candidate.from.the.displayed.face.proposal',
  ));
  dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
    'app.renderCleaningReview.in.the.approximate.sample.points.match.the.stand',
    { p1: finiteCount(data['removed_count']), p2: dependencies.confidenceLabel() },
  ) + dependencies.translate(
    'app.renderCleaningReview.protected.points.a.match.alone.does.not.prove',
    { p1: finiteCount(data['protected_count']), p2: dependencies.unknownSummary() },
  ) + dependencies.fixtureMeshReviewLabel(data['mesh_review']));
  dependencies.clearMaskControls();
  const preview = Array.isArray(data['removed_preview']) ? data['removed_preview'] : [];
  dependencies.viewer()?.setProposalPreview?.(preview.flatMap(item => {
    const point = record(item)?.['point'];
    return Array.isArray(point) ? [point] : [];
  }));
  if (afterPreview) {
    dependencies.viewer()?.setFixtureComparison?.(afterPreview);
    const comparison = dependencies.element('clean-comparison');
    if (comparison) comparison.hidden = false;
  }
  if (!afterPreview || !mesh?.['mask_sha256']) {
    dependencies.appendText(dependencies.element('clean-review'), () => dependencies.translate(
      'app.renderCleaningReview.this.proposal.cannot.create.a.cad.model.yet',
    ));
  }
  const adjust = dependencies.element('clean-adjust');
  if (adjust) adjust.hidden = !data['workflow_id'];
  return true;
}

export function renderManualMeshReview(result: unknown, dependencies: ManualMeshReviewDependencies): boolean {
  const data = record(result);
  if (!data || (data['kind'] !== 'MANUAL_FIXTURE_CUT' && data['kind'] !== 'MANUAL_FIXTURE_REGION')) return false;
  const mesh = record(data['mesh_review']);
  const viewer = dependencies.viewer();
  if (!mesh) {
    viewer?.setProposalPreview?.([]);
    viewer?.setUncertaintyPreview?.([]);
    dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
      'app.renderCleaningReview.this.proposal.cannot.create.a.cad.model.yet',
    ));
    const confirmation = dependencies.element('clean-confirm-wrap');
    if (confirmation) confirmation.hidden = true;
    const accept = dependencies.element('clean-accept');
    if (accept) (accept as HTMLButtonElement).disabled = true;
    return true;
  }
  const array = (value: unknown): unknown[] => Array.isArray(value) ? value : [];

  if (data['kind'] === 'MANUAL_FIXTURE_CUT') {
    const afterPreview = record(mesh['after_preview']);
    const deviation = record(afterPreview?.['deviation']);
    const deviationText = (): string => {
      const maximum = deviation?.['max_mm'];
      return typeof maximum === 'number' && Number.isFinite(maximum)
        ? dependencies.translate('app.renderCleaningReview.the.mesh.is.simplified.the.maximum.sampled.deviation', {
          p1: maximum.toLocaleString(dependencies.locale(), { maximumSignificantDigits: 4 }),
        })
        : '';
    };
    const preservedText = (): string => mesh['remaining_geometry_preserved']
      ? dependencies.translate('app.renderCleaningReview.simplification.would.exceed.the.safe.limit.so.all')
      : '';
    dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
      'app.renderCleaningReview.orange.shows.a.sample.of.marked.faces.this',
      { p1: finiteCount(mesh['removed_face_count']) },
    ) + dependencies.translate(
      'app.renderCleaningReview.faces.near.the.boundary.are.preserved.the.occluded',
      {
        p1: finiteCount(mesh['uncertain_face_count']),
        p2: deviationText(),
        p3: preservedText(),
      },
    ) + dependencies.translate('app.renderCleaningReview.are.the.orange.faces.only.the.lower.fixture'));
    viewer?.setProposalPreview?.(array(mesh['removed_preview']), () => dependencies.translate(
      'app.renderCleaningReview.orange.faces.proposed.for.removal.yellow.uncertain.boundary',
    ));
    viewer?.setUncertaintyPreview?.(array(mesh['uncertain_preview']));
    dependencies.updateManualCutGizmo();
    if (afterPreview && mesh['mask_sha256']) {
      viewer?.setFixtureComparison?.(afterPreview);
      const comparison = dependencies.element('clean-comparison');
      if (comparison) comparison.hidden = false;
      dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
        'app.renderCleaningReview.i.confirm.the.orange.faces.belong.only.to',
      ));
    }
    const adjust = dependencies.element('clean-adjust');
    if (adjust) adjust.hidden = false;
    return true;
  }

  const afterPreview = record(mesh['after_preview']);
  const ready = mesh['status'] === 'REVIEW_REQUIRED' && Boolean(afterPreview && mesh['mask_sha256']);
  const deviation = record(mesh['deviation']);
  const deviationText = (): string => {
    const maximum = deviation?.['max_mm'];
    return typeof maximum === 'number' && Number.isFinite(maximum)
      ? dependencies.translate('app.renderCleaningReview.the.mesh.was.simplified.estimated.maximum.sampled.deviation', {
        p1: maximum.toLocaleString(dependencies.locale(), { maximumSignificantDigits: 4 }),
      })
      : '';
  };
  const preservedText = (): string => mesh['remaining_geometry_preserved']
    ? dependencies.translate('app.renderCleaningReview.simplification.would.exceed.the.safe.limit.so.all.9601a8')
    : '';
  dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
    'app.renderCleaningReview.before.original.scan.orange.faces.proposed.for.removal',
    {
      p1: finiteCount(mesh['removed_face_count']),
      p2: finiteCount(mesh['uncertain_face_count']),
      p3: finiteCount(mesh['protected_face_count']),
      p4: dependencies.confidenceLabel(),
      p5: deviationText(),
      p6: preservedText(),
    },
  ));
  viewer?.setProposalPreview?.(array(mesh['removed_preview']));
  viewer?.setUncertaintyPreview?.(array(mesh['uncertain_preview']));
  if (ready && afterPreview) {
    viewer?.setFixtureComparison?.(afterPreview);
    const comparison = dependencies.element('clean-comparison');
    if (comparison) comparison.hidden = false;
    dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
      'app.renderCleaningReview.i.confirm.the.faces.marked.for.removal.protected',
    ));
  }
  const confirmation = dependencies.element('clean-confirm-wrap');
  if (confirmation) confirmation.hidden = !ready;
  const adjust = dependencies.element('clean-adjust');
  if (adjust) adjust.hidden = !data['workflow_id'];
  return true;
}

export function renderCleaningFailureSummary(result: unknown, dependencies: CleaningFailureSummaryDependencies): boolean {
  const data = record(result);
  if (!data) return false;
  if (data['reason'] === 'AUTO_FIT_HIDES_MISSING_SECTORS') {
    const preview = Array.isArray(data['added_preview']) ? data['added_preview'] : [];
    dependencies.viewer()?.setProposalPreview?.(preview);
    dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
      'app.renderCleaningReview.before.original.scan.orange.estimated.added.points.from',
      { p1: finiteCount(data['added_count']) },
    ) + dependencies.translate(
      'app.renderCleaningReview.automatic.translation.would.hide.this.area.is.the',
      { p1: dependencies.confidenceLabel() },
    ));
    return true;
  }
  if (data['kind'] !== 'MANUAL_FIXTURE_CUT') return false;
  const messages: Readonly<Record<string, string>> = {
    NO_FACES_SELECTED: 'app.renderCleaningReview.no.faces.beyond.the.boundary.would.be.removed',
    CUT_REMOVES_ALL_FACES: 'app.renderCleaningReview.the.boundary.would.select.the.entire.scan.move',
    CALIBRATION_REQUIRED: 'app.renderCleaningReview.confirm.scan.units.first',
    CALIBRATION_CHANGED: 'app.renderCleaningReview.scale.changed.create.a.new.proposal',
    MESH_REQUIRED: 'app.renderCleaningReview.use.an.stl.or.obj.scan.for.this',
    NONMANIFOLD_MESH: 'app.renderCleaningReview.the.mesh.has.ambiguous.connections.rescan.those.areas',
  };
  const reason = typeof data['reason'] === 'string' ? data['reason'] : '';
  const key = messages[reason] ?? 'app.renderCleaningReview.the.proposal.could.not.be.prepared.check.the';
  dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(key));
  return true;
}

export function renderLimitedCutPreview(result: unknown, dependencies: LimitedCutPreviewDependencies): boolean {
  const data = record(result);
  const mesh = record(data?.['mesh_review']);
  const afterPreview = record(mesh?.['after_preview']);
  if (data?.['kind'] !== 'MANUAL_FIXTURE_CUT' || !mesh || !afterPreview) return false;
  const deviation = record(afterPreview['deviation']);
  const formatMm = (value: unknown): string | null => typeof value === 'number' && Number.isFinite(value)
    ? `${value.toLocaleString(dependencies.locale(), { maximumSignificantDigits: 4 })} mm`
    : null;
  const deviationText = (): string => {
    const maximum = deviation?.['max_mm'];
    if (typeof maximum !== 'number' || !Number.isFinite(maximum)) return '';
    return dependencies.translate('app.renderCleaningReview.sample.deviation.estimated.limit.this.is.not.calibrated', {
      p1: formatMm(maximum),
      p2: formatMm(deviation?.['allowed_deviation_mm']),
    });
  };
  const array = (value: unknown): unknown[] => Array.isArray(value) ? value : [];
  const rawRemoved = mesh['removed_preview'] || data['removed_preview'];
  const rawUncertain = mesh['uncertain_preview'] || data['uncertain_preview'];
  const viewer = dependencies.viewer();
  viewer?.setUnknownRegions?.(array(data['unknown_regions']));
  viewer?.setProposalPreview?.(array(rawRemoved), () => dependencies.translate(
    'app.renderCleaningReview.orange.faces.proposed.for.removal.the.preview.exceeds',
  ));
  viewer?.setUncertaintyPreview?.(array(rawUncertain));
  viewer?.setFixtureComparison?.(afterPreview);
  (dependencies.element('clean-comparison') as HTMLElement).hidden = false;
  dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
    'app.renderCleaningReview.the.cut.preview.exceeds.the.deviation.limit.cad',
  ));
  dependencies.bindText(dependencies.element('clean-review'), () => [dependencies.cleaningGuidance(), deviationText()].filter(Boolean).join(' '));
  (dependencies.element('clean-confirm-wrap') as HTMLElement).hidden = true;
  (dependencies.element('clean-accept') as HTMLButtonElement).disabled = true;
  (dependencies.element('clean-adjust') as HTMLElement).hidden = !data['workflow_id'];
  (dependencies.element('clean-axis-controls') as HTMLElement).hidden = true;
  return true;
}

type Point3 = [number, number, number];

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function point3(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);
}

function finiteCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

function arrayLength(value: unknown): number {
  return Array.isArray(value) ? value.length : 0;
}

export function renderStatisticalOutlierReview(result: unknown, dependencies: StatisticalOutlierReviewDependencies): boolean {
  const data = record(result);
  if (data?.['kind'] !== 'STATISTICAL_OUTLIER_REMOVAL') return false;
  const removedPreview = Array.isArray(data['removed_preview']) ? data['removed_preview'] : [];
  const removed = removedPreview.flatMap((item): Point3[] => {
    const point = record(item)?.['point'];
    return point3(point) ? [point] : [];
  });
  const viewer = dependencies.viewer();
  viewer?.setProposalPreview?.(removed, () => dependencies.translate(
    'app.renderCleaningReview.orange.statistical.outliers.marked.for.review.only',
  ));

  const displayPoints = Array.isArray(data['display_points']) ? data['display_points'] : null;
  const reviewable = data['status'] === 'REVIEW_REQUIRED' && displayPoints !== null && displayPoints.length > 0;
  if (reviewable) {
    viewer?.setFixtureComparison?.({ display_points: displayPoints, new_boundary_preview: [] });
    viewer?.showFixtureComparison?.('after');
    (dependencies.element('clean-comparison') as HTMLElement).hidden = false;
    dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
      'app.renderCleaningReview.after.sampled.preview.without.the.orange.points.the',
    ));
    dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(
      'app.renderCleaningReview.before.original.scan.after.preview.without.statistical.outliers',
      {
        p1: finiteCount(data['removed_count']),
        p2: removed.length,
        p3: finiteCount(data['protected_point_count']),
      },
    ));
    const hasWorkflow = typeof data['workflow_id'] === 'string' && data['workflow_id'].length > 0
      && typeof data['proposal_sha256'] === 'string' && data['proposal_sha256'].length > 0;
    dependencies.bindText(dependencies.element('clean-face-label'), () => dependencies.translate(
      'app.renderCleaningReview.i.confirm.the.orange.points.are.noise.not',
    ));
    dependencies.bindText(dependencies.element('clean-accept'), () => dependencies.translate(
      'app.renderCleaningReview.save.a.new.cleaned.scan',
    ));
    (dependencies.element('clean-confirm-wrap') as HTMLElement).hidden = !hasWorkflow;
    (dependencies.element('clean-accept') as HTMLButtonElement).disabled = true;
  } else {
    (dependencies.element('clean-comparison') as HTMLElement).hidden = true;
    const key = data['reason'] === 'NO_OUTLIERS_DETECTED'
      ? 'app.renderCleaningReview.no.outliers.found.the.original.scan.is.preserved'
      : 'app.renderCleaningReview.the.proposal.marked.too.many.points.tighten.the';
    dependencies.bindText(dependencies.element('clean-review'), () => dependencies.translate(key));
    (dependencies.element('clean-confirm-wrap') as HTMLElement).hidden = true;
    (dependencies.element('clean-accept') as HTMLButtonElement).disabled = true;
  }
  (dependencies.element('clean-adjust') as HTMLElement).hidden = true;
  return true;
}
