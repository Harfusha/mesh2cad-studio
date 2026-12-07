import assert from "node:assert/strict";
import test from "node:test";
import { cleaningHistoryOptions, createCleaningHistoryRefreshAction, createSavedItemsRefresher, createSavedItemsRenderer } from "../web/dist/app/saved-items.mjs";
import type { CleaningHistoryRefreshDependencies } from "../web/app/saved-items.mts";

interface Deferred<T> {
  promise: Promise<T>;
  resolve(value: T): void;
}

interface Project { id: string; name: string; revision: number }

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(accept => { resolve = accept; });
  return { promise, resolve };
}

function fixture() {
  let project: Project | null = { id: "project-a", name: "Project A", revision: 4 };
  let selectionGeneration = 2;
  let savedProjectGeneration = 3;
  const requests: Array<readonly [string, Deferred<unknown>]> = [];
  const rendered: unknown[] = [];
  const menu = { value: "", options: [{ value: "project-a" }], add(option: { value: string; text: string }) { this.options.push(option); } };
  const refresh = createSavedItemsRefresher({
    currentProject: () => project,
    projectSelectionGeneration: () => selectionGeneration,
    savedProjectGeneration: () => savedProjectGeneration,
    api: path => {
      const request = deferred<unknown>();
      requests.push([path, request]);
      return request.promise;
    },
    projectSelector: () => menu,
    projectOption: current => ({ value: current.id, text: current.id } as HTMLOptionElement),
    renderSavedItems: snapshot => { rendered.push(snapshot); },
  });
  const resolve = (offset: number, batch = offset): void => {
    requests.slice(offset, offset + 4).forEach(([, request], index) => request.resolve([{ kind: index, batch }]));
  };
  return {
    refresh, requests, rendered, menu, resolve,
    setProject(value: Project | null) { project = value; },
    advanceSelection() { selectionGeneration += 1; },
    advanceSavedProject() { savedProjectGeneration += 1; },
    advanceRevision() { if (project) project.revision += 1; },
  };
}

test("refresh reads four project lists and renders without changing project selection state", async () => {
  const f = fixture();
  const request = f.refresh();
  assert.deepEqual(f.requests.map(([path]) => path), [
    "/projects/project-a/assets", "/projects/project-a/cad/candidates",
    "/projects/project-a/workflows", "/projects/project-a/questions",
  ]);
  f.resolve(0);
  await request;
  assert.equal(f.rendered.length, 1);
  assert.equal(f.menu.value, "project-a");
  assert.equal(JSON.stringify(f.rendered[0]), JSON.stringify({
    projectId: "project-a", assets: [{ kind: 0, batch: 0 }], candidates: [{ kind: 1, batch: 0 }],
    workflows: [{ kind: 2, batch: 0 }], questions: [{ kind: 3, batch: 0 }],
  }));
});

for (const change of ["project", "selection", "saved-project", "revision"] as const) {
  test(`refresh drops its response when ${change} changes`, async () => {
    const f = fixture();
    const request = f.refresh();
    if (change === "project") f.setProject({ id: "project-b", name: "Project B", revision: 4 });
    if (change === "selection") f.advanceSelection();
    if (change === "saved-project") f.advanceSavedProject();
    if (change === "revision") f.advanceRevision();
    f.resolve(0);
    await request;
    assert.equal(f.rendered.length, 0);
    assert.equal(f.menu.value, "");
  });
}

test("a slower prior refresh cannot replace a newer list", async () => {
  const f = fixture();
  const first = f.refresh();
  const second = f.refresh();
  f.resolve(4, 1);
  await second;
  f.resolve(0, 0);
  await first;
  assert.equal(f.rendered.length, 1);
  assert.equal(JSON.stringify(f.rendered[0]), JSON.stringify({
    projectId: "project-a", assets: [{ kind: 0, batch: 1 }], candidates: [{ kind: 1, batch: 1 }],
    workflows: [{ kind: 2, batch: 1 }], questions: [{ kind: 3, batch: 1 }],
  }));
});

test("refresh makes no requests without an active project", async () => {
  const f = fixture();
  f.setProject(null);
  await f.refresh();
  assert.equal(f.requests.length, 0);
  assert.equal(f.rendered.length, 0);
});

test("refresh rejects a malformed list response before rendering", async () => {
  const f = fixture();
  const request = f.refresh();
  const rejected = assert.rejects(request, /must return a list/);
  f.requests[0]?.[1].resolve({ malformed: true });
  f.requests.slice(1).forEach(([, pending], index) => pending.resolve([{ batch: index }]));
  await rejected;
  assert.equal(f.rendered.length, 0);
});

interface TestSelect {
  value: string;
  options: Array<{ value: string; text: string }>;
  add(option: { value: string; text: string }): void;
  replaceChildren(...options: { value: string; text: string }[]): void;
}

function savedItemsRendererFixture() {
  const selects = new Map<string, TestSelect>();
  const panels = new Map<string, { hidden: boolean; childElementCount: number }>();
  const buttons = new Map<string, { disabled: boolean }>();
  for (const [id, value] of ([
    ["wizard-model-select", "model-a"], ["wizard-scan-select", "scan-a"],
    ["wizard-cleaning-select", "clean-a"], ["wizard-multiscan-select", "align-a"],
  ] as const)) selects.set(id, { value, options: [{ value: "", text: "choose" }, { value, text: value }],
    add(option) { this.options.push(option); }, replaceChildren(...options) { this.options = options; this.value = ""; } });
  for (const id of ["wizard-saved-models", "wizard-saved-scans", "wizard-saved-cleaning", "wizard-saved-multiscan", "wizard-saved-questions", "wizard-saved-questions-list"])
    panels.set(id, { hidden: false, childElementCount: 0 });
  for (const id of ["wizard-open-model", "wizard-open-scan", "wizard-open-cleaning", "wizard-open-multiscan"])
    buttons.set(id, { disabled: false });
  const questionRenders: unknown[][] = [];
  const resumes: unknown[] = [];
  let signature = "";
  let status: (() => string) | null = null;
  const renderer = createSavedItemsRenderer({
    select: id => selects.get(id) as unknown as HTMLSelectElement,
    panel: id => panels.get(id) as unknown as HTMLElement,
    button: id => buttons.get(id) as unknown as HTMLButtonElement,
    statusElement: () => ({ textContent: "" } as HTMLElement),
    translate: key => key,
    locale: () => "en-US",
    translatedOption: (render, value) => ({ value, text: render() } as HTMLOptionElement),
    bindText: (node, render) => { (node as HTMLElement).textContent = render(); },
    currentCandidateId: () => "model-a",
    currentAssetId: () => "scan-a",
    savedQuestionsSignature: () => signature,
    setSavedQuestionsSignature: value => { signature = value; },
    renderSavedQuestions: (...args) => { questionRenders.push(args); },
    setSavedItemsStatus: render => { status = render; },
    renderProjectResume: snapshot => { resumes.push(snapshot); },
  });
  return { renderer, selects, panels, buttons, questionRenders, resumes, get status() { return status; } };
}

test("cleaning history options include only supported unresolved workflows", () => {
  const options = cleaningHistoryOptions([
    { id: "clean-a", status: "REVIEW_REQUIRED", updated_at: "2026-01-02T00:00:00Z", payload: { kind: "MANUAL_FIXTURE_CUT" } },
    { id: "candidate-work", status: "REVIEW_REQUIRED", payload: { kind: "MANUAL_FIXTURE_CUT", candidate_id: "model-a" } },
    { id: "completed", status: "COMPLETED", payload: { kind: "MANUAL_FIXTURE_CUT" } },
    { id: "unknown", status: "NEEDS_REVIEW", payload: { kind: "UNKNOWN" } },
  ], key => key, "en-US");
  assert.equal(options.length, 1);
  assert.equal(options[0]?.id, "clean-a");
  assert.match(options[0]?.label ?? "", /^app\.cleaningHistoryOptions\.stand\.marking/);
});

test("saved item rendering preserves choices and updates panels, status and resume counts", () => {
  const f = savedItemsRendererFixture();
  const snapshot = {
    projectId: "project-a",
    assets: [{ asset_id: "scan-a", original_name: "Scan A", calibrated: true }],
    candidates: [{ candidate_id: "model-a" }, { candidate_id: "model-b" }],
    workflows: [
      { id: "clean-a", status: "NEEDS_REVIEW", payload: { kind: "MANUAL_FIXTURE_CUT" } },
      { id: "align-a", type: "MULTISCAN_REGISTRATION", status: "REVIEW_REQUIRED", payload: { sources: [{ asset_id: "scan-a", original_name: "Scan A" }] } },
    ],
    questions: [{ id: "question-a", status: "PENDING" }],
  };
  f.renderer(snapshot);
  assert.equal(f.selects.get("wizard-model-select")?.value, "model-a");
  assert.equal(f.selects.get("wizard-scan-select")?.value, "scan-a");
  assert.equal(f.selects.get("wizard-cleaning-select")?.value, "clean-a");
  assert.equal(f.selects.get("wizard-multiscan-select")?.value, "align-a");
  assert.equal(f.panels.get("wizard-saved-models")?.hidden, false);
  assert.equal(f.panels.get("wizard-saved-scans")?.hidden, false);
  assert.equal(f.buttons.get("wizard-open-model")?.disabled, false);
  assert.match(f.status?.() ?? "", /waiting.for.an.answer/);
  assert.equal(f.questionRenders.length, 1);
  assert.equal(f.resumes.length, 1);
  f.renderer(snapshot);
  assert.equal(f.questionRenders.length, 1);
});

function cleaningHistoryRefreshFixture(overrides: Partial<CleaningHistoryRefreshDependencies> = {}) {
  const calls: unknown[][] = [];
  let projectId: string | undefined = "project-a";
  let generation = 3;
  const options: { value: string; text: string }[] = [];
  const menu = {
    options,
    replaceChildren(option?: { value: string; text: string }) { options.splice(0, options.length, ...(option ? [option] : [])); },
    add(option: { value: string; text: string }) { options.push(option); },
  };
  const deps: CleaningHistoryRefreshDependencies = {
    projectId: () => projectId,
    generation: () => generation,
    requestWorkflows: async id => { calls.push(["request", id]); return [{
      id: "clean-a", status: "NEEDS_REVIEW", payload: { kind: "MANUAL_FIXTURE_CUT" },
    }]; },
    menu: () => menu as unknown as HTMLSelectElement,
    translate: key => key,
    locale: () => "en-US",
    translatedOption: (render, value) => ({ value, text: render() } as HTMLOptionElement),
    report: render => calls.push(["report", render()]),
    missingProjectError: () => new Error("Choose a project first."),
    ...overrides,
  };
  return {
    calls,
    options,
    refresh: createCleaningHistoryRefreshAction(deps),
    changeProject(id: string | undefined) { projectId = id; },
    changeGeneration(value: number) { generation = value; },
  };
}

test("refreshes the saved cleaning menu and reports available proposals", async () => {
  const subject = cleaningHistoryRefreshFixture();
  await subject.refresh();
  assert.deepEqual(subject.calls, [
    ["request", "project-a"],
    ["report", "app.module.choose.an.unfinished.proposal"],
  ]);
  assert.deepEqual(subject.options.map(option => option.value), ["", "clean-a"]);
});

test("reports when no saved cleaning proposal is available", async () => {
  const subject = cleaningHistoryRefreshFixture({ requestWorkflows: async () => [] });
  await subject.refresh();
  assert.deepEqual(subject.calls, [["report", "app.module.this.project.has.no.unfinished.proposals"]]);
  assert.deepEqual(subject.options.map(option => option.value), [""]);
});

test("ignores a saved-workflow response after project changes", async () => {
  let subject: ReturnType<typeof cleaningHistoryRefreshFixture>;
  subject = cleaningHistoryRefreshFixture({ requestWorkflows: async () => {
    subject.changeProject("project-b");
    return [{ id: "clean-a", status: "NEEDS_REVIEW", payload: { kind: "MANUAL_FIXTURE_CUT" } }];
  } });
  await subject.refresh();
  assert.deepEqual(subject.options, []);
  assert.deepEqual(subject.calls, []);
});

test("requires a selected project before requesting saved cleaning workflows", async () => {
  const subject = cleaningHistoryRefreshFixture({ projectId: () => undefined });
  await assert.rejects(subject.refresh(), /Choose a project first/);
  assert.deepEqual(subject.calls, []);
});
