import assert from "node:assert/strict";
import test from "node:test";
import type {
  createProjectRevisionController as CreateProjectRevisionController,
  ProjectRevisionProject,
} from "../web/app/project-revision.mts";

const { createProjectRevisionController } = await import(new URL("../web/dist/app/project-revision.mjs", import.meta.url).href) as {
  createProjectRevisionController: typeof CreateProjectRevisionController;
};

function createHarness(initialProject: ProjectRevisionProject | null) {
  let project = initialProject;
  const option = { textContent: "Initial" };
  const projectNode = { textContent: "" };
  const editor = { dataset: {} as Record<string, string> };
  const projectList = { value: initialProject?.id ?? "", selectedOptions: [option] };
  const elements: Record<string, Element> = {
    project: projectNode as unknown as Element,
    "project-list": projectList as unknown as Element,
    "editor-panel": editor as unknown as Element,
  };
  const controller = createProjectRevisionController({
    currentProject: () => project,
    element: (id) => elements[id] ?? null,
    translate: (key) => key === "copy.revision" ? " · revize " : key,
    localizedError: (message) => new Error(message()),
    bindText: (element, render) => {
      if (element === projectNode as unknown as Element) projectNode.textContent = render();
      else if (element === option as unknown as Element) option.textContent = render();
      return element;
    },
    projectChoiceLabel: (value) => `${value.name} · rev ${value.revision}`,
  });
  return { controller, editor, option, projectNode, projectList, setProject: (value: ProjectRevisionProject | null) => { project = value; } };
}

test("revision controller updates project state and only the active project label", () => {
  const project = { id: "project-test", name: "Testovací projekt", revision: 12 };
  const harness = createHarness(project);

  assert.equal(harness.controller.revision(), 12);
  harness.controller.updateRevision(13);
  assert.equal(project.revision, 13);
  assert.equal(harness.editor.dataset["pcvrRevision"], "13");
  assert.equal(harness.projectNode.textContent, "Testovací projekt · revize 13");
  assert.equal(harness.option.textContent, "Testovací projekt · rev 13");

  harness.projectList.value = "another-project";
  harness.controller.updateRevision(14);
  assert.equal(project.revision, 14);
  assert.equal(harness.option.textContent, "Testovací projekt · rev 13");
});

test("revision controller requires an open project and rejects invalid revisions", () => {
  const harness = createHarness(null);
  assert.throws(() => harness.controller.revision(), /app\.revision\.create\.or\.open\.a\.project/);
  assert.throws(() => harness.controller.updateRevision(-1), /revision/i);
  assert.throws(() => harness.controller.updateRevision(Number.NaN), /revision/i);
});


test("a late response cannot rewind the open project's revision", () => {
  const harness = createHarness({ id: "project-first", name: "First", revision: 10 });
  harness.controller.updateRevision(12);
  harness.controller.updateRevision(11);

  assert.equal(harness.controller.revision(), 12);
  assert.equal(harness.editor.dataset["pcvrRevision"], "12");
  assert.equal(harness.projectNode.textContent, "First · revize 12");
  assert.equal(harness.option.textContent, "First · rev 12");

  harness.setProject({ id: "project-second", name: "Second", revision: 1 });
  harness.projectList.value = "project-second";
  harness.controller.updateRevision(1);
  assert.equal(harness.controller.revision(), 1);
  assert.equal(harness.editor.dataset["pcvrRevision"], "1");
  assert.equal(harness.option.textContent, "Second · rev 1");
});
