import assert from "node:assert/strict";
import test from "node:test";
import { createProExportHubUpdater, type ProExportHubDependencies } from "../web/app/pro-export-hub.mts";

class MockElement {
  hidden = true;
  disabled = false;
  textContent = "";
  value = "";
  placeholder = "";
  dataset: Record<string, string> = {};
  onclick: (() => unknown) | null = null;
  attributes = new Map<string, string>();
  setAttribute(name: string, value: string): void { this.attributes.set(name, value); }
  querySelector(): MockElement | null { return null; }
}

function fixture(overrides: Partial<ProExportHubDependencies> = {}) {
  const elements = new Map<string, MockElement>();
  for (const id of ["pro-export-hub", "metric-extents", "metric-volume", "hub-export-step", "hub-export-stl",
    "hub-export-dxf", "hub-export-script", "hub-copy-script", "hub-compile-script", "hub-code-editor"]) {
    elements.set(id, new MockElement());
  }
  let generation = 0;
  let projectId: string | undefined = "project-a";
  let candidateId: string | undefined = "candidate-a";
  const downloads: unknown[][] = [];
  const reports: string[] = [];
  const clipboard: string[] = [];
  const dependencies: ProExportHubDependencies = {
    element: id => elements.get(id) as unknown as HTMLElement | null,
    button: id => elements.get(id) as unknown as HTMLButtonElement | null,
    editor: () => elements.get("hub-code-editor") as unknown as HTMLTextAreaElement | null,
    projectId: () => projectId,
    candidateId: () => candidateId,
    nextGeneration: () => ++generation,
    generation: () => generation,
    scriptBuildPending: () => false,
    isOpenSurfaceCandidate: candidate => candidate === "surface",
    download: (...args) => { downloads.push(args); },
    fetch: async () => new Response("cad script", { status: 200 }),
    writeClipboard: async text => { clipboard.push(text); },
    setTimeout: callback => { callback(); },
    bindText: (element, render) => { if (element) (element as unknown as MockElement).textContent = render(); },
    bindAttribute: (element, name, render) => { element?.setAttribute(name, render()); },
    translate: (key, values) => values ? `${key}:${values["p1"] ?? ""}` : key,
    report: render => { reports.push(render()); },
    ...overrides,
  };
  return {
    elements, downloads, reports, clipboard,
    updater: createProExportHubUpdater(dependencies),
    setCurrent(project: string | undefined, candidate: string | undefined) { projectId = project; candidateId = candidate; },
  };
}

test("renders measured extents and volume, then routes verified artifact downloads", () => {
  const subject = fixture();
  subject.updater({
    candidate_id: "candidate-a",
    artifacts: {
      "model.step": { id: "step-a", sha256: "step-hash" },
      "model.stl": { id: "stl-a", sha256: "stl-hash" },
    },
    validation: { status: "VALID", volume_mm3: 2500, bounds: { min: [0, 0, 0], max: [10, 20, 30] } },
  });
  assert.equal(subject.elements.get("pro-export-hub")?.hidden, false);
  assert.equal(subject.elements.get("metric-extents")?.textContent, "10.0 × 20.0 × 30.0 mm");
  assert.equal(subject.elements.get("metric-volume")?.textContent, "2.50 cm³");
  assert.equal(subject.elements.get("hub-export-step")?.disabled, false);
  assert.equal(subject.elements.get("hub-export-stl")?.disabled, false);
  subject.elements.get("hub-export-step")?.onclick?.();
  assert.deepEqual(subject.downloads[0], ["/api/v1/projects/project-a/artifacts/step-a", "model.step", "step-hash", true]);
});

test("does not write a stale script response into the newly selected candidate", async () => {
  let finishFetch: ((response: Response) => void) | undefined;
  const subject = fixture({ fetch: () => new Promise(resolve => { finishFetch = resolve; }) });
  subject.updater({ candidate_id: "candidate-a", artifacts: { "model.py": { id: "script-a", sha256: "hash-a" } } });
  subject.setCurrent("project-a", "candidate-b");
  subject.updater({ candidate_id: "candidate-b", artifacts: {} });
  finishFetch?.(new Response("stale script", { status: 200 }));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(subject.elements.get("hub-code-editor")?.value, "");
  assert.equal(subject.elements.get("hub-code-editor")?.dataset["candidateId"], "candidate-b");
});

test("copies the selected script and reports clipboard failures", async () => {
  const subject = fixture();
  subject.updater({ candidate_id: "candidate-a", artifacts: { "model.mesh.py": { id: "mesh-a", sha256: "mesh-hash" } } });
  await subject.elements.get("hub-copy-script")?.onclick?.();
  assert.deepEqual(subject.clipboard, ["cad script"]);
  assert.equal(subject.reports.at(-1), "app.updateProExportHub.the.candidate.s.python.file.was.copied.to");

  const failing = fixture({ writeClipboard: async () => { throw new Error("clipboard unavailable"); } });
  failing.updater({ candidate_id: "candidate-a", artifacts: { "model.py": { id: "script-a", sha256: "hash-a" } } });
  await failing.elements.get("hub-copy-script")?.onclick?.();
  assert.equal(failing.reports.at(-1), "app.updateProExportHub.copy.failed:clipboard unavailable");
});
