import { localizedError, t } from './i18n.mjs';
import type { ApiClient } from './api-client.mjs';

type DataRecord = Record<string, unknown>;
type Project = DataRecord & { id: string; name: string; revision: number };
type UploadedAsset = DataRecord & { asset_id: string; original_name: string; revision: number };
type SharedScale = { source_asset_id: string; scale_mm_per_source_unit: number; reference_id: string };

export interface MultiscanUploaderDependencies {
  api: ApiClient;
  element(id: string): HTMLElement | null;
  bindText(element: Element | null, render: () => string): Element | null;
  translateOption(render: () => string, value: string): HTMLOptionElement;
  getProject(): Project | null;
  setProject(project: Project): void;
  projectSelectionGeneration(): number;
  nextUploadGeneration(): number;
  currentUploadGeneration(): number;
  revision(): number;
  updateRevision(revision: number): void;
  showProgress(generation: number): void;
  clearProgress(generation: number): void;
  setPendingAssetIds(ids: string[]): void;
  setPendingCalibratedIds(ids: Set<string>): void;
  selectAsset(asset: DataRecord): void;
  setWizardStep(step: number): void;
  updateWizardRunAvailability(): void;
  setPreview(preview: unknown): void;
  originalScanAssetIds(assets: unknown, workflows: unknown): string[];
  confirmedCommonScanScale(assets: unknown, scanIds: unknown, sourceAssetId: unknown): SharedScale | null;
  onProjectCreated(project: Project, revision: number): void;
  report(render: () => string): void;
  run(action: () => unknown | Promise<unknown>, shouldReport?: () => boolean): Promise<void>;
}

function record(value: unknown): DataRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as DataRecord
    : null;
}

function records(value: unknown): DataRecord[] {
  return Array.isArray(value) ? value.map(record).filter((item): item is DataRecord => item !== null) : [];
}

function requiredString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0;
}

function uploadedAsset(value: unknown): UploadedAsset | null {
  const asset = record(value);
  return asset && requiredString(asset['asset_id']) && requiredString(asset['original_name'])
    && typeof asset['revision'] === 'number' && Number.isInteger(asset['revision'])
    ? asset as UploadedAsset : null;
}

function project(value: unknown): Project | null {
  const item = record(value);
  return item && requiredString(item['id']) && typeof item['name'] === 'string'
    && typeof item['revision'] === 'number' && Number.isInteger(item['revision'])
    ? item as Project : null;
}

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function input(element: HTMLElement | null): element is HTMLInputElement {
  return element?.tagName === 'INPUT';
}

function select(element: HTMLElement | null): element is HTMLSelectElement {
  return element?.tagName === 'SELECT';
}

export function createMultiscanUploader(deps: MultiscanUploaderDependencies): (files: readonly File[]) => void {
  return files => {
    const generation = deps.nextUploadGeneration();
    const selectionGeneration = deps.projectSelectionGeneration();
    const scaleCheckbox = deps.element('wizard-multiscan-scale-confirm');
    const shareScaleConfirmed = input(scaleCheckbox) && scaleCheckbox.checked;
    let projectId = deps.getProject()?.id ?? null;
    let uploadRevision = deps.revision();
    const stillSelected = () => generation === deps.currentUploadGeneration()
      && selectionGeneration === deps.projectSelectionGeneration()
      && (!projectId || deps.getProject()?.id === projectId);
    const review = deps.element('wizard-multiscan-review');
    if (review) review.hidden = true;

    void deps.run(async () => {
      const firstFile = files[0];
      if (!firstFile) return;
      let serverVersion: DataRecord;
      try {
        const response = record(await deps.api('/version'));
        if (!response) throw new Error('Invalid server version response.');
        serverVersion = response;
      } catch (error: unknown) {
        if (!stillSelected()) return;
        const status = record(error)?.['status'];
        deps.report(() => status === 404
          ? t('app.uploadMultipleScans.the.running.server.does.not.support.multiple.scan')
          : t('app.uploadMultipleScans.the.server.version.could.not.be.verified.no'));
        return;
      }
      if (!stillSelected()) return;
      if (record(serverVersion['capabilities'])?.['multiscan_registration'] !== true) {
        deps.report(() => t('app.uploadMultipleScans.this.scan2cad.server.cannot.align.multiple.scans.no'));
        return;
      }
      deps.showProgress(generation);
      if (!deps.getProject()) {
        const name = t('copy.project') + firstFile.name.replace(/\.[^/.]+$/, '');
        const created = project(await deps.api('/projects', 'POST', { name }));
        if (!created) throw localizedError(() => t('copy.file.error'));
        if (selectionGeneration !== deps.projectSelectionGeneration()) return;
        projectId = created.id;
        uploadRevision = created.revision;
        deps.setProject(created);
        deps.onProjectCreated(created, uploadRevision);
      }
      projectId = projectId ?? deps.getProject()?.id ?? null;
      if (!projectId) throw localizedError(() => t('copy.file.error'));

      const existingAssetsValue = await deps.api(`/projects/${projectId}/assets`);
      if (!stillSelected()) return;
      if (!Array.isArray(existingAssetsValue)) throw localizedError(() => t('copy.file.error'));
      const existingWorkflows = await deps.api(`/projects/${projectId}/workflows`);
      const ids = deps.originalScanAssetIds(existingAssetsValue, existingWorkflows);
      const previousScanIds = [...ids];
      const firstBatch = ids.length === 0;
      if (ids.length + files.length > 8) {
        throw localizedError(() => t('app.uploadMultipleScans.a.project.can.contain.up.to.8.scans', { p1: ids.length }));
      }
      const existingAssets = records(existingAssetsValue);
      const uploadedAssets: UploadedAsset[] = [];
      const describeIntake = (asset: UploadedAsset): string => {
        const metadata = record(asset['intake_metadata']) ?? {};
        const triangles = () => metadata['triangle_count_status'] === 'AVAILABLE' && finite(metadata['triangle_count'])
          ? t('app.uploadScanFile.triangles', { p1: metadata['triangle_count'] })
          : t('app.uploadScanFile.triangle.count.unknown');
        const size = () => finite(metadata['file_size_bytes'])
          ? `${metadata['file_size_bytes']} B` : t('app.describeIntake.size.unknown');
        const points = () => finite(metadata['point_count'])
          ? t('app.describeIntake.points', { p1: metadata['point_count'] }) : t('app.describeIntake.point.count.unknown');
        const warnings = Array.isArray(metadata['warnings']) ? metadata['warnings'] : [];
        const warning = () => warnings.some(item => String(item).includes('UNITS_NOT_DECLARED'))
          ? t('app.describeIntake.units.unknown') : '';
        return t('copy.units', {
          p1: typeof metadata['file_type'] === 'string' ? metadata['file_type'] : 'SCAN',
          p2: size(), p3: points(), p4: triangles(),
          p5: typeof metadata['units'] === 'string' ? metadata['units'] : 'UNKNOWN', p6: warning(),
        });
      };

      for (let index = 0; index < files.length; index += 1) {
        const file = files[index];
        if (!file) continue;
        if (stillSelected() && deps.element('wizard-upload-filename')) {
          deps.bindText(deps.element('wizard-upload-filename'), () => t(
            'app.uploadMultipleScans.uploading.scan.of', { p1: index + 1, p2: files.length, p3: file.name },
          ));
        }
        if (stillSelected() && deps.element('wizard-upload-percent')) {
          deps.bindText(deps.element('wizard-upload-percent'), () => t(
            'app.uploadMultipleScans.scan.of.complete', { p1: index, p2: files.length },
          ));
        }
        const progress = deps.element('wizard-upload-bar');
        if (stillSelected() && progress) progress.removeAttribute('value');
        const uploaded = uploadedAsset(await deps.api(
          `/projects/${projectId}/upload?expected_revision=${uploadRevision}&filename=${encodeURIComponent(file.name)}`,
          'POST', file.slice(), true,
        ));
        if (!uploaded) throw localizedError(() => t('copy.file.error'));
        uploadRevision = uploaded.revision;
        if (stillSelected() && progress) (progress as HTMLProgressElement).value = Math.round((index + 1) / files.length * 100);
        if (stillSelected() && deps.element('wizard-upload-percent')) {
          deps.bindText(deps.element('wizard-upload-percent'), () => t(
            'app.uploadMultipleScans.scan.of.complete', { p1: index + 1, p2: files.length },
          ));
        }
        if (stillSelected()) deps.updateRevision(uploaded.revision);
        ids.push(uploaded.asset_id);
        uploadedAssets.push(uploaded);
        const assetList = deps.element('asset-list');
        if (stillSelected() && select(assetList)
            && !Array.from(assetList.options).some(option => option.value === uploaded.asset_id)) {
          assetList.add(deps.translateOption(() => uploaded.original_name, uploaded.asset_id));
        }
      }

      const allAssets = [...existingAssets, ...uploadedAssets];
      let sharedScaleMessage = () => '';
      const shareScale = deps.element('wizard-multiscan-scale-confirm');
      if (firstBatch) {
        if (stillSelected() && input(shareScale)) shareScale.checked = false;
        sharedScaleMessage = () => t('app.uploadMultipleScans.the.first.scans.have.no.saved.scale.confirm');
      } else if (shareScaleConfirmed) {
        const sourceAssetId = previousScanIds.find(id => allAssets.some(asset => asset['asset_id'] === id
          && asset['source_kind'] === 'SCAN' && asset['calibrated'] === true));
        const commonScale = sourceAssetId
          ? deps.confirmedCommonScanScale(allAssets, previousScanIds, sourceAssetId) : null;
        const targetAssetIds = uploadedAssets.filter(asset => asset['calibrated'] !== true).map(asset => asset.asset_id);
        if (commonScale && targetAssetIds.length) {
          const result = record(await deps.api(`/projects/${projectId}/calibrate/shared`, 'POST', {
            expected_revision: uploadRevision, source_asset_id: commonScale.source_asset_id,
            target_asset_ids: targetAssetIds, user_confirmed: true,
            confirmation_method: 'USER_CONFIRMED_SAME_SCALE_AS',
          }));
          if (!result || !Number.isInteger(result['revision']) || result['method'] !== 'USER_CONFIRMED_SAME_SCALE_AS') {
            throw localizedError(() => t('app.uploadMultipleScans.a.shared.scale.could.not.be.confirmed.safely'));
          }
          uploadRevision = result['revision'] as number;
          if (stillSelected()) deps.updateRevision(uploadRevision);
          for (const asset of allAssets.filter(item => targetAssetIds.includes(String(item['asset_id'])))) {
            asset['calibrated'] = true;
            asset['scale_mm_per_source_unit'] = result['scale_mm_per_source_unit'];
            asset['scale_reference_id'] = result['reference_id'];
          }
          sharedScaleMessage = () => t('app.uploadMultipleScans.new.scans.inherited.the.scale.from.confirmed.scan', {
            p1: commonScale.source_asset_id,
          });
        } else if (!commonScale) {
          sharedScaleMessage = () => t('app.uploadMultipleScans.a.shared.scale.could.not.be.verified.safely');
        } else {
          sharedScaleMessage = () => t('app.uploadMultipleScans.the.new.scans.declare.their.scale.in.the');
        }
        if (stillSelected() && input(shareScale)) shareScale.checked = false;
      }
      if (!stillSelected()) return;
      deps.setPendingAssetIds([...ids]);
      const calibratedIds = new Set(ids.filter(id => allAssets.some(asset => asset['asset_id'] === id && asset['calibrated'])));
      deps.setPendingCalibratedIds(calibratedIds);
      const firstNeedsCalibration = ids.find(id => !calibratedIds.has(id));
      const selectedAsset = allAssets.find(asset => asset['asset_id'] === (firstNeedsCalibration || ids[0]));
      if (selectedAsset) {
        deps.selectAsset(selectedAsset);
        const assetList = deps.element('asset-list');
        if (select(assetList) && typeof selectedAsset['asset_id'] === 'string') {
          assetList.value = selectedAsset['asset_id'];
        }
      }
      if (firstBatch) {
        const firstUploaded = uploadedAssets[0];
        if (!firstUploaded) throw localizedError(() => t('copy.file.error'));
        const preview = await deps.api(`/projects/${projectId}/assets/${firstUploaded.asset_id}/preview?max_points=5000`);
        if (!stillSelected()) return;
        deps.setPreview(preview);
        deps.setWizardStep(2);
        deps.updateWizardRunAvailability();
        const intake = uploadedAssets.map((asset, index) => `${index + 1}. ${describeIntake(asset)}`).join('\n');
        deps.report(() => t('app.uploadMultipleScans.uploaded.scans.choose.their.units.then.review.overlap', {
          p1: files.length, p2: intake, p3: sharedScaleMessage(),
        }));
        return;
      }
      deps.setWizardStep(2);
      deps.updateWizardRunAvailability();
      deps.report(() => t('app.uploadMultipleScans.added.scans.existing.calibrations.remain.saved', {
        p1: files.length,
        p2: sharedScaleMessage() || t('app.uploadMultipleScans.calibrate.each.new.scan.separately'),
      }));
    }, stillSelected).finally(() => deps.clearProgress(generation));
  };
}
