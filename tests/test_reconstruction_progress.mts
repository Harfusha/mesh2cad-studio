import assert from "node:assert/strict";
import test from "node:test";
import {
  createReconstructionProgressController,
  RECONSTRUCTION_JOB_TITLES,
  RECONSTRUCTION_STAGE_KEYS,
  type ReconstructionJobRecord,
} from "../web/dist/app/reconstruction-progress.mjs";

type FakeElement = {
  hidden: boolean;
  disabled: boolean;
  max: number;
  value: number;
  className: string;
  dataset: Record<string, string>;
  classList: { remove(...tokens: string[]): void };
  textContent: string | null;
  text?: () => string;
};

function makeElement(): FakeElement {
  const element: FakeElement = {
    hidden: false, disabled: false, max: 0, value: 0, className: "", dataset: {}, textContent: null,
    classList: { remove(...tokens) { element.className = element.className.split(" ").filter(token => !tokens.includes(token)).join(" "); } },
  };
  return element;
}

function createHarness(pendingCommands: ReadonlySet<string> = new Set()) {
  const elements = new Map<string, FakeElement>();
  const get = (id: string): FakeElement => {
    let found = elements.get(id);
    if (!found) { found = makeElement(); elements.set(id, found); }
    return found;
  };
  for (const stage of RECONSTRUCTION_STAGE_KEYS) get(`reconstruction-step-${stage}`);
  const state: { reconstructionJob: ReconstructionJobRecord | null; reconstructionJobId: string } = { reconstructionJob: null, reconstructionJobId: "job-1" };
  let workflowRenderCount = 0;
  const controller = createReconstructionProgressController({
    state,
    activeJobStates: ["QUEUED", "RUNNING", "PAUSE_REQUESTED", "CANCEL_REQUESTED"],
    reconstructionJobTitles: RECONSTRUCTION_JOB_TITLES,
    element: (id: string) => get(id) as unknown as HTMLElement,
    translate: (key: string, values?: Record<string, string | number | null | undefined>) => values ? `${key}:${JSON.stringify(values)}` : `translated:${key}`,
    bindText(target: Element | null | undefined, render: () => string) { if (target) (target as unknown as FakeElement).text = render; },
    projectErrorMessage: (error: unknown) => `friendly:${String(error)}`,
    commandPending: (id: string | null | undefined) => id !== undefined && id !== null && pendingCommands.has(id),
    renderWorkflowState() { workflowRenderCount += 1; },
  });
  return { controller, state, get, workflowRenderCount: () => workflowRenderCount };
}

test("running reconstruction updates stage progress and command controls", () => {
  const { controller, state, get, workflowRenderCount } = createHarness();
  const job = {
    id: "job-1",
    status: "RUNNING",
    current_step: "point_cloud_analyzed",
    last_saved_stage: "scan_loaded",
    progress: { stage: "primitives_segmented", total_stages: 8, completed_stages: 2 },
  };

  controller.render(job);

  assert.equal(state.reconstructionJob, job);
  assert.equal(get("wizard-reconstruction-progress").max, 8);
  assert.equal(get("wizard-reconstruction-progress").value, 2);
  assert.equal(get("reconstruction-step-scan_loaded").className, "done");
  assert.equal(get("reconstruction-step-primitives_segmented").className, "active");
  assert.equal(get("wizard-reconstruction-pause").hidden, false);
  assert.equal(get("wizard-reconstruction-cancel").hidden, false);
  assert.equal(get("wizard-reconstruction-resume").hidden, true);
  assert.equal(get("wizard-reconstruction-skeleton").hidden, false);
  assert.equal(get("wizard-reconstruction-pause-help").hidden, false);
  assert.match(get("wizard-reconstruction-status").text?.() ?? "", /saved/);
  assert.equal(workflowRenderCount(), 1);
});

test("paused reconstruction retains its last stage and disables a pending resume", () => {
  const { controller, get, workflowRenderCount } = createHarness(new Set(["job-1"]));
  const job = { id: "job-1", status: "PAUSED", last_saved_stage: "mesh_prepared", progress: { completed_stages: 6 } };

  controller.render(job);

  assert.equal(get("wizard-reconstruction-pause").hidden, true);
  assert.equal(get("wizard-reconstruction-cancel").hidden, false);
  assert.equal(get("wizard-reconstruction-resume").hidden, false);
  assert.equal(get("wizard-reconstruction-resume").disabled, true);
  assert.equal(get("wizard-reconstruction-skeleton").hidden, true);
  assert.equal(get("wizard-reconstruction-pause-help").hidden, true);
  assert.match(get("wizard-reconstruction-status").text?.() ?? "", /interrupted/);
  assert.equal(workflowRenderCount(), 1);
});

test("reset clears progress, stage state and reconstruction controls", () => {
  const { controller, get } = createHarness();
  controller.render({ status: "RUNNING", progress: { total_stages: 8, completed_stages: 4 } });
  get("wizard-reconstruction-status").dataset["kind"] = "error";

  controller.reset();

  assert.equal(get("wizard-reconstruction-progress").value, 0);
  assert.equal(get("wizard-reconstruction-progress").max, 7);
  assert.equal(get("wizard-reconstruction-progress-count").textContent, "0 / 7");
  assert.equal(get("wizard-reconstruction-skeleton").hidden, true);
  assert.equal(get("wizard-reconstruction-pause-help").hidden, true);
  assert.equal(get("wizard-reconstruction-pause").hidden, true);
  assert.equal(get("wizard-reconstruction-pause").disabled, false);
  assert.equal(get("wizard-reconstruction-resume").hidden, true);
  assert.equal(get("wizard-reconstruction-cancel").hidden, true);
  assert.equal(get("wizard-reconstruction-status").dataset["kind"], undefined);
  assert.equal(get("reconstruction-step-point_cloud_analyzed").className, "");
});
