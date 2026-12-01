'use strict';
const assert = require('node:assert/strict');
const {
  pickProjectedPoint,
  pickProjectedPointsInPolygon,
  pickProjectedTriangles,
  pickProjectedBoundTriangle,
  pickProjectedFeaturePoints,
} = require('../../web/viewer-picking.js');

const points=[
  [0,0,1], [1,0,1], [2,0,1], [1,1,1],
  [1,0,2], // Hidden behind the nearer point in the same projected cell.
  [8,8,1],
];
const project=point=>[point[0],point[1],point[2]];

{
  const triangles = [
    [[0,0,2],[2,0,2],[0,2,2]],
    [[0,0,5],[2,0,5],[0,2,5]],
    [[4,4,2],[6,4,2],[4,6,2]],
    [[0,0,0],[0,0,0],[0,0,0]],
  ];
  const bindings = [{feature_id:'A'}, {feature_id:'B'}, null, {feature_id:'A'}];
  const candidates = [[0.5,0.5,2], [0.5,0.5,5], [1.9,1.9,2], [NaN,0,2], [4.1,4.1,2]];
  let baselineCalls=0, cachedCalls=0;
  const baselineProject = p => {baselineCalls++; return project(p);};
  const cachedProject = p => {cachedCalls++; return project(p);};
  const expected = pickProjectedFeaturePoints(candidates,triangles,bindings,baselineProject,1,'A');
  const actual = pickProjectedFeaturePoints(candidates,triangles,bindings,cachedProject,1,'A',true);
  assert.deepEqual(actual, expected, 'static projection preserves occlusion and rejected points');
  assert.ok(cachedCalls < baselineCalls, 'static projection is reused across candidate points');
  assert.deepEqual(pickProjectedFeaturePoints([],triangles,bindings,cachedProject,1,'A',true), []);
  const clipped = [triangles[0], null, [[7,7,-1],[8,7,-1],[7,8,-1]], [[9,9,2],[10,9,2],[9,10,2]]];
  const clippedBindings = [{feature_id:'A'}, {feature_id:'A'}, {feature_id:'A'}, {feature_id:'A'}];
  const clippedProject = p => p[0]===9 ? [NaN,NaN,-1] : project(p);
  assert.deepEqual(
    pickProjectedFeaturePoints(candidates,clipped,clippedBindings,clippedProject,1,'A',true),
    pickProjectedFeaturePoints(candidates,clipped,clippedBindings,clippedProject,1,'A'),
    'malformed, clipped and nonfinite triangles remain unselectable',
  );
}

{
  let state=123456789;
  const random=()=>{state=(1664525*state+1013904223)>>>0;return state/2**32;};
  for(let trial=0;trial<20;trial++){
    const triangles=Array.from({length:30},()=>{
      const x=random()*5,y=random()*5,z=0.1+random()*5;
      return [[x,y,z],[x+random(),y,z],[x,y+random(),z]];
    });
    const bindings=triangles.map((_,i)=>i%5===0?null:{feature_id:i%2?'A':'B'});
    const candidates=Array.from({length:30},()=>[random()*5,random()*5,0.1+random()*5]);
    for(const id of ['A','B']){
      const baseline=pickProjectedFeaturePoints(candidates,triangles,bindings,project,2,id);
      const cached=pickProjectedFeaturePoints(candidates,triangles,bindings,project,2,id,true);
      assert.deepEqual(cached,baseline,'seeded static projections preserve exact feature selections');
    }
  }
  let calls=0;
  const stateful=p=>{calls++;return project(p)};
  const tri=[[[0,0,2],[2,0,2],[0,2,2]]],bind=[{feature_id:'A'}];
  pickProjectedFeaturePoints([[0.5,0.5,2],[0.6,0.6,2]],tri,bind,stateful,1,'A');
  assert.equal(calls,8,'default preserves per-point projection calls for stateful callbacks');
}
assert.deepEqual(
  pickProjectedPointsInPolygon(points,project,[[0,0],[3,0],[3,3],[0,3]],8,1),
  [[0,0,1],[1,0,1],[2,0,1],[1,1,1]],
);
assert.deepEqual(pickProjectedPointsInPolygon(points,project,[[0,0],[3,0],[3,3],[0,3]],2,1),[[0,0,1],[2,0,1]]);
assert.throws(()=>pickProjectedPointsInPolygon(points,project,[[0,0],[1,1]],8,1),/INVALID_SELECTION_POLYGON/);

{
  let state=754321;
  const random=()=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state/2**32;};
  for(let trial=0;trial<100;trial++){
    const polygon=Array.from({length:3+trial%30},()=>[random()*1000,random()*500]);
    if(trial%5===0)polygon[1]=polygon[0];
    const candidates=Array.from({length:80},()=>[random()*1600-300,random()*1100-300,1+random()]);
    candidates.push([polygon[0][0],polygon[0][1],1]);
    assert.deepEqual(
      pickProjectedPointsInPolygon(candidates,project,polygon,128,8,true),
      pickProjectedPointsInPolygon(candidates,project,polygon,128,8),
      'screen bounds preserve selections for arbitrary and degenerate polygons',
    );
  }
  const huge=[[0,0],[1e200,0],[0,1e200]], outside=[[2e200,5e199,1]];
  assert.deepEqual(pickProjectedPointsInPolygon(outside,project,huge,128,1,true),
    pickProjectedPointsInPolygon(outside,project,huge,128,1), 'extreme coordinates use the original path');
  const edge=[[-0.00001,0,1],[-0.001,0,1],[0.5,0.5,1]];
  assert.deepEqual(pickProjectedPointsInPolygon(edge,project,[[0,0],[1,0],[0,1]],128,0.000001,true),
    pickProjectedPointsInPolygon(edge,project,[[0,0],[1,0],[0,1]],128,0.000001), 'edge tolerance is preserved');
  for (const polygon of [
    [[0,0],[9000,0],[9000,0.0000001],[0,0.0000001]],
    [[-9999,-9999],[9999,9999],[-9999,9999],[9999,-9999]],
    [[0,0],[0,0],[0,0]],
  ]) {
    const candidates=polygon.flatMap(([x,y])=>[[x,y,1],[x,y+0.999999,1],[x,y+1.000001,1],
      [x,y-0.999999,1],[x,y-1.000001,1]]);
    candidates.push([1e200,0,1],[-1e200,0,1]);
    assert.deepEqual(pickProjectedPointsInPolygon(candidates,project,polygon,128,0.01,true),
      pickProjectedPointsInPolygon(candidates,project,polygon,128,0.01), 'edge pruning retains near and extreme points');
  }
  const many=Array.from({length:512},(_,i)=>[100*Math.cos(i*Math.PI/256),100*Math.sin(i*Math.PI/256)]);
  const cloud=Array.from({length:300},()=>[random()*250-125,random()*250-125,1]);
  assert.deepEqual(pickProjectedPointsInPolygon(cloud,project,many,128,1,true),
    pickProjectedPointsInPolygon(cloud,project,many,128,1), 'large polygons preserve the original selection');
  for(let trial=0;trial<80;trial++){
    const count=[128,129,256,512][trial%4];
    const polygon=Array.from({length:count},(_,i)=>{
      const angle=i*2*Math.PI/count, radius=100+random()*400;
      return [radius*Math.cos(angle),radius*Math.sin(angle)];
    });
    if(trial%4===0)polygon[1]=polygon[0];
    const candidates=Array.from({length:100},()=>[random()*1200-600,random()*1200-600,1+random()]);
    for(let i=0;i<20;i++){
      const a=polygon[i],b=polygon[(i+1)%count],mix=random();
      candidates.push([a[0]+(b[0]-a[0])*mix,a[1]+(b[1]-a[1])*mix+(i%2?1e-10:-1e-10),1]);
    }
    assert.deepEqual(pickProjectedPointsInPolygon(candidates,project,polygon,512,0.00001,true),
      pickProjectedPointsInPolygon(candidates,project,polygon,512,0.00001), 'large irregular polygon parity');
  }
  for (const polygon of [
    Array.from({length:128},(_,i)=>[i-64,Math.sin(i)*17]),
    Array.from({length:512},(_,i)=>[i-256,i%2?9999:-9999]),
  ]) {
    const candidates=[];
    for(let y=-64;y<=64;y+=16)for(const delta of [-1.000001,-1,-1e-10,0,1e-10,1,1.000001])
      candidates.push([0,y+delta,1]);
    assert.deepEqual(pickProjectedPointsInPolygon(candidates,project,polygon,512,0.000001,true),
      pickProjectedPointsInPolygon(candidates,project,polygon,512,0.000001), 'bin boundaries and large edge spans');
  }
  const source=require('node:fs').readFileSync(require.resolve('../../web/viewer-picking.js'),'utf8');
  assert.equal(source.split('bins=new Map();').length,2);
  let built=0;
  const observed={exports:{}};
  new Function('module','observe',source.replace('bins=new Map();','observe();bins=new Map();'))(observed,()=>built++);
  observed.exports.pickProjectedPointsInPolygon([[0,0,1]],project,many,128,1,true);
  assert.equal(built,0,'a single point does not allocate an index');
  observed.exports.pickProjectedPointsInPolygon([[0,0,1],[1,1,1]],project,many,128,1,true);
  assert.equal(built,1,'ordinary polygon allocates an index');
  const longEdges=Array.from({length:512},(_,i)=>[i-256,i%2?9999:-9999]);
  observed.exports.pickProjectedPointsInPolygon([[0,0,1],[1,1,1]],project,longEdges,128,1,true);
  assert.equal(built,1,'over-budget polygon does not allocate an index');
}

const overlappingPoints=[[0,0,5],[0,0,2]];
assert.deepEqual(
  pickProjectedPoint(overlappingPoints,project,0,0,1),
  [0,0,2],
  'point picking selects the visible front point independent of input order',
);
assert.deepEqual(
  pickProjectedPoint([...overlappingPoints].reverse(),project,0,0,1),
  [0,0,2],
);

const front=[[0,0,2],[2,0,2],[0,2,2]];
const back=[[0,0,5],[2,0,5],[0,2,5]];
for (const triangles of [[back,front],[front,back]]) {
  const hit=pickProjectedTriangles(triangles,project,0.5,0.5);
  assert.equal(hit.depth,2,'triangle picking returns the nearest visible surface');
  assert.deepEqual(hit.point,[0.5,0.5,2]);
}
assert.equal(
  pickProjectedTriangles([front],project,1.75,1.75),
  null,
  'triangle picking leaves unobserved space empty instead of filling a hole',
);
assert.equal(
  pickProjectedBoundTriangle([front,back],[null,{parameter_key:'hole_diameter'}],project,0.5,0.5),
  null,
  'an unbound visible face blocks selection of a mapped face hidden behind it',
);
assert.equal(
  pickProjectedBoundTriangle([front],[{parameter_key:'hole_diameter'}],project,0.5,0.5).binding.parameter_key,
  'hole_diameter',
);
assert.deepEqual(
  pickProjectedFeaturePoints([[0.5,0.5,2],[0.5,0.5,2.5]], [front],
    [{feature_id:'holes',parameter_key:'hole_diameter'}], project, 0.1, 'holes'),
  [[0.5,0.5,2]],
  'only scan points close to the selected visible feature surface are linked',
);
assert.deepEqual(
  pickProjectedFeaturePoints([[0.5,0.5,5]], [front,back],
    [null,{feature_id:'holes',parameter_key:'hole_diameter'}], project, 0.1, 'holes'),
  [],
  'scan points do not link through a nearer unbound CAD face',
);

{
  const candidates = [[-0.5e-9,0.25,2], [-4e-9,0.25,2], [0.25,0.25,2]];
  for (const triangle of [front, [front[0],front[2],front[1]]]) {
    const bindings = [{feature_id:'A'}];
    const baseline = pickProjectedFeaturePoints(candidates,[triangle],bindings,project,1,'A');
    const cached = pickProjectedFeaturePoints(candidates,[triangle],bindings,project,1,'A',true);
    assert.deepEqual(baseline, [candidates[0],candidates[2]], 'edge tolerance is preserved in either winding');
    assert.deepEqual(cached, baseline, 'cached projection matches exact edge tolerance');
  }
  const blocked = [front, back];
  assert.deepEqual(
    pickProjectedFeaturePoints(candidates,blocked,[null,{feature_id:'A'}],project,5,'A',true),
    [],
    'cached projection keeps unbound occlusion at triangle edges',
  );
}
