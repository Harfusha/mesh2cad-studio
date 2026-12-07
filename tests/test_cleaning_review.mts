import assert from "node:assert/strict";
import test from "node:test";
import { renderCleaningFailureSummary, renderLimitedCutPreview, renderStatisticalOutlierReview } from "../web/dist/app/cleaning-review.mjs";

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
