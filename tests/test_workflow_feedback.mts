import assert from "node:assert/strict";
import test from "node:test";
import { createWorkflowFeedbackController } from "../web/dist/app/workflow-feedback.mjs";

type FakeElement = {
  hidden: boolean;
  textContent: string;
  dataset: Record<string, string>;
  attributes: Map<string, string>;
  setAttribute(name: string, value: string): void;
};

function makeElement(): FakeElement {
  const value: FakeElement = {
    hidden: false,
    textContent: "",
    dataset: {},
    attributes: new Map(),
    setAttribute(name, content) { value.attributes.set(name, content); },
  };
  return value;
}

test("workflow feedback localizes messages, hides duplicate help and clears", () => {
  const elements = new Map<string, FakeElement>([
    ["log", makeElement()],
    ["workflow-feedback", makeElement()],
    ["workflow-stage-help", makeElement()],
  ]);
  let locale = "en-US";
  const controller = createWorkflowFeedbackController({
    element: (id) => (elements.get(id) ?? null) as unknown as HTMLElement | null,
    getLocale: () => locale,
    bindText(target, render) { (target as unknown as FakeElement).textContent = render(); },
  });
  const feedback = elements.get("workflow-feedback")!;
  const log = elements.get("log")!;

  controller.report(() => "Scale confirmed");
  assert.equal(feedback.hidden, false);
  assert.equal(feedback.dataset["kind"], "info");
  assert.equal(feedback.attributes.get("role"), "status");
  assert.match(log.textContent, /^Scale confirmed\n/);

  controller.dismiss();
  controller.render();
  assert.equal(feedback.hidden, true);

  elements.get("workflow-stage-help")!.textContent = "Scale confirmed";
  controller.render();
  assert.equal(feedback.hidden, true);

  controller.report(() => "Build failed", "error");
  assert.equal(feedback.hidden, false);
  assert.equal(feedback.attributes.get("role"), "alert");
  assert.equal(feedback.dataset["kind"], "error");

  locale = "cs-CZ";
  controller.clear();
  assert.equal(feedback.hidden, true);
  assert.match(log.textContent, /^\n/);
});
