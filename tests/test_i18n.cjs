const assert = require('node:assert/strict');
const { readFileSync, readdirSync } = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const test = require('node:test');
const service = require('../web/app/i18n-core.js');
const messages = require('../web/app/locales/messages.js');

function storage(initial = null) {
  let value = initial;
  const writes = [];
  return {
    getItem(key) { assert.equal(key, service.STORAGE_KEY); return value; },
    setItem(key, next) { assert.equal(key, service.STORAGE_KEY); value = next; writes.push(next); },
    writes,
  };
}

const sampleMessages = {
  en: { greeting: 'Hello, {name}', label: 'Length', suffix: ' in millimeters', title: 'Choose a scan' },
  cs: { greeting: 'Ahoj, {name}', label: 'Délka', suffix: ' v milimetrech', title: 'Vyberte sken' },
};

// A small DOM fixture exercises ownership of text nodes. Markup patching is
// exercised in Chromium by test_i18n_browser.py.
function element() {
  const result = {
    childNodes: [], attributes: {}, isConnected: true,
    append(child) { child.parentNode = this; this.childNodes.push(child); },
    setAttribute(name, value) { this.attributes[name] = String(value); },
    getAttribute(name) { return this.attributes[name] ?? null; },
    get firstChild() { return this.childNodes[0] || null; },
    get textContent() { return this.childNodes.map(child => child.nodeValue || '').join(''); },
    set textContent(value) {
      this.childNodes.forEach(child => { child.parentNode = null; });
      this.childNodes = [];
      if (String(value)) this.append({ nodeType: 3, nodeValue: String(value) });
    },
  };
  return result;
}

test('a fresh session starts in English and does not persist an implicit choice', () => {
  const saved = storage();
  const i18n = service.createI18n({ messages: sampleMessages, storage: saved });
  assert.equal(i18n.getLocale(), 'en');
  assert.equal(i18n.getIntlLocale(), 'en-GB');
  assert.equal(i18n.t('label'), 'Length');
  assert.deepEqual(saved.writes, []);
});

test('explicit Czech selection survives restart; invalid stored values resolve to English', () => {
  const saved = storage();
  const i18n = service.createI18n({ messages: sampleMessages, storage: saved });
  i18n.setLocale('cs');
  const reopened = service.createI18n({ messages: sampleMessages, storage: saved });
  assert.equal(reopened.getLocale(), 'cs');
  assert.equal(reopened.getIntlLocale(), 'cs-CZ');
  for (const invalid of ['de', 'CS', 'cs-CZ', '{broken', 'undefined', '']) {
    assert.equal(service.createI18n({ storage: storage(invalid) }).getLocale(), 'en');
  }
  assert.equal(reopened.setLocale('unsupported'), 'en');
});

test('unavailable storage never prevents in-memory language selection', () => {
  const inaccessible = { getItem() { throw Error('denied'); }, setItem() { throw Error('denied'); } };
  const i18n = service.createI18n({ messages: sampleMessages, storage: inaccessible });
  assert.equal(i18n.getLocale(), 'en');
  assert.doesNotThrow(() => i18n.setLocale('cs'));
  assert.equal(i18n.t('label'), 'Délka');
});

test('interpolation preserves user names, filenames, and numeric protocol values verbatim', () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const name = 'Můj projekt <script> {label} 12.75.stl';
  assert.equal(i18n.t('greeting', { name }), `Hello, ${name}`);
  i18n.setLocale('cs');
  assert.equal(i18n.t('greeting', { name }), `Ahoj, ${name}`);
  assert.equal(i18n.t('greeting'), 'Ahoj, {name}');
});

test('fallback and live subscriptions are deterministic and removable', () => {
  const i18n = service.createI18n({ messages: { en: { only: 'English fallback' }, cs: {} }, storage: null });
  const changes = [];
  const unsubscribe = i18n.onLocaleChange(locale => changes.push(locale));
  i18n.setLocale('cs');
  i18n.setLocale('cs');
  assert.equal(i18n.t('only'), 'English fallback');
  assert.equal(i18n.t('missing.key'), 'missing.key');
  unsubscribe();
  i18n.setLocale('en');
  assert.deepEqual(changes, ['cs']);
});

test('localized text keeps an appended input node and its user value', () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const label = element();
  i18n.bindText(label, 'label');
  const input = { nodeType: 1, value: '12.75', checked: true, id: 'user-scale' };
  label.append(input);
  i18n.setLocale('cs');
  assert.equal(label.firstChild.nodeValue, 'Délka');
  assert.equal(label.childNodes[1], input);
  assert.equal(input.value, '12.75');
  assert.equal(input.checked, true);
  i18n.setLocale('en');
  assert.equal(label.childNodes[1], input);
  assert.equal(label.firstChild.nodeValue, 'Length');
});

test('application replacement invalidates old text ownership and rebinding takes precedence', () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const status = element();
  i18n.bindText(status, 'label');
  status.textContent = 'Application-owned replacement';
  i18n.setLocale('cs');
  assert.equal(status.textContent, 'Application-owned replacement');
  i18n.bindText(status, 'title');
  i18n.setLocale('en');
  assert.equal(status.textContent, 'Choose a scan');
});

test('bound attributes and appended explanations refresh from their keys', () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const label = element();
  i18n.bindText(label, 'label');
  i18n.appendText(label, 'suffix');
  i18n.bindAttribute(label, 'aria-label', 'title');
  i18n.setLocale('cs');
  assert.equal(label.textContent, 'Délka v milimetrech');
  assert.equal(label.getAttribute('aria-label'), 'Vyberte sken');
});

test('all desktop catalogs have matching keys and interpolation parameters', async () => {
  const parameters = text => [...new Set([...text.matchAll(/\{([A-Za-z][A-Za-z0-9_]*)\}/g)].map(match => match[1]))].sort();
  const packs = [messages];
  for (const name of ['layout.mjs', 'workflow.mjs', 'backend.mjs', 'tool-search.mjs']) {
    packs.push((await import(pathToFileURL(path.resolve('web/app/locales', name)).href)).messages);
  }
  const all = { en: {}, cs: {} };
  for (const pack of packs) {
    assert.deepEqual(Object.keys(pack.en).sort(), Object.keys(pack.cs).sort());
    for (const key of Object.keys(pack.en)) {
      assert.equal(typeof pack.en[key], 'string', key);
      assert.equal(typeof pack.cs[key], 'string', key);
      assert.deepEqual(parameters(pack.en[key]), parameters(pack.cs[key]), key);
      assert.equal(Object.hasOwn(all.en, key), false, `Duplicate key: ${key}`);
    }
    Object.assign(all.en, pack.en); Object.assign(all.cs, pack.cs);
  }
  assert.ok(Object.keys(all.en).length > 1300);
});

test('explicit desktop translation keys resolve in both languages', async () => {
  const all = { en: { ...messages.en }, cs: { ...messages.cs } };
  for (const name of ['layout.mjs', 'workflow.mjs', 'backend.mjs', 'tool-search.mjs']) {
    const pack = (await import(pathToFileURL(path.resolve('web/app/locales', name)).href)).messages;
    Object.assign(all.en, pack.en); Object.assign(all.cs, pack.cs);
  }
  const files = [];
  function collect(directory) {
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      if (entry.name === 'locales') continue;
      const file = path.join(directory, entry.name);
      if (entry.isDirectory()) collect(file);
      else if (/\.(?:js|mjs|html)$/.test(file)) files.push(file);
    }
  }
  collect('web');
  for (const file of files) {
    const source = readFileSync(file, 'utf8');
    const keys = [...source.matchAll(/\bt\(\s*['"]([^'"]+)['"]\s*(?=[,)])/g)].map(match => match[1]);
    keys.push(...[...source.matchAll(/data-i18n(?:-(?:title|placeholder|aria-label|alt|data-prompt))?="([^"]+)"/g)].map(match => match[1]));
    for (const key of keys) {
      for (const locale of ['en', 'cs']) assert.ok(Object.hasOwn(all[locale], key), `${file}: missing ${locale} key ${key}`);
    }
  }
});

test('shared error and unit helpers follow the desktop language', () => {
  const copy = require('../web/error-copy.js');
  const units = require('../web/cleaning-units.js');
  service.setLocale('en');
  const candidate = copy.candidateResultCopy({ validation: { status: 'OPEN_SURFACE', solid_count: 0 },
    lineage: { unknown_regions: [{ reason: 'REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN' }] } });
  assert.match(candidate.title, /Open surface/);
  assert.match(candidate.description, /unknown/);
  assert.equal(units.coordinateUnitLabel('SOURCE_UNITS'), 'scan units');
  assert.match(copy.friendlyErrorMessage({ status: 413 }), /too large/);
  const failed = { status: 'NEEDS_CLARIFICATION', reason: 'UNKNOWN_REASON', question: 'Původní diagnostický text' };
  assert.doesNotMatch(copy.cleaningConfirmationOutcome(failed).message, /Původní diagnostický text/);
  assert.equal(failed.question, 'Původní diagnostický text');
  const nbv = require('../web/nbv-overlay.js');
  assert.match(nbv.formatNbvGuidance({ azimuth_deg: 45, elevation_deg: 30, recommends_flip: true, hud_guidance_text: 'Původní diagnostický text' }), /Turn the part over/);
  assert.match(nbv.formatNbvGuidance({ expected_gain: 0 }), /No useful additional view/);
  service.setLocale('cs');
  assert.match(candidate.title, /Otevřený povrch/i);
  assert.match(candidate.description, /neznámá/);
  assert.equal(units.coordinateUnitLabel('SOURCE_UNITS'), 'jednotky skenu');
  service.setLocale('en');
});

test('backend guidance uses stable protocol codes and leaves supplied prose untouched', async () => {
  const copy = await import(pathToFileURL(path.resolve('web/app/backend-copy.mjs')).href);
  const question = { prompt: 'Raw backend diagnostic', options: { accepted_input_kind: 'DIMENSION', why: 'Original diagnostic detail' } };
  service.setLocale('en');
  assert.match(copy.questionPrompt(question), /millimeters/);
  assert.match(copy.questionReason(question), /measured dimension/);
  assert.match(copy.photoPoseTitle({ status: 'NEEDS_CONFIRMED_REGISTRATION', question: 'Raw backend diagnostic' }), /confirm the alignment/);
  assert.match(copy.cleaningGuidance({ reason: 'SIMPLIFICATION_DEVIATION_TOO_HIGH', message: 'Raw backend diagnostic' }), /cannot be confirmed/);
  assert.doesNotMatch(copy.cleaningGuidance({ reason: 'NEW_UNKNOWN_CODE', question: 'Raw backend diagnostic' }), /Raw backend|NEW_UNKNOWN_CODE/);
  assert.equal(question.prompt, 'Raw backend diagnostic');
  assert.equal(question.options.why, 'Original diagnostic detail');
  service.setLocale('cs');
  assert.match(copy.questionPrompt(question), /milimetrech/);
  assert.match(copy.cleaningGuidance({ reason: 'SIMPLIFICATION_DEVIATION_TOO_HIGH' }), /nelze potvrdit/);
  service.setLocale('en');
});

test('photo review codes have localized coverage without copying geometric thresholds', async () => {
  const copy = await import(pathToFileURL(path.resolve('web/app/backend-copy.mjs')).href);
  for (const key of copy.backendCopyKeys) {
    assert.ok(service.catalogs.en[key], key);
    assert.ok(service.catalogs.cs[key], key);
  }
  const result = { review_reason_codes: ['MORE_CORRESPONDENCES', 'LENS_CALIBRATION_MISSING'], review_reasons: ['Original diagnostic detail'] };
  service.setLocale('en');
  assert.deepEqual(copy.photoReviewHints(result), [
    'Add more independent matching points for a more reliable estimate.',
    'Lens calibration is missing. This camera estimate remains a proposal for review.',
  ]);
  service.setLocale('cs');
  assert.match(copy.photoReviewHints(result)[1], /Chybí kalibrace objektivu/);
  assert.deepEqual(result.review_reasons, ['Original diagnostic detail']);
  service.setLocale('en');
});

test('a displayed local validation error follows language changes without losing error metadata', () => {
  const i18n = service.createI18n({ messages: sampleMessages, storage: null });
  const error = i18n.localizedError(() => i18n.t('greeting', { name: 'User value 12.75.stl' }));
  error.code = 'LOCAL_VALIDATION';
  error.data = { field: 'name', attempted: 'User value 12.75.stl' };
  const status = element();
  i18n.bindText(status, () => error.message);
  assert.ok(error instanceof Error);
  assert.equal(error.message, 'Hello, User value 12.75.stl');
  i18n.setLocale('cs');
  assert.equal(error.message, 'Ahoj, User value 12.75.stl');
  assert.equal(status.textContent, 'Ahoj, User value 12.75.stl');
  assert.equal(error.code, 'LOCAL_VALIDATION');
  assert.deepEqual(error.data, { field: 'name', attempted: 'User value 12.75.stl' });
  assert.match(error.stack, /test_i18n/);
});
