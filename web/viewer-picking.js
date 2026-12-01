(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Scan2CADViewerPicking = api;
})(typeof globalThis !== 'undefined' ? globalThis : null, function () {
  function pickProjectedPoint(points, project, x, y, radius) {
    let nearest = Infinity;
    const hits = [];
    for (const point of points) {
      const [px, py, depth] = project(point);
      if (![px, py, depth].every(Number.isFinite) || depth <= 0) continue;
      const distance = Math.hypot(px - x, py - y);
      if (distance <= radius) { hits.push({point, distance, depth}); nearest = Math.min(nearest, distance); }
    }
    let best = null;
    for (const hit of hits) {
      if (hit.distance <= nearest + 2 && (!best || hit.depth < best.depth)) best = hit;
    }
    return best ? best.point : null;
  }
  function pickProjectedTriangles(triangles, project, x, y, options = {}) {
    return pickProjectedTrianglesPrepared(triangles, project, x, y, options, null);
  }
  function pickProjectedTrianglesPrepared(triangles, project, x, y, options, prepared) {
    let best = null;
    const preferFrontFacing = options.preferFrontFacing !== false;
    for (let faceIndex = 0; faceIndex < triangles.length; faceIndex++) {
      const triangle = triangles[faceIndex];
      if (!Array.isArray(triangle) || triangle.length !== 3) continue;
      const projected = prepared ? prepared[faceIndex] : triangle.map(project);
      if (prepared ? projected === null : projected.some(p => !Array.isArray(p) || p.length < 3 || !p.slice(0, 3).every(Number.isFinite) || p[2] <= 0)) continue;
      const [a, b, c] = projected;
      const denominator = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1]);
      if (!Number.isFinite(denominator) || Math.abs(denominator) < 1e-12) continue;
      const wa = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / denominator;
      const wb = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / denominator;
      const wc = 1 - wa - wb;
      if (wa < -1e-9 || wb < -1e-9 || wc < -1e-9) continue;
      const reciprocalDepth = wa / a[2] + wb / b[2] + wc / c[2];
      if (!Number.isFinite(reciprocalDepth) || reciprocalDepth <= 0) continue;
      const weights = [wa / a[2], wb / b[2], wc / c[2]].map(value => value / reciprocalDepth);
      const point = [0, 1, 2].map(axis =>
        weights[0] * triangle[0][axis] + weights[1] * triangle[1][axis] + weights[2] * triangle[2][axis]
      );
      const depth = 1 / reciprocalDepth;
      const isFrontFacing = denominator > 0;
      if (options.frontFacingOnly && !isFrontFacing) continue;
      const hit = {point, depth, face_index: faceIndex, is_front_facing: isFrontFacing};
      if (!best) {
        best = hit;
      } else if (preferFrontFacing && hit.is_front_facing && !best.is_front_facing) {
        best = hit;
      } else if (preferFrontFacing && !hit.is_front_facing && best.is_front_facing) {
        // Keep front-facing hit
      } else if (depth < best.depth) {
        best = hit;
      }
    }
    return best;
  }
  function pickProjectedBoundTriangle(triangles, bindings, project, x, y, options = {}) {
    if(!Array.isArray(bindings)||bindings.length!==triangles.length)return null;
    const hit=pickProjectedTriangles(triangles,project,x,y,options);
    return hit&&bindings[hit.face_index]?{...hit,binding:bindings[hit.face_index]}:null;
  }
  function pickProjectedFeaturePoints(points, triangles, bindings, project, maxDistance, featureId, staticProjection = false) {
    if(!Array.isArray(points)||!Array.isArray(triangles)||!Array.isArray(bindings)||
       bindings.length!==triangles.length||typeof project!=='function'||!Number.isFinite(maxDistance)||maxDistance<=0||
       typeof featureId!=='string')return [];
    const maxDistanceSquared=maxDistance*maxDistance,selected=[];
    let prepared=null;
    for(const point of points){
      if(!Array.isArray(point)||point.length!==3||!point.every(Number.isFinite))continue;
      const projected=project(point);
      if(!Array.isArray(projected)||projected.length<2||!Number.isFinite(projected[0])||!Number.isFinite(projected[1]))continue;
      const [x,y]=projected;
      let hit;
      if(staticProjection===true&&points.length>1){
        if(!prepared)prepared=triangles.map(triangle=>{
          if(!Array.isArray(triangle)||triangle.length!==3)return null;
          const projected=triangle.map(project);
          return projected.some(p=>!Array.isArray(p)||p.length<3||!p.slice(0,3).every(Number.isFinite)||p[2]<=0)?null:projected;
        });
        const face=pickProjectedTrianglesPrepared(triangles,project,x,y,{},prepared);
        hit=face&&bindings[face.face_index]?{...face,binding:bindings[face.face_index]}:null;
      }else hit=pickProjectedBoundTriangle(triangles,bindings,project,x,y);
      if(!hit||hit.binding.feature_id!==featureId)continue;
      if(point.reduce((sum,value,index)=>sum+(value-hit.point[index])**2,0)<=maxDistanceSquared)selected.push(point);
    }
    return selected;
  }
  function pointInPolygon(point, polygon, bounded, bins) {
    let inside=false;
    const edges=bounded&&bins?(bins.get(Math.floor(point[1]/16))||[]):null;
    for(let k=0;k<(edges?edges.length:polygon.length);k++){
      const i=edges?edges[k]:k,j=(i+polygon.length-1)%polygon.length;
      const [xi,yi]=polygon[i],[xj,yj]=polygon[j];
      if(bounded&&(point[1]<Math.min(yi,yj)-1||point[1]>Math.max(yi,yj)+1))continue;
      const cross=(point[0]-xi)*(yj-yi)-(point[1]-yi)*(xj-xi);
      const dot=(point[0]-xi)*(point[0]-xj)+(point[1]-yi)*(point[1]-yj);
      if(Math.abs(cross)<=1e-9&&dot<=1e-9)return true;
      const crosses=(yi>point[1])!==(yj>point[1]) &&
        point[0]<(xj-xi)*(point[1]-yi)/(yj-yi)+xi;
      if(crosses)inside=!inside;
    }
    return inside;
  }
  function pickProjectedPointsInPolygon(points, project, polygon, limit=128, cellSize=8, staticScreen=false) {
    if(!Array.isArray(points)||typeof project!=='function'||!Array.isArray(polygon)||polygon.length<3||polygon.length>512||
       polygon.some(point=>!Array.isArray(point)||point.length<2||!point.slice(0,2).every(Number.isFinite))||
       !Number.isSafeInteger(limit)||limit<1||limit>512||!Number.isFinite(cellSize)||cellSize<=0)
      throw new Error('INVALID_SELECTION_POLYGON');
    let bounds=null;
    if(staticScreen===true && polygon.every(p=>Math.abs(p[0])<=10000&&Math.abs(p[1])<=10000)){
      const xs=polygon.map(p=>p[0]),ys=polygon.map(p=>p[1]);
      // One pixel exceeds edge tolerance; extreme coordinates retain the original arithmetic.
      bounds=[Math.min(...xs)-1,Math.max(...xs)+1,Math.min(...ys)-1,Math.max(...ys)+1];
    }
    let bins=null;
    if(bounds&&polygon.length>=128&&points.length>1){
      let entries=0;
      for(let i=0;i<polygon.length;i++){
        const j=(i+polygon.length-1)%polygon.length;
        const lo=Math.floor((Math.min(polygon[i][1],polygon[j][1])-1)/16);
        const hi=Math.floor((Math.max(polygon[i][1],polygon[j][1])+1)/16);
        entries+=hi-lo+1;
        if(entries>65536)break;
      }
      if(entries<=65536){
        bins=new Map();
        for(let i=0;i<polygon.length;i++){
          const j=(i+polygon.length-1)%polygon.length;
          const lo=Math.floor((Math.min(polygon[i][1],polygon[j][1])-1)/16);
          const hi=Math.floor((Math.max(polygon[i][1],polygon[j][1])+1)/16);
          for(let b=lo;b<=hi;b++){
            if(!bins.has(b))bins.set(b,[]);
            bins.get(b).push(i);
          }
        }
      }
    }
    const visible=new Map();
    for(const point of points){
      const projected=project(point);
      if(!Array.isArray(projected)||projected.length<3||!projected.slice(0,3).every(Number.isFinite)||projected[2]<=0||
         (bounds&&Math.abs(projected[0])<=10000&&Math.abs(projected[1])<=10000&&
          (projected[0]<bounds[0]||projected[0]>bounds[1]||projected[1]<bounds[2]||projected[1]>bounds[3]))||
         !pointInPolygon(projected,polygon,bounds&&polygon.length>=128&&Math.abs(projected[0])<=10000&&Math.abs(projected[1])<=10000,bins))continue;
      const key=`${Math.floor(projected[0]/cellSize)}:${Math.floor(projected[1]/cellSize)}`;
      const current=visible.get(key);
      if(!current||projected[2]<current.depth)visible.set(key,{point,depth:projected[2],x:projected[0],y:projected[1]});
    }
    const selected=[...visible.values()].sort((a,b)=>a.y-b.y||a.x-b.x);
    if(selected.length<=limit)return selected.map(item=>item.point);
    const stride=Math.ceil(selected.length/limit),bounded=[];
    for(let i=0;i<selected.length&&bounded.length<limit;i+=stride)bounded.push(selected[i].point);
    return bounded;
  }
  return {pickProjectedPoint, pickProjectedTriangles, pickProjectedBoundTriangle, pickProjectedFeaturePoints, pickProjectedPointsInPolygon};
});
