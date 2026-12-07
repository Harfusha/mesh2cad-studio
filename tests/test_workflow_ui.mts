import assert from "node:assert/strict";
import test from "node:test";
import { createWorkflowStepNavigator, deriveWorkflowReadinessFromStudio, renderStudioWorkflowState, renderWorkflowState } from "../web/dist/app/workflow-ui.mjs";
import { deriveWorkflow } from "../web/dist/app/workflow.mjs";

type FakeElement = {
  id: string;
  hidden: boolean;
  disabled: boolean;
  dataset: Record<string, string>;
  text?: () => string;
  attributes: Map<string, string>;
  classes: Map<string, boolean>;
  descendants: Map<string, FakeElement>;
  classList: { toggle(name: string, enabled: boolean): void };
  setAttribute(name: string, value: string): void;
  removeAttribute(name: string): void;
  querySelector(selector: string): FakeElement | null;
};

function element(id: string): FakeElement {
  const value: FakeElement = {
    id,
    hidden: false,
    disabled: false,
    dataset: {},
    attributes: new Map(),
    classes: new Map(),
    descendants: new Map(),
    classList: { toggle(name, enabled) { value.classes.set(name, enabled); } },
    setAttribute(name, content) { value.attributes.set(name, content); },
    removeAttribute(name) { value.attributes.delete(name); },
    querySelector(selector) { return value.descendants.get(selector) ?? null; },
  };
  return value;
}

function render(currentStep: number, workflow: ReturnType<typeof deriveWorkflow>, reconstructionJob: { status: string } | null = null) {
  const elements = new Map<string, FakeElement>();
  const get = (id: string): FakeElement => {
    let found = elements.get(id);
    if (!found) { found = element(id); elements.set(id, found); }
    return found;
  };
  get("wizard-run-btn").descendants.set("span", element("build-label"));
  const translate = (key: string) => `translated:${key}`;
  renderWorkflowState({
    workflow,
    currentStep,
    reconstructionJobTitles: new Map([["RUNNING", "workflow.customRunning"]]),
    reconstructionJob,
    workflowBusy: false,
    element: (id: string) => get(id) as unknown as HTMLElement,
    translate,
    bindText(target: Element | null | undefined, text: () => string) { if (target) (target as unknown as FakeElement).text = text; },
    bindAttribute(target: Element | null | undefined, name: string, text: () => string) { if (target) (target as unknown as FakeElement).attributes.set(name, text()); },
  });
  return { elements, get };
}

test("workflow renderer exposes the active stage and evidence-based navigation", () => {
  const workflow = deriveWorkflow({
    project: { id: "p" },
    asset: { asset_id: "a", source_kind: "ORIGINAL_RAW", calibrated: true },
    candidate: { candidate_id: "c", result_assessment: { user_confirmed: false } },
    cadReconstructionAvailable: true,
  });
  const { get } = render(3, workflow);

  assert.equal(get("step-node-3").classes.get("active"), true);
  assert.equal(get("step-node-3").classes.get("completed"), true);
  assert.equal(get("step-node-4").attributes.get("aria-disabled"), "false");
  assert.equal(get("step-node-3").attributes.get("aria-current"), "step");
  assert.equal(get("workflow-stage-title").text?.(), "translated:workflow.heading3");
  assert.equal(get("workflow-stage-help").text?.(), "translated:workflow.buildHelp");
  assert.equal(get("workflow-next-action").hidden, true);
  assert.equal(get("wizard-prepare-btn").disabled, false);
  assert.equal(get("wizard-run-btn").disabled, false);
  assert.equal(get("wizard-build-progress").hidden, true);
});

test("workflow capability action remains visible and actionable", () => {
  const workflow = deriveWorkflow({ project: { id: "p" }, asset: { asset_id: "a", source_kind: "ORIGINAL_RAW", calibrated: true }, cadReconstructionAvailable: null });
  const { get } = render(3, workflow);

  assert.equal(get("workflow-next-action").hidden, false);
  assert.equal(get("workflow-next-action").dataset["action"], "capability");
  assert.equal(get("workflow-next-action").disabled, false);
  assert.equal(get("wizard-build-intro").hidden, true);
});

test("workflow confirms candidate only from a literal boolean assessment", () => {
  const base = { project: { id: "p" }, asset: { asset_id: "a", source_kind: "ORIGINAL_RAW", calibrated: true } };
  assert.equal(deriveWorkflow({ ...base, candidate: { candidate_id: "c", lineage: { result_assessment: { user_confirmed: true } } } }).completed[3], true);
  assert.equal(deriveWorkflow({ ...base, candidate: { candidate_id: "c", lineage: { result_assessment: { user_confirmed: "true" } } } }).completed[3], false);
});

test("active reconstruction uses its localized job title and progress state", () => {
  const reconstructionJob = { status: "RUNNING" };
  const workflow = deriveWorkflow({ project: { id: "p" }, reconstructionJob, asset: { asset_id: "a", source_kind: "ORIGINAL_RAW", calibrated: true }, cadReconstructionAvailable: true });
  const { get } = render(3, workflow, reconstructionJob);

  assert.equal(get("workflow-stage-title").text?.(), "translated:workflow.customRunning");
  assert.equal(get("wizard-run-btn").disabled, true);
  assert.equal(get("wizard-build-progress").hidden, false);
});

test("workflow readiness reads scale presets and custom scale visibility", () => {
  const state = {
    project: { id: "project" },
    asset: { asset_id: "scan", source_kind: "ORIGINAL_RAW", calibrated: false },
    cadReconstructionAvailable: true,
  };
  const scaleInput = { value: "10" };
  const scaleReference = { value: "known dimension" };
  const customScalePanel = { hidden: true };
  let unitPresetSelected = true;
  const document = {
    getElementById(id: string) { return id === "wizard-custom-scale-panel" ? customScalePanel : null; },
    querySelector(selector: string) {
      if (selector === "#wizard-scale-input") return scaleInput;
      if (selector === "#wizard-scale-reference") return scaleReference;
      if (selector === '.scale-preset-btn[aria-pressed="true"]') return unitPresetSelected ? {} : null;
      return null;
    },
  } as unknown as Document;

  assert.equal(deriveWorkflowReadinessFromStudio(document, state).canPrepare, true);
  unitPresetSelected = false;
  assert.equal(deriveWorkflowReadinessFromStudio(document, state).canPrepare, false);
  customScalePanel.hidden = false;
  assert.equal(deriveWorkflowReadinessFromStudio(document, state).canPrepare, true);
});

test("studio preflight shows the selected scan, confirmed scale and design mode", () => {
  const elements = new Map<string, FakeElement>();
  const get = (id: string): FakeElement => {
    let found = elements.get(id);
    if (!found) { found = element(id); elements.set(id, found); }
    return found;
  };
  const document = {
    getElementById() { return null; },
    querySelector(selector: string) {
      return selector === '.scale-preset-btn[aria-pressed="true"]' ? {} : null;
    },
  } as unknown as Document;
  const labels = new Map<string, string>();
  const translate = (key: string, values?: Record<string, string | number>) => `${key}:${values?.['scale'] ?? ''}`;

  renderStudioWorkflowState({
    document,
    state: {
      project: { id: 'project' },
      asset: { asset_id: 'scan', source_kind: 'ORIGINAL_RAW', calibrated: true,
        original_name: 'housing.ply', scale_mm_per_source_unit: 2.5 },
      cadReconstructionAvailable: true,
    },
    currentStep: 3,
    reconstructionJobTitles: new Map(),
    locale: () => 'en-US',
    element: id => get(id) as unknown as HTMLElement,
    translate,
    bindText(target, renderText) { if (target) labels.set((target as HTMLElement & { id: string }).id, renderText()); },
    bindAttribute() {},
    designIntentEnabled: () => true,
  });

  assert.equal(get('wizard-build-preflight').hidden, false);
  assert.equal(labels.get('wizard-build-source'), 'housing.ply');
  assert.equal(labels.get('wizard-build-scale'), 'workflow.preflightScaleValue:2.5');
  assert.equal(labels.get('wizard-build-mode'), 'workflow.preflightStandard:');
});

test("step navigation hides other views, refreshes state and restores focus", () => {
  let currentStep = 1;
  const activeElement = {} as Node;
  let focused = false;
  const previous = { hidden: false, contains: (node: Node | null) => node === activeElement };
  const next = { hidden: false, contains: () => false };
  const title = { focus(options?: FocusOptions) { focused = options?.preventScroll === true; } };
  const elements = new Map<string, object>([
    ["wizard-step-1", previous],
    ["wizard-step-2", next],
    ["wizard-step-3", { hidden: false, contains: () => false }],
    ["wizard-step-4", { hidden: false, contains: () => false }],
    ["workflow-stage-title", title],
  ]);
  const document = { body: { dataset: { studioView: "workspace" } }, activeElement } as unknown as Document;
  const calls: string[] = [];
  const navigate = createWorkflowStepNavigator({
    currentStep: () => currentStep,
    setCurrentStep(step) { currentStep = step; calls.push(`step:${step}`); },
    document,
    element: (id) => (elements.get(id) ?? null) as HTMLElement | null,
    setWorkspaceStage(step) { calls.push(`workspace:${step}`); },
    renderWorkflowState() { calls.push("render"); },
    renderWorkflowFeedback() { calls.push("feedback"); },
  });

  navigate(2);
  assert.equal(currentStep, 2);
  assert.equal(previous.hidden, true);
  assert.equal(next.hidden, false);
  assert.equal(focused, true);
  assert.deepEqual(calls, ["step:2", "workspace:2", "render", "feedback"]);

  navigate(5);
  assert.equal(currentStep, 2);
  assert.deepEqual(calls, ["step:2", "workspace:2", "render", "feedback"]);
});
