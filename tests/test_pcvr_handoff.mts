import assert from "node:assert/strict";
import test from "node:test";
import type { createProjectRevisionController as CreateProjectRevisionController } from "../web/app/project-revision.mts";
import type { setupPcvrControls as SetupPcvrControls } from "../web/app/pcvr-controls.mts";

const { createProjectRevisionController } = await import(new URL("../web/dist/app/project-revision.mjs", import.meta.url).href) as {
  createProjectRevisionController: typeof CreateProjectRevisionController;
};
const { setupPcvrControls } = await import(new URL("../web/dist/app/pcvr-controls.mjs", import.meta.url).href) as {
  setupPcvrControls: typeof SetupPcvrControls;
};

class TestButton {
  disabled = false;
  textContent = "";
  listener: (() => void) | undefined;

  addEventListener(_name: string, listener: () => void): void {
    this.listener = listener;
  }
}

class TestSelect {
  value = "";
}

test("desktop PCVR launch sends the current project, revision and selected scan or CAD model", async () => {
  const project = { id: "project-0123456789abcdef01234567", name: "Fixture", revision: 12 };
  const editor = { dataset: { pcvrAssetId: "asset-0123456789abcdef01234567" } };
  const projectList = Object.assign(new TestSelect(), { value: project.id, selectedOptions: [] });
  const elements: Record<string, object> = { "editor-panel": editor, "project-list": projectList };
  const revision = createProjectRevisionController({
    currentProject: () => project,
    element: (id) => (elements[id] as Element | undefined) ?? null,
    translate: (key) => key,
    localizedError: (message) => new Error(message()),
    bindText: (element) => element,
    projectChoiceLabel: (value) => value.name,
  });
  revision.updateRevision(13);

  const section = { hidden: true };
  const status = { textContent: "" };
  const launch = new TestButton();
  const document = {
    getElementById: (id: string) => ({
      "pcvr-controls": section,
      "pcvr-status": status,
      "pcvr-launch": launch,
      "project-list": projectList,
      "editor-panel": editor,
    } as Record<string, object>)[id] ?? null,
  };
  const calls: { command: string; args?: Record<string, unknown> }[] = [];
  const browserWindow = {
    __TAURI__: {
      tauri: {
        invoke: async <T,>(command: string, args?: Record<string, unknown>): Promise<T> => {
          calls.push({ command, ...(args ? { args } : {}) });
          return { installed: true, running: false } as T;
        },
      },
    },
    setInterval: () => 1,
  };
  const buttonDescriptor = Object.getOwnPropertyDescriptor(globalThis, "HTMLButtonElement");
  const selectDescriptor = Object.getOwnPropertyDescriptor(globalThis, "HTMLSelectElement");
  Object.defineProperty(globalThis, "HTMLButtonElement", { configurable: true, value: TestButton });
  Object.defineProperty(globalThis, "HTMLSelectElement", { configurable: true, value: TestSelect });
  try {
    let candidateId: string | undefined;
    setupPcvrControls(document as unknown as Document, browserWindow as unknown as Window, () => candidateId);
    await new Promise<void>((resolve) => setImmediate(resolve));
    assert.equal(launch.disabled, false);
    launch.listener?.();
    await new Promise<void>((resolve) => setImmediate(resolve));
    assert.equal(launch.disabled, false);
    assert.deepEqual(calls.find((call) => call.command === "launch_pcvr")?.args, {
      projectId: project.id,
      assetId: editor.dataset.pcvrAssetId,
      revision: 13,
    });

    candidateId = "cad-0123456789abcdef01234567";
    launch.listener?.();
    await new Promise<void>((resolve) => setImmediate(resolve));
    assert.deepEqual(calls.at(-1)?.args, { projectId: project.id, candidateId, revision: 13 });
  } finally {
    if (buttonDescriptor) Object.defineProperty(globalThis, "HTMLButtonElement", buttonDescriptor);
    else Reflect.deleteProperty(globalThis, "HTMLButtonElement");
    if (selectDescriptor) Object.defineProperty(globalThis, "HTMLSelectElement", selectDescriptor);
    else Reflect.deleteProperty(globalThis, "HTMLSelectElement");
  }
});

test("malformed PCVR status fails closed", async () => {
  const section = { hidden: true };
  const status = { textContent: "" };
  const launch = new TestButton();
  const document = {
    getElementById: (id: string) => ({
      "pcvr-controls": section,
      "pcvr-status": status,
      "pcvr-launch": launch,
    } as Record<string, object>)[id] ?? null,
  };
  const browserWindow = {
    __TAURI__: {
      tauri: {
        invoke: async (command: string): Promise<unknown> => {
          assert.equal(command, "pcvr_status");
          return { installed: "yes", running: false };
        },
      },
    },
    setInterval: () => 1,
  };
  const buttonDescriptor = Object.getOwnPropertyDescriptor(globalThis, "HTMLButtonElement");
  Object.defineProperty(globalThis, "HTMLButtonElement", { configurable: true, value: TestButton });
  try {
    setupPcvrControls(document as unknown as Document, browserWindow as unknown as Window);
    await new Promise<void>((resolve) => setImmediate(resolve));
    assert.equal(launch.disabled, true);
    assert.notEqual(status.textContent, "pcvr.stopped");
  } finally {
    if (buttonDescriptor) Object.defineProperty(globalThis, "HTMLButtonElement", buttonDescriptor);
    else Reflect.deleteProperty(globalThis, "HTMLButtonElement");
  }
});

test("desktop PCVR controls recover after the companion exits", async () => {
  const section = { hidden: true };
  const status = { textContent: "" };
  const launch = new TestButton();
  const document = {
    getElementById: (id: string) => ({
      "pcvr-controls": section,
      "pcvr-status": status,
      "pcvr-launch": launch,
    } as Record<string, object>)[id] ?? null,
  };
  const states: unknown[] = [
    { installed: true, running: false },
    { installed: true, running: false },
  ];
  let poll: (() => void) | undefined;
  const browserWindow = {
    __TAURI__: {
      tauri: {
        invoke: async <T,>(command: string): Promise<T> => {
          if (command === "launch_pcvr") return { installed: true, running: true } as T;
          assert.equal(command, "pcvr_status");
          return states.shift() as T;
        },
      },
    },
    setInterval: (callback: () => void) => { poll = callback; return 1; },
  };
  const buttonDescriptor = Object.getOwnPropertyDescriptor(globalThis, "HTMLButtonElement");
  const selectDescriptor = Object.getOwnPropertyDescriptor(globalThis, "HTMLSelectElement");
  Object.defineProperty(globalThis, "HTMLButtonElement", { configurable: true, value: TestButton });
  Object.defineProperty(globalThis, "HTMLSelectElement", { configurable: true, value: TestSelect });
  try {
    setupPcvrControls(document as unknown as Document, browserWindow as unknown as Window);
    await new Promise<void>((resolve) => setImmediate(resolve));
    launch.listener?.();
    await new Promise<void>((resolve) => setImmediate(resolve));
    assert.equal(launch.disabled, true);
    assert.equal(status.textContent, "PCVR companion is running.");

    poll?.();
    await new Promise<void>((resolve) => setImmediate(resolve));
    assert.equal(launch.disabled, false);
    assert.equal(status.textContent, "PCVR companion is not running.");
  } finally {
    if (buttonDescriptor) Object.defineProperty(globalThis, "HTMLButtonElement", buttonDescriptor);
    else Reflect.deleteProperty(globalThis, "HTMLButtonElement");
    if (selectDescriptor) Object.defineProperty(globalThis, "HTMLSelectElement", selectDescriptor);
    else Reflect.deleteProperty(globalThis, "HTMLSelectElement");
  }
});
