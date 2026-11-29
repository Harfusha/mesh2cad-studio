(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = root.Scan2CADI18n || factory(require('./locales/messages.js'));
    root.Scan2CADI18n = module.exports;
    return;
  }
  if (!root.Scan2CADI18n) root.Scan2CADI18n = factory(root.Scan2CADMessages);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (initialMessages) {
  'use strict';
  const STORAGE_KEY = 'scan2cad.locale';
  const supportedLocales = Object.freeze(['en', 'cs']);

  function createI18n({ messages = initialMessages, storage, document: suppliedDocument } = {}) {
    const catalogs = { en: {}, cs: {} };
    const listeners = new Set();
    const bindings = new Set();
    const elementBindings = new WeakMap();
    const documents = new Set();
    let preferenceStorage = storage;
    if (preferenceStorage === undefined) {
      try { preferenceStorage = typeof localStorage === 'undefined' ? null : localStorage; }
      catch { preferenceStorage = null; }
    }
    let locale = 'en';
    try {
      const saved = preferenceStorage?.getItem(STORAGE_KEY);
      if (supportedLocales.includes(saved)) locale = saved;
    } catch { /* Restricted storage does not prevent using the application. */ }

    function addMessages(additions) {
      for (const language of supportedLocales) Object.assign(catalogs[language], additions?.[language] || {});
    }
    addMessages(messages);

    function getLocale() { return locale; }
    function getIntlLocale() { return locale === 'cs' ? 'cs-CZ' : 'en-GB'; }
    function t(key, params = {}) {
      const message = catalogs[locale][key] ?? catalogs.en[key];
      if (message === undefined) return key;
      return String(message).replace(/\{([A-Za-z][A-Za-z0-9_]*)\}/g,
        (token, name) => Object.prototype.hasOwnProperty.call(params, name) ? String(params[name] ?? '') : token);
    }
    function number(value, options = {}) { return new Intl.NumberFormat(getIntlLocale(), options).format(value); }
    function date(value, options = {}) { return new Intl.DateTimeFormat(getIntlLocale(), options).format(value); }
    function renderer(keyOrRender, params) {
      return typeof keyOrRender === 'function' ? keyOrRender : () => t(keyOrRender, typeof params === 'function' ? params() : params);
    }
    function localizedError(keyOrRender, params = {}) {
      const render = renderer(keyOrRender, params);
      const error = new Error(String(render() ?? ''));
      // Keep the thrown error and its metadata intact while its presentation
      // follows the selected language, including feedback already on screen.
      Object.defineProperty(error, 'message', {
        configurable: true,
        get: () => String(render() ?? ''),
      });
      return error;
    }
    function register(element, property, apply) {
      if (!element) return element;
      let registered = elementBindings.get(element);
      if (!registered) { registered = new Map(); elementBindings.set(element, registered); }
      const old = registered.get(property);
      if (old) bindings.delete(old);
      const binding = { element, property, apply };
      registered.set(property, binding);
      bindings.add(binding);
      apply();
      return element;
    }
    function bindText(element, keyOrRender, params = {}) {
      const render = renderer(keyOrRender, params);
      let textNode = null;
      let initialized = false;
      register(element, 'textContent', () => {
        const value = String(render() ?? '');
        if (!initialized || !element.childNodes) {
          element.textContent = value;
          textNode = element.firstChild;
          initialized = true;
          return;
        }
        // A label may gain an input after its text was bound. Update the owned
        // text node rather than replacing those controls on a language change.
        if (textNode?.parentNode === element && textNode.nodeType === 3) textNode.nodeValue = value;
        else if (!textNode && element.childNodes.length === 0) {
          element.textContent = value;
          textNode = element.firstChild;
        }
        // If another application render replaced the node, this binding is stale.
      });
      if (element) elementBindings.get(element).get('textContent').render = render;
      return element;
    }
    function appendText(element, keyOrRender, params = {}) {
      if (!element) return element;
      const existing = elementBindings.get(element)?.get('textContent')?.render;
      const previous = existing || (() => element.textContent);
      const initial = previous();
      const before = existing || (() => initial);
      const addition = renderer(keyOrRender, params);
      return bindText(element, () => before() + addition());
    }
    function bindAttribute(element, attribute, keyOrRender, params = {}) {
      const render = renderer(keyOrRender, params);
      return register(element, `attribute:${attribute}`, () => { element.setAttribute(attribute, render()); });
    }
    function translatedOption(keyOrRender, value, defaultSelected = false, selected = false) {
      const option = new Option('', value, defaultSelected, selected);
      return bindText(option, keyOrRender);
    }

    // Explicit bindings for existing trusted UI templates. Only text nodes and
    // presentation attributes are refreshed. Form values, focus, DOM identity,
    // selection and event listeners remain untouched when the locale changes.
    function bindMarkup(element, render) {
      if (!element) return element;
      element.innerHTML = render();
      const document = element.ownerDocument;
      const presentationAttributes = ['title', 'aria-label', 'aria-description', 'placeholder', 'alt'];
      const recorded = [];
      function record(node, path) {
        if (node.nodeType === 3) recorded.push({ node, path, kind: 'text' });
        if (node.nodeType === 1) {
          for (const attribute of presentationAttributes) {
            if (node.hasAttribute(attribute)) recorded.push({ node, path, kind: 'attribute', attribute });
          }
        }
        Array.from(node.childNodes || []).forEach((child, index) => record(child, [...path, index]));
      }
      Array.from(element.childNodes).forEach((node, index) => record(node, [index]));
      let first = true;
      return register(element, 'markup', () => {
        if (first) { first = false; return; }
        const template = document.createElement('template');
        template.innerHTML = render();
        for (const item of recorded) {
          // An ordinary application render may have replaced this subtree.
          if (!element.contains(item.node)) continue;
          let next = template.content;
          for (const index of item.path) next = next?.childNodes[index];
          if (!next || next.nodeType !== item.node.nodeType || next.nodeName !== item.node.nodeName) continue;
          if (item.kind === 'text') item.node.nodeValue = next.nodeValue;
          else if (next.hasAttribute(item.attribute)) item.node.setAttribute(item.attribute, next.getAttribute(item.attribute));
        }
      });
    }

    function applyTranslations(documentOrElement) {
      if (!documentOrElement) return;
      const targets = [];
      const selector = '[data-i18n],[data-i18n-title],[data-i18n-placeholder],[data-i18n-aria-label],[data-i18n-alt],[data-i18n-data-prompt]';
      if (documentOrElement.matches?.(selector)) targets.push(documentOrElement);
      targets.push(...documentOrElement.querySelectorAll(selector));
      for (const element of targets) {
        if (element.dataset.i18n) bindText(element, element.dataset.i18n);
        for (const attribute of ['title', 'placeholder', 'aria-label', 'alt', 'data-prompt']) {
          const key = element.getAttribute(`data-i18n-${attribute}`);
          if (key) bindAttribute(element, attribute, key);
        }
      }
    }
    function setLocale(requestedLocale) {
      const next = supportedLocales.includes(requestedLocale) ? requestedLocale : 'en';
      try { preferenceStorage?.setItem(STORAGE_KEY, next); } catch { /* In-memory selection still works. */ }
      if (next === locale) return locale;
      locale = next;
      for (const document of documents) {
        document.documentElement?.setAttribute('lang', locale);
        for (const select of document.querySelectorAll('[data-locale-select],#studio-language')) select.value = locale;
      }
      for (const binding of [...bindings]) {
        // Detached controls from discarded projects must not be retained forever.
        if (binding.element.isConnected === false && binding.element.ownerDocument?.documentElement) {
          bindings.delete(binding);
          continue;
        }
        binding.apply();
      }
      for (const listener of [...listeners]) listener(locale);
      return locale;
    }
    function onLocaleChange(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    }
    function setupLocalization(document = suppliedDocument, window) {
      if (!document) return;
      documents.add(document);
      document.documentElement?.setAttribute('lang', locale);
      applyTranslations(document);
      for (const select of document.querySelectorAll('[data-locale-select],#studio-language')) {
        select.value = locale;
        if (select.dataset.localeBound !== 'true') {
          select.dataset.localeBound = 'true';
          select.addEventListener('change', () => setLocale(select.value));
        }
      }
    }
    return { t, localizedError, getLocale, getIntlLocale, setLocale, onLocaleChange, addMessages, catalogs,
      bindText, appendText, bindAttribute, bindMarkup, translatedOption, applyTranslations, setupLocalization, number, date };
  }
  return Object.assign(createI18n(), { createI18n, STORAGE_KEY, supportedLocales });
});
