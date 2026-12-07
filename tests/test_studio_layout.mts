import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { setWorkspaceStage, setupDiagnosticsDrawer, setupEditorWorkspace, setupStudioNavigation, syncWorkspaceProjectVisibility } from "../web/dist/app/layout.mjs";

type Listener = (event: Event) => void;

interface FixtureElement {
  hidden: boolean;
  dataset: Record<string, string>;
  children: FixtureElement[];
  attributes: Record<string, string>;
  listeners: Record<string, Listener>;
  inputValue?: string;
  open?: boolean;
  scrollTop?: number;
  selected?: string;
  value?: string;
  addEventListener(type: string, listener: Listener): void;
  setAttribute(name: string, value: string): void;
  getAttribute(name: string): string | null;
  removeAttribute(name: string): void;
  append(child: FixtureElement): void;
  prepend(child: FixtureElement): void;
  querySelector(): null;
  querySelectorAll(): FixtureElement[];
  focus?(): void;
}

function element(dataset: Record<string, string> = {}): FixtureElement {
  return {
    hidden: false,
    dataset,
    children: [],
    attributes: {},
    listeners: {},
    addEventListener(type, listener) { this.listeners[type] = listener; },
    setAttribute(name, value) { this.attributes[name] = value; },
    getAttribute(name) { return this.attributes[name] ?? null; },
    removeAttribute(name) { delete this.attributes[name]; },
    append(child) { this.children.push(child); },
    prepend(child) { this.children.unshift(child); },
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
}

function asDocument(value: object): Document { return value as unknown as Document; }
function asWindow(value: object): Window { return value as unknown as Window; }

function navigationFixture() {
  const links = ["projects", "workspace", "settings"].map(view => element({ view }));
  const nav = element();
  nav.querySelectorAll = () => links;
  const overview = element();
  const editor = element({ active: "false", hasProject: "false" });
  const settings = element();
  const elements: Record<string, FixtureElement> = {
    "studio-primary-nav": nav,
    "projects-overview": overview,
    "editor-panel": editor,
    "settings-view": settings,
  };
  const events: string[] = [];
  const windowFixture = {
    location: { hash: "" },
    listeners: {} as Record<string, Listener>,
    addEventListener(type: string, callback: Listener) { this.listeners[type] = callback; },
    dispatchEvent(event: Event) { events.push(event.type); return true; },
  };
  const documentFixture: { body: FixtureElement; documentElement: FixtureElement; activeElement?: FixtureElement; getElementById(id: string): FixtureElement | null } = {
    body: element(),
    documentElement: element(),
    getElementById: id => elements[id] ?? null,
  };
  for (const id of ["projects-overview-title", "workspace-title", "settings-title"]) {
    const heading = element();
    heading.focus = () => { documentFixture.activeElement = heading; };
    elements[id] = heading;
  }
  const click = (view: string): void => {
    const link = links.find(item => item.dataset["view"] === view);
    const listener = nav.listeners["click"];
    assert.ok(listener);
    listener({ target: { closest: () => link } } as unknown as Event);
  };
  return { document: documentFixture, window: windowFixture, overview, editor, settings, links, click, events };
}

test("Studio entry imports only existing local modules", () => {
  const entry = path.resolve("web/app.ts");
  const source = readFileSync(entry, "utf8");
  const imports = [...source.matchAll(/from\s+['"](\.[^'"]+)['"]/g)];
  assert.ok(imports.length > 0);
  for (const match of imports) {
    const specifier = match[1];
    assert.ok(specifier);
    const sourcePaths = [specifier, specifier.replace(/\.mjs$/, ".mts"), specifier.replace(/\.js$/, ".ts"), `${specifier}.d.ts`]
      .map(candidate => path.resolve(path.dirname(entry), candidate));
    assert.ok(sourcePaths.some(existsSync), `${specifier} has no TypeScript source`);
  }
});

test("navigation shows one view and requires a project to enter workspace", () => {
  const fixture = navigationFixture();
  const { document, window, overview, editor, settings, links, click } = fixture;
  setupStudioNavigation(asDocument(document), asWindow(window));
  assert.deepEqual([overview.hidden, editor.hidden, settings.hidden], [false, true, true]);
  click("workspace");
  assert.deepEqual([overview.hidden, editor.hidden, settings.hidden], [false, true, true]);
  editor.dataset["hasProject"] = "true";
  click("workspace");
  assert.deepEqual([overview.hidden, editor.hidden, settings.hidden], [true, false, true]);
  assert.equal(document.activeElement, document.getElementById("workspace-title"));
  assert.equal(editor.dataset["active"], "true");
  assert.equal(links[1]?.getAttribute("aria-current"), "page");
  click("settings");
  assert.deepEqual([overview.hidden, editor.hidden, settings.hidden], [true, true, false]);
  assert.equal(editor.dataset["active"], "false");
  assert.equal(links[1]?.getAttribute("aria-current"), null);
  assert.equal(links[2]?.getAttribute("aria-current"), "page");
  assert.equal(document.activeElement, document.getElementById("settings-title"));
  assert.equal(editor.dataset["hasProject"], "true");
  click("workspace");
  assert.equal(editor.hidden, false);
});

test("hash navigation restores useful views without revealing unrelated forms", () => {
  const fixture = navigationFixture();
  fixture.editor.dataset["hasProject"] = "true";
  fixture.window.location.hash = "#studio-settings-panel";
  setupStudioNavigation(asDocument(fixture.document), asWindow(fixture.window));
  assert.equal(fixture.settings.hidden, false);
  assert.equal(fixture.editor.hidden, true);
  fixture.window.location.hash = "#pipeline-wizard";
  fixture.window.listeners["hashchange"]?.(new Event("hashchange"));
  assert.equal(fixture.settings.hidden, true);
  assert.equal(fixture.editor.hidden, false);
  fixture.window.location.hash = "#projects-overview";
  fixture.window.listeners["hashchange"]?.(new Event("hashchange"));
  assert.equal(fixture.overview.hidden, false);
  assert.ok(fixture.events.includes("scan2cad:projects-view"));
});

test("context tools follow stage while preserving inputs and child availability", () => {
  const scan = element({ workflowStages: "1 2" });
  const prepare = element({ workflowStages: "2" });
  const review = element({ workflowStages: "4" });
  const approval = element();
  approval.hidden = true;
  review.children.push(approval);
  prepare.inputValue = "8.2";
  prepare.open = true;
  const workspace = element();
  const inspector = element();
  inspector.scrollTop = 240;
  const tools = element();
  tools.querySelectorAll = () => [scan, prepare, review];
  const elements: Record<string, FixtureElement> = {
    "editor-workspace": workspace,
    "editor-inspector": inspector,
    "advanced-tools-section": tools,
  };
  const documentFixture = {
    getElementById: (id: string) => elements[id] ?? null,
    querySelectorAll: () => [scan, prepare, review],
  };
  const document = asDocument(documentFixture);
  setWorkspaceStage(document, 2);
  assert.deepEqual([scan.hidden, prepare.hidden, review.hidden], [false, false, true]);
  assert.equal(tools.hidden, false);
  assert.equal(inspector.scrollTop, 0);
  inspector.scrollTop = 180;
  setWorkspaceStage(document, 2);
  assert.equal(inspector.scrollTop, 180);
  setWorkspaceStage(document, 4);
  assert.deepEqual([scan.hidden, prepare.hidden, review.hidden], [true, true, false]);
  assert.equal(approval.hidden, true);
  assert.equal(prepare.inputValue, "8.2");
  assert.equal(prepare.open, true);
  assert.equal(inspector.scrollTop, 0);
  setWorkspaceStage(document, 3);
  assert.equal(tools.hidden, true);
  setWorkspaceStage(document, 99);
  assert.equal(workspace.dataset["workflowStage"], "3");
});

test("source panel toggles without destroying its state", () => {
  const sidebar = element(); sidebar.hidden = true;
  const tree = element(); tree.children = [{ ...element(), selected: "scan-123", value: "Measured bracket" }];
  const inspector = element();
  const workspace = element({ sourcesCollapsed: "true" });
  const toggle = element(); toggle.setAttribute("aria-expanded", "false");
  const left = element(); left.hidden = true;
  const elements: Record<string, FixtureElement> = {
    "editor-sidebar": sidebar,
    "editor-source-tree-content": tree,
    "editor-inspector-content": inspector,
    "editor-workspace": workspace,
    "workspace-sources-toggle": toggle,
    "editor-left-resizer": left,
  };
  const document = asDocument({ getElementById: (id: string) => elements[id] ?? null, querySelector: () => null, querySelectorAll: () => [] });
  setupEditorWorkspace(document);
  toggle.listeners["click"]?.(new Event("click"));
  assert.equal(sidebar.hidden, false);
  assert.equal(left.hidden, false);
  assert.equal(workspace.dataset["sourcesCollapsed"], "false");
  toggle.listeners["click"]?.(new Event("click"));
  assert.equal(sidebar.hidden, true);
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.equal(tree.children[0]?.selected, "scan-123");
});

test("diagnostics stay closed on setup", () => {
  const drawer = element();
  drawer.open = true;
  setupDiagnosticsDrawer(asDocument({ getElementById: () => drawer }));
  assert.equal(drawer.open, false);
});

test("workspace visibility and title follow the active project", () => {
  const editor = element({ active: "false" });
  const title = element();
  const elements: Record<string, FixtureElement> = { "editor-panel": editor, "workspace-title": title };
  const document = asDocument({ getElementById: (id: string) => elements[id] ?? null });
  const rendered = new Map<FixtureElement, string>();
  const bindText = (node: Element | null, render: () => string): void => {
    if (node) rendered.set(node as unknown as FixtureElement, render());
  };
  const translate = (key: string): string => key;

  syncWorkspaceProjectVisibility(document, { name: "Project" }, bindText, translate);
  assert.equal(editor.dataset["hasProject"], "true");
  assert.equal(editor.hidden, true);
  assert.equal(rendered.get(title), "Project");

  editor.dataset["active"] = "true";
  syncWorkspaceProjectVisibility(document, { name: "Project" }, bindText, translate);
  assert.equal(editor.hidden, false);

  syncWorkspaceProjectVisibility(document, null, bindText, translate);
  assert.equal(editor.dataset["hasProject"], "false");
  assert.equal(editor.hidden, true);
  assert.equal(rendered.get(title), "shell.workspace");
});

test("workflow navigation, language and primary action hooks stay unique", () => {
  const html = readFileSync(path.resolve("web/index.html"), "utf8");
  for (const id of ["studio-language", "studio-tool-search", "workspace-title", "workflow-stage-nav", "workflow-feedback", "workflow-next-action", "wizard-prepare-btn",
    "wizard-build-intro", "wizard-build-progress", "wizard-run-btn", "wizard-reconstruction-retry", "viewer-empty-state"]) {
    assert.equal([...html.matchAll(new RegExp(`id="${id}"`, "g"))].length, 1, `${id} must be unique`);
  }
  const navStart = html.indexOf('<nav id="workflow-stage-nav"');
  const nav = html.slice(navStart, html.indexOf("</nav>", navStart));
  for (const stage of [1, 2, 3, 4]) assert.match(nav, new RegExp(`<button[^>]+id="step-node-${stage}"`));
  assert.ok(navStart < html.indexOf('id="editor-workspace"'));
  assert.match(html, /<html lang="en">/);
  assert.ok(!html.includes('id="studio-mode-toggle"'));
});
