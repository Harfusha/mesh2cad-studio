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
    let best = null;
    const preferFrontFacing = options.preferFrontFacing !== false;
    for (let faceIndex = 0; faceIndex < triangles.length; faceIndex++) {
      const triangle = triangles[faceIndex];
      if (!Array.isArray(triangle) || triangle.length !== 3) continue;
      const projected = triangle.map(project);
      if (projected.some(p => !Array.isArray(p) || p.length < 3 || !p.slice(0, 3).every(Number.isFinite) || p[2] <= 0)) continue;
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
  function pickProjectedFeaturePoints(points, triangles, bindings, project, maxDistance, featureId) {
    if(!Array.isArray(points)||!Array.isArray(triangles)||!Array.isArray(bindings)||
       bindings.length!==triangles.length||typeof project!=='function'||!Number.isFinite(maxDistance)||maxDistance<=0||
       typeof featureId!=='string')return [];
    const maxDistanceSquared=maxDistance*maxDistance,selected=[];
    for(const point of points){
      if(!Array.isArray(point)||point.length!==3||!point.every(Number.isFinite))continue;
      const projected=project(point);
      if(!Array.isArray(projected)||projected.length<2||!Number.isFinite(projected[0])||!Number.isFinite(projected[1]))continue;
      const [x,y]=projected;
      const hit=pickProjectedBoundTriangle(triangles,bindings,project,x,y);
      if(!hit||hit.binding.feature_id!==featureId)continue;
      if(point.reduce((sum,value,index)=>sum+(value-hit.point[index])**2,0)<=maxDistanceSquared)selected.push(point);
    }
    return selected;
  }
  function pointInPolygon(point, polygon) {
    let inside=false;
    for(let i=0,j=polygon.length-1;i<polygon.length;j=i++){
      const [xi,yi]=polygon[i],[xj,yj]=polygon[j];
      const cross=(point[0]-xi)*(yj-yi)-(point[1]-yi)*(xj-xi);
      const dot=(point[0]-xi)*(point[0]-xj)+(point[1]-yi)*(point[1]-yj);
      if(Math.abs(cross)<=1e-9&&dot<=1e-9)return true;
      const crosses=(yi>point[1])!==(yj>point[1]) &&
        point[0]<(xj-xi)*(point[1]-yi)/(yj-yi)+xi;
      if(crosses)inside=!inside;
    }
    return inside;
  }
  function pickProjectedPointsInPolygon(points, project, polygon, limit=128, cellSize=8) {
    if(!Array.isArray(points)||typeof project!=='function'||!Array.isArray(polygon)||polygon.length<3||polygon.length>512||
       polygon.some(point=>!Array.isArray(point)||point.length<2||!point.slice(0,2).every(Number.isFinite))||
       !Number.isSafeInteger(limit)||limit<1||limit>512||!Number.isFinite(cellSize)||cellSize<=0)
      throw new Error('INVALID_SELECTION_POLYGON');
    const visible=new Map();
    for(const point of points){
      const projected=project(point);
      if(!Array.isArray(projected)||projected.length<3||!projected.slice(0,3).every(Number.isFinite)||projected[2]<=0||
         !pointInPolygon(projected,polygon))continue;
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
