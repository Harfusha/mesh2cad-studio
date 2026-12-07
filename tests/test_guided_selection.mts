import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";
import { createCandidateResultController, type CandidateResultDependencies } from "../web/dist/app/candidate-result.mjs";
import {
  createCandidateModelPreviewLoader,
  createCandidatePreviewLoader,
  type CandidatePreviewViewer,
} from "../web/dist/app/candidate-preview.mjs";
import { createCandidatePreviewUi } from "../web/app/candidate-preview-ui.mts";
import { createCandidateReviewController, createWizardSavedModelOpenAction } from "../web/app/candidate-review.mts";
import { createAssetPreviewLoader } from "../web/app/asset-preview-loader.mts";
import { createProjectMediaLoader } from "../web/app/project-media-loader.mts";

interface Candidate {
  candidate_id: string;
  asset_id: string;
  revision: number;
  validation: { status: string; volume_mm3?: number; geometry_evidence?: unknown };
  artifacts: Record<string, { id: string }>;
  metrology: { rms_deviation_mm: number };
  primitives_detected_count: number;
}
interface MockNode {
  id: string;
  value: string;
  checked: boolean;
  dataset: Record<string, string>;
  textContent: string;
  hidden: boolean;
  disabled: boolean;
  onclick?: () => Promise<void>;
  onchange?: () => void;
  setAttribute(name: string, value: string): void;
  classList: { toggle(name: string, force?: boolean): void };
  [key: string]: unknown;
}
interface Project { id: string; revision: number; assets: unknown[] }
interface CandidateErrorCopy {
  candidateSourceAssetId(doc: Candidate): string;
  mergeCandidateValidation(stored: Candidate, verified: Candidate): Candidate;
  savedCandidateValidation(doc: Candidate): Candidate["validation"];
  metrologyStatusLabel(metrology: Candidate): string;
}
interface GuidedContext {
  createCandidatePreviewUi: typeof createCandidatePreviewUi;
  createCandidateReviewController: typeof createCandidateReviewController;
  createWizardSavedModelOpenAction: typeof createWizardSavedModelOpenAction;
  createAssetPreviewLoader: typeof createAssetPreviewLoader;
  createProjectMediaLoader: typeof createProjectMediaLoader;
  $(id: string): MockNode;
  api(path: string): Promise<unknown>;
  state: { project: Project; candidate: Candidate | { candidate_id: string } | null };
  projectSelectionGeneration: number;
  candidateSelectionGeneration: number;
  savedProjectGeneration: number;
  candidatePreviewGeneration: number;
  cleaningGeneration: number;
  invalidateCleaningReview(): void;
  resetCleaningRegionsForAsset(): void;
  renderCleaningRegionStrokes(): void;
  localizedError(render: () => string): Error;
  errorCopy: CandidateErrorCopy;
  window: {
    scan2cadViewer: Record<string, (value?: unknown) => void> & CandidatePreviewViewer;
    Scan2CADErrorCopy: CandidateErrorCopy;
    Scan2CADUnknownRegionGeometry: {
      candidateUnknownRegions(doc: Candidate): unknown[];
      candidateObservedOpenBoundaries(doc: Candidate): unknown[];
    };
  };
  loadCandidatePreviews(doc: Candidate, projectId: string, candidateId: string, isCurrent: () => boolean): Promise<void>;
  showCandidateResult(doc: Candidate, message: string): Promise<void>;
  bindText(node: MockNode, render: () => string): void;
  updateRevision(revision: number): void;
  renderCandidate(doc: Candidate): void;
  renderAssets(assets: unknown[]): void;
  renderReferencePhotos(result: unknown, projectId: string): unknown[];
  renderWizardDownloads(doc: Candidate): void;
  refreshCandidates(): Promise<unknown>;
  showDownloads(artifacts: unknown): void;
  isOpenSurfaceCandidate(doc: Candidate): boolean;
  setWizardResultCopy(doc: Candidate): void;
  setWizardStep(step: number): void;
  report(message: string): void;
  loadModelPreview(projectId: string, candidateId: string, isCurrent?: () => boolean): Promise<unknown>;
  t(key: string): string;
  waitForViewer(target: GuidedContext['window']): Promise<GuidedContext['window']['scan2cadViewer']>;
}
interface Fixture { context: GuidedContext; $: (id: string) => MockNode; mutations: unknown[][] }
interface Deferred<T> { promise: Promise<T>; resolve(value?: T): void; reject(error: Error): void }
type Api = (path: string) => Promise<unknown>;
type SelectionKind = "project" | "candidate";

const app = readFileSync(path.resolve("web/app.ts"), "utf8");

function section(start: string, end: string): string {
  const first = app.indexOf(start);
  const last = app.indexOf(end, first + start.length);
  assert.ok(first >= 0 && last > first, `Missing production section: ${start}`);
  return app.slice(first, last);
}

const production = [
  section("let candidatePreviewGeneration=0;", "const errorCopy=createErrorCopy"),
  section("const projectMedia=createProjectMediaLoader", "Object.assign(window,{state});"),
  section("if($('wizard-model-select'))", "if($('wizard-scan-select'))"),
  section("const openSavedModel=createWizardSavedModelOpenAction", "const loadCandidatePreviews="),
].join("\n");

function deferred<T = unknown>(): Deferred<T> {
  let accept!: (value: T) => void;
  let fail!: (error: Error) => void;
  const promise = new Promise<T>((resolve, reject) => { accept = resolve; fail = reject; });
  return { promise, resolve: value => accept(value as T), reject: fail };
}

function fixture(api: Api): Fixture {
  const mutations: unknown[][] = [];
  const nodes = new Map<string, MockNode>();
  const record = (kind: string, ...values: unknown[]): void => { mutations.push([kind, ...values]); };
  const $ = (id: string): MockNode => {
    let node = nodes.get(id);
    if (!node) {
      const target: MockNode = {
        id, value: "", checked: false, dataset: {}, textContent: "", hidden: false, disabled: false,
        setAttribute: (...args: [string, string]) => record("attribute", id, ...args),
        classList: { toggle: (...args: [string, boolean?]) => record("class", id, ...args) },
      };
      node = new Proxy(target, {
        set(current, key: string, value: unknown): boolean {
          record("node", id, key, value);
          return Reflect.set(current, key, value);
        },
      });
      nodes.set(id, node);
    }
    return node;
  };

  const errorCopy: CandidateErrorCopy = {
    candidateSourceAssetId: doc => doc.asset_id,
    mergeCandidateValidation: (stored, verified) => ({ ...stored, ...verified }),
    savedCandidateValidation: doc => doc.validation,
    metrologyStatusLabel: () => "Unverified",
  };
  const context = {
    $, api, errorCopy, createCandidatePreviewUi, createCandidateReviewController, createWizardSavedModelOpenAction, createAssetPreviewLoader,
    createProjectMediaLoader,
    state: { project: { id: "project-a", revision: 3, assets: [] }, candidate: null as GuidedContext["state"]["candidate"] },
    projectSelectionGeneration: 1,
    candidateSelectionGeneration: 1,
    savedProjectGeneration: 1,
    candidatePreviewGeneration: 0,
    cleaningGeneration: 1,
    invalidateCleaningReview: (): void => record("invalidateCleaningReview"),
    resetCleaningRegionsForAsset: (): void => record("resetCleaningRegionsForAsset"),
    renderCleaningRegionStrokes: (): void => record("renderCleaningRegionStrokes"),
    localizedError: (render: () => string) => new Error(render()),
    console: { warn() {} },
    waitForViewer: async (target: GuidedContext['window']) => target.scan2cadViewer,
    t: (key: string): string => key,
    getIntlLocale: (): string => 'en-US',
    bindText: (node: MockNode, render: () => string): void => { node.textContent = render(); },
    run: (action: () => void): void => action(),
    updateRevision: (value: number): void => { context.state.project.revision = value; record("revision", value); },
    renderCandidate: (doc: Candidate): void => { context.state.candidate = doc; record("candidate", doc.candidate_id); },
    renderAssets: (assets: unknown[]): void => record("assets", assets),
    renderReferencePhotos: (result: unknown, projectId: string): unknown[] => { record("referencePhotos", projectId, result); return []; },
    showDownloads: (artifacts: unknown): void => record("downloads", artifacts),
    renderWizardDownloads: (doc: Candidate): void => record("wizardDownloads", doc.candidate_id),
    refreshCandidates: async (): Promise<unknown[]> => { record("refreshCandidates"); return []; },
    isOpenSurfaceCandidate: (doc: Candidate): boolean => doc.validation?.status === "OPEN_SURFACE",
    setWizardResultCopy: (doc: Candidate): void => record("resultCopy", doc.candidate_id),
    setWizardStep: (step: number): void => record("stage", step),
    report: (message: string): void => record("report", message),
    window: {
      scan2cadViewer: Object.fromEntries([
        "setPreview", "setCadPreview", "setUnknownRegions", "setObservedOpenBoundaries", "setGeometryEvidence", "clear", "clearCadPreview",
      ].map(method => [method, (value?: unknown) => record("viewer", method, value)])) as GuidedContext['window']['scan2cadViewer'],
      Scan2CADErrorCopy: errorCopy,
      Scan2CADUnknownRegionGeometry: {
        candidateUnknownRegions: (doc: Candidate) => [{ candidate: doc.candidate_id }],
        candidateObservedOpenBoundaries: () => [],
      },
    },
  } as unknown as GuidedContext;

  context.loadCandidatePreviews = createCandidatePreviewLoader({
    generation: () => context.candidatePreviewGeneration,
    beginPreview: clearSource => {
      const generation = ++context.candidatePreviewGeneration;
      if (clearSource) context.window.scan2cadViewer["clear"]?.();
      context.bindText($("viewer-preview-feedback"), () => "viewer.loadingModel");
      return generation;
    },
    sourceAssetId: doc => context.errorCopy.candidateSourceAssetId(doc as unknown as Candidate),
    assets: () => context.state.project.assets,
    requestPreview: api,
    waitForViewer: () => context.waitForViewer(context.window),
    restoreEvidence: doc => {
      const candidate = doc as Candidate;
      context.window.scan2cadViewer["setUnknownRegions"]?.(
        context.window.Scan2CADUnknownRegionGeometry.candidateUnknownRegions(candidate),
      );
      context.window.scan2cadViewer["setObservedOpenBoundaries"]?.(
        context.window.Scan2CADUnknownRegionGeometry.candidateObservedOpenBoundaries(candidate),
      );
      context.window.scan2cadViewer["setGeometryEvidence"]?.(
        candidate.validation?.geometry_evidence ?? null,
      );
    },
    setFeedback: key => context.bindText($("viewer-preview-feedback"), () => key ?? ""),
    bindText: (node, render) => context.bindText(node as unknown as MockNode, render),
    element: id => $(id) as unknown as Element,
    translate: key => key,
  });
  context.loadModelPreview = createCandidateModelPreviewLoader({
    projectId: () => context.state.project.id,
    projectGeneration: () => context.projectSelectionGeneration,
    candidateGeneration: () => context.candidateSelectionGeneration,
    previewGeneration: () => context.candidatePreviewGeneration,
    beginPreview: () => {
      const generation = ++context.candidatePreviewGeneration;
      context.window.scan2cadViewer['clearCadPreview']?.();
      context.bindText($('viewer-preview-feedback'), () => 'viewer.loadingModel');
      return generation;
    },
    requestPreview: (projectId, candidateId) =>
      api(`/projects/${projectId}/cad/candidates/${encodeURIComponent(candidateId)}/preview`),
    waitForViewer: () => context.waitForViewer(context.window),
    currentCandidate: () => context.state.candidate,
    restoreEvidence: doc => {
      const candidate = doc as Candidate;
      context.window.scan2cadViewer['setUnknownRegions']?.(
        context.window.Scan2CADUnknownRegionGeometry.candidateUnknownRegions(candidate),
      );
      context.window.scan2cadViewer['setObservedOpenBoundaries']?.(
        context.window.Scan2CADUnknownRegionGeometry.candidateObservedOpenBoundaries(candidate),
      );
      context.window.scan2cadViewer['setGeometryEvidence']?.(candidate.validation?.geometry_evidence ?? null);
    },
    clearCadPreview: () => context.window.scan2cadViewer['clearCadPreview']?.(),
    setFeedback: key => context.bindText($('viewer-preview-feedback'), () => key ?? ''),
  });

  const executable = ts.transpileModule(production, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.None } }).outputText;
  vm.runInNewContext(executable, context as unknown as vm.Context, { filename: "app-guided-selection.js" });
  const deps: CandidateResultDependencies = {
    state: context.state as unknown as CandidateResultDependencies['state'],
    currentProject: () => context.state.project,
    projectGeneration: () => context.projectSelectionGeneration,
    candidateGeneration: () => context.candidateSelectionGeneration,
    updateRevision: context.updateRevision,
    clearCadPreview: () => context.window.scan2cadViewer['clearCadPreview']?.(),
    renderCandidate: doc => context.renderCandidate(doc as unknown as Candidate),
    renderWizardDownloads: doc => context.renderWizardDownloads(doc as unknown as Candidate),
    refreshCandidates: context.refreshCandidates,
    element: id => $(id) as unknown as HTMLElement,
    designIntentEnabled: () => $('wizard-design-intent').checked,
    loadModelPreview: async (projectId, candidateId, isCurrent) => {
      await context.loadModelPreview(projectId, candidateId, isCurrent);
    },
    showDownloads: context.showDownloads,
    candidateUnknownRegions: doc => context.window.Scan2CADUnknownRegionGeometry.candidateUnknownRegions(doc as unknown as Candidate),
    candidateObservedOpenBoundaries: doc => context.window.Scan2CADUnknownRegionGeometry.candidateObservedOpenBoundaries(doc as unknown as Candidate),
    setUnknownRegions: regions => context.window.scan2cadViewer['setUnknownRegions']?.(regions),
    setObservedOpenBoundaries: boundaries => context.window.scan2cadViewer['setObservedOpenBoundaries']?.(boundaries),
    setGeometryEvidence: evidence => context.window.scan2cadViewer['setGeometryEvidence']?.(evidence),
    bindText: (node, render) => context.bindText(node as unknown as MockNode, render),
    translate: context.t,
    intlLocale: () => 'en-US',
    metrologyStatusLabel: metrology => context.window.Scan2CADErrorCopy.metrologyStatusLabel(metrology as unknown as Candidate),
    isOpenSurfaceCandidate: doc => context.isOpenSurfaceCandidate(doc as unknown as Candidate),
    setWizardResultCopy: doc => context.setWizardResultCopy(doc as unknown as Candidate),
    setWizardStep: context.setWizardStep,
    selectCandidate: id => { $('candidate-list').value = id; },
    report: message => context.report(message()),
  };
  context.showCandidateResult = async (doc, message) => createCandidateResultController(deps)(doc, () => message);
  $("wizard-model-select").value = "candidate-a";
  mutations.length = 0;
  return { context, $, mutations };
}

function candidate(): Candidate {
  return {
    candidate_id: "candidate-a", asset_id: "scan-a", revision: 4,
    validation: { status: "VALID", volume_mm3: 125, geometry_evidence: { observed: true } },
    artifacts: { "model.step": { id: "artifact-a" } },
    metrology: { rms_deviation_mm: 0.25 }, primitives_detected_count: 2,
  };
}

function changeSelection(fixture: Fixture, kind: SelectionKind): void {
  const { context, $ } = fixture;
  if (kind === "project") {
    context.projectSelectionGeneration++;
    context.savedProjectGeneration++;
    context.state.project = { id: "project-b", revision: 20, assets: [] };
  } else {
    const select = $("wizard-model-select");
    select.value = "candidate-b";
    assert.equal(typeof select.onchange, "function");
    select.onchange!();
  }
  context.state.candidate = { candidate_id: "candidate-b" };
  fixture.mutations.length = 0;
}

for (const kind of ["project", "candidate"] as const) {
  test(`saved source and model previews cannot replace a newer ${kind} selection`, async () => {
    const source = deferred(), cad = deferred();
    const f = fixture(path => path.includes("/assets/") ? source.promise : cad.promise);
    const generation = f.context.savedProjectGeneration;
    const work = f.context.loadCandidatePreviews(candidate(), "project-a", "candidate-a", () =>
      f.context.state.project.id === "project-a" && f.context.savedProjectGeneration === generation &&
      f.$("wizard-model-select").value === "candidate-a");
    changeSelection(f, kind);
    source.resolve({ scan: "stale-source" });
    if (kind === "candidate") cad.reject(new Error("Preview unavailable"));
    else cad.resolve({ cad: "stale-model" });
    await work;
    assert.deepEqual(f.mutations, []);
    assert.equal(f.context.state.candidate?.candidate_id, "candidate-b");
  });
}

test("current saved selection applies both previews only after their requests settle", async () => {
  const source = deferred(), cad = deferred();
  const requested: string[] = [];
  const f = fixture(path => { requested.push(path); return path.includes("/assets/") ? source.promise : cad.promise; });
  const work = f.context.loadCandidatePreviews(candidate(), "project-a", "candidate-a", () => true);
  assert.deepEqual(requested, [
    "/projects/project-a/assets/scan-a/preview?max_points=3000",
    "/projects/project-a/cad/candidates/candidate-a/preview",
  ]);
  assert.equal(f.mutations[0]?.[1], "clear");
  assert.equal(f.$("viewer-preview-feedback").textContent, "viewer.loadingModel");
  f.mutations.length = 0;
  source.resolve({ scan: "current-source" });
  await Promise.resolve();
  assert.deepEqual(f.mutations, []);
  cad.resolve({ cad: "current-model" });
  await work;
  assert.deepEqual(f.mutations.filter(item => item[0] === "viewer").map(item => item[1]),
    ["setPreview", "setCadPreview", "setUnknownRegions", "setObservedOpenBoundaries", "setGeometryEvidence"]);
  assert.deepEqual(f.mutations[0]?.[2], { scan: "current-source" });
  assert.deepEqual(f.mutations[1]?.[2], { cad: "current-model" });
});

test("a failed current saved preview keeps the available preview and reports the missing one", async () => {
  const source = deferred(), cad = deferred();
  const f = fixture(path => path.includes("/assets/") ? source.promise : cad.promise);
  const work = f.context.loadCandidatePreviews(candidate(), "project-a", "candidate-a", () => true);
  source.reject(new Error("Source preview unavailable"));
  cad.resolve({ cad: "current-model" });
  await work;
  assert.equal(f.mutations.some(item => item[0] === "viewer" && item[1] === "setPreview"), false);
  assert.equal(f.mutations.some(item => item[0] === "viewer" && item[1] === "setCadPreview"), true);
  assert.match(f.$("wizard-saved-status").textContent, /model\.loaded\.for\.review/);
});

for (const kind of ["project", "candidate"] as const) {
  for (const outcome of ["resolve", "reject"] as const) {
    test(`a reconstructed preview that ${outcome}s after ${kind} changes cannot update the new workspace`, async () => {
      const preview = deferred(), requested = deferred<string>();
      const f = fixture(path => { requested.resolve(path); return preview.promise; });
      const work = f.context.showCandidateResult(candidate(), "Ready");
      assert.equal(await requested.promise, "/projects/project-a/cad/candidates/candidate-a/preview");
      changeSelection(f, kind);
      if (outcome === "resolve") preview.resolve({ cad: "stale-model" });
      else preview.reject(new Error("Old preview request failed"));
      await work;
      assert.deepEqual(f.mutations, []);
      assert.equal(f.context.state.candidate?.candidate_id, "candidate-b");
      if (kind === "project") assert.equal(f.context.state.project.revision, 20);
    });
  }
}

test("current reconstruction still shows metrics and exports when its preview fails", async () => {
  const preview = deferred(), requested = deferred<void>();
  const f = fixture(() => { requested.resolve(); return preview.promise; });
  const work = f.context.showCandidateResult(candidate(), "Ready");
  await requested.promise;
  f.mutations.length = 0;
  preview.reject(new Error("Preview unavailable"));
  await work;
  assert.equal(f.$("m-stat-rms").textContent, "0.250 mm");
  assert.equal(f.$("m-stat-volume").textContent, "125 mm³");
  assert.equal(f.mutations.some(item => item[0] === "wizardDownloads"), true);
  assert.equal(f.mutations.some(item => item[0] === "viewer" && item[1] === "setCadPreview"), false);
  assert.deepEqual(f.mutations.filter(item => item[0] === "stage"), [["stage", 4]]);
  assert.equal(f.context.state.candidate?.candidate_id, "candidate-a");
  assert.equal(f.$("viewer-preview-feedback").textContent, "viewer.previewFailed");
  assert.equal(f.$("viewer-preview-retry").hidden, false);
});

test("rejected preview payload clears partial mesh data and offers retry", async () => {
  const f = fixture(async () => ({ malformed: true }));
  f.context.window.scan2cadViewer["setCadPreview"] = () => { throw new Error("Invalid mesh payload"); };
  const result = await f.context.loadModelPreview("project-a", "candidate-a");
  assert.equal(result, null);
  assert.equal(f.mutations.filter(item => item[0] === "viewer" && item[1] === "clearCadPreview").length, 2);
  assert.equal(f.$("viewer-preview-feedback").textContent, "viewer.previewFailed");
  assert.equal(f.$("viewer-preview-retry").hidden, false);
});

test("opening saved model invalidates old reconstruction before awaiting its API response", async () => {
  const document = deferred<Candidate>();
  const f = fixture(path => path.endsWith("/validate") ? Promise.resolve({ status: "VALID" }) : document.promise);
  const before = f.context.candidateSelectionGeneration;
  const openButton = f.$("wizard-open-model");
  assert.equal(typeof openButton.onclick, "function");
  const work = openButton.onclick!();
  assert.equal(f.context.candidateSelectionGeneration, before + 1);
  assert.equal(openButton.disabled, true);
  changeSelection(f, "project");
  document.resolve(candidate());
  await work;
  assert.deepEqual(f.mutations, []);
  assert.equal(f.context.state.project.id, "project-b");
});
