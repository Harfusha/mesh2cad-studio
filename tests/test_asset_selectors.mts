import assert from 'node:assert/strict';
import test from 'node:test';
import { renderAssetSelectors } from '../web/app/asset-selectors.mts';

interface FakeOption { value: string; label: () => string }
interface FakeSelect {
  value: string;
  options: FakeOption[];
  replaceChildren(...options: FakeOption[]): void;
  add(option: FakeOption): void;
}
function select(value: string): FakeSelect {
  const result: FakeSelect = {
    value,
    options: [],
    replaceChildren(...options) { result.options = [...options]; result.value = options[0]?.value ?? ''; },
    add(option) { result.options.push(option); },
  };
  return result;
}

function fixture() {
  const assetList = select('scan-b');
  const part = select('scan-a');
  const fixtureMenu = select('scan-b');
  const upload = { disabled: true };
  const propose = { disabled: true };
  const renderedOption = (label: () => string, value: string): FakeOption => ({ label, value });
  return {
    assetList, part, fixtureMenu, upload, propose,
    render(assets: unknown, hasProject: boolean) {
      renderAssetSelectors({
        assetList: assetList as unknown as HTMLSelectElement,
        part: part as unknown as HTMLSelectElement,
        fixture: fixtureMenu as unknown as HTMLSelectElement,
        fixtureUpload: upload as HTMLButtonElement,
        propose: propose as HTMLButtonElement,
        assets,
        hasProject,
        translatedOption: renderedOption as unknown as (label: () => string, value: string) => HTMLOptionElement,
        translate: key => key,
      });
    },
  };
}

test('renders validated assets in all selectors, preserves valid choices and updates project controls', () => {
  const state = fixture();
  state.render([
    { asset_id: 'scan-a', original_name: 'Part scan.ply' },
    { asset_id: 'scan-b', original_name: 'Stand scan.ply' },
  ], true);
  assert.deepEqual([state.assetList.value, state.part.value, state.fixtureMenu.value], ['scan-b', 'scan-a', 'scan-b']);
  assert.deepEqual(state.assetList.options.map(option => option.value), ['', 'scan-a', 'scan-b']);
  assert.equal(state.assetList.options[1]?.label(), 'Part scan.ply');
  assert.equal(state.part.options[0]?.label(), 'app.fillCleaningAssetSelectors.choose.the.part.scan');
  assert.equal(state.fixtureMenu.options[0]?.label(), 'app.fillCleaningAssetSelectors.choose.a.separate.stand.scan');
  assert.equal(state.upload.disabled, false);
  assert.equal(state.propose.disabled, false);
});

test('skips malformed asset rows and resets selections that disappeared', () => {
  const state = fixture();
  state.render([
    null,
    { asset_id: '', original_name: 'empty id' },
    { asset_id: 'scan-a', original_name: 42 },
    { asset_id: 'scan-c', original_name: 'New scan.ply' },
  ], false);
  assert.deepEqual([state.assetList.value, state.part.value, state.fixtureMenu.value], ['', '', '']);
  assert.deepEqual(state.assetList.options.map(option => option.value), ['', 'scan-c']);
  assert.equal(state.upload.disabled, true);
  assert.equal(state.propose.disabled, true);
});

test('rejects a malformed asset-list response', () => {
  const state = fixture();
  assert.throws(() => state.render({ assets: [] }, true), /asset list must be an array/i);
});
