import assert from "node:assert/strict";
import test from "node:test";
import { renderDraft } from "../web/app/draft-renderer.mts";

class ElementMock {
  readonly tagName: string;
  constructor(tagName = "") { this.tagName = tagName; }
  children: ElementMock[] = [];
  className = "";
  id = "";
  min = "";
  step = "";
  type = "";
  value = "";
  checked = true;
  textContent = "";
  append(...children: ElementMock[]): void { this.children.push(...children); }
  replaceChildren(...children: ElementMock[]): void { this.children = children; }
}

function fixture() {
  const proposal = new ElementMock();
  const params = new ElementMock();
  const confirmation = new ElementMock();
  const confirmationLabel = new ElementMock();
  const copyKeys: string[] = [];
  const labels = { width: "Width", length: "Length" };
  return {
    proposal, params, confirmation, confirmationLabel, copyKeys,
    render(document: unknown) {
      renderDraft({
        document: { createElement: (tag: string) => new ElementMock(tag.toUpperCase()) } as unknown as Document,
        proposal: proposal as unknown as HTMLElement,
        params: params as unknown as HTMLElement,
        confirmation: confirmation as unknown as HTMLInputElement,
        confirmationLabel: confirmationLabel as unknown as Element,
        labels,
        bindText: (element, renderText) => { (element as unknown as ElementMock).textContent = renderText(); },
        translate: key => { copyKeys.push(key); return key; },
        usesStoredProposalIr: family => family === "STEPPED_ROTARY_SHAFT",
        parameterKeys: family => family === "PLATE_FOUR_HOLES" ? ["length", "width"] : ["width"],
        updateControls: () => {},
      }, document);
    },
  };
}

test("renders a parameterized draft, localized labels and resets confirmation", () => {
  const subject = fixture();
  subject.render({ family: "PLATE_FOUR_HOLES", parameters: { length: 10, width: 5 } });

  assert.equal(subject.proposal.textContent, '{\n  "family": "PLATE_FOUR_HOLES",\n  "parameters": {\n    "length": 10,\n    "width": 5\n  }\n}');
  assert.equal(subject.confirmation.checked, false);
  assert.equal(subject.params.children.length, 2);
  assert.deepEqual(subject.params.children.map(label => {
    const input = label.children[0];
    return [input?.id, input?.value, input?.min, input?.step];
  }), [
    ["value-length", "10", "0.000001", "any"],
    ["value-width", "5", "0.000001", "any"],
  ]);
  assert.deepEqual(subject.copyKeys, ["app.renderDraft.i.confirm.the.plate.with.four.through.holes"]);
});

test("uses the stored IR confirmation and parameter summary", () => {
  const subject = fixture();
  subject.render({ family: "STEPPED_ROTARY_SHAFT", parameters: { width: 7 } });

  assert.deepEqual(subject.copyKeys, [
    "app.renderDraft.i.confirm.the.proposed.stepped.rotary.shaft",
    "app.renderDraft.cad.will.be.built.from.the.exact.saved",
  ]);
  assert.equal(subject.params.children.length, 2);
  assert.equal(subject.params.children[0]?.tagName, "P");
  assert.equal(subject.params.children[1]?.tagName, "PRE");
  assert.equal(subject.params.children[1]?.textContent, '{\n  "width": 7\n}');
});

test("rejects malformed draft data before changing the view", () => {
  const subject = fixture();
  assert.throws(() => subject.render({ family: "PLATE_FOUR_HOLES", parameters: null }), /invalid draft/i);
  assert.equal(subject.params.children.length, 0);
});
