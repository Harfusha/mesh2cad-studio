(() => {
type Locale = "en" | "cs";
type Messages = Partial<Record<Locale, Record<string, string>>>;
type TranslationParams = Record<string, string | number | null | undefined>;
type Render = () => string;
type RenderInput = string | Render;
type RenderParams = TranslationParams | (() => TranslationParams);

interface Binding {
  element: Element;
  property: string;
  apply: () => void;
  render?: Render;
}
interface I18nInstance {
  t(key: string, params?: TranslationParams): string;
  localizedError(keyOrRender: RenderInput, params?: RenderParams): Error;
  getLocale(): Locale;
  getIntlLocale(): "cs-CZ" | "en-GB";
  setLocale(locale: string): Locale;
  onLocaleChange(listener: (locale: Locale) => void): () => boolean;
  addMessages(additions: Messages | null | undefined): void;
  catalogs: Record<Locale, Record<string, string>>;
  bindText(element: Element | null, keyOrRender: RenderInput, params?: RenderParams): Element | null;
  appendText(element: Element | null, keyOrRender: RenderInput, params?: RenderParams): Element | null;
  bindAttribute(element: Element | null, attribute: string, keyOrRender: RenderInput, params?: RenderParams): Element | null;
  bindMarkup(element: Element | null, render: Render): Element | null;
  translatedOption(keyOrRender: RenderInput, value: string, defaultSelected?: boolean, selected?: boolean): HTMLOptionElement;
  applyTranslations(documentOrElement?: Document | Element | null): void;
  setupLocalization(document?: Document | null, window?: Window): void;
  number(value: number, options?: Intl.NumberFormatOptions): string;
  date(value: Date | number, options?: Intl.DateTimeFormatOptions): string;
}
interface I18nService extends I18nInstance {
  createI18n(options?: I18nOptions): I18nInstance;
  readonly STORAGE_KEY: string;
  readonly supportedLocales: readonly Locale[];
}
interface I18nOptions {
  messages?: Messages;
  storage?: Pick<Storage, "getItem" | "setItem"> | null;
  document?: Document | null;
}
interface RecordedText { kind: "text"; node: Text; path: number[] }
interface RecordedAttribute { kind: "attribute"; node: Element; path: number[]; attribute: string }
type RecordedBinding = RecordedText | RecordedAttribute;

const STORAGE_KEY = "scan2cad.locale";
const supportedLocales = Object.freeze(["en", "cs"] as const);
const root = globalThis as typeof globalThis & { Scan2CADMessages?: Messages; Scan2CADI18n?: I18nService };
const initialMessages = root.Scan2CADMessages
  ?? (typeof module === "object" && module.exports ? require("./locales/messages.js") as Messages : undefined);

function isLocale(value: string): value is Locale { return value === "en" || value === "cs"; }

function createI18n(options: I18nOptions = {}): I18nInstance {
  const { messages = initialMessages, storage, document: suppliedDocument } = options;
  const catalogs: Record<Locale, Record<string, string>> = { en: {}, cs: {} };
  const listeners = new Set<(locale: Locale) => void>();
  const bindings = new Set<Binding>();
  const elementBindings = new WeakMap<Element, Map<string, Binding>>();
  const documents = new Set<Document>();
  let preferenceStorage = storage;
  if (preferenceStorage === undefined) {
    try { preferenceStorage = typeof localStorage === "undefined" ? null : localStorage; }
    catch { preferenceStorage = null; }
  }
  let locale: Locale = "en";
  try {
    const saved = preferenceStorage?.getItem(STORAGE_KEY);
    if (saved && isLocale(saved)) locale = saved;
  } catch { /* Restricted storage does not prevent using the application. */ }

  function addMessages(additions: Messages | null | undefined): void {
    if (!additions) return;
    for (const language of supportedLocales) Object.assign(catalogs[language], additions[language] || {});
  }
  addMessages(messages);

  function getLocale(): Locale { return locale; }
  function getIntlLocale(): "cs-CZ" | "en-GB" { return locale === "cs" ? "cs-CZ" : "en-GB"; }
  function t(key: string, params: TranslationParams = {}): string {
    const message = catalogs[locale][key] ?? catalogs.en[key];
    if (message === undefined) return key;
    return message.replace(/\{([A-Za-z][A-Za-z0-9_]*)\}/g,
      (token, name: string) => Object.prototype.hasOwnProperty.call(params, name) ? String(params[name] ?? "") : token);
  }
  function number(value: number, format: Intl.NumberFormatOptions = {}): string {
    return new Intl.NumberFormat(getIntlLocale(), format).format(value);
  }
  function date(value: Date | number, format: Intl.DateTimeFormatOptions = {}): string {
    return new Intl.DateTimeFormat(getIntlLocale(), format).format(value);
  }
  function renderer(keyOrRender: RenderInput, params?: RenderParams): Render {
    return typeof keyOrRender === "function"
      ? keyOrRender
      : () => t(keyOrRender, typeof params === "function" ? params() : params);
  }
  function localizedError(keyOrRender: RenderInput, params: RenderParams = {}): Error {
    const render = renderer(keyOrRender, params);
    const error = new Error(render());
    // Keep error identity and metadata while updating only its localized presentation.
    Object.defineProperty(error, "message", { configurable: true, get: render });
    return error;
  }
  function register(element: Element | null, property: string, apply: () => void): Element | null {
    if (!element) return element;
    let registered = elementBindings.get(element);
    if (!registered) { registered = new Map<string, Binding>(); elementBindings.set(element, registered); }
    const old = registered.get(property);
    if (old) bindings.delete(old);
    const binding: Binding = { element, property, apply };
    registered.set(property, binding);
    bindings.add(binding);
    apply();
    return element;
  }
  function bindText(element: Element | null, keyOrRender: RenderInput, params: RenderParams = {}): Element | null {
    const render = renderer(keyOrRender, params);
    let textNode: ChildNode | null = null;
    let initialized = false;
    register(element, "textContent", () => {
      if (!element) return;
      const value = render();
      if (!initialized || !element.childNodes) {
        element.textContent = value;
        textNode = element.firstChild;
        initialized = true;
        return;
      }
      // Update the owned text node so localized labels retain their controls.
      if (textNode?.parentNode === element && textNode.nodeType === 3) textNode.nodeValue = value;
      else if (!textNode && element.childNodes.length === 0) {
        element.textContent = value;
        textNode = element.firstChild;
      }
    });
    if (element) {
      const binding = elementBindings.get(element)?.get("textContent");
      if (binding) binding.render = render;
    }
    return element;
  }
  function appendText(element: Element | null, keyOrRender: RenderInput, params: RenderParams = {}): Element | null {
    if (!element) return element;
    const existing = elementBindings.get(element)?.get("textContent")?.render;
    const previous = existing || (() => element.textContent || "");
    const initial = previous();
    const before = existing || (() => initial);
    const addition = renderer(keyOrRender, params);
    return bindText(element, () => before() + addition());
  }
  function bindAttribute(element: Element | null, attribute: string, keyOrRender: RenderInput, params: RenderParams = {}): Element | null {
    const render = renderer(keyOrRender, params);
    return register(element, `attribute:${attribute}`, () => { element?.setAttribute(attribute, render()); });
  }
  function translatedOption(keyOrRender: RenderInput, value: string, defaultSelected = false, selected = false): HTMLOptionElement {
    const option = new Option("", value, defaultSelected, selected);
    bindText(option, keyOrRender);
    return option;
  }
  function bindMarkup(element: Element | null, render: Render): Element | null {
    if (!element) return element;
    element.innerHTML = render();
    const document = element.ownerDocument;
    const presentationAttributes = ["title", "aria-label", "aria-description", "placeholder", "alt"];
    const recorded: RecordedBinding[] = [];
    function record(node: Node, path: number[]): void {
      if (node.nodeType === 3) recorded.push({ node: node as Text, path, kind: "text" });
      if (node.nodeType === 1) {
        const elementNode = node as Element;
        for (const attribute of presentationAttributes) {
          if (elementNode.hasAttribute(attribute)) recorded.push({ node: elementNode, path, kind: "attribute", attribute });
        }
      }
      Array.from(node.childNodes).forEach((child, index) => record(child, [...path, index]));
    }
    Array.from(element.childNodes).forEach((node, index) => record(node, [index]));
    let first = true;
    return register(element, "markup", () => {
      if (first) { first = false; return; }
      const template = document.createElement("template");
      template.innerHTML = render();
      for (const item of recorded) {
        if (!element.contains(item.node)) continue;
        let next: Node | undefined = template.content;
        for (const index of item.path) next = next?.childNodes[index];
        if (!next || next.nodeType !== item.node.nodeType || next.nodeName !== item.node.nodeName) continue;
        if (item.kind === "text") item.node.nodeValue = next.nodeValue;
        else if (next instanceof Element && next.hasAttribute(item.attribute)) {
          item.node.setAttribute(item.attribute, next.getAttribute(item.attribute) || "");
        }
      }
    });
  }
  function applyTranslations(documentOrElement?: Document | Element | null): void {
    if (!documentOrElement) return;
    const targets: Element[] = [];
    const selector = "[data-i18n],[data-i18n-title],[data-i18n-placeholder],[data-i18n-aria-label],[data-i18n-alt],[data-i18n-data-prompt]";
    if (documentOrElement.nodeType === Node.ELEMENT_NODE && (documentOrElement as Element).matches(selector)) {
      targets.push(documentOrElement as Element);
    }
    targets.push(...documentOrElement.querySelectorAll(selector));
    for (const element of targets) {
      const textKey = element.getAttribute("data-i18n");
      if (textKey) bindText(element, textKey);
      for (const attribute of ["title", "placeholder", "aria-label", "alt", "data-prompt"]) {
        const key = element.getAttribute(`data-i18n-${attribute}`);
        if (key) bindAttribute(element, attribute, key);
      }
    }
  }
  function setLocale(requestedLocale: string): Locale {
    const next = isLocale(requestedLocale) ? requestedLocale : "en";
    try { preferenceStorage?.setItem(STORAGE_KEY, next); } catch { /* In-memory selection still works. */ }
    if (next === locale) return locale;
    locale = next;
    for (const document of documents) {
      document.documentElement?.setAttribute("lang", locale);
      for (const select of document.querySelectorAll<HTMLSelectElement>("[data-locale-select],#studio-language")) select.value = locale;
    }
    for (const binding of [...bindings]) {
      if (binding.element.isConnected === false && binding.element.ownerDocument?.documentElement) {
        bindings.delete(binding);
        continue;
      }
      binding.apply();
    }
    for (const listener of [...listeners]) listener(locale);
    return locale;
  }
  function onLocaleChange(listener: (locale: Locale) => void): () => boolean {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }
  function setupLocalization(document: Document | null = suppliedDocument ?? null, _window?: Window): void {
    if (!document) return;
    documents.add(document);
    document.documentElement?.setAttribute("lang", locale);
    applyTranslations(document);
    for (const select of document.querySelectorAll<HTMLSelectElement>("[data-locale-select],#studio-language")) {
      select.value = locale;
      if (select.dataset["localeBound"] !== "true") {
        select.dataset["localeBound"] = "true";
        select.addEventListener("change", () => setLocale(select.value));
      }
    }
  }
  return { t, localizedError, getLocale, getIntlLocale, setLocale, onLocaleChange, addMessages, catalogs,
    bindText, appendText, bindAttribute, bindMarkup, translatedOption, applyTranslations, setupLocalization, number, date };
}

const service = root.Scan2CADI18n ?? Object.assign(createI18n(), { createI18n, STORAGE_KEY, supportedLocales });
root.Scan2CADI18n = service;
if (typeof module === "object" && module.exports) module.exports = service;
})();
