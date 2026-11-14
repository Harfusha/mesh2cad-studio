'use strict';
const assert = require('node:assert/strict');
const {createHistory,createAssetStateStore} = require('../../web/cleaning-history.js');

const history=createHistory(2);
const state={remove:[],keep:[]};
history.push(state,'raw-asset');
state.remove.push({center:[1,2,3],radius:4});
history.push(state,'raw-asset');
state.keep.push({center:[4,5,6],radius:2});

assert.deepEqual(history.undo('raw-asset'),{remove:[{center:[1,2,3],radius:4}],keep:[]});
assert.equal(history.canUndo('other-asset'),false);
assert.equal(history.undo('other-asset'),null);
assert.equal(history.canUndo('raw-asset'),true);
assert.deepEqual(history.undo('raw-asset'),{remove:[],keep:[]});

history.push(state,'raw-asset');
history.push(state,'raw-asset');
history.push(state,'raw-asset');
assert.equal(history.canUndo('raw-asset'),true);
assert.deepEqual(history.undo('raw-asset'),state);

const interleaved=createHistory(3);
const assetA={remove:[{center:[1,0,0],radius:1}],keep:[]};
const assetB={remove:[],keep:[{center:[0,1,0],radius:2}]};
interleaved.push({remove:[],keep:[]},'asset-a');
interleaved.push(assetA,'asset-a');
interleaved.push({remove:[],keep:[]},'asset-b');
interleaved.push(assetB,'asset-b');
assert.equal(interleaved.canUndo('asset-a'),true);
assert.equal(interleaved.canUndo('asset-b'),true);
assert.deepEqual(interleaved.undo('asset-a'),assetA);
assert.deepEqual(interleaved.undo('asset-b'),assetB);
const bounded=createHistory(2);
bounded.push(assetA,'asset-a');bounded.push(assetB,'asset-b');bounded.push(assetB,'asset-b');
assert.equal(bounded.canUndo('asset-a'),false);

const states=createAssetStateStore();
states.save('asset-a',assetA);
states.save('asset-b',assetB);
assetA.remove[0].center[0]=99;
assert.deepEqual(states.load('asset-a'),{remove:[{center:[1,0,0],radius:1}],keep:[]});
assert.deepEqual(states.load('asset-b'),assetB);
states.load('asset-b').keep[0].center[1]=99;
assert.deepEqual(states.load('asset-b'),assetB);
const boundedStates=createAssetStateStore(2);
boundedStates.save('asset-a',assetA);boundedStates.save('asset-b',assetB);
boundedStates.save('asset-c',{remove:[],keep:[]});
assert.deepEqual(boundedStates.load('asset-a'),{remove:[],keep:[]});
