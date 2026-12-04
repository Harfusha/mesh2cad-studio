import assert from "node:assert/strict";
import test from "node:test";
import { createCandidateListController, parseCandidateList } from "../web/app/candidate-list.mts";

interface Deferred<T> { promise: Promise<T>; resolve(value: T): void }
function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(accept => { resolve = accept; });
  return { promise, resolve };
}

test("candidate parsing rejects malformed API records", () => {
  assert.throws(() => parseCandidateList({ items: [] }), /list/i);
  assert.throws(() => parseCandidateList([null]), /candidate/i);
  assert.throws(() => parseCandidateList([{ candidate_id: "" }]), /candidate/i);
  assert.throws(() => parseCandidateList([{ candidate_id: "candidate-a", geometry_comparison: [] }]), /comparison/i);
});

test("candidate refresh validates, preserves selection and updates source identity", async () => {
  const menu = {
    value: "candidate-a",
    options: [] as Array<{ value: string; text: string }>,
    add(option: { value: string; text: string }) { this.options.push(option); },
    replaceChildren(...options: { value: string; text: string }[]) { this.options = options; },
  };
  const identity = { hidden: true, textContent: "" };
  let candidateGeneration = 3;
  let controlSyncs = 0;
  const candidates = [
    {
      candidate_id: "candidate-a", source_asset_name: "scan.stl", lineage: { source_asset_id: "asset-a" },
      geometry_comparison: { status: "IDENTICAL_FILE", same_as_candidate_id: "candidate-a" },
    },
    { candidate_id: "candidate-b" },
  ];
  const controller = createCandidateListController({
    api: async path => { assert.equal(path, "/projects/project-a/cad/candidates"); return candidates; },
    currentProjectId: () => "project-a", projectSelectionGeneration: () => 4,
    candidateSelectionGeneration: () => candidateGeneration,
    currentCandidate: () => candidates[0],
    currentAsset: () => ({ asset_id: "asset-a", original_name: "active-scan.stl" }),
    candidateSelect: () => menu as unknown as HTMLSelectElement,
    identity: () => identity as unknown as HTMLElement,
    translatedOption: (render, value) => ({ value, text: render() } as HTMLOptionElement),
    translate: (key, values) => `${key}:${values?.["p1"] ?? ""}:${values?.["p2"] ?? ""}`,
    bindText: (node, render) => { (node as HTMLElement).textContent = render(); },
    controls: () => { controlSyncs += 1; },
  });

  const result = await controller.refresh();
  assert.equal(result.length, 2);
  assert.equal(menu.value, "candidate-a");
  assert.deepEqual(menu.options.map(option => option.value), ["", "candidate-a", "candidate-b"]);
  assert.equal(menu.options[1]?.text, "app.refreshCandidates.proposal.same.surface.as.proposal:1:1");
  assert.equal(identity.textContent, "scan.stl · v1");
  assert.equal(identity.hidden, false);
  assert.equal(controlSyncs, 1);
});

test("candidate refresh drops responses after project or candidate selection changes", async () => {
  for (const change of ["project", "selection"] as const) {
    const pending = deferred<unknown>();
    let projectId: string | undefined = "project-a";
    let projectGeneration = 4;
    let candidateGeneration = 3;
    let controlSyncs = 0;
    const menu = { value: "", options: [] as Array<{ value: string }>, add() {}, replaceChildren() {} };
    const controller = createCandidateListController({
      api: async () => pending.promise,
      currentProjectId: () => projectId,
      projectSelectionGeneration: () => projectGeneration,
      candidateSelectionGeneration: () => candidateGeneration,
      currentCandidate: () => null,
      currentAsset: () => null,
      candidateSelect: () => menu as unknown as HTMLSelectElement,
      identity: () => ({ hidden: true, textContent: "" } as HTMLElement),
      translatedOption: (render, value) => ({ value, text: render() } as HTMLOptionElement),
      translate: key => key, bindText: (node, render) => { (node as HTMLElement).textContent = render(); },
      controls() { controlSyncs += 1; },
    });
    const request = controller.refresh();
    if (change === "project") { projectId = "project-b"; projectGeneration += 1; }
    else candidateGeneration += 1;
    pending.resolve([{ candidate_id: "candidate-a" }]);
    assert.deepEqual(await request, []);
    assert.equal(controlSyncs, 0);
  }
});
