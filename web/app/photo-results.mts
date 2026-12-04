type TranslationValues = Readonly<Record<string, string | number>>;
type Translate = (key: string, values?: TranslationValues) => string;
type TextBinder = (element: Element | null, render: () => string) => Element | null;

export interface PhotoResultsDependencies {
  document: Document;
  panel: (id: string) => HTMLElement | null;
  bindText: TextBinder;
  appendText: TextBinder;
  translate: Translate;
  photoPoseTitle: (result: unknown) => string;
  photoProjectionTitle: (result: unknown) => string;
  photoReviewHints: (result: unknown) => readonly string[];
}

export interface PhotoResultsRenderer {
  backendDetails: (result: unknown, details?: HTMLDetailsElement) => HTMLDetailsElement;
  photoAnnotationTypeLabel: (type: unknown) => string;
  renderPhotoCameraPoseResult: (result: unknown) => void;
  renderPhotoRegionProjectionResult: (result: unknown) => void;
}

type JsonRecord = Record<string, unknown>;
type PhotoRegionType = 'target_part' | 'fixture' | 'intentional_feature' | 'unknown';

const DETAIL_KEYS = [
  'status', 'reason', 'code', 'message', 'question', 'next_step', 'next_question', 'review_reasons',
  'review_reason_codes', 'uncertainty',
] as const;

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function finite(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
}

function arrayLength(value: unknown): number {
  return Array.isArray(value) ? value.length : 0;
}

function regionType(value: unknown): PhotoRegionType {
  return value === 'target_part' || value === 'fixture' || value === 'intentional_feature' || value === 'unknown'
    ? value
    : 'unknown';
}

export function createPhotoResultsRenderer(deps: PhotoResultsDependencies): PhotoResultsRenderer {
  function backendDetails(result: unknown, details = deps.document.createElement('details')): HTMLDetailsElement {
    details.className = 'wizard-details-panel';
    details.replaceChildren();
    const summary = deps.document.createElement('summary');
    deps.bindText(summary, () => deps.translate('workflow.serverDetails'));
    const content = deps.document.createElement('pre');
    const source = record(result);
    const evidence: JsonRecord = {};
    for (const key of DETAIL_KEYS) {
      const value = source?.[key];
      if (value !== null && value !== undefined) evidence[key] = value;
    }
    content.textContent = JSON.stringify(evidence, null, 2);
    details.append(summary, content);
    details.hidden = Object.keys(evidence).length === 0;
    return details;
  }

  function photoAnnotationTypeLabel(type: unknown): string {
    switch (type) {
      case 'target_part': return deps.translate('app.photoAnnotationTypeLabel.part.to.keep');
      case 'fixture': return deps.translate('app.photoAnnotationTypeLabel.fixture.or.stand');
      case 'intentional_feature': return deps.translate('app.photoAnnotationTypeLabel.intentional.detail');
      case 'unknown': return deps.translate('app.photoAnnotationTypeLabel.uncertain.area');
      default: return deps.translate('copy.region');
    }
  }

  function renderPhotoCameraPoseResult(result: unknown): void {
    const panel = deps.panel('photo-camera-pose-result');
    if (!panel) return;
    panel.replaceChildren();
    panel.hidden = false;
    const title = deps.document.createElement('strong');
    deps.bindText(title, () => deps.photoPoseTitle(result));
    panel.append(title);

    const source = record(result);
    const confidence = finite(source?.['confidence']);
    if (confidence !== undefined) {
      const line = deps.document.createElement('p');
      deps.bindText(line, () => deps.translate(
        'app.renderPhotoCameraPoseResult.estimated.proposal.confidence', { p1: Math.round(confidence * 100) },
      ));
      panel.append(line);
    }

    const reprojection = record(source?.['reprojection_error_px']);
    const rms = finite(reprojection?.['rms']);
    if (rms !== undefined) {
      const line = deps.document.createElement('p');
      deps.bindText(line, () => deps.translate(
        'app.renderPhotoCameraPoseResult.mean.distance.between.marked.points.and.the.estimate', { p1: rms.toFixed(1) },
      ));
      panel.append(line);
    }

    for (let index = 0; index < deps.photoReviewHints(result).length; index += 1) {
      const line = deps.document.createElement('p');
      deps.bindText(line, () => deps.photoReviewHints(result)[index] ?? '');
      panel.append(line);
    }
    const limitation = deps.document.createElement('p');
    deps.bindText(limitation, () => deps.translate(
      'app.renderPhotoCameraPoseResult.this.is.an.estimate.from.manually.selected.points',
    ));
    panel.append(limitation, backendDetails(result));
  }

  function renderPhotoRegionProjectionResult(result: unknown): void {
    const panel = deps.panel('photo-region-projection-result');
    if (!panel) return;
    panel.replaceChildren();
    panel.hidden = false;
    const title = deps.document.createElement('strong');
    deps.bindText(title, () => deps.photoProjectionTitle(result));
    panel.append(title, backendDetails(result));

    const source = record(result);
    const regions = Array.isArray(source?.['regions']) ? source['regions'] : [];
    for (const [index, rawRegion] of regions.entries()) {
      const region = record(rawRegion);
      if (!region) continue;
      const type = region['region_type'];
      const row = deps.document.createElement('p');
      row.className = `photo-projection-region photo-projection-${regionType(type)}`;
      const visible = finite(region['visible_face_count']) ?? arrayLength(region['visible_face_indices']);
      const occluded = finite(region['occluded_face_count']) ?? arrayLength(region['occluded_face_indices']);
      const uncertain = finite(region['ambiguous_face_count']) ?? arrayLength(region['ambiguous_face_indices']);
      deps.bindText(row, () => deps.translate(
        'app.renderPhotoRegionProjectionResult.visible.faces.occluded.uncertain',
        { p1: photoAnnotationTypeLabel(type), p2: index + 1, p3: visible, p4: occluded, p5: uncertain },
      ));

      if (region['visible_indices_truncated'] === true) {
        deps.appendText(row, () => deps.translate('app.renderPhotoRegionProjectionResult.the.visible.face.list.is.truncated'));
      }
      const partial = finite(region['partial_roi_or_image_face_uncertain']);
      if (partial !== undefined && partial > 0) {
        deps.appendText(row, () => deps.translate(
          'app.renderPhotoRegionProjectionResult.partly.captured.faces.uncertain', { p1: partial },
        ));
      }
      if (region['roi_is_convex'] === false) {
        deps.appendText(row, () => deps.translate(
          'app.renderPhotoRegionProjectionResult.the.region.is.not.convex.its.intersections.are',
        ));
      }
      const degenerate = finite(region['degenerate_projected_face_uncertain']);
      if (degenerate !== undefined && degenerate > 0) {
        deps.appendText(row, () => deps.translate(
          'app.renderPhotoRegionProjectionResult.no.confirmed.surface.in.the.image.uncertain', { p1: degenerate },
        ));
      }
      panel.append(row);
    }

    const summary = deps.document.createElement('p');
    const unknown = finite(source?.['unknown_regions']) ?? 0;
    const unprojectable = finite(source?.['unprojectable_face_count']) ?? 0;
    deps.bindText(summary, () => deps.translate(
      'app.renderPhotoRegionProjectionResult.unknown.photo.regions.faces.outside.the.image.or',
      { p1: unknown, p2: unprojectable },
    ));
    panel.append(summary);

    const limitation = deps.document.createElement('p');
    deps.bindText(limitation, () => source?.['geometry_changed'] === false
      ? deps.translate('app.renderPhotoRegionProjectionResult.review.projection.only.unknown.regions.remain.unknown.the')
      : deps.translate('app.renderPhotoRegionProjectionResult.the.review.projection.does.not.modify.the.scan'));
    panel.append(limitation);
  }

  return { backendDetails, photoAnnotationTypeLabel, renderPhotoCameraPoseResult, renderPhotoRegionProjectionResult };
}
