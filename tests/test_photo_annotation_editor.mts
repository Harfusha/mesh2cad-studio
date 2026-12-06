import assert from "node:assert/strict";
import { test } from "node:test";
import { createPhotoAnnotationEditor } from "../web/dist/app/photo-annotation-editor.mjs";
import type { PhotoAnnotationDataLoaderInput } from "../web/app/photo-annotation-data-loader.mts";
import type { PhotoAnnotationImageInput } from "../web/app/photo-annotation-image.mts";
import type { PhotoAnnotationEventControls } from "../web/app/photo-annotation-events.mts";

test("clears the previous photo before loading and guards the selected photo", async () => {
  const effects: string[] = [];
  const state = {
    projectId: "old-project",
    photoId: "old-photo",
    image: { old: true } as unknown as HTMLImageElement,
    annotations: [{ region_type: "target_part" }],
    points: [[0.1, 0.2] as [number, number]],
    correspondences: [{ image_point: [0.1, 0.2] as [number, number], scan_point_mm: [1, 2, 3] as [number, number, number] }],
    cameraPoseProposal: { status: "READY_FOR_REVIEW" },
    confirmedPoseWorkflowId: "old-workflow",
  };
  let dataInput: PhotoAnnotationDataLoaderInput | undefined;
  let imageInput: PhotoAnnotationImageInput | undefined;
  const loadPhoto = createPhotoAnnotationEditor({
    state,
    api: async () => ({}),
    getControls: () => ({
      canvas: { width: 10, height: 10, getContext: () => ({ clearRect: () => effects.push("clear-canvas") }) },
      inputMode: {}, cancelPoint: { hidden: false }, correspondenceControls: {}, asset: { value: "" },
      coordinates: { x: {}, y: {}, z: {} }, pointStatus: {}, pickPoint: {}, undo: {}, clear: {},
      save: {}, estimate: {}, confirm: {}, project: {},
    } as unknown as PhotoAnnotationEventControls),
    getCameraPoseResult: () => ({ hidden: false } as HTMLElement),
    getRegionProjectionResult: () => ({ hidden: false } as HTMLElement),
    getAnnotationNote: () => ({ value: "old note" } as HTMLInputElement),
    getRegistrationMenu: () => ({ options: [] } as unknown as HTMLSelectElement),
    getCorrespondenceControls: () => ({ querySelector: () => null } as unknown as HTMLElement),
    getCorrespondencePointStatus: () => ({} as HTMLElement),
    viewer: () => ({ cancelPointSelection: () => effects.push("cancel-point-selection") }),
    pointPicked: { get: () => false, set: () => effects.push("reset-point-picked") },
    currentAssetId: () => null,
    bindEvents: () => effects.push("bind-events"),
    draw: () => effects.push("draw"),
    setStatus: message => effects.push(`status:${message}`),
    bindText: () => undefined,
    bindAttribute: () => undefined,
    translate: key => key,
    translatedOption: () => ({ value: "" } as HTMLOptionElement),
    renderAnnotationList: () => effects.push("render-annotations"),
    updateControls: () => effects.push("update-controls"),
    restoreConfirmedPhotoPose: async () => effects.push("restore-pose"),
    save: () => undefined,
    estimate: () => undefined,
    confirm: () => undefined,
    project: () => undefined,
    createImage: () => ({ src: "" } as HTMLImageElement),
    loadData: async input => { dataInput = input; effects.push("load-data"); },
    loadImage: async input => { imageInput = input; effects.push("load-image"); },
  });

  await loadPhoto("project-2", { photo_id: "photo-2", url: "/photo-2" });

  assert.deepEqual(effects.slice(0, 4), ["cancel-point-selection", "reset-point-picked", "clear-canvas", "bind-events"]);
  assert.deepEqual(effects.slice(-2), ["load-data", "load-image"]);
  assert.equal(state.projectId, "project-2");
  assert.equal(state.photoId, "photo-2");
  assert.equal(state.image, null);
  assert.deepEqual(state.annotations, []);
  assert.deepEqual(state.points, []);
  assert.deepEqual(state.correspondences, []);
  assert.equal(state.cameraPoseProposal, null);
  assert.equal(state.confirmedPoseWorkflowId, null);
  assert.equal(dataInput?.isCurrent(), true);
  assert.equal(imageInput?.isCurrent(), true);

  state.photoId = "newer-photo";
  assert.equal(dataInput?.isCurrent(), false);
  assert.equal(imageInput?.isCurrent(), false);
});
