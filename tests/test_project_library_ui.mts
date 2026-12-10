import assert from "node:assert/strict";
import test from "node:test";
import { filterProjects, readProjectSnapshot, type ProjectSnapshot as LibraryProjectSnapshot } from "../web/app/project-library.mts";
import { createProjectCreator, createProjectOpener } from "../web/app/project-controller.mts";
import { createSavedScanOpener, type SavedScanAsset } from "../web/app/saved-scan-opener.mts";
import { createProjectListController, parseProjectList } from "../web/app/project-list-controller.mts";
import { createProjectOverviewRenderer } from "../web/app/project-overview.mts";
import { createProjectChoiceLabeler } from "../web/app/project-choice.mts";
import { createProjectFeedbackController } from "../web/app/project-feedback.mts";
import { createProjectActionSynchronizer } from "../web/app/project-actions.mts";
import { createProjectResumeRenderer, parseProjectResumeSnapshot } from "../web/app/project-resume.mts";

interface Project { id: string; name?: string; revision?: number; [field: string]: unknown }
interface Asset { asset_id: string; [field: string]: unknown }
interface Candidate { candidate_id: string; [field: string]: unknown }
interface ProjectSnapshot { project: Project; job?: { id: string; status: string }; reconstruction?: unknown }
interface Deferred<T> { promise: Promise<T>; resolve(value: T): void; reject(error: Error): void }
interface Request extends Deferred<unknown> { id?: string; path?: string; method: string | undefined; body: unknown }
interface MockNode {
  value: string;
  dataset: Record<string, string | undefined>;
  text?: string;
  hidden?: boolean;
  options: unknown[];
  setAttribute(name: string, value: string): void;
  removeAttribute(name?: string): void;
  focus(): void;
  add(option: unknown): void;
  replaceChildren(...options: unknown[]): void;
}
class OverviewElement {
  readonly tagName: string;
  className = "";
  dataset: Record<string, string | undefined> = {};
  hidden = false;
  disabled = false;
  value = "";
  dateTime = "";
  type = "";
  text = "";
  id = "";
  tabIndex = 0;
  focused = false;
  open = false;
  scrolled = false;
  clicks = 0;
  children: OverviewElement[] = [];
  parent: OverviewElement | null = null;
  attributes = new Map<string, string>();
  onclick: (() => void) | null = null;
  constructor(tagName: string) { this.tagName = tagName; }
  append(...children: OverviewElement[]): void { for (const child of children) child.parent = this; this.children.push(...children); }
  replaceChildren(...children: OverviewElement[]): void { this.children = children; }
  getAttribute(name: string): string | null {
    if (name === "data-open-project") return this.dataset["openProject"] ?? null;
    return this.attributes.get(name) ?? null;
  }
  setAttribute(name: string, value: string): void { this.attributes.set(name, value); }
  toggleAttribute(name: string, force: boolean): void {
    if (force) this.attributes.set(name, ""); else this.attributes.delete(name);
    if (name === "disabled") this.disabled = force;
  }
  closest(selector: string): OverviewElement | null {
    let node = this.parent;
    while (node && node.tagName !== selector) node = node.parent;
    return node;
  }
  querySelectorAll<T extends Element = Element>(selector = ""): NodeListOf<T> {
    if (selector.includes("adaptive-workflow")) {
      const descendants = (nodes: OverviewElement[]): OverviewElement[] => nodes.flatMap(node => [node, ...descendants(node.children)]);
      return descendants(this.children).filter(node => node.dataset["adaptiveWorkflowId"] || node.dataset["adaptiveWorkflowIdentity"]) as unknown as NodeListOf<T>;
    }
    const buttons = this.children.flatMap(card => card.children.flatMap(child =>
      child.dataset["openProject"] ? [child] : child.children.filter(item => item.dataset["openProject"])));
    return buttons as unknown as NodeListOf<T>;
  }
  focus(): void { this.focused = true; }
  click(): void { this.clicks++; }
  matches(selector: string): boolean { return selector === this.tagName; }
  querySelector(): OverviewElement | null { return this.children[0] ?? null; }
  scrollIntoView(): void { this.scrolled = true; }
}
type FeedbackValue = string | (() => string);
interface ProjectContext {
  state: { project: Project | null; projects: Project[]; asset: Asset | null; candidate: Candidate | null };
  projectOpenGeneration: number;
  projectCreatePending: boolean;
  pendingProjectId: string;
  savedItemsStatus(): string;
  savedResumeSnapshot: unknown;
  projectsRefreshGeneration: number;
  projectsRefreshPending: boolean;
  projectFeedbackGeneration: number;
  step: number;
  $(id: string): MockNode;
  document: { body: { dataset: { studioView: string } } };
  t(key: string, values?: Record<string, string | number>): string;
  projectErrorMessage(error: unknown): string;
  setProjectFeedback(message: FeedbackValue, kind: string, retry?: () => unknown): number;
  setCreateFeedback(message: FeedbackValue, kind: string, retry?: () => unknown): void;
  bindText(target: MockNode, render: () => string): void;
  syncProjectActions(): void;
  report(): void;
  enterProjectWorkspace(): void;
  readProjectSnapshot(read: unknown, id: string): Promise<unknown>;
  api(path: string, method?: string, body?: unknown): Promise<unknown>;
  applyProjectSnapshot(snapshot: unknown): void;
  renderProjectChoices(projects: Project[]): void;
  renderProjectsOverview(): void;
  refreshProjectLibrary(options?: { created?: boolean }): Promise<unknown>;
  openProject(id: string, options?: { enterWorkspace?: boolean; reload?: boolean }): Promise<boolean>;
  invalidateProjectRefresh(): void;
  createProject(name: string, options?: { enterWorkspace?: boolean }): Promise<Project | null>;
  refreshProjects(): Promise<Project[]>;
  renderProjectResume(): void;
  openSavedScan(id: string): Promise<unknown>;
  translatedOption(render: () => string, value: string): unknown;
  projectChoiceName(project: Project): string;
  projectChoiceLabel(project: Project): string;
  projectSelectionGeneration: number;
  savedProjectGeneration: number;
  candidateSelectionGeneration: number;
  run(action: () => void): void;
  resetCandidatePreview(): void;
  invalidateCleaningReview(): void;
  clearCleaningExclusions(): void;
  renderAssets(): void;
  selectAsset(asset: Asset): void;
  refreshReferencePhotos(): Promise<unknown[]>;
  loadAssetPreview(id: string): Promise<unknown>;
}
interface Fixture {
  context: ProjectContext;
  projectLists: ReturnType<typeof createProjectListController>;
  requests: Request[];
  applied: unknown[];
  feedback: [FeedbackValue, string, (() => unknown)?][];
  navigations: string[];
  refreshes: { created?: boolean }[];
  node(id: string): MockNode;
}

function deferred<T = unknown>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((accept, fail) => { resolve = accept; reject = fail; });
  return { promise, resolve, reject };
}

function requestAt(fixture: Fixture, index: number): Request {
  const request = fixture.requests[index];
  assert.ok(request, `Missing request ${index}`);
  return request;
}

function last<T>(items: readonly T[]): T {
  const item = items.at(-1);
  assert.ok(item, "Expected at least one item");
  return item;
}

function fixture(): Fixture {
  const requests: Request[] = [];
  const applied: unknown[] = [];
  const feedback: Fixture["feedback"] = [];
  const navigations: string[] = [];
  const refreshes: Fixture["refreshes"] = [];
  const nodes = new Map<string, MockNode>();
  const node = (id: string): MockNode => {
    let value = nodes.get(id);
    if (!value) {
      value = {
        value: id === "projects-overview-name" ? "Bracket" : "",
        options: [], dataset: {},
        setAttribute() {}, removeAttribute() {}, focus() {},
        add(option) { this.options.push(option); },
        replaceChildren(...options) { this.options = options; this.value = ""; },
      };
      nodes.set(id, value);
    }
    return value;
  };
  const context = {
    state: { project: { id: "old", name: "Existing part", revision: 9 }, projects: [],
      asset: { asset_id: "scan-old" }, candidate: { candidate_id: "model-old" } },
    projectOpenGeneration: 0, projectCreatePending: false, pendingProjectId: "",
    savedItemsStatus: () => "Current project saved work",
    savedResumeSnapshot: null,
    projectsRefreshGeneration: 0, projectsRefreshPending: false, projectFeedbackGeneration: 0, step: 0,
    $: node,
    document: { body: { dataset: { studioView: "projects" } } },
    t: (key: string, values?: Record<string, string | number>) => key === "app.projectChoiceName.unknown.date"
      ? "Unknown date" : key === "app.projectChoiceName.created.project"
        ? ` (${String(values?.["p1"])} #${String(values?.["p2"])})` : key,
    translatedOption: (render: () => string, value: string) => ({ value, text: render() }),
    projectChoiceName: (project: Project) => project.name ?? project.id,
    projectChoiceLabel: (project: Project) => project.name ?? project.id,
    projectErrorMessage: (error: unknown) => error instanceof Error ? error.message : "Unknown error",
    setProjectFeedback: (message: FeedbackValue, kind: string, retry?: () => unknown) => {
      const generation = ++context.projectFeedbackGeneration;
      feedback.push(retry ? [message, kind, retry] : [message, kind]);
      return generation;
    },
    setCreateFeedback: (message: FeedbackValue, kind: string, retry?: () => unknown) => {
      feedback.push(retry ? [message, kind, retry] : [message, kind]);
    },
    bindText: (target: MockNode, render: () => string) => { target.text = render(); },
    syncProjectActions() {}, report() {},
    enterProjectWorkspace: () => { if (context.state.project) navigations.push(context.state.project.id); },
    readProjectSnapshot: (_read: unknown, id: string) => {
      const request = deferred<unknown>(); requests.push({ id, method: undefined, body: undefined, ...request }); return request.promise;
    },
    api: (apiPath: string, method?: string, body?: unknown) => {
      const request = deferred<unknown>(); requests.push({ path: apiPath, method, body, ...request }); return request.promise;
    },
    applyProjectSnapshot: (snapshot: unknown) => {
      applied.push(snapshot);
      context.state.project = (snapshot as ProjectSnapshot).project;
    },
    renderProjectChoices: (projects: Project[]) => { context.state.projects = projects; },
    renderProjectsOverview() {},
    refreshProjectLibrary: (options: { created?: boolean } = {}) => {
      refreshes.push(options); return new Promise<unknown>(() => {});
    },
  } as unknown as ProjectContext;

  const projectChoiceLabels = createProjectChoiceLabeler({
    projects: () => context.state.projects,
    intlLocale: () => "en-US",
    translate: (key, values) => context.t(key, values),
  });
  context.projectChoiceName = projectChoiceLabels.projectChoiceName;
  context.projectChoiceLabel = projectChoiceLabels.projectChoiceLabel;

  context.openProject = createProjectOpener({
    opening: {
      get generation() { return context.projectOpenGeneration; },
      set generation(value: number) { context.projectOpenGeneration = value; },
      get pendingId() { return context.pendingProjectId; },
      set pendingId(value: string) { context.pendingProjectId = value; },
    },
    currentProjectId: () => context.state.project?.id,
    projects: () => context.state.projects,
    setProjectSelectors: id => { node("project-list").value = id; node("wizard-project-select").value = id; },
    get savedItemsStatus() { return context.savedItemsStatus; },
    readProjectSnapshot: async id => await context.readProjectSnapshot(() => Promise.resolve(null), id) as LibraryProjectSnapshot,
    setProjectFeedback: (message, kind, retry) => context.setProjectFeedback(message ?? "", kind ?? "info", retry),
    bindSavedStatus: render => context.bindText(node("wizard-saved-status"), render),
    syncProjectActions: context.syncProjectActions,
    enterProjectWorkspace: context.enterProjectWorkspace,
    applyProjectSnapshot: snapshot => context.applyProjectSnapshot(snapshot),
    translate: key => context.t(key),
    projectErrorMessage: context.projectErrorMessage,
    studioView: () => context.document.body.dataset.studioView,
    report: () => context.report(),
  });
  context.renderProjectResume = createProjectResumeRenderer({
    document: context.document as unknown as Document,
    panel: () => node("wizard-resume") as unknown as HTMLElement,
    actions: () => node("wizard-resume-actions") as unknown as HTMLElement,
    savedSnapshot: () => context.savedResumeSnapshot,
    setSavedSnapshot: snapshot => { context.savedResumeSnapshot = snapshot; },
    currentProjectId: () => context.state.project?.id,
    hasWorkspaceContent: () => Boolean(context.state.asset || context.state.candidate),
    controlWorkflow: async () => {},
    reportWorkflowError: () => {},
    pendingAlignments: () => 0,
    pendingEdits: () => 0,
    bindText: (target, render) => context.bindText(target as unknown as MockNode, render),
    translate: (key, values) => context.t(key, values),
    editorWorkspace: () => null,
    sourcesToggle: () => null,
    savedProjects: () => null,
    target: () => null,
  });
  const projectLists = createProjectListController({
    state: context.state,
    refresh: {
      get generation() { return context.projectsRefreshGeneration; },
      set generation(value: number) { context.projectsRefreshGeneration = value; },
      get pending() { return context.projectsRefreshPending; },
      set pending(value: boolean) { context.projectsRefreshPending = value; },
    },
    readProjectList: () => context.api("/projects", "GET", null),
    selectors: () => ({ list: node("project-list"), saved: node("wizard-project-select") }),
    translatedOption: (render, value) => context.translatedOption(render, value),
    translate: key => context.t(key),
    projectChoiceName: project => context.projectChoiceName(project as Project),
    projectChoiceLabel: project => context.projectChoiceLabel(project as Project),
    renderProjectsOverview: () => context.renderProjectsOverview(),
    setProjectFeedback: (message, kind, retry) => context.setProjectFeedback(message ?? "", kind ?? "info", retry),
    isProjectFeedbackCurrent: generation => context.projectFeedbackGeneration === generation,
    projectErrorMessage: context.projectErrorMessage,
  });
  context.renderProjectChoices = projectLists.renderProjectChoices;
  context.refreshProjects = projectLists.refreshProjects;
  context.invalidateProjectRefresh = projectLists.invalidateProjectRefresh;
  context.createProject = createProjectCreator({
    opening: {
      get generation() { return context.projectOpenGeneration; },
      set generation(value: number) { context.projectOpenGeneration = value; },
      get pendingId() { return context.pendingProjectId; },
      set pendingId(value: string) { context.pendingProjectId = value; },
    },
    creating: {
      get pending() { return context.projectCreatePending; },
      set pending(value: boolean) { context.projectCreatePending = value; },
    },
    projects: () => context.state.projects,
    createProjectRequest: name => context.api("/projects", "POST", { name }),
    markProjectNameInvalid: invalid => invalid
      ? node("projects-overview-name").setAttribute("aria-invalid", "true")
      : node("projects-overview-name").removeAttribute("aria-invalid"),
    focusProjectName: () => node("projects-overview-name").focus(),
    clearProjectNameIfMatches: name => { const input = node("projects-overview-name"); if (input.value.trim() === name) input.value = ""; },
    isProjectsView: () => context.document.body.dataset.studioView === "projects",
    setProjectFeedback: (message, kind, retry) => context.setProjectFeedback(message ?? "", kind ?? "info", retry),
    setCreateFeedback: (message, kind) => context.setCreateFeedback(message ?? "", kind ?? "info"),
    syncProjectActions: context.syncProjectActions,
    invalidateProjectRefresh: projectLists.invalidateProjectRefresh,
    renderProjectChoices: projects => context.renderProjectChoices([...projects]),
    applyProjectSnapshot: snapshot => context.applyProjectSnapshot(snapshot),
    report: () => context.report(),
    enterProjectWorkspace: context.enterProjectWorkspace,
    refreshProjectLibrary: options => context.refreshProjectLibrary(options),
    translate: key => context.t(key),
    projectErrorMessage: context.projectErrorMessage,
    openProject: (id, options) => context.openProject(id, options),
  });
  return { context, projectLists, requests, applied, feedback, navigations, refreshes, node };
}

test("project opening reads all prerequisites before producing a complete snapshot", async () => {
  const calls: string[] = [];
  const pending: Deferred<unknown>[] = [];
  const result = readProjectSnapshot(path => {
    calls.push(path); const next = deferred<unknown>(); pending.push(next); return next.promise;
  }, "project-a");
  assert.equal(calls.length, 6);
  assert.ok(calls.every(requestPath => requestPath.startsWith("/projects/project-a")));
  let settled = false; result.then(() => { settled = true; });
  pending[0]?.resolve({ id: "project-a", name: "Project A", revision: 0 }); pending[1]?.resolve([]); pending[2]?.resolve([]);
  pending[3]?.resolve({ photos: [] }); pending[4]?.resolve([]);
  await Promise.resolve(); assert.equal(settled, false);
  pending[5]?.resolve([]);
  const snapshot = await result;
  assert.equal(snapshot.project["id"], "project-a");
  assert.equal(snapshot.job, null);
});

test("a resumable build must also be readable before a project snapshot is ready", async () => {
  const calls: string[] = [];
  const job = deferred<unknown>();
  const reconstruction = { id: "job-a", type: "SMART_GPU_RECONSTRUCTION", status: "PAUSED", updated_at: "2026-11-29T10:00:00Z" };
  const result = readProjectSnapshot(path => {
    calls.push(path);
    if (path.endsWith("/workflows")) return Promise.resolve([reconstruction]);
    if (path.includes("/reconstruction-jobs/")) return job.promise;
    return Promise.resolve(path.endsWith("/project-a") ? { id: "project-a", name: "Project A", revision: 0 } : []);
  }, "project-a");
  await Promise.resolve(); await Promise.resolve();
  job.resolve({ id: "job-a", status: "PAUSED" });
  const snapshot = await result;
  assert.equal(calls.at(-1), "/projects/project-a/smart-gpu/reconstruction-jobs/job-a");
  assert.equal((snapshot.job as { status: string }).status, "PAUSED");
  assert.equal(snapshot.reconstruction, reconstruction);
});

test("project search matches Czech names without accents and preserves user content", () => {
  const projects = [{ id: "a", name: "Příruba motoru" }, { id: "b", name: "Workshop Bracket" }];
  assert.deepEqual(filterProjects(projects, "MOTORU priruba"), [projects[0]]);
  assert.deepEqual(filterProjects(projects, "BRACKET"), [projects[1]]);
  assert.deepEqual(filterProjects(projects, "absent"), []);
  assert.deepEqual(filterProjects(projects, "  "), projects);
  assert.equal(projects[0]?.name, "Příruba motoru");
});

test("project search keeps the same results with a Turkish browser locale", async t => {
  const localeLowerCase = String.prototype.toLocaleLowerCase;
  t.mock.method(String.prototype, "toLocaleLowerCase", function (this: string) {
    return localeLowerCase.call(this, "tr");
  });
  const project = { id: "c", name: "İpek fixture" };
  assert.deepEqual(filterProjects([project], "ipek"), [project]);
});

test("duplicate project labels include stable ordinals and date fallback", () => {
  const projects = [
    { id: "a", name: "Bracket", created_at: "2026-01-02T03:04:00Z", revision: 3 },
    { id: "b", name: "Bracket", created_at: "invalid", revision: 4 },
    { id: "c", name: "Plate", revision: 1 },
  ];
  const labels = createProjectChoiceLabeler({
    projects: () => projects,
    intlLocale: () => "en-US",
    translate: (key, values) => key === "app.projectChoiceName.unknown.date"
      ? "Unknown date" : key === "app.projectChoiceName.created.project"
        ? ` (${String(values?.p1)} #${String(values?.p2)})` : key,
  });
  const first = labels.projectChoiceName(projects[0]!);
  assert.match(first, /Bracket \(.+ #1\)$/);
  assert.equal(labels.projectChoiceName(projects[1]!), "Bracket (Unknown date #2)");
  assert.equal(labels.projectChoiceName(projects[2]!), "Plate");
  assert.equal(labels.projectChoiceLabel(projects[0]!), `${first} · rev 3`);
});

test("project feedback owns generations, alert roles and retry actions", () => {
  const projectFeedback = new OverviewElement("div");
  const retryButton = new OverviewElement("button");
  const createFeedback = new OverviewElement("div");
  const controller = createProjectFeedbackController({
    projectFeedback: () => projectFeedback as unknown as HTMLElement,
    retryButton: () => retryButton as unknown as HTMLButtonElement,
    createFeedback: () => createFeedback as unknown as HTMLElement,
    bindText: (target, render) => { (target as unknown as OverviewElement).text = render(); },
  });
  let retries = 0;
  const first = controller.setProjectFeedback(() => "Loading");
  const latest = controller.setProjectFeedback("Failed", "error", () => { retries++; });
  assert.equal(controller.isCurrentGeneration(first), false);
  assert.equal(controller.isCurrentGeneration(latest), true);
  assert.equal(projectFeedback.text, "Failed");
  assert.equal(projectFeedback.hidden, false);
  assert.equal(projectFeedback.getAttribute("role"), "alert");
  assert.equal(retryButton.hidden, false);
  retryButton.onclick?.();
  assert.equal(retries, 1);
  controller.setCreateFeedback("Creating", "info");
  assert.equal(createFeedback.text, "Creating");
  assert.equal(createFeedback.getAttribute("role"), "status");
});

test("project actions expose pending, refresh and current-project state to controls", () => {
  const elements = new Map<string, OverviewElement>();
  const element = (id: string): OverviewElement => {
    let value = elements.get(id);
    if (!value) { value = new OverviewElement(id); elements.set(id, value); }
    return value;
  };
  const currentCard = new OverviewElement("article");
  const current = new OverviewElement("button"); current.dataset["openProject"] = "current"; current.dataset["projectName"] = "Current";
  currentCard.append(current);
  const pendingCard = new OverviewElement("article");
  const pending = new OverviewElement("button"); pending.dataset["openProject"] = "pending"; pending.dataset["projectName"] = "Pending";
  pendingCard.append(pending);
  for (const id of ["projects-overview-create", "projects-overview-name", "projects-overview-submit",
    "create", "project-list", "wizard-project-select", "projects-overview-refresh", "refresh-projects", "projects-overview-list"]) element(id);
  const buttons = [current, pending];
  const doc = {
    getElementById: (id: string) => elements.get(id) ?? null,
    querySelectorAll: () => buttons,
  } as unknown as Document;
  const projects = [{ id: "current", name: "Current part" }, { id: "pending", name: "Pending part" }];
  let creating = false;
  let refreshing = true;
  let pendingId = "pending";
  const sync = createProjectActionSynchronizer({
    document: doc,
    projectCreatePending: () => creating,
    projectsRefreshPending: () => refreshing,
    pendingProjectId: () => pendingId,
    currentProjectId: () => "current",
    projects: () => projects,
    projectChoiceName: project => project.name ?? project.id,
    bindText: (target, draw) => { (target as unknown as OverviewElement).text = draw(); },
    bindAttribute: (target, name, draw) => (target as unknown as OverviewElement).setAttribute(name, draw()),
    translate: (key, values) => `${key}:${String(values?.["name"] ?? "")}`,
  });
  sync();
  assert.equal(element("projects-overview-create").getAttribute("aria-busy"), "false");
  assert.equal(element("projects-overview-list").getAttribute("aria-busy"), "true");
  assert.equal(element("projects-overview-refresh").disabled, true);
  assert.equal(current.disabled, false);
  assert.equal(current.text, "home.returnToWorkspace:");
  assert.equal(current.getAttribute("aria-label"), "home.returnToWorkspace: · Current");
  assert.equal(pending.disabled, true);
  assert.equal(pendingCard.getAttribute("aria-busy"), "true");
  assert.equal(pending.text, "home.opening:Pending part");

  creating = true; refreshing = false; pendingId = "";
  sync();
  assert.equal(element("projects-overview-create").getAttribute("aria-busy"), "true");
  assert.equal(element("projects-overview-name").disabled, true);
  assert.equal(element("projects-overview-submit").text, "home.creating:");
  assert.equal(element("projects-overview-refresh").disabled, false);
  assert.equal(current.disabled, true);
});

test("project resume renders grouped counts and opens the saved-work destination", () => {
  const panel = new OverviewElement("section");
  const actions = new OverviewElement("div");
  const workspace = new OverviewElement("div"); workspace.dataset["sourcesCollapsed"] = "true";
  const sourcesToggle = new OverviewElement("button");
  const savedProjects = new OverviewElement("details");
  const questions = new OverviewElement("div");
  const questionInput = new OverviewElement("input"); questions.append(questionInput);
  const targets = new Map<string, OverviewElement>([["wizard-saved-questions", questions]]);
  const document = { createElement: (tag: string) => new OverviewElement(tag) } as unknown as Document;
  const snapshot = parseProjectResumeSnapshot({
    projectId: "active", assets: [{}], candidates: [{}], workflows: [{ id: "workflow" }], questions: [{ status: "PENDING" }],
  });
  assert.ok(snapshot);
  let stored: unknown;
  let workspaceContent = false;
  const render = createProjectResumeRenderer({
    document,
    panel: () => panel as unknown as HTMLElement,
    actions: () => actions as unknown as HTMLElement,
    savedSnapshot: () => stored,
    setSavedSnapshot: value => { stored = value; },
    currentProjectId: () => "active",
    hasWorkspaceContent: () => workspaceContent,
    controlWorkflow: async () => {},
    reportWorkflowError: () => {},
    pendingAlignments: () => 1,
    pendingEdits: () => 2,
    bindText: (target, draw) => { (target as unknown as OverviewElement).text = draw(); },
    translate: (key, values) => `${key}:${String(values?.["count"] ?? "")}`,
    editorWorkspace: () => workspace as unknown as HTMLElement,
    sourcesToggle: () => sourcesToggle as unknown as HTMLElement,
    savedProjects: () => savedProjects as unknown as HTMLDetailsElement,
    target: id => (targets.get(id) as unknown as HTMLElement | undefined) ?? null,
  });
  assert.throws(() => parseProjectResumeSnapshot({ projectId: "active", assets: [], candidates: [], workflows: [], questions: [{ }] }), /missing its status/);
  render({ projectId: "stale" });
  assert.equal(panel.hidden, true);
  assert.equal(actions.children.length, 0);
  render(snapshot);
  assert.equal(panel.hidden, false);
  assert.deepEqual(actions.children.map(button => button.dataset["resumeTarget"]), [
    "wizard-saved-questions", "wizard-multiscan-select", "wizard-cleaning-select", "wizard-model-select", "wizard-scan-select",
  ]);
  assert.equal(actions.children[0]?.text, "home.resumeQuestions:1");
  const firstButton = actions.children[0];
  render(snapshot);
  assert.equal(actions.children[0], firstButton);
  render({ projectId: "stale" });
  assert.equal(actions.children.length, 0);
  render(snapshot);
  assert.notEqual(actions.children[0], firstButton);
  actions.children[0]?.onclick?.();
  assert.equal(workspaceContent, false);
  assert.equal(sourcesToggle.clicks, 1);
  assert.equal(savedProjects.open, true);
  assert.equal(questions.scrolled, true);
  assert.equal(questionInput.focused, true);
  workspaceContent = true;
  render(snapshot);
  assert.equal(panel.hidden, true);
});

test("project resume exposes lifecycle controls for active adaptive workflows", () => {
  const panel = new OverviewElement("section");
  const actions = new OverviewElement("div");
  const documentState = { activeElement: null as Element | null, createElement: (tag: string) => new OverviewElement(tag) };
  const document = documentState as unknown as Document;
  const snapshot = parseProjectResumeSnapshot({
    projectId: "active", assets: [{ asset_id: "asset-bracket", original_name: "bracket-left.ply" }], candidates: [], questions: [],
    workflows: [
      { id: "mode-running", type: "DESIGN_AROUND", status: "RUNNING", payload: { mode: "ADAPTIVE_RECONSTRUCTION", primary_asset_id: "asset-bracket" } },
      { id: "paused", type: "ADAPTIVE_RECONSTRUCTION", status: "PAUSED", payload: {} },
      { id: "stopping", type: "ADAPTIVE_RECONSTRUCTION", status: "CANCEL_REQUESTED", payload: {} },
      { id: "ordinary", type: "SMART_GPU_RECONSTRUCTION", status: "RUNNING", payload: {} },
      { id: "complete", type: "ADAPTIVE_RECONSTRUCTION", status: "COMPLETED", payload: {} },
    ],
  });
  assert.ok(snapshot);
  const controls: Array<[string, string, string]> = [];
  const render = createProjectResumeRenderer({
    document,
    panel: () => panel as unknown as HTMLElement,
    actions: () => actions as unknown as HTMLElement,
    savedSnapshot: () => snapshot,
    setSavedSnapshot: () => {},
    currentProjectId: () => "active",
    hasWorkspaceContent: () => true,
    controlWorkflow: async (projectId, workflowId, action) => { controls.push([projectId, workflowId, action]); },
    reportWorkflowError: () => {},
    pendingAlignments: () => 0,
    pendingEdits: () => 0,
    bindText: (target, draw) => { (target as unknown as OverviewElement).text = draw(); },
    translate: (key, values) => `${({
      "home.adaptiveWorkflowName": "Adaptive reconstruction",
      "home.adaptiveWorkflowStatusRunning": "Running",
      "home.adaptiveWorkflowStatusPaused": "Paused",
    } as Record<string, string>)[key] ?? key}:${Object.values(values ?? {}).join("|")}`,
    editorWorkspace: () => null,
    sourcesToggle: () => null,
    savedProjects: () => null,
    target: () => null,
  });

  render();
  assert.equal(panel.hidden, false);
  assert.deepEqual(actions.children.flatMap(group => group.children.filter(button => button.dataset["workflowAction"])
    .map(button => [button.dataset["adaptiveWorkflowId"], button.dataset["workflowAction"]])), [
    ["mode-running", "pause"], ["mode-running", "cancel"], ["paused", "resume"], ["paused", "cancel"],
  ]);
  const runningGroup = actions.children.find(group => group.dataset["adaptiveWorkflowId"] === "mode-running");
  assert.match(runningGroup?.children[0]?.text ?? "", /bracket-left\.ply/);
  assert.match(runningGroup?.children[0]?.text ?? "", /Running/);
  assert.equal(runningGroup?.getAttribute("title"), "mode-running");
  const pause = runningGroup?.children.find(button => button.dataset["workflowAction"] === "pause");
  assert.equal(pause?.text, "home.adaptiveWorkflowPauseAction:");
  pause?.onclick?.();
  assert.deepEqual(controls, [["active", "mode-running", "pause"]]);
});

test("project resume locks one workflow during control and restores focus after completion", async () => {
  const panel = new OverviewElement("section");
  const actions = new OverviewElement("div");
  const documentState = { activeElement: null as Element | null, createElement: (tag: string) => new OverviewElement(tag) };
  const document = documentState as unknown as Document;
  const snapshot = parseProjectResumeSnapshot({
    projectId: "active", assets: [], candidates: [], questions: [],
    workflows: [
      { id: "adaptive-a", type: "ADAPTIVE_RECONSTRUCTION", status: "RUNNING", payload: {} },
      { id: "adaptive-b", type: "ADAPTIVE_RECONSTRUCTION", status: "PAUSED", payload: {} },
    ],
  });
  assert.ok(snapshot);
  let resolve!: () => void;
  const request = new Promise<void>(done => { resolve = done; });
  const controls: string[] = [];
  const render = createProjectResumeRenderer({
    document,
    panel: () => panel as unknown as HTMLElement,
    actions: () => actions as unknown as HTMLElement,
    savedSnapshot: () => snapshot,
    setSavedSnapshot: () => {},
    currentProjectId: () => "active",
    hasWorkspaceContent: () => false,
    controlWorkflow: (_projectId, workflowId) => { controls.push(workflowId); return request; },
    reportWorkflowError: () => {},
    pendingAlignments: () => 0,
    pendingEdits: () => 0,
    bindText: (target, draw) => { (target as unknown as OverviewElement).text = draw(); },
    translate: key => key,
    editorWorkspace: () => null,
    sourcesToggle: () => null,
    savedProjects: () => null,
    target: () => null,
  });

  render();
  const groupA = actions.children.find(group => group.dataset["adaptiveWorkflowId"] === "adaptive-a");
  const pause = groupA?.children.find(button => button.dataset["workflowAction"] === "pause");
  assert.ok(groupA && pause);
  documentState.activeElement = pause as unknown as Element;
  pause.onclick?.();

  const pendingGroupA = actions.children.find(group => group.dataset["adaptiveWorkflowId"] === "adaptive-a");
  const pendingButtonsA = pendingGroupA?.children.filter(button => button.dataset["workflowAction"]) ?? [];
  const groupB = actions.children.find(group => group.dataset["adaptiveWorkflowId"] === "adaptive-b");
  assert.ok(pendingButtonsA.length > 0 && pendingButtonsA.every(button => button.disabled));
  assert.equal(groupB?.children.find(button => button.dataset["workflowAction"] === "resume")?.disabled, false);
  assert.deepEqual(controls, ["adaptive-a"]);

  resolve();
  await request;
  const completedGroupA = actions.children.find(group => group.dataset["adaptiveWorkflowId"] === "adaptive-a");
  assert.equal(completedGroupA?.children.find(button => button.dataset["workflowAction"] === "pause")?.focused, true);
});

test("project-list API parsing rejects malformed items at the trust boundary", () => {
  assert.throws(() => parseProjectList([{ id: "missing-name" }]), /missing its ID or name/);
  assert.throws(() => parseProjectList([{ name: "Missing ID" }]), /missing its ID or name/);
  assert.throws(() => parseProjectList([{ id: "", name: "Empty ID" }]), /missing its ID or name/);
});

test("project creation rejects an empty response ID before opening it", async () => {
  let rendered = false;
  let applied = false;
  const feedback: string[] = [];
  const createProject = createProjectCreator({
    opening: { generation: 0, pendingId: "" },
    creating: { pending: false },
    projects: () => [],
    createProjectRequest: async () => ({ id: "", name: "Broken" }),
    markProjectNameInvalid: () => {},
    focusProjectName: () => {},
    clearProjectNameIfMatches: () => {},
    isProjectsView: () => true,
    setProjectFeedback: () => {},
    setCreateFeedback: (message) => feedback.push(typeof message === "function" ? message() : message ?? ""),
    syncProjectActions: () => {},
    invalidateProjectRefresh: () => {},
    renderProjectChoices: () => { rendered = true; },
    applyProjectSnapshot: () => { applied = true; },
    report: () => {},
    enterProjectWorkspace: () => {},
    refreshProjectLibrary: async () => null,
    translate: key => key,
    projectErrorMessage: error => error instanceof Error ? error.message : String(error),
    openProject: async () => false,
  });

  assert.equal(await createProject("Broken"), null);
  assert.equal(rendered, false);
  assert.equal(applied, false);
  assert.ok(feedback.some(message => message.startsWith("home.savedOpenFailed")));
});

test("project creation rejects a response without its initial revision", async () => {
  const f = fixture(); f.node("projects-overview-name").value = "Bracket";
  const creation = f.context.createProject("Bracket");
  requestAt(f, 0).resolve({ id: "created", name: "Bracket" });

  assert.equal(await creation, null);
  assert.equal(f.applied.length, 0);
  assert.equal(f.requests.length, 1);
  assert.equal(f.node("projects-overview-name").value, "");
});

test("project overview sorts recent projects and restores focus to the same project", () => {
  const list = new OverviewElement("div");
  const status = new OverviewElement("p");
  const search = new OverviewElement("input"); search.value = "  ";
  const clear = new OverviewElement("button");
  const active = new OverviewElement("button"); active.dataset["openProject"] = "old";
  const doc = {
    activeElement: active,
    createElement: (tagName: string) => new OverviewElement(tagName),
  } as unknown as Document;
  let actionSyncs = 0;
  const render = createProjectOverviewRenderer({
    document: doc,
    list: () => list as unknown as HTMLElement,
    status: () => status as unknown as HTMLElement,
    search: () => search as unknown as HTMLInputElement,
    clearButton: () => clear as unknown as HTMLElement,
    projectsRefreshPending: () => false,
    currentProjectId: () => "old",
    filterProjects: (projects, query) => filterProjects(projects, query),
    projectChoiceName: project => project.name ?? project.id,
    bindText: (target, draw) => { (target as unknown as OverviewElement).text = draw(); },
    bindAttribute: (target, name, draw) => (target as unknown as OverviewElement).setAttribute(name, draw()),
    translate: (key, values) => `${key} ${JSON.stringify(values ?? {})}`,
    intlLocale: () => "en-US",
    syncProjectActions: () => { actionSyncs++; },
    openProject: async () => true,
  });
  render([
    { id: "old", name: "Old bracket", created_at: "2026-01-01T00:00:00Z" },
    { id: "new", name: "New bracket", created_at: "2026-02-01T00:00:00Z" },
  ]);
  assert.deepEqual(list.children.map(card => card.dataset["projectId"]), ["new", "old"]);
  assert.equal(clear.hidden, true);
  assert.match(status.text, /saved\.projects.*2/);
  assert.equal(list.children[1]?.children[1]?.focused, true);
  assert.equal(list.children[1]?.children[0]?.children[1]?.text, "home.currentProject {}");
  assert.equal(actionSyncs, 1);
});

test("project library refresh clears only its own pending feedback", async () => {
  const f = fixture();
  const refresh = f.projectLists.refreshProjectLibrary();
  assert.equal(last(f.feedback)[0] instanceof Function, true);
  requestAt(f, 0).resolve([{ id: "project", name: "Part" }]);
  await refresh;
  assert.equal(last(f.feedback)[0], "");
  assert.equal(f.context.projectsRefreshPending, false);
});

test("project library refresh exposes a retry and suppresses superseded failures", async () => {
  const f = fixture();
  const refresh = f.projectLists.refreshProjectLibrary({ created: true });
  requestAt(f, 0).reject(new Error("Storage unavailable"));
  await refresh;
  const [message, kind, retry] = last(f.feedback);
  assert.equal(kind, "error");
  assert.equal(typeof retry, "function");
  assert.match((message as () => string)(), /home\.savedRefreshFailed Storage unavailable/);
  const retrying = retry?.();
  requestAt(f, 1).resolve([{ id: "project", name: "Part" }]);
  await retrying;

  const stale = f.projectLists.refreshProjectLibrary();
  const newerFeedback = () => "Newer message";
  f.context.setProjectFeedback(newerFeedback, "info");
  requestAt(f, 2).reject(new Error("Late failure"));
  await stale;
  assert.equal(last(f.feedback)[0], newerFeedback);
});

test("a failed project read keeps the old session and exposes a retry", async () => {
  const f = fixture(); const original = f.context.state.project; const originalModel = f.context.state.candidate;
  const operation = f.context.openProject("broken", { enterWorkspace: true });
  assert.equal(f.context.state.project, original);
  assert.equal(f.context.pendingProjectId, "broken");
  requestAt(f, 0).reject(new Error("Cannot read saved scans"));
  assert.equal(await operation, false);
  assert.equal(f.applied.length, 0);
  assert.equal(f.context.state.project, original);
  assert.equal(f.context.state.candidate, originalModel);
  assert.equal(f.node("wizard-project-select").value, "old");
  assert.equal(last(f.feedback)[1], "error");
  assert.equal(typeof last(f.feedback)[2], "function");
  assert.deepEqual(f.navigations, []);
  assert.equal(f.context.pendingProjectId, "");
});

test("the newest project selection wins even when the previous response arrives last", async () => {
  const f = fixture();
  const first = f.context.openProject("a", { enterWorkspace: true });
  const second = f.context.openProject("b", { enterWorkspace: true });
  requestAt(f, 1).resolve({ project: { id: "b" } });
  assert.equal(await second, true);
  requestAt(f, 0).resolve({ project: { id: "a" } });
  assert.equal(await first, false);
  assert.equal(f.applied.length, 1);
  assert.equal(f.context.state.project?.id, "b");
  assert.deepEqual(f.navigations, ["b"]);
});

test("a superseded project failure cannot report an error over a newer success", async () => {
  const f = fixture();
  const first = f.context.openProject("a"); const second = f.context.openProject("b");
  requestAt(f, 1).resolve({ project: { id: "b" } }); await second;
  const before = f.feedback.length;
  requestAt(f, 0).reject(new Error("Stale failure")); await first;
  assert.equal(f.feedback.length, before);
  assert.equal(f.context.state.project?.id, "b");
});

test("returning to the current project preserves its session and cancels an older pending open", async () => {
  const f = fixture(); const original = f.context.state.project;
  const pending = f.context.openProject("other");
  assert.equal(await f.context.openProject("old", { enterWorkspace: true }), true);
  requestAt(f, 0).resolve({ project: { id: "other" } }); await pending;
  assert.equal(f.requests.length, 1);
  assert.equal(f.context.state.project, original);
  assert.equal(f.context.state.candidate?.candidate_id, "model-old");
  assert.equal(f.applied.length, 0);
  assert.deepEqual(f.navigations, ["old"]);
  assert.equal(f.node("wizard-saved-status").text, "Current project saved work");
});

test("returning to the current project reads the latest saved-items status", async () => {
  const f = fixture();
  f.context.savedItemsStatus = () => "Updated saved work";
  assert.equal(await f.context.openProject("old"), true);
  assert.equal(f.node("wizard-saved-status").text, "Updated saved work");
});

test("pending project creation sends one POST despite repeated submission", async () => {
  const f = fixture();
  const first = f.context.createProject("Bracket", { enterWorkspace: true });
  assert.equal(await f.context.createProject("Bracket", { enterWorkspace: true }), null);
  assert.equal(f.requests.length, 1);
  assert.equal(requestAt(f, 0).method, "POST");
  assert.equal(f.context.projectCreatePending, true);
  requestAt(f, 0).resolve({ id: "created", name: "Bracket", revision: 0 });
  assert.equal((await first)?.id, "created");
  assert.equal(f.context.projectCreatePending, false);
  assert.equal(f.applied.length, 1);
  assert.equal(f.node("projects-overview-name").value, "");
  assert.deepEqual(f.navigations, ["created"]);
  assert.equal(f.refreshes[0]?.created, true);
});

test("a malformed successful creation response is treated as saved, never as a retryable POST failure", async () => {
  const f = fixture(); f.node("projects-overview-name").value = "Bracket";
  const creation = f.context.createProject("Bracket");
  requestAt(f, 0).resolve({ name: "Bracket" });
  assert.equal(await creation, null);
  assert.equal(f.requests.length, 1);
  assert.equal(f.node("projects-overview-name").value, "");
  const [message, kind, retry] = last(f.feedback);
  assert.equal(typeof message, "function");
  assert.equal(kind, "error");
  assert.equal(retry, undefined);
  assert.match((message as () => string)(), /home\.savedOpenFailed/);
});

test("creation failure preserves the name and current model and allows a fresh attempt", async () => {
  const f = fixture(); const original = f.context.state.project;
  const first = f.context.createProject("Bracket");
  requestAt(f, 0).reject(new Error("Storage unavailable"));
  assert.equal(await first, null);
  assert.equal(f.node("projects-overview-name").value, "Bracket");
  assert.equal(f.context.state.project, original);
  assert.equal(f.context.state.candidate?.candidate_id, "model-old");
  assert.equal(f.context.projectCreatePending, false);
  const retry = f.context.createProject("Bracket");
  assert.equal(f.requests.length, 2);
  requestAt(f, 1).resolve({ id: "new", name: "Bracket", revision: 0 }); await retry;
  assert.equal(f.applied.length, 1);
});

test("a saved project is not presented as unsaved if its workspace cannot open", async () => {
  const f = fixture();
  f.context.applyProjectSnapshot = () => { throw new Error("Could not render the workspace"); };
  const creation = f.context.createProject("Bracket");
  requestAt(f, 0).resolve({ id: "saved", name: "Bracket", revision: 0 });
  await creation;
  assert.equal(f.requests.length, 1);
  assert.equal(f.context.state.projects[0]?.id, "saved");
  assert.equal(f.node("projects-overview-name").value, "");
  const [message, kind, retry] = last(f.feedback);
  assert.equal(typeof message, "function");
  assert.equal(kind, "error");
  assert.equal(typeof retry, "function");
  const reopening = retry?.();
  assert.equal(last(f.requests).id, "saved");
  f.context.applyProjectSnapshot = snapshot => { f.context.state.project = (snapshot as ProjectSnapshot).project; };
  last(f.requests).resolve({ project: { id: "saved" } }); await reopening;
  assert.equal(f.context.state.project?.id, "saved");
});

test("the resume panel is empty and hidden before the first project exists", () => {
  const f = fixture();
  f.context.state.project = null; f.context.savedResumeSnapshot = null;
  const actions = f.node("wizard-resume-actions"); let clears = 0;
  actions.replaceChildren = () => { clears++; };
  f.context.renderProjectResume();
  assert.equal(f.node("wizard-resume").hidden, true);
  assert.equal(clears, 1);
});

test("a creation response cannot take over a newer explicit project selection", async () => {
  const f = fixture();
  const creation = f.context.createProject("Bracket", { enterWorkspace: true });
  const opening = f.context.openProject("chosen", { enterWorkspace: true });
  requestAt(f, 1).resolve({ project: { id: "chosen" } }); await opening;
  requestAt(f, 0).resolve({ id: "created", name: "Bracket", revision: 0 }); await creation;
  assert.equal(f.context.state.project?.id, "chosen");
  assert.deepEqual(f.navigations, ["chosen"]);
  assert.ok(f.context.state.projects.some(project => project.id === "created"));
});

test("an older project-list response cannot replace a newer list", async () => {
  const f = fixture();
  const first = f.context.refreshProjects(); const second = f.context.refreshProjects();
  requestAt(f, 1).resolve([{ id: "new", name: "New" }]); await second;
  requestAt(f, 0).resolve([{ id: "old", name: "Old" }]); await first;
  assert.equal(f.context.state.projects[0]?.id, "new");
  assert.equal(f.context.projectsRefreshPending, false);
});

test("an older project-list success is applied when the newer refresh fails", async () => {
  const f = fixture();
  const first = f.context.refreshProjects(); const second = f.context.refreshProjects();
  const failure = new Error("newer refresh failed");
  const callerOwnedFailure = assert.rejects(second, error => error === failure);
  requestAt(f, 1).reject(failure);
  await callerOwnedFailure;
  assert.equal(f.context.projectsRefreshPending, true);
  requestAt(f, 0).resolve([{ id: "available", name: "Available" }]);
  await first;
  assert.equal(f.context.state.projects[0]?.id, "available");
  assert.equal(f.context.projectsRefreshPending, false);
});

test("project-list invalidation isolates pending refreshes from the new list", async () => {
  const f = fixture();
  const oldRefresh = f.context.refreshProjects();
  f.context.invalidateProjectRefresh();
  f.context.renderProjectChoices([{ id: "created", name: "Created" }]);
  const freshRefresh = f.context.refreshProjects();
  requestAt(f, 0).resolve([{ id: "stale", name: "Stale" }]);
  await oldRefresh;
  assert.equal(f.context.state.projects[0]?.id, "created");
  assert.equal(f.context.projectsRefreshPending, true);
  requestAt(f, 1).resolve([{ id: "created", name: "Created" }, { id: "fresh", name: "Fresh" }]);
  await freshRefresh;
  assert.deepEqual(f.context.state.projects.map(project => project.id), ["created", "fresh"]);
  assert.equal(f.context.projectsRefreshPending, false);
});

test("a project-list refresh retains a selection changed while the request was pending", async () => {
  const f = fixture();
  for (const id of ["project-list", "wizard-project-select"]) {
    const menu = f.node(id); menu.value = "a";
    menu.add = option => menu.options.push(option);
    menu.replaceChildren = (...options) => { menu.options = options; menu.value = ""; };
  }
  f.context.translatedOption = (render, value) => ({ value, text: render() });
  f.context.projectChoiceName = project => project.id;
  f.context.projectChoiceLabel = project => project.id;
  const pending = f.context.refreshProjects();
  f.node("wizard-project-select").value = "b";
  requestAt(f, 0).resolve([{ id: "a", name: "A" }, { id: "b", name: "B" }]); await pending;
  assert.equal(f.node("wizard-project-select").value, "b");
  assert.equal(f.node("project-list").value, "a");
});

function scanFixture(): Fixture {
  const f = fixture();
  Object.assign(f.context, {
    projectSelectionGeneration: 1, savedProjectGeneration: 1, candidateSelectionGeneration: 1,
  });
  f.context.openSavedScan = createSavedScanOpener({
    currentProjectId: () => f.context.state.project?.id,
    projectSelectionGeneration: () => f.context.projectSelectionGeneration,
    savedScanGeneration: () => f.context.savedProjectGeneration,
    beginSavedScanGeneration: () => ++f.context.savedProjectGeneration,
    incrementCandidateSelectionGeneration: () => { f.context.candidateSelectionGeneration++; },
    resetCandidatePreview() {},
    run: async action => await action(),
    loadAssets: projectId => f.context.api(`/projects/${projectId}/assets`, "GET", null) as Promise<SavedScanAsset[]>,
    chooseSavedScanError: () => new Error("Choose a saved scan."),
    scanNotFoundError: () => new Error("Saved scan was not found."),
    invalidateCleaningReview() {},
    clearCleaningExclusions() {},
    renderAssets() {},
    setSelectedAssetId: id => { f.node("asset-list").value = id; },
    selectAsset: asset => { f.context.state.asset = asset; f.applied.push(asset); },
    element: id => f.node(id) as unknown as Element,
    bindText: (target, render) => { if (target) (target as unknown as MockNode).text = render(); },
    translate: key => f.context.t(key),
    setWizardStep: step => { f.context.step = step; },
    refreshReferencePhotos: async () => [],
    loadAssetPreview: async id => ({ asset_id: id }),
    report() {},
  });
  return f;
}

test("a saved scan opens by its ID even after Add another scan clears the advanced selector", async () => {
  const f = scanFixture();
  assert.equal(f.node("asset-list").value, "");
  const loading = f.context.openSavedScan("saved-scan");
  requestAt(f, 0).resolve([{ asset_id: "saved-scan", original_name: "Part.ply", calibrated: true }]);
  await loading;
  assert.equal(f.context.state.asset?.asset_id, "saved-scan");
  assert.equal(f.node("asset-list").value, "saved-scan");
  assert.equal(f.context.step, 2);
});

test("a delayed saved-scan response cannot replace the most recently chosen scan", async () => {
  const f = scanFixture();
  const first = f.context.openSavedScan("scan-a"); const second = f.context.openSavedScan("scan-b");
  const assets = [{ asset_id: "scan-a" }, { asset_id: "scan-b" }];
  requestAt(f, 1).resolve(assets); await second;
  requestAt(f, 0).resolve(assets); await first;
  assert.equal(f.context.state.asset?.asset_id, "scan-b");
  assert.equal(f.applied.length, 1);
});
