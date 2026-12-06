import assert from "node:assert/strict";
import test from "node:test";
import { createLocalizedCopilotMessageAppender } from "../web/app/localized-copilot-message.mts";

class FakeElement {
  readonly children: unknown[] = [];
  textContent = "";
  readonly strong = new FakeElementTag();

  append(...nodes: unknown[]): void {
    this.children.push(...nodes);
  }

  querySelector(selector: string): FakeElementTag | null {
    return selector === "strong" ? this.strong : null;
  }
}

class FakeElementTag {
  textContent = "";
}

test("localized copilot message binds label and deferred body safely", () => {
  const container = new FakeElement();
  const appended: unknown[][] = [];
  const document = {
    createElement: (tag: string) => ({ tag, textContent: "" }),
  };
  const appendMessage = (target: Element, label: string, message: string): void => {
    appended.push([target, label, message]);
  };
  const bindText = (target: Element | null, render: string | (() => string)): Element | null => {
    if (target) {
      (target as unknown as FakeElementTag).textContent = typeof render === "function" ? render() : render;
    }
    return target;
  };
  const append = createLocalizedCopilotMessageAppender({
    appendMessage,
    bindText,
    document: document as unknown as Document,
  });

  append(container as unknown as Element, () => "assistant", () => "localized response");

  assert.deepEqual(appended, [[container, "", ""]]);
  assert.equal(container.strong.textContent, "assistant");
  assert.deepEqual(container.children, [{ tag: "span", textContent: "localized response" }]);
});

test("localized copilot message passes literal body through safe renderer", () => {
  const container = new FakeElement();
  const appended: unknown[][] = [];
  const append = createLocalizedCopilotMessageAppender({
    appendMessage: (target, label, message) => {
      appended.push([target, label, message]);
    },
    bindText: (target, render) => {
      assert.equal(render, "You");
      return target;
    },
    document: { createElement: () => assert.fail("literal body must not create a span") } as unknown as Document,
  });

  append(container as unknown as Element, "You", "plain response");

  assert.deepEqual(appended, [[container, "", "plain response"]]);
});
