// First-run English and explicit Czech selection are tested here; Czech browser rendering is covered in test_i18n_browser.py.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import test from "node:test";
import { pathToFileURL } from "node:url";
import { loadClassicScript } from "./helpers/load_classic_script.mts";
import { createCleaningUnits } from "../web/app/cleaning-units.mts";
import { createErrorCopy } from "../web/app/error-copy.mts";

type Locale = "en" | "cs";
type Catalog = Record<Locale, Record<string, string>>;
type StoragePort = { getItem(key: string): string | null; setItem(key: string, value: string): void };
type RenderInput = string | (() => string);
type RenderParams = Record<string, string | number | null | undefined> | (() => Record<string, string | number | null | undefined>);
type TranslationParams = Record<string, string | number | null | undefined>;
type StudioTranslator = typeof import("../web/app/i18n.mts").t;
type AcceptsNullishParams = TranslationParams extends NonNullable<Parameters<StudioTranslator>[1]> ? true : false;
const studioTranslatorAcceptsNullishParams: AcceptsNullishParams = true;
void studioTranslatorAcceptsNullishParams;

interface I18nInstance {
  t(key: string, params?: Record<string, string | number | null | undefined>): string;
  localizedError(render: () => string): Error & { code?: string; data?: unknown };
  getLocale(): Locale;
  getIntlLocale(): string;
  setLocale(locale: string): Locale;
  onLocaleChange(listener: (locale: Locale) => void): () => boolean;
  catalogs: Catalog;
  bindText(element: Element, render: RenderInput, params?: RenderParams): Element;
  appendText(element: Element, render: RenderInput, params?: RenderParams): Element;
  bindAttribute(element: Element, attribute: string, render: RenderInput, params?: RenderParams): Element;
}
interface I18nService extends I18nInstance {
  readonly STORAGE_KEY: string;
  createI18n(options?: { messages?: Partial<Catalog>; storage?: StoragePort | null }): I18nInstance;
}
interface TextNodeFixture {
  nodeType: 3;
  nodeValue: string;
  parentNode: FixtureElement | null;
}
interface InputFixture {
  nodeType: 1;
  nodeValue?: string;
  value: string;
  checked: boolean;
  id: string;
  parentNode: FixtureElement | null;
}
type ChildFixture = TextNodeFixture | InputFixture;
interface FixtureElement {
  childNodes: ChildFixture[];
  attributes: Record<string, string>;
  isConnected: boolean;
  append(child: ChildFixture): void;
  setAttribute(name: string, value: string): void;
  getAttribute(name: string): string | null;
  readonly firstChild: TextNodeFixture | InputFixture | null;
  textContent: string;
}

const require = createRequire(import.meta.url);
const service = require("../web/dist/app/i18n-core.js") as I18nService;
const messages = require("../web/dist/app/locales/messages.js") as Catalog;
const sampleMessages: Catalog = {
  en: { greeting: "Hello, {name}", label: "Length", suffix: " in millimeters", title: "Choose a scan" },
  cs: { greeting: "Ahoj, {name}", label: "Délka", suffix: " v milimetrech", title: "Vyberte sken" },
};

function storage(initial: string | null = null): StoragePort & { writes: string[] } {
  let value = initial;
  const writes: string[] = [];
  return {
    getItem(key) { assert.equal(key, service.STORAGE_KEY); return value; },
    setItem(key, next) { assert.equal(key, service.STORAGE_KEY); value = next; writes.push(next); },
    writes,
  };
}

function fixtureElement(): FixtureElement {
  const result: FixtureElement = {
    childNodes: [],
    attributes: {},
    isConnected: true,
    append(child) { child.parentNode = result; result.childNodes.push(child); },
    setAttribute(name, value) { result.attributes[name] = String(value); },
    getAttribute(name) { return result.attributes[name] ?? null; },
    get firstChild() { return result.childNodes[0] ?? null; },
    get textContent() { return result.childNodes.map(child => child.nodeValue ?? "").join(""); },
    set textContent(value) {
      for (const child of result.childNodes) child.parentNode = null;
      result.childNodes = [];
      if (String(value)) result.append({ nodeType: 3, nodeValue: String(value), parentNode: null });
    },
  };
  return result;
}

function asElement(element: FixtureElement): Element { return element as unknown as Element; }
async function loadMessages(name: string): Promise<Catalog> {
  const loaded: unknown = await import(pathToFileURL(path.resolve("web/dist/app/locales", name)).href);
  assert.ok(typeof loaded === "object" && loaded !== null && "messages" in loaded);
  return (loaded as { messages: Catalog }).messages;
}

test("fresh session starts in English without persisting an implicit choice", () => {
  const saved = storage();
  const i18n = service.createI18n({ messages: sampleMessages, storage: saved });
  assert.equal(i18n.getLocale(), "en");
  assert.equal(i18n.getIntlLocale(), "en-GB");
  assert.equal(i18n.t("label"), "Length");
  assert.deepEqual(saved.writes, []);
});

test("explicit Czech choice survives restart; invalid stored values resolve to English", () => {
  const saved = storage();
  const i18n = service.createI18n({ messages: sampleMessages, storage: saved });
  i18n.setLocale("cs");
  const reopened = service.createI18n({ messages: sampleMessages, storage: saved });
  assert.equal(reopened.getLocale(), "cs");
  assert.equal(reopened.getIntlLocale(), "cs-CZ");
  for (const invalid of ["de", "CS", "cs-CZ", "{broken", "undefined", ""]) {
    assert.equal(service.createI18n({ storage: storage(invalid) }).getLocale(), "en");
  }
  assert.equal(reopened.setLocale("unsupported"), "en");
});

test("unavailable storage never prevents in-memory language selection", () => {
  const inaccessible: StoragePort = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } };
  const i18n = service.createI18n({ messages: sampleMessages, storage: inaccessible });
  assert.equal(i18n.getLocale(), "en");
  assert.doesNotThrow(() => i18n.setLocale("cs"));
  assert.equal(i18n.t("label"), "Délka");
});

test("interpolation preserves user names, filenames and numeric protocol values", () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const name = "Můj projekt <script> {label} 12.75.stl";
  assert.equal(i18n.t("greeting", { name }), `Hello, ${name}`);
  i18n.setLocale("cs");
  assert.equal(i18n.t("greeting", { name }), `Ahoj, ${name}`);
  assert.equal(i18n.t("greeting"), "Ahoj, {name}");
});

test("nullish interpolation values render as empty text", () => {
  const i18n = service.createI18n({ messages: { en: { optional: "{first}|{second}" }, cs: {} }, storage: null });
  assert.equal(i18n.t("optional", { first: null, second: undefined }), "|");
});

test("fallback and live subscriptions are deterministic and removable", () => {
  const i18n = service.createI18n({ messages: { en: { only: "English fallback" }, cs: {} }, storage: null });
  const changes: Locale[] = [];
  const unsubscribe = i18n.onLocaleChange(locale => changes.push(locale));
  i18n.setLocale("cs");
  i18n.setLocale("cs");
  assert.equal(i18n.t("only"), "English fallback");
  assert.equal(i18n.t("missing.key"), "missing.key");
  unsubscribe();
  i18n.setLocale("en");
  assert.deepEqual(changes, ["cs"]);
});

test("localized text retains appended input and its user value", () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const label = fixtureElement();
  i18n.bindText(asElement(label), "label");
  const input: InputFixture = { nodeType: 1, value: "12.75", checked: true, id: "user-scale", parentNode: null };
  label.append(input);
  i18n.setLocale("cs");
  assert.equal(label.firstChild?.nodeValue, "Délka");
  assert.equal(label.childNodes[1], input);
  assert.equal(input.value, "12.75");
  assert.equal(input.checked, true);
  i18n.setLocale("en");
  assert.equal(label.childNodes[1], input);
  assert.equal(label.firstChild?.nodeValue, "Length");
});

test("application text replacement invalidates old ownership and rebinding takes precedence", () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const status = fixtureElement();
  i18n.bindText(asElement(status), "label");
  status.textContent = "Application-owned replacement";
  i18n.setLocale("cs");
  assert.equal(status.textContent, "Application-owned replacement");
  i18n.bindText(asElement(status), "title");
  i18n.setLocale("en");
  assert.equal(status.textContent, "Choose a scan");
});

test("bound attributes and appended explanations refresh from their keys", () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const label = fixtureElement();
  i18n.bindText(asElement(label), "label");
  i18n.appendText(asElement(label), "suffix");
  i18n.bindAttribute(asElement(label), "aria-label", "title");
  i18n.setLocale("cs");
  assert.equal(label.textContent, "Délka v milimetrech");
  assert.equal(label.getAttribute("aria-label"), "Vyberte sken");
});

test("desktop catalogs have matching keys and interpolation parameters", async () => {
  const parameters = (text: string): string[] => [...new Set([...text.matchAll(/\{([A-Za-z][A-Za-z0-9_]*)\}/g)].map(match => match[1]!))].sort();
  const packs = [messages, await loadMessages("layout.mjs"), await loadMessages("workflow.mjs"), await loadMessages("backend.mjs"), await loadMessages("tool-search.mjs")];
  const all: Catalog = { en: {}, cs: {} };
  for (const pack of packs) {
    assert.deepEqual(Object.keys(pack.en).sort(), Object.keys(pack.cs).sort());
    for (const key of Object.keys(pack.en)) {
      assert.equal(typeof pack.en[key], "string", key);
      assert.equal(typeof pack.cs[key], "string", key);
      assert.deepEqual(parameters(pack.en[key]!), parameters(pack.cs[key]!), key);
      assert.equal(Object.hasOwn(all.en, key), false, `Duplicate key: ${key}`);
    }
    Object.assign(all.en, pack.en);
    Object.assign(all.cs, pack.cs);
  }
  assert.ok(Object.keys(all.en).length > 1300);
});

test("explicit desktop translation keys resolve in both languages", async () => {
  const all: Catalog = { en: { ...messages.en }, cs: { ...messages.cs } };
  for (const name of ["layout.mjs", "workflow.mjs", "backend.mjs", "tool-search.mjs"]) {
    const pack = await loadMessages(name);
    Object.assign(all.en, pack.en);
    Object.assign(all.cs, pack.cs);
  }
  const files: string[] = [];
  const collect = (directory: string): void => {
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      if (entry.name === "locales") continue;
      const file = path.join(directory, entry.name);
      if (entry.isDirectory()) collect(file);
      else if (/\.(?:js|mjs|ts|mts|html)$/.test(file)) files.push(file);
    }
  };
  collect("web");
  for (const file of files) {
    const source = readFileSync(file, "utf8");
    const keys = [...source.matchAll(/\bt\(\s*['"]([^'"]+)['"]\s*(?=[,)])/g)].map(match => match[1]!);
    keys.push(...[...source.matchAll(/data-i18n(?:-(?:title|placeholder|aria-label|alt|data-prompt))?="([^"]+)"/g)].map(match => match[1]!));
    for (const key of keys) {
      for (const locale of ["en", "cs"] as const) assert.ok(Object.hasOwn(all[locale], key), `${file}: missing ${locale} key ${key}`);
    }
  }
});

test("shared error and unit helpers follow the desktop language", () => {
  const copy = createErrorCopy(service);
  const units = createCleaningUnits(service);
  service.setLocale("en");
  const candidate = copy.candidateResultCopy({ validation: { status: "OPEN_SURFACE", solid_count: 0 }, lineage: { unknown_regions: [{ reason: "REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN" }] } });
  assert.match(candidate.title, /Open surface/);
  assert.match(candidate.description, /unknown/);
  assert.equal(units.coordinateUnitLabel("SOURCE_UNITS"), "scan units");
  assert.match(copy.friendlyErrorMessage({ status: 413 }), /too large/);
  const failed = { status: "NEEDS_CLARIFICATION", reason: "UNKNOWN_REASON", question: "Původní diagnostický text" };
  assert.doesNotMatch(copy.cleaningConfirmationOutcome(failed).message, /Původní diagnostický text/);
  assert.equal(failed.question, "Původní diagnostický text");
  const nbv = loadClassicScript<{ formatNbvGuidance(value: unknown): string }>("nbv-overlay.js", "Scan2CADNbvOverlay");
  assert.match(nbv.formatNbvGuidance({ azimuth_deg: 45, elevation_deg: 30, recommends_flip: true, hud_guidance_text: "Původní diagnostický text" }), /Turn the part over/);
  assert.match(nbv.formatNbvGuidance({ expected_gain: 0 }), /No useful additional view/);
  service.setLocale("cs");
  assert.match(candidate.title, /Otevřený povrch/i);
  assert.match(candidate.description, /neznámá/);
  assert.equal(units.coordinateUnitLabel("SOURCE_UNITS"), "jednotky skenu");
  service.setLocale("en");
});

test("backend guidance uses stable protocol codes and preserves supplied prose", async () => {
  const copy = await import(pathToFileURL(path.resolve("web/dist/app/backend-copy.mjs")).href) as unknown as {
    questionPrompt(value: unknown): string;
    questionReason(value: unknown): string;
    photoPoseTitle(value: unknown): string;
    cleaningGuidance(value: unknown): string;
  };
  const question = { prompt: "Raw backend diagnostic", options: { accepted_input_kind: "DIMENSION", why: "Original diagnostic detail" } };
  service.setLocale("en");
  assert.match(copy.questionPrompt(question), /millimeters/);
  assert.match(copy.questionReason(question), /measured dimension/);
  assert.match(copy.photoPoseTitle({ status: "NEEDS_CONFIRMED_REGISTRATION", question: "Raw backend diagnostic" }), /confirm the alignment/);
  assert.match(copy.cleaningGuidance({ reason: "SIMPLIFICATION_DEVIATION_TOO_HIGH", message: "Raw backend diagnostic" }), /cannot be confirmed/);
  assert.doesNotMatch(copy.cleaningGuidance({ reason: "NEW_UNKNOWN_CODE", question: "Raw backend diagnostic" }), /Raw backend|NEW_UNKNOWN_CODE/);
  assert.equal(question.prompt, "Raw backend diagnostic");
  assert.equal(question.options.why, "Original diagnostic detail");
  service.setLocale("cs");
  assert.match(copy.questionPrompt(question), /milimetrech/);
  assert.match(copy.cleaningGuidance({ reason: "SIMPLIFICATION_DEVIATION_TOO_HIGH" }), /nelze potvrdit/);
  service.setLocale("en");
});

test("photo review codes have localized coverage without copying geometric thresholds", async () => {
  const copy = await import(pathToFileURL(path.resolve("web/dist/app/backend-copy.mjs")).href) as unknown as {
    backendCopyKeys: readonly string[];
    photoReviewHints(value: unknown): string[];
  };
  for (const key of copy.backendCopyKeys) {
    assert.ok(service.catalogs.en[key], key);
    assert.ok(service.catalogs.cs[key], key);
  }
  const result = { review_reason_codes: ["MORE_CORRESPONDENCES", "LENS_CALIBRATION_MISSING"], review_reasons: ["Original diagnostic detail"] };
  service.setLocale("en");
  assert.deepEqual(copy.photoReviewHints(result), [
    "Add more independent matching points for a more reliable estimate.",
    "Lens calibration is missing. This camera estimate remains a proposal for review.",
  ]);
  service.setLocale("cs");
  assert.match(copy.photoReviewHints(result)[1]!, /Chybí kalibrace objektivu/);
  assert.deepEqual(result.review_reasons, ["Original diagnostic detail"]);
  service.setLocale("en");
});

test("displayed local validation error follows language changes and retains metadata", () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const error = i18n.localizedError(() => i18n.t("greeting", { name: "User value 12.75.stl" })) as Error & { code?: string; data?: unknown };
  error.code = "LOCAL_VALIDATION";
  error.data = { field: "name", attempted: "User value 12.75.stl" };
  const status = fixtureElement();
  i18n.bindText(asElement(status), () => error.message);
  assert.ok(error instanceof Error);
  assert.equal(error.message, "Hello, User value 12.75.stl");
  i18n.setLocale("cs");
  assert.equal(error.message, "Ahoj, User value 12.75.stl");
  assert.equal(status.textContent, "Ahoj, User value 12.75.stl");
  assert.equal(error.code, "LOCAL_VALIDATION");
  assert.deepEqual(error.data, { field: "name", attempted: "User value 12.75.stl" });
  assert.match(error.stack ?? "", /test_i18n/);
});
