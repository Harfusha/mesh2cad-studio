'use strict';
const assert = require('node:assert/strict');
const {isOriginalRawAsset} = require('../../web/cleaning-source.js');

assert.equal(isOriginalRawAsset({asset_id:'scan-1',source_kind:'SCAN'}),true);
assert.equal(isOriginalRawAsset({asset_id:'cad-1',source_kind:'DERIVED_CAD'}),false);
assert.equal(isOriginalRawAsset({asset_id:'',source_kind:'SCAN'}),false);
assert.equal(isOriginalRawAsset({source_kind:'SCAN'}),false);
assert.equal(isOriginalRawAsset(null),false);
