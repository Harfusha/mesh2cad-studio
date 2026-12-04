export type PhotoImagePoint = [number, number];
export type PhotoScanPoint = [number, number, number];

export interface PhotoAnnotationCorrespondence {
  image_point: PhotoImagePoint;
  scan_point_mm: PhotoScanPoint;
}

export interface PhotoAnnotationEventState {
  image: HTMLImageElement | null;
  points: PhotoImagePoint[];
  correspondences: PhotoAnnotationCorrespondence[];
}

export interface PhotoAnnotationEventControls {
  canvas: HTMLCanvasElement;
  inputMode: HTMLSelectElement;
  cancelPoint: HTMLButtonElement;
  correspondenceControls: HTMLElement;
  asset: HTMLSelectElement;
  coordinates: { x: HTMLInputElement; y: HTMLInputElement; z: HTMLInputElement };
  pointStatus: HTMLElement;
  pickPoint: HTMLButtonElement;
  undo: HTMLButtonElement;
  clear: HTMLButtonElement;
  save: HTMLButtonElement;
  estimate: HTMLButtonElement;
  confirm: HTMLButtonElement;
  project: HTMLButtonElement;
}

export interface PhotoAnnotationEventsInput {
  controls: PhotoAnnotationEventControls;
  state: PhotoAnnotationEventState;
  currentAssetId: () => string | null;
  pointPicked: { get: () => boolean; set: (picked: boolean) => void };
  viewer: {
    cancelPointSelection: () => void;
    startPointSelection?: (callback: (point: unknown) => boolean) => boolean;
  } | undefined;
  draw: () => void;
  setStatus: (message: string) => void;
  bindText: (element: Element | null, render: () => string) => unknown;
  bindAttribute: (element: Element | null, name: string, render: () => string) => unknown;
  translate: (key: string, params?: Record<string, string | number | null | undefined>) => string;
  save: () => void;
  estimate: () => void;
  confirm: () => void;
  project: () => void;
}

const axes = ['x', 'y', 'z'] as const;

function finiteScanPoint(value: unknown): value is PhotoScanPoint {
  return Array.isArray(value) && value.length === 3
    && value.every((coordinate: unknown) => typeof coordinate === 'number' && Number.isFinite(coordinate));
}

export function bindPhotoAnnotationEvents(input: PhotoAnnotationEventsInput): void {
  const { controls, state } = input;
  const { canvas } = controls;
  if (canvas.dataset['bound']) return;
  canvas.dataset['bound'] = 'true';

  canvas.addEventListener('click', event => {
    if (!state.image) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const imagePoint: PhotoImagePoint = [
      Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)),
      Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height)),
    ];
    if (controls.inputMode.value === 'correspondence') {
      const assetId = controls.asset.value;
      const values = axes.map(axis => controls.coordinates[axis].value.trim());
      const scanPoint: PhotoScanPoint = [Number(values[0]), Number(values[1]), Number(values[2])];
      if (!assetId) {
        input.setStatus(input.translate('app.loadPhotoAnnotationEditor.choose.a.calibrated.scan.first'));
        return;
      }
      if (values.some(value => !value) || !finiteScanPoint(scanPoint)) {
        input.setStatus(input.translate('app.loadPhotoAnnotationEditor.enter.valid.x.y.and.z.coordinates.in'));
        return;
      }
      if (state.correspondences.length >= 64) {
        input.setStatus(input.translate('app.loadPhotoAnnotationEditor.you.can.save.up.to.64.matching.points'));
        return;
      }
      if (state.correspondences.some(item => item.scan_point_mm.every((value, index) => value === scanPoint[index]))) {
        input.setStatus(input.translate('app.loadPhotoAnnotationEditor.each.scan.point.must.be.unique'));
        return;
      }
      const usedPickedScanPoint = input.pointPicked.get();
      state.correspondences.push({ image_point: imagePoint, scan_point_mm: scanPoint });
      input.draw();
      if (usedPickedScanPoint) {
        for (const axis of axes) controls.coordinates[axis].value = '';
        input.pointPicked.set(false);
        input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.point.matched.choose.another.location.in.the.3d'));
      }
      input.setStatus(input.translate('app.loadPhotoAnnotationEditor.point.added.this.correspondence.does.not.yet.determine', {
        p1: state.correspondences.length,
      }));
      return;
    }
    state.points.push(imagePoint);
    input.draw();
    input.setStatus(input.translate('app.loadPhotoAnnotationEditor.outline.points.add.at.least.3', { p1: state.points.length }));
  });

  controls.inputMode.onchange = () => {
    const enabled = controls.inputMode.value === 'correspondence';
    input.viewer?.cancelPointSelection();
    input.pointPicked.set(false);
    controls.cancelPoint.hidden = true;
    controls.correspondenceControls.hidden = !enabled;
    input.draw();
    input.bindAttribute(canvas, 'aria-label', () => input.translate(enabled
      ? 'app.loadPhotoAnnotationEditor.photo.select.a.point.in.the.3d.preview'
      : 'app.loadPhotoAnnotationEditor.photo.click.to.add.points.around.the.region'));
    if (!enabled) return;
    input.setStatus(input.translate(controls.asset.options.length > 1
      ? 'app.loadPhotoAnnotationEditor.select.a.point.in.the.3d.preview.then'
      : 'app.loadPhotoAnnotationEditor.confirm.the.calibration.of.at.least.one.scan'));
  };

  for (const axis of axes) {
    const field = controls.coordinates[axis];
    if (field.dataset['pointEditBound']) continue;
    field.dataset['pointEditBound'] = 'true';
    field.addEventListener('input', () => input.pointPicked.set(false));
  }

  controls.pickPoint.onclick = () => {
    const assetId = controls.asset.value;
    if (!assetId) {
      input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.choose.a.calibrated.scan.first'));
      return;
    }
    if (input.currentAssetId() !== assetId) {
      input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.select.the.same.scan.in.the.project.list'));
      return;
    }
    for (const axis of axes) controls.coordinates[axis].value = '';
    input.pointPicked.set(false);
    const started = input.viewer?.startPointSelection?.(point => {
      if (!finiteScanPoint(point)) {
        input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.the.point.could.not.be.read.try.another'));
        return true;
      }
      if (input.currentAssetId() !== assetId || controls.asset.value !== assetId) {
        input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.selection.cancelled.the.selected.scan.changed'));
        return true;
      }
      axes.forEach((axis, index) => { controls.coordinates[axis].value = String(point[index]); });
      input.pointPicked.set(true);
      controls.cancelPoint.hidden = true;
      input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.point.selected.now.click.the.same.location.in'));
      input.setStatus(input.translate('app.loadPhotoAnnotationEditor.scan.point.selected.click.its.matching.location.in'));
      return true;
    });
    if (!started) {
      input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.load.the.selected.scan.into.the.3d.preview'));
      return;
    }
    controls.cancelPoint.hidden = false;
    input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.click.a.point.in.the.3d.preview.the'));
  };

  controls.cancelPoint.onclick = () => {
    input.viewer?.cancelPointSelection();
    input.pointPicked.set(false);
    controls.cancelPoint.hidden = true;
    input.bindText(controls.pointStatus, () => input.translate('app.loadPhotoAnnotationEditor.point.selection.cancelled'));
  };
  controls.undo.onclick = () => {
    const correspondence = controls.inputMode.value === 'correspondence';
    (correspondence ? state.correspondences : state.points).pop();
    input.draw();
    input.setStatus(input.translate('app.loadPhotoAnnotationEditor.last.point.removed'));
  };
  controls.clear.onclick = () => {
    const correspondence = controls.inputMode.value === 'correspondence';
    if (correspondence) state.correspondences = [];
    else state.points = [];
    input.draw();
    input.setStatus(input.translate(correspondence
      ? 'app.loadPhotoAnnotationEditor.matching.points.cleared'
      : 'app.loadPhotoAnnotationEditor.outline.cleared'));
  };
  controls.save.onclick = input.save;
  controls.estimate.onclick = input.estimate;
  controls.confirm.onclick = input.confirm;
  controls.project.onclick = input.project;
}
