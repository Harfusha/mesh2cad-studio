import assert from "node:assert/strict";
import test from "node:test";
import { createCopilotChangePreviewRenderer } from "../web/app/copilot-change-preview.mts";

class FakeElement {
  children: FakeElement[] = [];
  textContent = "";
  hidden = false;
  disabled = false;

  appendChild(child: FakeElement): void {
    this.children.push(child);
  }

  replaceChildren(): void {
    this.children = [];
  }
}

test("copilot change preview renders safe diff and preserves proposal identity", () => {
  const ids = [
    "copilot-change-review", "copilot-change-diff", "copilot-change-title",
    "copilot-change-summary", "copilot-change-warning", "copilot-change-confirm",
    "copilot-change-reject", "copilot-change-refresh", "copilot-change-rebase",
  ];
  const elements = new Map(ids.map((id) => [id, new FakeElement()]));
  const pending: unknown[] = [];
  const renderer = createCopilotChangePreviewRenderer({
    document: { createElement: () => new FakeElement() } as unknown as Document,
    element: (id) => (elements.get(id) as unknown as HTMLElement | undefined) ?? null,
    bindText: (target, render) => {
      if (target) {
        (target as unknown as FakeElement).textContent = typeof render === "function" ? render() : render;
      }
      return target;
    },
    translate: (key, values) => `${key}:${values?.p1 ?? ""}`,
    formatValue: (value) => String(value),
    currentProjectId: () => "project-a",
    setPending: (proposal) => pending.push(proposal),
  });

  renderer({
    proposal_id: "proposal-1",
    proposal_sha256: "a".repeat(64),
    proposal_revision: 4,
    candidate_id: "candidate-1",
    diff: { thickness: { before: 5, after: 7 } },
    warnings: ["check units"],
  }, "increase thickness");

  assert.equal(elements.get("copilot-change-review")?.hidden, false);
  assert.equal(elements.get("copilot-change-title")?.textContent, "app.showCopilotChangePreview.parameter.change.proposal:");
  assert.equal(elements.get("copilot-change-summary")?.textContent, "increase thickness");
  assert.equal(elements.get("copilot-change-diff")?.children[0]?.textContent, "thickness: 5 → 7");
  assert.match(elements.get("copilot-change-warning")?.textContent ?? "", /check units/);
  assert.equal(elements.get("copilot-change-confirm")?.disabled, false);
  assert.equal(elements.get("copilot-change-rebase")?.hidden, true);
  assert.deepEqual(pending, [{
    projectId: "project-a",
    proposalId: "proposal-1",
    proposalSha256: "a".repeat(64),
    proposalRevision: 4,
    candidateId: "candidate-1",
    intent: "increase thickness",
  }]);
});

test("copilot preview leaves state unchanged when required panel is absent", () => {
  let pending = false;
  const renderer = createCopilotChangePreviewRenderer({
    document: { createElement: () => new FakeElement() } as unknown as Document,
    element: () => null,
    bindText: () => null,
    translate: (key) => key,
    formatValue: String,
    currentProjectId: () => "project-a",
    setPending: () => { pending = true; },
  });

  renderer({
    proposal_id: "proposal-1",
    proposal_sha256: "a".repeat(64),
    proposal_revision: 4,
    candidate_id: "candidate-1",
  }, null);

  assert.equal(pending, false);
});

test("copilot preview is ignored after project selection clears", () => {
  const ids = [
    "copilot-change-review", "copilot-change-diff", "copilot-change-title",
    "copilot-change-summary", "copilot-change-warning", "copilot-change-confirm",
    "copilot-change-reject", "copilot-change-refresh", "copilot-change-rebase",
  ];
  const elements = new Map(ids.map((id) => [id, new FakeElement()]));
  const review = elements.get("copilot-change-review") as FakeElement;
  review.hidden = true;
  let pending = false;
  const renderer = createCopilotChangePreviewRenderer({
    document: { createElement: () => new FakeElement() } as unknown as Document,
    element: (id) => (elements.get(id) as unknown as HTMLElement | undefined) ?? null,
    bindText: (target) => target,
    translate: (key) => key,
    formatValue: String,
    currentProjectId: () => null,
    setPending: () => { pending = true; },
  });

  renderer({
    proposal_id: "proposal-1",
    proposal_sha256: "a".repeat(64),
    proposal_revision: 4,
    candidate_id: "candidate-1",
  }, null);

  assert.equal(review.hidden, true);
  assert.equal(pending, false);
});
