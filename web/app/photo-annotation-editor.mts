import type { ApiClient } from './api-client.mjs';
import type { PhotoAnnotationDataLoaderInput, PhotoAnnotationEditorRegistration } from './photo-annotation-data-loader.mjs';
import type { PhotoAnnotationImageInput } from './photo-annotation-image.mjs';
import type { PhotoAnnotationEventsInput, PhotoAnnotationEventControls, PhotoAnnotationEventState } from './photo-annotation-events.mjs';
import { savedPhotoAssetIds } from './photo-annotation-assets.mjs';

export interface PhotoAnnotationEditorState extends PhotoAnnotationEventState {
  projectId: string | null;
  photoId: string | null;
  annotations: unknown[];
  cameraPoseProposal: unknown | null;
  confirmedPoseWorkflowId: string | null;
}

type RegistrationSelect = HTMLSelectElement & {
  _registrations?: readonly PhotoAnnotationEditorRegistration[];
};

export interface PhotoAnnotationEditorDependencies {
  state: PhotoAnnotationEditorState;
  api: ApiClient;
  getControls(): PhotoAnnotationEventControls;
  getCameraPoseResult(): Pick<HTMLElement, 'hidden'>;
  getRegionProjectionResult(): Pick<HTMLElement, 'hidden'>;
  getAnnotationNote(): Pick<HTMLInputElement, 'value'>;
  getRegistrationMenu(): RegistrationSelect;
  getCorrespondenceControls(): Pick<HTMLElement, 'querySelector'>;
  getCorrespondencePointStatus(): Element | null;
  viewer(): PhotoAnnotationEventsInput['viewer'];
  pointPicked: PhotoAnnotationEventsInput['pointPicked'];
  currentAssetId(): string | null;
  draw(): void;
  setStatus(message: string): void;
  bindText(element: Element | null, render: () => string): unknown;
  bindAttribute(element: Element | null, name: string, render: () => string): unknown;
  translate(key: string, params?: Record<string, string | number | null | undefined>): string;
  translatedOption(render: () => string, value: string): HTMLOptionElement;
  renderAnnotationList(): void;
  updateControls(): void;
  restoreConfirmedPhotoPose(): Promise<unknown>;
  save(): void;
  estimate(): void;
  confirm(): void;
  project(): void;
  createImage(): HTMLImageElement;
  bindEvents(input: PhotoAnnotationEventsInput): void;
  loadData(input: PhotoAnnotationDataLoaderInput): Promise<void>;
  loadImage(input: PhotoAnnotationImageInput): Promise<void>;
}

export interface PhotoAnnotationEditorPhoto {
  photo_id: string;
  url: string;
}

export function createPhotoAnnotationEditor(deps: PhotoAnnotationEditorDependencies) {
  return async function loadPhotoAnnotationEditor(projectId: string, photo: PhotoAnnotationEditorPhoto): Promise<void> {
    const controls = deps.getControls();
    const { canvas, asset: assetMenu } = controls;
    const registrationMenu = deps.getRegistrationMenu();
    deps.viewer()?.cancelPointSelection();
    deps.pointPicked.set(false);
    controls.cancelPoint.hidden = true;
    deps.state.projectId = projectId;
    deps.state.photoId = photo.photo_id;
    deps.state.image = null;
    deps.state.points = [];
    deps.state.annotations = [];
    deps.state.correspondences = [];
    deps.state.cameraPoseProposal = null;
    deps.state.confirmedPoseWorkflowId = null;
    deps.getCameraPoseResult().hidden = true;
    deps.getRegionProjectionResult().hidden = true;
    controls.project.hidden = true;
    controls.project.disabled = true;
    deps.getAnnotationNote().value = '';
    canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height);

    deps.bindEvents({
      controls,
      state: deps.state,
      currentAssetId: deps.currentAssetId,
      pointPicked: deps.pointPicked,
      viewer: deps.viewer(),
      draw: deps.draw,
      setStatus: deps.setStatus,
      bindText: deps.bindText,
      bindAttribute: deps.bindAttribute,
      translate: deps.translate,
      save: deps.save,
      estimate: deps.estimate,
      confirm: deps.confirm,
      project: deps.project,
    });

    const assetNames = new Map<string, string>();
    await deps.loadData({
      api: deps.api,
      projectId,
      photoId: photo.photo_id,
      isCurrent: () => deps.state.photoId === photo.photo_id && deps.state.projectId === projectId,
      onAnnotations: annotations => {
        deps.state.annotations = annotations;
        deps.renderAnnotationList();
        assetMenu.replaceChildren(deps.translatedOption(
          () => deps.translate('app.loadPhotoAnnotationEditor.choose.a.calibrated.scan'), '',
        ));
      },
      onAssets: assets => {
        assetNames.clear();
        for (const asset of assets.all) assetNames.set(asset.asset_id, asset.original_name);
        for (const asset of assets.calibrated) {
          assetMenu.add(deps.translatedOption(() => asset.original_name, asset.asset_id));
        }
        const savedAssetIds = savedPhotoAssetIds(deps.state.annotations);
        if (savedAssetIds.length === 1) assetMenu.value = savedAssetIds[0]!;
        assetMenu.onchange = () => {
          deps.viewer()?.cancelPointSelection();
          deps.pointPicked.set(false);
          controls.cancelPoint.hidden = true;
          deps.bindText(deps.getCorrespondencePointStatus(), () => deps.translate(
            'app.loadPhotoAnnotationEditor.load.the.selected.scan.into.the.3d.preview.2ccd6c',
          ));
          deps.state.cameraPoseProposal = null;
          deps.state.confirmedPoseWorkflowId = null;
          deps.getCameraPoseResult().hidden = true;
          deps.updateControls();
          void deps.restoreConfirmedPhotoPose();
        };
        deps.updateControls();
        registrationMenu.replaceChildren(deps.translatedOption(
          () => deps.translate('app.loadPhotoAnnotationEditor.choose.a.confirmed.alignment'), '',
        ));
      },
      onRegistrations: async registrations => {
        registrationMenu._registrations = registrations;
        for (const registration of registrations) {
          const label = registration.source_asset_ids.map(id => assetNames.get(id) || id).join(' + ');
          registrationMenu.add(deps.translatedOption(
            () => `${label} — ${registration.workflow_id}`,
            registration.workflow_id,
          ));
        }
        registrationMenu.onchange = () => {
          deps.state.cameraPoseProposal = null;
          deps.state.confirmedPoseWorkflowId = null;
          deps.getCameraPoseResult().hidden = true;
          deps.getRegionProjectionResult().hidden = true;
          controls.project.hidden = true;
          deps.updateControls();
          void deps.restoreConfirmedPhotoPose();
        };
        deps.updateControls();
        await deps.restoreConfirmedPhotoPose();
        if (assetMenu.options.length === 1) {
          deps.bindText(deps.getCorrespondenceControls().querySelector('p'), () => deps.translate(
            'app.loadPhotoAnnotationEditor.confirm.the.calibration.of.at.least.one.scan.43dca0',
          ));
        }
      },
    });

    await deps.loadImage({
      canvas,
      createImage: deps.createImage,
      isCurrent: () => deps.state.photoId === photo.photo_id && deps.state.projectId === projectId,
      onLoaded: image => {
        deps.state.image = image;
        deps.draw();
        deps.setStatus(deps.state.confirmedPoseWorkflowId
          ? deps.translate('app.loadPhotoAnnotationEditor.the.confirmed.camera.position.was.restored.for.the')
          : deps.translate('app.loadPhotoAnnotationEditor.click.to.outline.a.region.the.annotation.affects'));
      },
      onError: () => deps.setStatus(deps.translate(
        'app.loadPhotoAnnotationEditor.the.photo.could.not.be.loaded',
      )),
      url: photo.url,
    });
  };
}
