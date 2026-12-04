import assert from "node:assert/strict";
import test from "node:test";
import { createSavedSurfaceQuestionRenderer, parseSavedSurfaceQuestions } from "../web/app/saved-questions.mts";

test("saved question parsing keeps pending surface and typed-input requests only", () => {
  const rows = [
    { id: "surface", status: "PENDING", options: { field: "surface_topology" } },
    { id: "typed", status: "PENDING", options: { accepted_input_kind: "PHOTO_PAIR" } },
    { id: "complete", status: "ANSWERED", options: { field: "surface_topology" } },
    { id: "unrelated", status: "PENDING", options: { field: "units" } },
  ];
  const parsed = parseSavedSurfaceQuestions(rows);
  assert.deepEqual(parsed.map(question => question.id), ["surface", "typed"]);
  assert.deepEqual(rows[0], { id: "surface", status: "PENDING", options: { field: "surface_topology" } });
});

test("saved question parsing rejects malformed API records and option payloads", () => {
  for (const value of [null, "invalid", {}, { id: "missing-status" }, { id: "bad-options", status: "PENDING", options: [] }]) {
    assert.throws(() => parseSavedSurfaceQuestions([value]), /saved question/i);
  }
  assert.throws(() => parseSavedSurfaceQuestions({ id: "not-a-list" }), /list/i);
});

class ElementMock {
  readonly children: ElementMock[] = [];
  readonly options: ElementMock[] = [];
  readonly attributes = new Map<string, string>();
  readonly listeners = new Map<string, (event: Event) => void>();
  className = "";
  hidden = false;
  required = false;
  disabled = false;
  multiple = false;
  value = "";
  textContent = "";
  type = "";
  min = "";
  maxLength = 0;
  step = "";
  accept = "";
  files: FileList | null = null;
  readonly tagName: string;

  constructor(tagName: string) { this.tagName = tagName; }
  append(...nodes: ElementMock[]): void { this.children.push(...nodes); }
  add(option: ElementMock): void {
    this.options.push(option);
    if (this.options.length === 1) this.value = option.value;
  }
  replaceChildren(...nodes: ElementMock[]): void { this.children.splice(0, this.children.length, ...nodes); }
  setAttribute(name: string, value: string): void { this.attributes.set(name, value); }
  addEventListener(type: string, listener: EventListenerOrEventListenerObject): void {
    this.listeners.set(type, event => typeof listener === "function" ? listener(event) : listener.handleEvent(event));
  }
  dispatch(type: string): void { this.listeners.get(type)?.({ preventDefault() {} } as Event); }
}

function rendererFixture() {
  const section = new ElementMock("section");
  const host = new ElementMock("div");
  const requests: Array<readonly [string, string, unknown]> = [];
  const photoRequests: string[] = [];
  const tasks: Promise<void>[] = [];
  let currentRevision = 4;
  let reopened = 0;
  let clearedOverlay = 0;
  const renderer = createSavedSurfaceQuestionRenderer({
    document: { createElement: (tag: string) => new ElementMock(tag) } as unknown as Document,
    section: () => section as unknown as HTMLElement,
    host: () => host as unknown as HTMLElement,
    translate: key => key,
    bindText: (node, render) => { (node as unknown as ElementMock).textContent = render(); },
    bindAttribute: (node, name, render) => { (node as unknown as ElementMock).setAttribute(name, render()); },
    translatedOption: (render, value) => {
      const option = new ElementMock("option");
      option.textContent = render();
      option.value = value;
      return option as unknown as HTMLOptionElement;
    },
    localizedError: render => new Error(render()),
    questionPrompt: question => question.id,
    questionReason: () => "reason",
    activeProjectId: () => "project-a",
    projectRevision: () => currentRevision,
    updateRevision: value => { currentRevision = value as number; },
    projectSelector: () => ({ value: "project-a" }),
    api: async (path, method, body) => { requests.push([path, method, body]); return {}; },
    fetchPhoto: async url => {
      photoRequests.push(url);
      return { ok: true, json: async () => ({ id: "photo-a", revision: photoRequests.length + 4 }) } as Response;
    },
    openProject: async () => { reopened += 1; return true; },
    run: action => { tasks.push(action()); },
    clearNbvOverlay: () => { clearedOverlay += 1; },
    setNbvOverlay: () => {},
  });
  return { renderer, section, host, requests, photoRequests, tasks, get reopened() { return reopened; }, get clearedOverlay() { return clearedOverlay; } };
}

test("surface answer form switches fields and submits the selected answer", async () => {
  const f = rendererFixture();
  f.renderer([{ id: "surface-q", status: "PENDING", options: { field: "surface_topology" } }], [
    { asset_id: "scan-a", original_name: "Calibrated scan", source_kind: "SCAN", calibrated: true },
  ], "project-a");
  assert.equal(f.section.hidden, false);
  const form = f.host.children[0];
  assert.ok(form);
  const intent = form.children[1];
  const dimensions = form.children[2];
  const boundary = form.children[3];
  const scans = form.children[4];
  assert.ok(intent && dimensions && boundary && scans);
  assert.equal(scans.options.length, 2);
  intent.value = "INTENTIONAL_OPEN_BOUNDARY";
  intent.dispatch("change");
  assert.equal(dimensions.hidden, true);
  assert.equal(boundary.hidden, false);
  assert.equal(scans.hidden, true);
  boundary.value = "Leave this edge open";
  form.dispatch("submit");
  await f.tasks[0];
  assert.equal(f.requests[0]?.[0], "/questions/surface-q/resolve");
  assert.deepEqual(f.requests[0]?.[2], { answer: JSON.stringify({ intent: "INTENTIONAL_OPEN_BOUNDARY", details: "Leave this edge open" }) });
  assert.equal(f.reopened, 1);
});

test("empty pending-question results hide the panel and clear the guidance overlay", () => {
  const f = rendererFixture();
  f.renderer([], [], "project-a");
  assert.equal(f.section.hidden, true);
  assert.equal(f.host.children.length, 0);
  assert.equal(f.clearedOverlay, 1);
});

test("photo-pair answer uploads exactly two files with the latest project revision", async () => {
  const f = rendererFixture();
  f.renderer([{ id: "photo-q", status: "PENDING", options: { accepted_input_kind: "PHOTO_PAIR" } }], [], "project-a");
  const form = f.host.children[0];
  const fileInput = form?.children[1]?.children[0]?.children[0];
  assert.ok(form && fileInput);
  fileInput.files = [
    { name: "front.png", type: "image/png" },
    { name: "side.png", type: "image/png" },
  ] as unknown as FileList;
  form.dispatch("submit");
  await f.tasks[0];
  assert.equal(f.photoRequests.length, 2);
  assert.match(f.photoRequests[0] ?? "", /expected_revision=4&name=front.png/);
  assert.match(f.photoRequests[1] ?? "", /expected_revision=5&name=side.png/);
  assert.deepEqual(f.requests[0]?.[2], { answer: JSON.stringify({ photo_ids: ["photo-a", "photo-a"] }), expected_revision: 6 });
});
