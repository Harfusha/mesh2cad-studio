import assert from "node:assert/strict";
import test from "node:test";
import { renderCleaningFailureSummary, renderFixtureRemovalReview, renderLimitedCutPreview, renderManualMeshReview, renderMirrorCrossReview, renderMirrorPlaneReview, renderRotationalAxisReview, renderStatisticalOutlierReview } from "../web/dist/app/cleaning-review.mjs";

type FakeElement = { hidden: boolean; disabled: boolean; text?: string };

function createHarness() {
  const elements = new Map<string, FakeElement>();
  const get = (id: string): FakeElement => {
    let element = elements.get(id);
    if (!element) { element = { hidden: true, disabled: false }; elements.set(id, element); }
    return element;
  };
  const events: unknown[][] = [];
  const viewer = {
    setProposalPreview(points: unknown[], caption?: () => string) { events.push(["preview", points, caption?.()]); },
    setFixtureComparison(value: unknown) { events.push(["comparison", value]); },
    showFixtureComparison(mode: "after") { events.push(["show", mode]); },
    setUnknownRegions(regions: unknown[]) { events.push(["unknown", regions]); },
    setUncertaintyPreview(points: unknown[]) { events.push(["uncertain", points]); },
  };
  const render = (result: unknown) => renderStatisticalOutlierReview(result, {
    element: id => get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    viewer: () => viewer,
  });
  return { elements, events, get, render };
}

test("reviewable outlier result filters invalid preview points and requires confirmation", () => {
  const harness = createHarness();
  const handled = harness.render({
    kind: "STATISTICAL_OUTLIER_REMOVAL",
    status: "REVIEW_REQUIRED",
    removed_preview: [{ point: [1, 2, 3] }, { point: [1, Number.NaN, 3] }, { point: [4, 5, 6] }],
    display_points: [[0, 0, 0]], removed_count: 7, protected_point_count: 2,
    workflow_id: "workflow", proposal_sha256: "digest",
  });

  assert.equal(handled, true);
  assert.deepEqual(harness.events[0], [
    "preview", [[1, 2, 3], [4, 5, 6]], "app.renderCleaningReview.orange.statistical.outliers.marked.for.review.only:{}",
  ]);
  assert.deepEqual(harness.events[1], ["comparison", { display_points: [[0, 0, 0]], new_boundary_preview: [] }]);
  assert.deepEqual(harness.events[2], ["show", "after"]);
  assert.equal(harness.get("clean-comparison").hidden, false);
  assert.equal(harness.get("clean-confirm-wrap").hidden, false);
  assert.equal(harness.get("clean-accept").disabled, true);
  assert.equal(harness.get("clean-adjust").hidden, true);
  assert.match(harness.get("clean-review").text ?? "", /"p1":7,"p2":2,"p3":2/);
  assert.equal(harness.get("clean-face-label").text, "app.renderCleaningReview.i.confirm.the.orange.points.are.noise.not:{}");
  assert.equal(harness.get("clean-accept").text, "app.renderCleaningReview.save.a.new.cleaned.scan:{}");
});

test("non-reviewable outlier result hides comparison and confirmation controls", () => {
  const harness = createHarness();
  const handled = harness.render({
    kind: "STATISTICAL_OUTLIER_REMOVAL", status: "REJECTED", removed_preview: [],
    reason: "NO_OUTLIERS_DETECTED",
  });

  assert.equal(handled, true);
  assert.equal(harness.events.length, 1);
  assert.equal(harness.events[0]?.[0], "preview");
  assert.equal(harness.get("clean-comparison").hidden, true);
  assert.equal(harness.get("clean-confirm-wrap").hidden, true);
  assert.equal(harness.get("clean-accept").disabled, true);
  assert.equal(harness.get("clean-adjust").hidden, true);
  assert.match(harness.get("clean-review").text ?? "", /^app\.renderCleaningReview\.no\.outliers\.found/);
});

test("other cleaning result kinds are left for the main review renderer", () => {
  assert.equal(createHarness().render({ kind: "MANUAL_FIXTURE_CUT" }), false);
});

test("limited cut preview shows uncertainty and disables candidate acceptance", () => {
  const harness = createHarness();
  const handled = renderLimitedCutPreview({
    kind: "MANUAL_FIXTURE_CUT", workflow_id: "workflow", unknown_regions: [{ id: "unknown" }],
    mesh_review: {
      removed_preview: [[1, 2, 3]], uncertain_preview: [[4, 5, 6]],
      after_preview: { deviation: { max_mm: 0.125, allowed_deviation_mm: 0.1 }, display_points: [[0, 0, 0]] },
    },
  }, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    locale: () => "en-US",
    cleaningGuidance: () => "review guidance",
    viewer: () => ({
      setUnknownRegions: regions => harness.events.push(["unknown", regions]),
      setProposalPreview: (points, label) => harness.events.push(["preview", points, label?.()]),
      setUncertaintyPreview: points => harness.events.push(["uncertain", points]),
      setFixtureComparison: preview => harness.events.push(["comparison", preview]),
    }),
  });

  assert.equal(handled, true);
  assert.equal(harness.get("clean-comparison").hidden, false);
  assert.equal(harness.get("clean-confirm-wrap").hidden, true);
  assert.equal(harness.get("clean-accept").disabled, true);
  assert.equal(harness.get("clean-adjust").hidden, false);
  assert.equal(harness.get("clean-axis-controls").hidden, true);
  assert.equal(harness.get("clean-face-label").text, "app.renderCleaningReview.the.cut.preview.exceeds.the.deviation.limit.cad:{}");
  assert.match(harness.get("clean-review").text ?? "", /review guidance/);
  assert.match(harness.get("clean-review").text ?? "", /0\.125 mm/);
  assert.deepEqual(harness.events.map(event => event[0]), ["unknown", "preview", "uncertain", "comparison"]);
});

test("limited cut preview declines incomplete mesh output", () => {
  const harness = createHarness();
  assert.equal(renderLimitedCutPreview({ kind: "MANUAL_FIXTURE_CUT", mesh_review: {} }, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText() {}, translate: key => key, locale: () => "en-US", cleaningGuidance: () => "",
    viewer: () => null,
  }), false);
});

test("auto-fit failure preserves proposed points and uncertainty guidance", () => {
  const harness = createHarness();
  const handled = renderCleaningFailureSummary({
    reason: "AUTO_FIT_HIDES_MISSING_SECTORS", added_preview: [[1, 2, 3]], added_count: 4,
  }, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    confidenceLabel: () => " 80%.",
    viewer: () => ({ setProposalPreview: points => harness.events.push(["preview", points]) }),
  });

  assert.equal(handled, true);
  assert.deepEqual(harness.events, [["preview", [[1, 2, 3]]]]);
  assert.match(harness.get("clean-review").text ?? "", /"p1":4/);
  assert.match(harness.get("clean-review").text ?? "", /80%/);
});

test("manual cut failure uses localized reason or safe fallback", () => {
  const harness = createHarness();
  const dependencies = {
    element: (id: string) => harness.get(id) as unknown as HTMLElement,
    bindText(target: Element | null | undefined, text: () => string) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: (key: string) => key,
    confidenceLabel: () => "",
    viewer: () => null,
  };

  assert.equal(renderCleaningFailureSummary({ kind: "MANUAL_FIXTURE_CUT", reason: "CALIBRATION_REQUIRED" }, dependencies), true);
  assert.equal(harness.get("clean-review").text, "app.renderCleaningReview.confirm.scan.units.first");
  assert.equal(renderCleaningFailureSummary({ kind: "MANUAL_FIXTURE_CUT", reason: "UNEXPECTED" }, dependencies), true);
  assert.equal(harness.get("clean-review").text, "app.renderCleaningReview.the.proposal.could.not.be.prepared.check.the");
  assert.equal(renderCleaningFailureSummary({ kind: "ROTATIONAL_AXIS" }, dependencies), false);
});

test("manual fixture cut review preserves uncertainty and requires explicit confirmation", () => {
  const harness = createHarness();
  const handled = renderManualMeshReview({
    kind: "MANUAL_FIXTURE_CUT", workflow_id: "workflow", mesh_review: {
      removed_face_count: 120, uncertain_face_count: 17, remaining_geometry_preserved: true,
      mask_sha256: "digest",
      removed_preview: [[1, 1, 1]], uncertain_preview: [[2, 2, 2]],
      after_preview: { deviation: { max_mm: 0.05 }, display_points: [[0, 0, 0]] },
    },
  }, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    locale: () => "en-US",
    confidenceLabel: () => "high confidence",
    updateManualCutGizmo: () => harness.events.push(["manual-gizmo"]),
    viewer: () => ({
      setProposalPreview: points => harness.events.push(["preview", points]),
      setUncertaintyPreview: points => harness.events.push(["uncertain", points]),
      setFixtureComparison: preview => harness.events.push(["comparison", preview]),
    }),
  });

  assert.equal(handled, true);
  assert.equal(harness.get("clean-comparison").hidden, false);
  assert.equal(harness.get("clean-adjust").hidden, false);
  assert.equal(harness.get("clean-face-label").text, "app.renderCleaningReview.i.confirm.the.orange.faces.belong.only.to:{}");
  assert.match(harness.get("clean-review").text ?? "", /are.the.orange.faces.only.the.lower.fixture/);
  assert.match(harness.get("clean-review").text ?? "", /120/);
  assert.match(harness.get("clean-review").text ?? "", /17/);
  assert.deepEqual(harness.events.map(event => event[0]), ["preview", "uncertain", "manual-gizmo", "comparison"]);
});

test("manual fixture region review confirms only complete, hashed mesh preview", () => {
  const harness = createHarness();
  const complete = renderManualMeshReview({
    kind: "MANUAL_FIXTURE_REGION", workflow_id: "workflow", mesh_review: {
      status: "REVIEW_REQUIRED", mask_sha256: "digest", removed_face_count: 9,
      uncertain_face_count: 2, protected_face_count: 3, removed_preview: [[1, 2, 3]], uncertain_preview: [[4, 5, 6]],
      after_preview: { display_points: [[0, 0, 0]] }, deviation: { max_mm: 0.02 },
    },
  }, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    locale: () => "en-US", confidenceLabel: () => "medium confidence", updateManualCutGizmo() {}, viewer: () => null,
  });
  assert.equal(complete, true);
  assert.equal(harness.get("clean-confirm-wrap").hidden, false);
  assert.equal(harness.get("clean-adjust").hidden, false);
  assert.equal(harness.get("clean-comparison").hidden, false);

  const incomplete = createHarness();
  renderManualMeshReview({ kind: "MANUAL_FIXTURE_REGION", mesh_review: { status: "REVIEW_REQUIRED" } }, {
    element: id => incomplete.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: key => key, locale: () => "en-US", confidenceLabel: () => "", updateManualCutGizmo() {}, viewer: () => null,
  });
  assert.equal(incomplete.get("clean-confirm-wrap").hidden, true);
  assert.equal(incomplete.get("clean-comparison").hidden, true);
});

test("manual mesh review without mesh payload clears stale confirmation", () => {
  const harness = createHarness();
  harness.get("clean-confirm-wrap").hidden = false;
  harness.get("clean-accept").disabled = false;
  assert.equal(renderManualMeshReview({ kind: "MANUAL_FIXTURE_REGION", workflow_id: "workflow" }, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: key => key, locale: () => "en-US", confidenceLabel: () => "", updateManualCutGizmo() {}, viewer: () => null,
  }), true);
  assert.equal(harness.get("clean-confirm-wrap").hidden, true);
  assert.equal(harness.get("clean-accept").disabled, true);
  assert.match(harness.get("clean-review").text ?? "", /cannot.create.a.cad.model.yet/);
});

test("fixture removal renders valid face points and withholds CAD readiness without hashed mesh", () => {
  const harness = createHarness();
  const appended: string[] = [];
  const dependencies = {
    element: (id: string) => harness.get(id) as unknown as HTMLElement,
    bindText(target: Element | null | undefined, text: () => string) {
      if (target) (target as unknown as FakeElement).text = text();
    },
    appendText(target: Element | null | undefined, text: () => string) {
      if (target) {
        const element = target as unknown as FakeElement;
        element.text = `${element.text ?? ""}${text()}`;
        appended.push(text());
      }
    },
    translate: (key: string, values?: Record<string, string | number | null | undefined>) => `${key}:${JSON.stringify(values ?? {})}`,
    confidenceLabel: () => "high confidence",
    unknownSummary: () => "one unobserved region",
    fixtureMeshReviewLabel: () => "mesh unavailable",
    clearMaskControls() {},
    viewer: () => ({
      setProposalPreview: (points: unknown[]) => harness.events.push(["preview", points]),
      setFixtureComparison: (preview: Record<string, unknown>) => harness.events.push(["comparison", preview]),
    }),
  };

  assert.equal(renderFixtureRemovalReview({
    kind: "FIXTURE_REMOVAL", workflow_id: "workflow", removed_count: 7, protected_count: 2,
    removed_preview: [{ point: [1, 2, 3] }, { point: "invalid" }],
    mesh_review: { after_preview: { display_points: [[0, 0, 0]] } },
  }, dependencies), true);
  assert.equal(harness.get("clean-adjust").hidden, false);
  assert.equal(harness.get("clean-comparison").hidden, false);
  assert.match(harness.get("clean-review").text ?? "", /7/);
  assert.match(harness.get("clean-review").text ?? "", /one unobserved region/);
  assert.match(harness.get("clean-review").text ?? "", /mesh unavailable/);
  assert.deepEqual(harness.events, [["preview", [[1, 2, 3]]], ["comparison", { display_points: [[0, 0, 0]] }]]);
  assert.deepEqual(appended, ["app.renderCleaningReview.this.proposal.cannot.create.a.cad.model.yet:{}"]);
  assert.equal(renderFixtureRemovalReview({ kind: "MANUAL_FIXTURE_CUT" }, dependencies), false);
});

test("mirror cross review preserves symmetry proposal and only compares reviewable mesh", () => {
  const harness = createHarness();
  const proposals: unknown[] = [];
  const result = {
    kind: "MIRROR_CROSS", cross: { x: 1 }, mesh_review: {
      status: "REVIEW_REQUIRED", mask_sha256: "digest", added_face_count: 21, original_face_count: 900,
      simplification_deviation: { max_mm: 0.125 }, after_preview: { display_points: [[0, 0, 0]] },
    },
  };
  assert.equal(renderMirrorCrossReview(result, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    locale: () => "en-US", confidenceLabel: () => "high confidence",
    renderCrossProposal: proposal => proposals.push(proposal),
    viewer: () => ({ setFixtureComparison: preview => harness.events.push(["comparison", preview]) }),
  }), true);
  assert.deepEqual(proposals, [result]);
  assert.equal(harness.get("clean-axis-controls").hidden, false);
  assert.equal(harness.get("clean-adjust").hidden, false);
  assert.equal(harness.get("clean-comparison").hidden, false);
  assert.equal(harness.get("clean-face-label").text, "app.renderCleaningReview.i.confirm.both.planes.and.the.proposed.added:{}");
  assert.match(harness.get("clean-review").text ?? "", /21/);
  assert.match(harness.get("clean-review").text ?? "", /0\.125/);
  assert.deepEqual(harness.events, [["comparison", result.mesh_review.after_preview]]);

  const incomplete = createHarness();
  renderMirrorCrossReview({ kind: "MIRROR_CROSS", cross: {}, mesh_review: { status: "PREVIEW_ONLY" } }, {
    element: id => incomplete.get(id) as unknown as HTMLElement,
    bindText() {}, translate: key => key, locale: () => "en-US", confidenceLabel: () => "",
    renderCrossProposal() {}, viewer: () => null,
  });
  assert.equal(incomplete.get("clean-comparison").hidden, true);
  assert.equal(incomplete.get("clean-axis-controls").hidden, false);
  assert.equal(incomplete.get("clean-adjust").hidden, false);
});

test("mirror plane review shows estimated geometry and keeps unavailable preview unconfirmed", () => {
  const harness = createHarness();
  const basePlanes: unknown[][] = [];
  const inputs: unknown[][] = [];
  const proposal = {
    kind: "MIRROR_PLANE", plane: { point: [1, 2, 3], normal: [0, 0, 1] }, added_preview: [[4, 5, 6]],
    mesh_review: {
      status: "REVIEW_REQUIRED", mask_sha256: "digest", added_face_count: 7, support_ratio: 0.8,
      original_face_count: 90, original_support_ratio: 0.9, original_overlap_face_count: 2,
      simplification_deviation: { max_mm: 0.02 }, after_preview: { display_points: [[0, 0, 0]] },
    },
  };
  assert.equal(renderMirrorPlaneReview(proposal, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    confidenceLabel: () => "high confidence", coordinateUnitLabel: () => "mm", locale: () => "en-US",
    formatVector: value => `[${Array.isArray(value) ? value.join(",") : "invalid"}]`,
    unknownSummary: () => "unseen region",
    setBasePlane: (point, normal) => basePlanes.push([point, normal]),
    setPlaneControl: (axis, value) => inputs.push([axis, value]),
    viewer: () => ({
      setProposalPreview: points => harness.events.push(["preview", points]),
      setFixtureComparison: preview => harness.events.push(["comparison", preview]),
    }),
  }), true);
  assert.deepEqual(basePlanes, [[proposal.plane.point, proposal.plane.normal]]);
  assert.deepEqual(inputs, [["px", 1], ["py", 2], ["pz", 3], ["nx", 0], ["ny", 0], ["nz", 1]]);
  assert.equal(harness.get("clean-adjust").hidden, false);
  assert.equal(harness.get("clean-comparison").hidden, false);
  assert.match(harness.get("clean-review").text ?? "", /unseen region/);
  assert.match(harness.get("clean-review").text ?? "", /overlap/);
  assert.deepEqual(harness.events, [["preview", [[4, 5, 6]]], ["comparison", proposal.mesh_review.after_preview]]);

  const unavailable = createHarness();
  renderMirrorPlaneReview({ ...proposal, mesh_review: { status: "UNAVAILABLE" } }, {
    element: id => unavailable.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    translate: key => key, confidenceLabel: () => "", coordinateUnitLabel: () => "mm", locale: () => "en-US", formatVector: () => "vector",
    unknownSummary: () => "unknown", setBasePlane() {}, setPlaneControl() {}, viewer: () => null,
  });
  assert.equal(unavailable.get("clean-comparison").hidden, true);
  assert.match(unavailable.get("clean-review").text ?? "", /face.preview.could.not.be.prepared.safely/);
});

test("rotational axis review keeps proposal controls and gates before/after comparison", () => {
  const harness = createHarness();
  const proposals: unknown[] = [];
  const result = {
    axis: { origin: [1, 2, 3], direction: [0, 0, 1] }, repair_available: true,
    four_sector_similarity: 0.875, added_count: 10, added_preview: [[3, 2, 1]],
    mesh_review: {
      status: "REVIEW_REQUIRED", mask_sha256: "digest", added_face_count: 12, original_face_count: 80,
      simplification_deviation: { max_mm: 0.01 }, added_preview: [[5, 5, 5]],
      after_preview: { display_points: [[0, 0, 0]] },
    },
  };
  assert.equal(renderRotationalAxisReview(result, {
    element: id => harness.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    appendText(target, text) { if (target) (target as unknown as FakeElement).text += text(); },
    translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
    confidenceLabel: () => "high confidence", coordinateUnitLabel: () => "mm", locale: () => "en-US",
    formatVector: value => `[${Array.isArray(value) ? value.join(",") : "invalid"}]`,
    unknownSummary: () => "unseen region", renderAxisProposal: proposal => proposals.push(proposal),
    viewer: () => ({
      setProposalPreview: points => harness.events.push(["preview", points]),
      setFixtureComparison: preview => harness.events.push(["comparison", preview]),
    }),
  }), true);
  assert.deepEqual(proposals, [result]);
  assert.equal(harness.get("clean-axis-controls").hidden, false);
  assert.equal(harness.get("clean-adjust").hidden, false);
  assert.equal(harness.get("clean-comparison").hidden, false);
  assert.equal(harness.get("clean-face-label").text, "app.renderCleaningReview.i.confirm.the.axis.and.proposed.added.faces:{}");
  assert.match(harness.get("clean-review").text ?? "", /12/);
  assert.match(harness.get("clean-review").text ?? "", /0\.01/);
  assert.deepEqual(harness.events, [["preview", result.mesh_review.added_preview], ["comparison", result.mesh_review.after_preview]]);

  const incomplete = createHarness();
  renderRotationalAxisReview({ ...result, repair_available: false, mesh_review: { reason: "FULL_RESOLUTION_SUPPORT_REQUIRED" } }, {
    element: id => incomplete.get(id) as unknown as HTMLElement,
    bindText(target, text) { if (target) (target as unknown as FakeElement).text = text(); },
    appendText(target, text) { if (target) (target as unknown as FakeElement).text += text(); },
    translate: key => key, confidenceLabel: () => "", coordinateUnitLabel: () => "mm", locale: () => "en-US",
    formatVector: () => "vector", unknownSummary: () => "unknown", renderAxisProposal() {}, viewer: () => null,
  });
  assert.equal(incomplete.get("clean-comparison").hidden, true);
  assert.match(incomplete.get("clean-review").text ?? "", /original.scan.is.preserved/);
  assert.match(incomplete.get("clean-review").text ?? "", /supporting.faces.cannot.be.verified/);
});
