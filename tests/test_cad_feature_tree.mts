import assert from "node:assert/strict";
import test from "node:test";
import { renderCadFeatureTree } from "../web/app/cad-feature-tree.mts";

class ElementMock {
  children: ElementMock[] = [];
  dataset: Record<string, string> = {};
  hidden = false;
  textContent = "";
  type = "";
  onclick: (() => void) | null = null;
  readonly attributes = new Map<string, string>();
  focused = false;

  replaceChildren(...children: ElementMock[]): void { this.children = children; }
  append(child: ElementMock): void { this.children.push(child); }
  setAttribute(name: string, value: string): void { this.attributes.set(name, value); }
  querySelectorAll(): ElementMock[] { return this.children.flatMap(item => item.children); }
  focus(): void { this.focused = true; }
}

function render(candidate: unknown = {
  candidate_id: "candidate-1",
  cad_ir: { features: [{ id: "feature-1", operation: "extrude" }], parameters: { width: 12 } },
}, preview: unknown = {
  display_face_bindings: [{ feature_id: "feature-1", parameter_key: "width" }],
}) {
  const tree = new ElementMock();
  const status = new ElementMock();
  const widthInput = new ElementMock();
  let selected = "";
  const dependencies = {
    document: { createElement: () => new ElementMock() } as unknown as Document,
    tree: tree as unknown as HTMLElement,
    status: status as unknown as HTMLElement,
    candidate,
    candidateId: "candidate-1",
    preview,
    labels: { width: "Šířka" },
    editableParameterKeys: new Set(["width"]),
    bindText: (element: Element, renderText: () => string): void => {
      (element as unknown as ElementMock).textContent = renderText();
    },
    translate: (_key: string, values?: Record<string, string>): string => `Zvýrazněno ${values?.["p1"] ?? ""}`,
    viewer: () => ({ selectCadFeature: (id: string) => { selected = id; } }),
    parameterInput: (key: string) => key === "width" ? widthInput as unknown as HTMLElement : null,
  };
  return { rendered: renderCadFeatureTree(dependencies), tree, status, widthInput, selected: () => selected };
}

test("renders a bound feature and selects it with localized status on click", () => {
  const subject = render();
  const button = subject.tree.children[0]?.children[0];

  assert.equal(subject.rendered, true);
  assert.equal(subject.tree.hidden, false);
  assert.equal(button?.dataset["featureId"], "feature-1");
  assert.equal(button?.textContent, "extrude · feature-1 · Šířka");
  button?.onclick?.();
  assert.equal(subject.selected(), "feature-1");
  assert.equal(button?.attributes.get("aria-pressed"), "true");
  assert.equal(subject.status.textContent, "Zvýrazněno feature-1");
  assert.equal(subject.widthInput.focused, true);
});

test("hides and clears the tree for mismatched or malformed candidate and preview data", () => {
  for (const [candidate, preview] of [
    [{ candidate_id: "other" }, { display_face_bindings: [] }],
    [null, { display_face_bindings: [] }],
    [{ candidate_id: "candidate-1" }, null],
    [{ candidate_id: "candidate-1" }, { display_face_bindings: [{ feature_id: "missing", parameter_key: "width" }] }],
  ] as const) {
    const subject = render(candidate, preview);
    assert.equal(subject.rendered, false);
    assert.equal(subject.tree.hidden, true);
    assert.equal(subject.tree.children.length, 0);
  }
});

test("hides bindings for parameters outside the editable family policy", () => {
  const tree = new ElementMock();
  const rendered = renderCadFeatureTree({
    document: { createElement: () => new ElementMock() } as unknown as Document,
    tree: tree as unknown as HTMLElement,
    status: null,
    candidate: {
      candidate_id: "candidate-1",
      cad_ir: { features: [{ id: "feature-1", operation: "extrude" }], parameters: { width: 12 } },
    },
    candidateId: "candidate-1",
    preview: { display_face_bindings: [{ feature_id: "feature-1", parameter_key: "width" }] },
    labels: { width: "Šířka" },
    editableParameterKeys: new Set(["length"]),
    bindText: (element: Element, renderText: () => string): void => {
      (element as unknown as ElementMock).textContent = renderText();
    },
    translate: () => "",
    viewer: () => null,
    parameterInput: () => null,
  });

  assert.equal(rendered, false);
  assert.equal(tree.hidden, true);
  assert.equal(tree.children.length, 0);
});
