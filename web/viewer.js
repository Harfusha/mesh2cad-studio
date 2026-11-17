'use strict';
// Offline native WebGL2 point-cloud and CAD surface viewer [D].
// Read-only VISUAL preview, not independent visibility/registration/measurement evidence.
(()=>{
 const canvas=document.getElementById('scan-viewport');
 if(!canvas)return;
 const selectionOverlay=document.getElementById('scan-selection-overlay');
 const status=document.getElementById('scan-viewport-status');
 const axisOverlay=document.getElementById('scan-axis-overlay');
 const axisSegments=document.getElementById('scan-axis-segments');
 const axisHandle=axisOverlay?.querySelector('[data-axis-drag-handle]');
 const protectedOverlay=document.getElementById('scan-protected-regions');
 const unknownOverlay=document.getElementById('scan-unknown-regions');
 const layerVisibility={scan:true,cad:true,proposal:true,uncertainty:true,unknown:true,protected:true,axis:true};
 const layerControls=[...document.querySelectorAll('[data-view-layer]')];
 let protectedRegions=[],unknownRegions=[],unknownRegionCount=0,observedOpenBoundaries=[],geometryEvidence=null;
 let points=[],cadPoints=[],proposalPoints=[],uncertaintyPoints=[],center=[0,0,0],extent=1,yaw=.65,pitch=.38,zoom=1;
 let scanUnits='source_units',cadUnits='source_units';
 let scanSourceKind='SCAN_POINT_CLOUD',cadSourceKind='CAD_PREVIEW';
 let scanSamplingResolution=null,cadSamplingResolution=null,scanFrameId=null,cadFrameId=null;
 let symmetryHeatmap=null,deviationHeatmap=null,symmetryHeatmapEnabled=false;
 const heatmapModeSelect=document.getElementById('viewer-heatmap-mode');
 const heatmapLegend=document.getElementById('viewer-heatmap-legend');
 const heatmapBuffers=[];
 let axisGizmo=null,axisGizmoMove=null,axisPointer=null;
 let dragging=false,last=null,pointerStart=null,pointerMoved=false;
 let pickCallback=null,selectedPoint=null,fixtureComparison=null;
 let areaSelectionCallback=null,areaSelectionMode='',areaSelectionStart=null,areaSelectionPointerId=null,areaSelectionPath=[],areaSelectionLimit=256;
  let gl=null,software=null,contextLost=false,statusBeforeContextLoss='',program=null,buffer=null,cadBuffer=null,cadSurfaceBuffer=null,cadIndexBuffer=null,proposalBuffer=null,uncertaintyBuffer=null,selectionBuffer=null,cadFeatureSelectionBuffer=null,featureScanBuffer=null,u={};
  const contextLossMessage='WebGL kontext ztracen; čekám na obnovení.';
 let cadMeshVertices=[],cadMeshFaces=[],cadTriangles=[],cadFaceBindings=[],selectedCadFaceIndex=null,selectedCadFeatureId=null,cadFeaturePickCallback=null,featureScanPoints=[];
  const vertex=`#version 300 es
     in vec3 a_position;
     uniform vec3 u_center;
     uniform float u_scale,u_yaw,u_pitch,u_zoom,u_point_size,u_aspect;
     out float v_depth;
     out vec3 v_view_position;
     void main(){
       vec3 p=(a_position-u_center)*u_scale;
       float sy=sin(u_yaw),cy=cos(u_yaw),sp=sin(u_pitch),cp=cos(u_pitch);
       vec3 y=vec3(cy*p.x+sy*p.z,p.y,-sy*p.x+cy*p.z);
       vec3 v=vec3(y.x,cp*y.y-sp*y.z,sp*y.y+cp*y.z);
       float distance=3.4/u_zoom;
       float denom=distance-v.z;
       float aspect=max(u_aspect,0.01);
       if(denom<0.1||denom>100.0){
         gl_Position=vec4(2.0,2.0,2.0,1.0);
       }else{
         gl_Position=vec4((v.x*2.0)/aspect,v.y*2.0,denom-0.4,denom);
         gl_PointSize=clamp(u_point_size/denom,1.5,16.0);
       }
       v_depth=v.z;
       v_view_position=v;
      }`;
  const fragment=`#version 300 es
     precision highp float;
     in float v_depth;
     in vec3 v_view_position;
     uniform vec3 u_color;
     uniform int u_surface_mode;
     out vec4 pixel;
     void main(){
       if(u_surface_mode==1){
         vec3 normal=normalize(cross(dFdx(v_view_position),dFdy(v_view_position)));
         float light=max(.22,abs(dot(normal,normalize(vec3(.35,.55,.76)))));
         pixel=vec4(u_color*light,1.);
       }else{
         vec2 d=gl_PointCoord-vec2(.5);
         if(dot(d,d)>.25)discard;
         float t=clamp(v_depth*.42+.55,0.,1.);
         pixel=vec4(mix(u_color*0.75,min(vec3(1.0),u_color*1.25),t),1.);
       }
      }`;
  function initializeWebGL(){
    try {gl=canvas.getContext('webgl2',{antialias:true,alpha:false});}catch(_){gl=null}
    if(!gl)return false;
    const compile=(type,source)=>{const sh=gl.createShader(type);gl.shaderSource(sh,source);
       gl.compileShader(sh);if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));return sh;};
   try{
     program=gl.createProgram();gl.attachShader(program,compile(gl.VERTEX_SHADER,vertex));
     gl.attachShader(program,compile(gl.FRAGMENT_SHADER,fragment));gl.linkProgram(program);
     if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
     buffer=gl.createBuffer();cadBuffer=gl.createBuffer();cadSurfaceBuffer=gl.createBuffer();cadIndexBuffer=gl.createBuffer();proposalBuffer=gl.createBuffer();uncertaintyBuffer=gl.createBuffer();selectionBuffer=gl.createBuffer();cadFeatureSelectionBuffer=gl.createBuffer();featureScanBuffer=gl.createBuffer();
     heatmapBuffers.length=0;while(heatmapBuffers.length<6)heatmapBuffers.push(gl.createBuffer());
     u.center=gl.getUniformLocation(program,'u_center');
     u.scale=gl.getUniformLocation(program,'u_scale');u.yaw=gl.getUniformLocation(program,'u_yaw');
     u.pitch=gl.getUniformLocation(program,'u_pitch');u.zoom=gl.getUniformLocation(program,'u_zoom');
     u.pointSize=gl.getUniformLocation(program,'u_point_size');
     u.aspect=gl.getUniformLocation(program,'u_aspect');
     u.color=gl.getUniformLocation(program,'u_color');
     u.surfaceMode=gl.getUniformLocation(program,'u_surface_mode');
      return true;
    }catch(error){status.textContent='WebGL shader nelze inicializovat: '+String(error);gl=null;return false;}
 }
  initializeWebGL();
 if(!gl)software=canvas.getContext('2d');
 function currentCamera() {
   return { center, extent, yaw, pitch, zoom, nearClip: 0.1, farClip: 100.0 };
 }
 function projection(p, width, height){
   if (window.Scan2CADCameraProjection) {
     const v = window.Scan2CADCameraProjection.transformWorldToView(p, currentCamera());
     return [v.x, v.y, v.z, v.denom];
   }
   const a=(p[0]-center[0])*2/extent,b=(p[1]-center[1])*2/extent,c=(p[2]-center[2])*2/extent;
   const x=Math.cos(yaw)*a+Math.sin(yaw)*c;
   const z=-Math.sin(yaw)*a+Math.cos(yaw)*c;
   const y=Math.cos(pitch)*b-Math.sin(pitch)*z;
   const zz=Math.sin(pitch)*b+Math.cos(pitch)*z;
   return [x,y,zz,3.4/zoom-zz];
 }
 function projectToCanvas(point,width,height){
   const w = width || canvas.clientWidth || 960;
   const h = height || canvas.clientHeight || 330;
   if (window.Scan2CADCameraProjection) {
     return window.Scan2CADCameraProjection.projectPointToScreen(point, currentCamera(), w, h);
   }
   const [x,y,z,d]=projection(point,w,h);
   if (!Number.isFinite(d) || d < 0.1 || d > 100.0) return [NaN, NaN, -1];
   const aspect = (w && h) ? w / h : 1.0;
   return [(x/(d*aspect)+.5)*w,(.5-y/d)*h,d];
 }
 function renderProtectedRegions(){
   if(!protectedOverlay)return;
   protectedOverlay.replaceChildren();
   if(!layerVisibility.protected||!protectedRegions.length||!points.length){protectedOverlay.classList.remove('is-visible');return}
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   protectedOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   protectedOverlay.classList.add('is-visible');
   for(const region of protectedRegions){
     for(const [a,b] of [[0,1],[0,2],[1,2]]){
       const line=document.createElementNS('http://www.w3.org/2000/svg','polyline');
       const projected=[];
       for(let i=0;i<=48;i++){
         const angle=i*2*Math.PI/48,point=[...region.center];
         point[a]+=region.radius*Math.cos(angle);point[b]+=region.radius*Math.sin(angle);
         projected.push(projectToCanvas(point,width,height).join(','));
       }
       line.setAttribute('points',projected.join(' '));protectedOverlay.appendChild(line);
     }
   }
 }
 function renderUnknownRegions(){
   if(!unknownOverlay)return;
   unknownOverlay.replaceChildren();
   if(!layerVisibility.unknown||(!unknownRegionCount&&!observedOpenBoundaries.length&&!geometryEvidence)||(!points.length&&!cadPoints.length)){
     unknownOverlay.classList.remove('is-visible');return;
   }
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   unknownOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   unknownOverlay.classList.add('is-visible');
   if(geometryEvidence){
     const observedPoints=geometryEvidence.observed_regions.reduce((sum,region)=>sum+(region.point_count||0),0);
     const observedTriangles=geometryEvidence.observed_regions.reduce((sum,region)=>sum+(region.triangle_count||0),0);
     const observed=observedPoints?`${observedPoints} bodů`:`${observedTriangles} trojúhelníků`;
     const legend=document.createElementNS('http://www.w3.org/2000/svg','text');
     legend.setAttribute('x','12');legend.setAttribute('y','18');legend.setAttribute('fill','#cbd5e1');
     legend.setAttribute('font-size','11');
     legend.textContent=`Pozorováno: ${observed} · odhady: ${geometryEvidence.inferred_regions.length} · neznámé: ${geometryEvidence.unknown_regions.length} · zakryté: nezjištěno · doplněno: ${geometryEvidence.completed_regions.length}`;
     unknownOverlay.appendChild(legend);
   }
   if(!unknownRegions.length&&unknownRegionCount){
     const label=document.createElementNS('http://www.w3.org/2000/svg','text');
     label.setAttribute('x','12');label.setAttribute('y',geometryEvidence?'38':'22');label.setAttribute('fill','#94a3b8');
     label.setAttribute('font-size','12');label.textContent=observedOpenBoundaries.length
       ?'Okraje ukazují konec pozorovaného skenu; chybějící plocha zůstává neznámá.'
       :'Neznámý povrch; jeho hranice nebyla určena.';
     unknownOverlay.appendChild(label);
     if(!observedOpenBoundaries.length)return;
   }
   for(const region of unknownRegions){
     const group=document.createElementNS('http://www.w3.org/2000/svg','g');
     const title=document.createElementNS('http://www.w3.org/2000/svg','title');
     title.textContent='Přibližná hranice oblasti bez spolehlivých dat; nejde o doplněný povrch.';
     group.appendChild(title);
     for(const [start,end] of window.Scan2CADUnknownRegionGeometry.boxEdges(region)){
       const line=document.createElementNS('http://www.w3.org/2000/svg','line');
       const a=projectToCanvas(start,width,height),b=projectToCanvas(end,width,height);
       line.setAttribute('x1',a[0]);line.setAttribute('y1',a[1]);
       line.setAttribute('x2',b[0]);line.setAttribute('y2',b[1]);
       group.appendChild(line);
     }
     unknownOverlay.appendChild(group);
   }
   for(const boundary of observedOpenBoundaries){
     const group=document.createElementNS('http://www.w3.org/2000/svg','g');
     const title=document.createElementNS('http://www.w3.org/2000/svg','title');
     title.textContent=`Pozorovaný okraj skenu (${boundary.edge_count} hran). Povrch za okrajem není doplněn.`;
     group.appendChild(title);
     for(const [start,end] of window.Scan2CADUnknownRegionGeometry.boxEdges(boundary)){
       const line=document.createElementNS('http://www.w3.org/2000/svg','line');
       const a=projectToCanvas(start,width,height),b=projectToCanvas(end,width,height);
       line.setAttribute('x1',a[0]);line.setAttribute('y1',a[1]);
       line.setAttribute('x2',b[0]);line.setAttribute('y2',b[1]);
       line.setAttribute('stroke','#38bdf8');line.setAttribute('stroke-dasharray','4 3');line.setAttribute('stroke-width','1.5');
       group.appendChild(line);
     }
     unknownOverlay.appendChild(group);
   }
 }
 function renderAxisOverlay(){
   if(!axisOverlay)return;
   if(!layerVisibility.axis||!axisGizmo||(!points.length&&!cadPoints.length)){
     axisOverlay.classList.remove('is-visible');return;
   }
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   axisOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   axisOverlay.classList.add('is-visible');axisSegments.replaceChildren();
   const radius=Math.max(extent*.34,1e-6);
   const segments=window.Scan2CADSymmetryGizmo.buildAxisGizmoSegments(
     axisGizmo.origin,axisGizmo.direction,axisGizmo.gizmo,radius,axisGizmo.directions);
   for(const [start,end] of segments){
     const line=document.createElementNS('http://www.w3.org/2000/svg','line');
     const a=projectToCanvas(start,width,height),b=projectToCanvas(end,width,height);
     line.setAttribute('x1',a[0]);line.setAttribute('y1',a[1]);
     line.setAttribute('x2',b[0]);line.setAttribute('y2',b[1]);
     axisSegments.appendChild(line);
   }
   const centerPoint=projectToCanvas(axisGizmo.origin,width,height);
   axisHandle?.setAttribute('cx',centerPoint[0]);axisHandle?.setAttribute('cy',centerPoint[1]);
 }
 function syncLayerControls(){
   const available={scan:points.length>0,cad:cadPoints.length>0,proposal:proposalPoints.length>0,
     uncertainty:uncertaintyPoints.length>0,unknown:unknownRegionCount>0,
     protected:protectedRegions.length>0,axis:Boolean(axisGizmo)};
   for(const control of layerControls){
     const layer=control.dataset.viewLayer;
     if(!Object.prototype.hasOwnProperty.call(layerVisibility,layer))continue;
     control.checked=layerVisibility[layer];
     control.disabled=!available[layer];
   }
 }
 for(const control of layerControls){
   const layer=control.dataset.viewLayer;
   if(!Object.prototype.hasOwnProperty.call(layerVisibility,layer))continue;
   layerVisibility[layer]=control.checked;
   control.addEventListener('change',()=>{layerVisibility[layer]=control.checked;draw();});
 }
 function draw(){
   syncLayerControls();
   const w=canvas.clientWidth||640,h=canvas.clientHeight||340;
   const dpr=Math.min(2,window.devicePixelRatio||1);
   if(canvas.width!==Math.ceil(w*dpr)||canvas.height!==Math.ceil(h*dpr)){
     canvas.width=Math.ceil(w*dpr);canvas.height=Math.ceil(h*dpr);
   }
    if(gl&&program&&!contextLost){
     gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(.055,.093,.15,1);
     gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LESS);gl.clearDepth(1.0);
     gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
     gl.useProgram(program);gl.uniform3fv(u.center,center);gl.uniform1f(u.scale,2/extent);
     gl.uniform1f(u.yaw,yaw);gl.uniform1f(u.pitch,pitch);gl.uniform1f(u.zoom,zoom);
     gl.uniform1f(u.aspect,(w&&h)?(w/h):1.0);
     gl.uniform1i(u.surfaceMode,0);
     const a=gl.getAttribLocation(program,'a_position');gl.enableVertexAttribArray(a);
     const activeHeatmap=heatmapModeSelect?.value==='symmetry'?symmetryHeatmap:heatmapModeSelect?.value==='deviation'?deviationHeatmap:null;
     if(layerVisibility.scan&&activeHeatmap){
       gl.uniform1f(u.pointSize,8.0);
       heatmapBuffers.forEach((target,index)=>{
         const group=activeHeatmap.groups[index];
         if(!group?.length)return;
         gl.uniform3f(u.color,...[1,3,5].map(offset=>parseInt(heatmapColors[index].slice(offset,offset+2),16)/255));
         gl.bindBuffer(gl.ARRAY_BUFFER,target);
         gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(group.flat()),gl.DYNAMIC_DRAW);
         gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,group.length);
       });
     }else if(layerVisibility.scan&&points.length>0&&buffer){
       gl.uniform1f(u.pointSize,8.0);
       gl.uniform3f(u.color,0.49,0.77,0.98);
       gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,points.length);
     }
     if(layerVisibility.cad&&cadMeshFaces.length>0&&cadSurfaceBuffer&&cadIndexBuffer){
       gl.uniform3f(u.color,0.20,0.83,0.60);
       gl.uniform1i(u.surfaceMode,1);
       gl.bindBuffer(gl.ARRAY_BUFFER,cadSurfaceBuffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);
       gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,cadIndexBuffer);
       gl.drawElements(gl.TRIANGLES,cadMeshFaces.length*3,gl.UNSIGNED_INT,0);
       gl.uniform1i(u.surfaceMode,0);
       if(selectedCadFeatureId&&cadFeatureSelectionBuffer){
         const featureTriangles=cadMeshFaces.filter((_,index)=>cadFaceBindings[index]?.feature_id===selectedCadFeatureId);
         if(featureTriangles.length){
           gl.uniform3f(u.color,1.0,0.55,0.12);gl.uniform1i(u.surfaceMode,1);
           gl.bindBuffer(gl.ARRAY_BUFFER,cadFeatureSelectionBuffer);
           gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(featureTriangles.flatMap(face=>face.flatMap(i=>cadMeshVertices[i]))),gl.DYNAMIC_DRAW);
           gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.TRIANGLES,0,featureTriangles.length*3);gl.uniform1i(u.surfaceMode,0);
         }
       }else if(selectedCadFaceIndex!==null&&cadFeatureSelectionBuffer){
         gl.uniform3f(u.color,1.0,0.55,0.12);gl.uniform1i(u.surfaceMode,1);
         gl.bindBuffer(gl.ARRAY_BUFFER,cadFeatureSelectionBuffer);
         gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(cadMeshFaces[selectedCadFaceIndex].flatMap(i=>cadMeshVertices[i])),gl.DYNAMIC_DRAW);
         gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.TRIANGLES,0,3);gl.uniform1i(u.surfaceMode,0);
       }
     }else if(layerVisibility.cad&&cadPoints.length>0&&cadBuffer){
       gl.uniform1f(u.pointSize,8.0);
       gl.uniform3f(u.color,0.20,0.83,0.60);
       gl.bindBuffer(gl.ARRAY_BUFFER,cadBuffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,cadPoints.length);
     }
     if(layerVisibility.proposal&&proposalPoints.length>0&&proposalBuffer){
       gl.uniform1f(u.pointSize,28.0);
       gl.uniform3f(u.color,1.0,0.45,0.24);
       gl.bindBuffer(gl.ARRAY_BUFFER,proposalBuffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,proposalPoints.length);
     }
     if(layerVisibility.uncertainty&&uncertaintyPoints.length>0&&uncertaintyBuffer){
       gl.uniform1f(u.pointSize,24.0);gl.uniform3f(u.color,0.98,0.80,0.08);
       gl.bindBuffer(gl.ARRAY_BUFFER,uncertaintyBuffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,uncertaintyPoints.length);
     }
     if(layerVisibility.scan&&selectedPoint&&selectionBuffer){
       gl.uniform1f(u.pointSize,32.0);gl.uniform3f(u.color,1.0,0.9,0.15);
       gl.bindBuffer(gl.ARRAY_BUFFER,selectionBuffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,1);
     }
     if(layerVisibility.scan&&featureScanPoints.length&&featureScanBuffer){
       gl.uniform1f(u.pointSize,14.0);gl.uniform3f(u.color,1.0,0.74,0.12);
       gl.bindBuffer(gl.ARRAY_BUFFER,featureScanBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(featureScanPoints.flat()),gl.DYNAMIC_DRAW);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,featureScanPoints.length);
     }
   }else if(software){
     software.fillStyle='#0e1827';software.fillRect(0,0,canvas.width,canvas.height);
     const visiblePoints=[];
     const activeHeatmap=heatmapModeSelect?.value==='symmetry'?symmetryHeatmap:heatmapModeSelect?.value==='deviation'?deviationHeatmap:null;
     if(layerVisibility.scan&&activeHeatmap)
       activeHeatmap.groups.forEach((group,index)=>group.forEach(point=>visiblePoints.push({point,color:heatmapColors[index],size:8})));
     else if(layerVisibility.scan)for(const point of points)visiblePoints.push({point,color:'#7fc6fb',size:3});
     if(layerVisibility.cad)for(const point of cadPoints)visiblePoints.push({point,color:'#34d399',size:3});
     if(layerVisibility.proposal)for(const point of proposalPoints)visiblePoints.push({point,color:'#ff7340',size:10});
     if(layerVisibility.uncertainty)for(const point of uncertaintyPoints)visiblePoints.push({point,color:'#facc15',size:9});
     // Painter's order gives the 2D fallback the same front-most point behavior.
     visiblePoints.map(item=>({...item,proj:projectToCanvas(item.point,canvas.width,canvas.height)})).filter(item=>Number.isFinite(item.proj[0]))
       .sort((a,b)=>b.proj[2]-a.proj[2])
       .forEach(({point,color,size,proj:[px,py,d]})=>{
         software.fillStyle=color;software.beginPath();software.arc(px,py,Math.max(1,size/d*dpr),0,Math.PI*2);software.fill();
       });
     if(layerVisibility.scan&&selectedPoint){
       const [px,py,d]=projectToCanvas(selectedPoint,canvas.width,canvas.height);
       if(Number.isFinite(px)){
         software.fillStyle='#ffe626';software.beginPath();software.arc(px,py,Math.max(4,12/d*dpr),0,Math.PI*2);software.fill();
       }
     }
     if(layerVisibility.scan)for(const point of featureScanPoints){
       const [px,py,d]=projectToCanvas(point,canvas.width,canvas.height);
       if(Number.isFinite(px)){software.fillStyle='#ffbd1a';software.beginPath();software.arc(px,py,Math.max(3,7/d*dpr),0,Math.PI*2);software.fill();}
     }
   }
   renderProtectedRegions();renderUnknownRegions();renderAxisOverlay();
 }
 function setPreview(data){
   if(data.status!=='PREVIEW_ONLY'||!Array.isArray(data.display_points)||data.display_points.length>5000)
     throw Error('Neplatný návrh náhledu');
   const clean=data.display_points.map(p=>{if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw Error('Neplatné 3D body');return p;});
   points=clean;
   clearSymmetryHeatmap();
   clearDeviationHeatmap();
   scanSourceKind=typeof data.source_kind==='string'?data.source_kind:'SCAN_POINT_CLOUD';
   scanSamplingResolution=Number.isFinite(data.sampling_resolution_mm)?data.sampling_resolution_mm:null;
   pickCallback=null;selectedPoint=null;fixtureComparison=null;unknownRegions=[];unknownRegionCount=0;
   scanUnits=data.units;
   scanFrameId=typeof data.frame_id==='string'?data.frame_id:null;featureScanPoints=[];
   axisGizmo=null;axisGizmoMove=null;
   proposalPoints=[];uncertaintyPoints=[];
   const lo=data.bounds.min,hi=data.bounds.max;
   center=lo.map((v,i)=>(v+hi[i])/2);extent=Math.max(1e-9,...hi.map((v,i)=>v-lo[i]));
   if(gl&&buffer){gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(points.flat()),gl.STATIC_DRAW);}
   zoom=1;yaw=.65;pitch=.38;
   let badge='[Vzorkovaný náhled (PREVIEW)]';
   if(data.representation==='RAW'||data.source_kind==='ORIGINAL_RAW'||(data.total_sampled_surface_points&&points.length>=data.total_sampled_surface_points)){
     badge='[Surový sken (RAW)]';
   }else if(data.source_kind==='MERGED_MULTISCAN'||data.representation==='MERGED_MULTISCAN'||(data.representation==='SAMPLED_POINT_CLOUD'&&data.origin_workflow==='MULTISCAN')){
     badge='[Sloučený multiscan (MULTISCAN)]';
   }else if(data.total_sampled_surface_points>points.length){
     badge=`[Vzorkovaný náhled (PREVIEW - ~${Math.round(points.length/1000)}k)]`;
   }
   const isSampled=Number(data.total_sampled_surface_points)>points.length;
   const warningText=isSampled?' · Zobrazen redukovaný náhled pro plynulé vykreslení; metrologické výpočty probíhají nad plnými daty.':'';
   status.textContent=`${badge} Náhled skenu · ${points.length} z ${data.total_sampled_surface_points} bodů · orientační rozměry ${data.bounds.extents.map(x=>Number(x).toFixed(2)).join(' × ')} ${data.units === 'mm' ? 'mm' : 'v jednotkách skenu'}${warningText}`;
   draw();
   if(data.open_boundary?.edge_count>0 && Array.isArray(data.open_boundary.display_points))
     setBoundaryPreview(data.open_boundary.display_points);
 }
 const heatmapColors=['#2563eb','#06b6d4','#22c55e','#facc15','#ef4444','#9ca3af'];
 function clearSymmetryHeatmap(){
   symmetryHeatmap=null;symmetryHeatmapEnabled=false;
   if(heatmapModeSelect){heatmapModeSelect.value='scan';heatmapModeSelect.querySelector('option[value="symmetry"]')?.setAttribute('disabled','');}
   if(heatmapLegend){heatmapLegend.hidden=true;heatmapLegend.textContent='';}
   draw();
 }
 function clearDeviationHeatmap(){
   deviationHeatmap=null;
   if(heatmapModeSelect){heatmapModeSelect.value=heatmapModeSelect.value==='deviation'?'scan':heatmapModeSelect.value;heatmapModeSelect.querySelector('option[value="deviation"]')?.setAttribute('disabled','');}
   if(heatmapLegend&&heatmapModeSelect?.value==='scan'){heatmapLegend.hidden=true;heatmapLegend.textContent='';}
   draw();
 }
 function setDeviationHeatmap(data){
   if(!data||!Array.isArray(data.points)||data.points.length>5000||data.points.some(point=>!Array.isArray(point)||point.length!==3||point.some(value=>!Number.isFinite(value)))||!Array.isArray(data.groups)||data.groups.length!==5||!Number.isSafeInteger(data.totalCount)||
      !Number.isFinite(data.maxDeviationMm)||data.groups.some(group=>!Array.isArray(group)||group.length>5000||group.some(point=>!Array.isArray(point)||point.length!==3||point.some(value=>!Number.isFinite(value)))))
     throw Error('Neplatná PLY mapa odchylek.');
   deviationHeatmap=data;
   heatmapModeSelect?.querySelector('option[value="deviation"]')?.removeAttribute('disabled');
   if(heatmapModeSelect){heatmapModeSelect.value='deviation';symmetryHeatmapEnabled=false;}
   if(heatmapLegend){heatmapLegend.hidden=false;heatmapLegend.textContent=`CAD–sken [mm]: 0 až ≥${data.maxDeviationMm.toFixed(3)}; vzorek ${data.points.length} / ${data.totalCount}; orientační mapa.`;}
   draw();
 }
 function setDeviationAvailable(available){
   clearDeviationHeatmap();
   if(available)heatmapModeSelect?.querySelector('option[value="deviation"]')?.removeAttribute('disabled');
 }
 function setSymmetryHeatmap(options){
   if(scanUnits!=='mm'||!Number.isFinite(scanSamplingResolution)||scanSamplingResolution<=0)
     throw Error('Pro mapu symetrie je nutné potvrzené měřítko v mm a známé rozlišení vzorku.');
   const result=window.Scan2CADSymmetryHeatmap.buildSymmetryHeatmap(points,{
     ...options,scaleMmPerUnit:1,samplingResolutionMm:scanSamplingResolution,
   });
   const max=result.legend.maxMm||0;
   const groups=Array.from({length:6},()=>[]);
   result.deviationMm.forEach((value,index)=>{
     const group=value===null?5:(max===0?0:Math.min(4,Math.floor(value/max*5)));
     groups[group].push(points[index]);
   });
   symmetryHeatmap={groups,result};symmetryHeatmapEnabled=true;
   if(heatmapModeSelect){heatmapModeSelect.querySelector('option[value="symmetry"]')?.removeAttribute('disabled');heatmapModeSelect.value='symmetry';}
   if(heatmapLegend){
     heatmapLegend.hidden=false;
     heatmapLegend.textContent=`Symetrie [mm]: ${result.legend.minMm?.toFixed(3)??'—'} až ${result.legend.maxMm?.toFixed(3)??'—'}; šedá = neznámé; ${result.measuredCount} porovnáno, ${result.unknownCount} neznámé.`;
   }
   draw();return result;
 }
 heatmapModeSelect?.addEventListener('change',()=>{
   symmetryHeatmapEnabled=heatmapModeSelect.value==='symmetry'&&Boolean(symmetryHeatmap);
   if(heatmapLegend)heatmapLegend.hidden=!symmetryHeatmapEnabled;
   if(heatmapModeSelect.value==='deviation'&&deviationHeatmap&&heatmapLegend){heatmapLegend.hidden=false;heatmapLegend.textContent=`CAD–sken [mm]: 0 až ≥${deviationHeatmap.maxDeviationMm.toFixed(3)}; vzorek ${deviationHeatmap.points.length} / ${deviationHeatmap.totalCount}; orientační mapa.`;}
   window.dispatchEvent(new CustomEvent('scan2cad-heatmap-change',{detail:{mode:heatmapModeSelect.value}}));
   draw();
 });
 function setProposalPreview(data,description){
   if(!Array.isArray(data)||data.length>5000)throw Error('Neplatný náhled návrhu');
   proposalPoints=data.map(p=>{if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw Error('Neplatné body návrhu');return p;});
   uncertaintyPoints=[];
   if(gl&&proposalBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,proposalBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(proposalPoints.flat()),gl.STATIC_DRAW);}
   if(proposalPoints.length){
     status.textContent=description||`Návrh oranžově: ${proposalPoints.length} zobrazených bodů; původní sken modře.`;
   }else if(description){
     status.textContent=description;
   }
   draw();
 }
 function setUncertaintyPreview(data){
   if(!Array.isArray(data)||data.length>5000||data.some(p=>!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v))))
     throw Error('Neplatné body nejisté hranice');
   uncertaintyPoints=data.map(p=>[...p]);
   if(gl&&uncertaintyBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,uncertaintyBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(uncertaintyPoints.flat()),gl.STATIC_DRAW);}
   draw();
 }
 function setBoundaryPreview(data){
   setProposalPreview(data);
   status.textContent=data.length?'Oranžové body ukazují část otevřených hran skenu. Zakrytý povrch zůstává neznámý.':'Otevřené hrany nejsou v náhledu k dispozici.';
 }
 function setFixtureComparison(data){
   const valid=arr=>Array.isArray(arr)&&arr.length<=5000&&arr.every(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite));
   if(!data||!valid(data.display_points)||!valid(data.new_boundary_preview)||!data.display_points.length||
      (data.added_preview!==undefined&&!valid(data.added_preview)))
     throw Error('Neplatný náhled ploch');
   fixtureComparison={before:points.map(p=>[...p]),beforeOverlay:proposalPoints.map(p=>[...p]),beforeUncertainty:uncertaintyPoints.map(p=>[...p]),
     after:data.display_points.map(p=>[...p]),afterOverlay:(data.added_preview||data.new_boundary_preview).map(p=>[...p]),
     isMirror:Array.isArray(data.added_preview)};
 }
 function showFixtureComparison(mode){
   if(!fixtureComparison||!['before','after'].includes(mode))return false;
   points=fixtureComparison[mode].map(p=>[...p]);
   proposalPoints=fixtureComparison[mode==='before'?'beforeOverlay':'afterOverlay'].map(p=>[...p]);
   uncertaintyPoints=mode==='before'?fixtureComparison.beforeUncertainty.map(p=>[...p]):[];
   selectedPoint=null;pickCallback=null;
   if(gl&&buffer){gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(points.flat()),gl.STATIC_DRAW);}
   if(gl&&proposalBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,proposalBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(proposalPoints.flat()),gl.STATIC_DRAW);}
   if(gl&&uncertaintyBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,uncertaintyBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(uncertaintyPoints.flat()),gl.STATIC_DRAW);}
   status.textContent=mode==='before'?`Před úpravou: sken modře, návrh změny oranžově.${uncertaintyPoints.length?' Nejistá hranice je žlutě.':''}`:
     (fixtureComparison.isMirror?'Možný výsledek: sken modře, odhad doplněných ploch oranžově. Neznámá místa zůstávají neznámá.':
     'Možný výsledek: vzorek zbývajících ploch modře, nové otevřené hrany oranžově. Povrch nebyl doplněn.');
   draw();return true;
 }
 function setAxisGizmo(data,onMove){
   if(!data||!Array.isArray(data.origin)||data.origin.length!==3||
      !Array.isArray(data.direction)||data.direction.length!==3||
      [...data.origin,...data.direction].some(value=>!Number.isFinite(value))||
      !['line','cross'].includes(data.gizmo))throw Error('Neplatná osa souměrnosti');
   if(data.directions!==undefined&&(!Array.isArray(data.directions)||data.directions.length!==2||
      data.directions.some(v=>!Array.isArray(v)||v.length!==3||v.some(x=>!Number.isFinite(x)))))
     throw Error('Neplatné směry kříže');
   if(symmetryHeatmap)clearSymmetryHeatmap();
   axisGizmo={origin:[...data.origin],direction:[...data.direction],gizmo:data.gizmo,
              directions:data.directions?.map(v=>[...v])||null};
   axisHandle?.setAttribute('aria-label',data.label||'Přetáhnout střed osy souměrnosti');
   axisOverlay?.setAttribute('aria-label',data.description||'Upravitelná osa souměrnosti v náhledu skenu');
   axisGizmoMove=typeof onMove==='function'?onMove:null;draw();
 }
 function moveAxisFromPointer(dx,dy){
   if(!axisGizmo)return;
   const depth=projection(axisGizmo.origin)[3];
   const scaleX=extent*depth/(2*(canvas.clientWidth||960));
   const scaleY=extent*depth/(2*(canvas.clientHeight||330));
   const right=[Math.cos(yaw),0,-Math.sin(yaw)];
   const up=[Math.sin(yaw)*Math.sin(pitch),Math.cos(pitch),-Math.cos(yaw)*Math.sin(pitch)];
   axisGizmo.origin=axisGizmo.origin.map((value,index)=>value+
     right[index]*dx*scaleX-up[index]*dy*scaleY);
   axisGizmoMove?.([...axisGizmo.origin]);draw();
 }
 if(axisOverlay&&axisHandle){
   axisHandle.addEventListener('pointerdown',event=>{
     event.preventDefault();event.stopPropagation();axisPointer={id:event.pointerId,x:event.clientX,y:event.clientY};
     axisHandle.setPointerCapture(event.pointerId);
   });
   axisHandle.addEventListener('pointermove',event=>{
     if(!axisPointer||axisPointer.id!==event.pointerId)return;
     const dx=event.clientX-axisPointer.x,dy=event.clientY-axisPointer.y;
     axisPointer={id:event.pointerId,x:event.clientX,y:event.clientY};moveAxisFromPointer(dx,dy);
   });
   const stopAxisDrag=event=>{if(axisPointer?.id===event.pointerId)axisPointer=null};
   axisHandle.addEventListener('pointerup',stopAxisDrag);
   axisHandle.addEventListener('pointercancel',stopAxisDrag);
   axisHandle.addEventListener('keydown',event=>{
     if(!axisGizmo||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return;
     event.preventDefault();moveAxisFromPointer(event.key==='ArrowRight'?5:event.key==='ArrowLeft'?-5:0,
       event.key==='ArrowDown'?5:event.key==='ArrowUp'?-5:0);
   });
 }
 function setCadPreview(data){
   const hasMesh=data&&Array.isArray(data.display_vertices)&&Array.isArray(data.display_faces);
   if(data.status!=='PREVIEW_ONLY'||(!Array.isArray(data.display_points)&&!hasMesh))throw Error('Neplatný CAD náhled');
   if(Array.isArray(data.display_points)&&data.display_points.length>5000)throw Error('CAD náhled je příliš velký');
   cadMeshVertices=[];cadMeshFaces=[];cadTriangles=[];cadFaceBindings=[];selectedCadFaceIndex=null;selectedCadFeatureId=null;cadFeaturePickCallback=null;featureScanPoints=[];
   if(hasMesh){
     if(data.display_vertices.length>30000||data.display_faces.length>20000||!data.display_faces.length)
       throw Error('CAD povrchový náhled je příliš velký');
     cadMeshVertices=data.display_vertices.map(p=>{
       if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw Error('Neplatné vrcholy CAD povrchu');
       return [...p];
     });
     cadMeshFaces=data.display_faces.map(face=>{
       if(!Array.isArray(face)||face.length!==3||face.some(i=>!Number.isSafeInteger(i)||i<0||i>=cadMeshVertices.length))
         throw Error('Neplatné trojúhelníky CAD povrchu');
       return [...face];
     });
     cadTriangles=cadMeshFaces.map(face=>face.map(index=>cadMeshVertices[index]));
     if(Array.isArray(data.display_face_bindings)&&data.display_face_bindings.length===cadMeshFaces.length){
       cadFaceBindings=data.display_face_bindings.map(binding=>{
         if(binding===null)return null;
         if(!binding||typeof binding.parameter_key!=='string'||typeof binding.feature_id!=='string')throw Error('Neplatné vazby CAD ploch');
         return {parameter_key:binding.parameter_key,feature_id:binding.feature_id,label:typeof binding.label==='string'?binding.label:binding.feature_id};
       });
     }
   }
   cadUnits=data.units;
   cadFrameId=typeof data.frame_id==='string'?data.frame_id:null;
   cadSourceKind=typeof data.source_kind==='string'?data.source_kind:'CAD_PREVIEW';
   cadSamplingResolution=Number.isFinite(data.sampling_resolution_mm_estimate)
     ?data.sampling_resolution_mm_estimate:Number.isFinite(data.sampling_resolution_mm)?data.sampling_resolution_mm:null;
   cadPoints=Array.isArray(data.display_points)?data.display_points.map(p=>{
     if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw Error('Neplatné body CAD náhledu');
     return [...p];
   }):cadMeshVertices.map(p=>[...p]);
   if(points.length===0&&data.bounds){
     const lo=data.bounds.min,hi=data.bounds.max;
     center=lo.map((v,i)=>(v+hi[i])/2);extent=Math.max(1e-9,...hi.map((v,i)=>v-lo[i]));
   }
   if(gl&&cadBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,cadBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(cadPoints.flat()),gl.STATIC_DRAW);}
   if(gl&&cadSurfaceBuffer&&cadIndexBuffer&&hasMesh){
     gl.bindBuffer(gl.ARRAY_BUFFER,cadSurfaceBuffer);
     gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(cadMeshVertices.flat()),gl.STATIC_DRAW);
     gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,cadIndexBuffer);
     gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint32Array(cadMeshFaces.flat()),gl.STATIC_DRAW);
   }
   const unitLabel=data.units === 'mm' ? 'mm' : 'jednotky skenu';
   const cadBadge='[CAD kandidát (B-REP)] ';
   status.textContent=cadBadge+(points.length===0
     ? 'Porovnání není k dispozici: sken není načten.'
       : cadPoints.length===0&&cadMeshFaces.length===0
       ? 'Porovnání není k dispozici: model neobsahuje zobrazitelné body.'
       : cadMeshFaces.length&&gl
         ? `3D povrch modelu: ${cadMeshFaces.length} vzorkovaných zdrojových trojúhelníků se z-bufferem · ${unitLabel}`
       : cadMeshFaces.length
         ? `WebGL není dostupný; model je zobrazen pouze vzorkovanými body. Povrchové měření je vypnuto · ${unitLabel}`
         : `Porovnání: sken ${points.length} bodů (modře), model ${cadPoints.length} bodů (zeleně) · ${unitLabel}`);
   draw();
 }
 function selectCadFeature(featureId){
   if(typeof featureId!=='string'||!cadFaceBindings.some(binding=>binding?.feature_id===featureId))return false;
   selectedCadFeatureId=featureId;selectedCadFaceIndex=null;featureScanPoints=[];
   if(scanFrameId&&scanFrameId===cadFrameId&&scanUnits==='mm'&&cadUnits==='mm'&&
      Number.isFinite(scanSamplingResolution)&&scanSamplingResolution>0&&
      Number.isFinite(cadSamplingResolution)&&cadSamplingResolution>0){
     const tolerance=Math.max(scanSamplingResolution,cadSamplingResolution)*3;
     const featureVertices=cadTriangles.flatMap((triangle,index)=>cadFaceBindings[index]?.feature_id===featureId?triangle:[]);
     const min=[0,1,2].map(axis=>Math.min(...featureVertices.map(point=>point[axis])));
     const max=[0,1,2].map(axis=>Math.max(...featureVertices.map(point=>point[axis])));
     // Restrict costly visibility picks to points inside this mapped feature's 3D bounds.
     const candidates=points.filter(point=>point.every((value,axis)=>value>=min[axis]-tolerance&&value<=max[axis]+tolerance));
     featureScanPoints=window.Scan2CADViewerPicking.pickProjectedFeaturePoints(candidates,cadTriangles,cadFaceBindings,
       point=>projectToCanvas(point,canvas.clientWidth||960,canvas.clientHeight||330),tolerance,featureId);
   }
   draw();return true;
 }
 canvas.addEventListener('pointerdown',e=>{
   if(areaSelectionCallback){
     e.preventDefault();dragging=false;areaSelectionPointerId=e.pointerId;areaSelectionStart=selectionPosition(e);areaSelectionPath=[areaSelectionStart];
     canvas.setPointerCapture(e.pointerId);renderAreaSelection(areaSelectionPath);return;
   }
   dragging=true;last=[e.clientX,e.clientY];pointerStart=last;pointerMoved=false;canvas.setPointerCapture(e.pointerId);
 });
 canvas.addEventListener('pointerup',e=>{
   if(finishAreaSelection(e))return;
   dragging=false;last=null;
 });
 canvas.addEventListener('pointercancel',e=>{
   if(finishAreaSelection(e,true))return;
   dragging=false;last=null;
 });
 canvas.addEventListener('pointermove',e=>{
   if(areaSelectionCallback&&areaSelectionPointerId===e.pointerId){
     const point=selectionPosition(e);
     if(areaSelectionMode==='lasso'){
       const previous=areaSelectionPath[areaSelectionPath.length-1];
       if(!previous||Math.hypot(point[0]-previous[0],point[1]-previous[1])>=4){
         if(areaSelectionPath.length<512)areaSelectionPath.push(point);
         renderAreaSelection(areaSelectionPath);
       }
     }else if(areaSelectionStart){
       renderAreaSelection([areaSelectionStart,[point[0],areaSelectionStart[1]],point,[areaSelectionStart[0],point[1]]],true);
     }
     return;
   }
   if(!dragging||!last)return;
   if(pointerStart&&Math.hypot(e.clientX-pointerStart[0],e.clientY-pointerStart[1])>5)pointerMoved=true;
   yaw+=(e.clientX-last[0])*.008;pitch=Math.max(-1.5,Math.min(1.5,pitch+(e.clientY-last[1])*.008));
   last=[e.clientX,e.clientY];draw();
 });
 canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.2,Math.min(6,zoom*Math.exp(-e.deltaY*.002)));draw();},{passive:false});
 canvas.addEventListener('keydown',e=>{if(e.key==='ArrowLeft')yaw-=.1;
   else if(e.key==='ArrowRight')yaw+=.1;
   else if(e.key==='ArrowUp')pitch=Math.max(-1.5,pitch-.1);
   else if(e.key==='ArrowDown')pitch=Math.min(1.5,pitch+.1);
   else if(e.key==='+')zoom=Math.min(6,zoom*1.2);
   else if(e.key==='-')zoom=Math.max(.2,zoom/1.2);
   else return;e.preventDefault();draw();});
  let caliperMode=false,caliperPoints=[];
  const caliperBtn=document.getElementById('caliper-toggle');
  if(caliperBtn){
    caliperBtn.addEventListener('click',()=>{
      pickCallback=null;
      caliperMode=!caliperMode;caliperPoints=[];
      caliperBtn.classList.toggle('is-active',caliperMode);
      caliperBtn.textContent=caliperMode?'Měření aktivní (klikněte 2 body)':'Měření vzdálenosti (Caliper)';
      if(!caliperMode)status.textContent='Měření ukončeno.';
    });
  }
  function restoreWebGL(){
    contextLost=false;
    if(!initializeWebGL()){
      contextLost=true;
      status.textContent='WebGL se po obnovení kontextu nepodařilo inicializovat.';
      return;
    }
    if(status.textContent===contextLossMessage)status.textContent=statusBeforeContextLoss;
    const upload=(target,data)=>{gl.bindBuffer(gl.ARRAY_BUFFER,target);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(data.flat()),gl.STATIC_DRAW);};
    upload(buffer,points);upload(cadBuffer,cadPoints);upload(proposalBuffer,proposalPoints);upload(uncertaintyBuffer,uncertaintyPoints);
    if(cadMeshVertices.length&&cadMeshFaces.length){
      upload(cadSurfaceBuffer,cadMeshVertices);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,cadIndexBuffer);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint32Array(cadMeshFaces.flat()),gl.STATIC_DRAW);
    }
    if(selectedPoint)upload(selectionBuffer,[selectedPoint]);
    draw();
  }
  window.Scan2CADViewerLifecycle?.attachViewerLifecycle(canvas,draw,
    ()=>{contextLost=true;statusBeforeContextLoss=status.textContent;status.textContent=contextLossMessage;},restoreWebGL,window);

  function pickPoint(clientX,clientY){
    const rect=canvas.getBoundingClientRect();
    const dpr=Math.min(2,window.devicePixelRatio||1);
    const mx=(clientX-rect.left)*dpr,my=(clientY-rect.top)*dpr;
    const pool=[];
    if(layerVisibility.scan)for(const point of points)
      pool.push({point,source_kind:scanSourceKind,sampling_resolution_mm:scanSamplingResolution,units:scanUnits});
    if(layerVisibility.cad)for(const point of cadPoints)
      pool.push({point,source_kind:cadSourceKind,sampling_resolution_mm:cadSamplingResolution,units:cadUnits});
    const width=canvas.clientWidth||rect.width||960,height=canvas.clientHeight||rect.height||330;
    const pointPick=window.Scan2CADViewerPicking.pickProjectedPoint(pool,item=>{
      return projectToCanvas(item.point,width,height);
    },clientX-rect.left,clientY-rect.top,12);
    let best=pointPick?{...pointPick,depth:pointPick.point?projectToCanvas(pointPick.point,width,height)[2]:0}:null;
    if(gl&&layerVisibility.cad&&cadTriangles.length){
      const surfacePick=window.Scan2CADViewerPicking.pickProjectedTriangles(cadTriangles,point=>{
        return projectToCanvas(point,width,height);
      },clientX-rect.left,clientY-rect.top);
      if(surfacePick&&(!best||surfacePick.depth<best.depth))best={
        ...surfacePick,source_kind:cadSourceKind,
        sampling_resolution_mm:cadSamplingResolution,units:cadUnits,
      };
    }
    return best;
  }

  function selectionPosition(event){
    const rect=canvas.getBoundingClientRect();
    return [event.clientX-rect.left,event.clientY-rect.top];
  }
  function renderAreaSelection(pointsToDraw,closed=false){
    if(!selectionOverlay)return;
    selectionOverlay.replaceChildren();
    if(!pointsToDraw.length)return;
    const width=canvas.clientWidth||960,height=canvas.clientHeight||480;
    selectionOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
    const shape=document.createElementNS('http://www.w3.org/2000/svg',closed?'polygon':'polyline');
    shape.setAttribute('points',pointsToDraw.map(point=>point.join(',')).join(' '));
    shape.setAttribute('fill',closed?'rgba(255,209,102,.12)':'none');
    shape.setAttribute('stroke','#ffd166');shape.setAttribute('stroke-width','2');
    shape.setAttribute('stroke-dasharray','5 3');shape.setAttribute('vector-effect','non-scaling-stroke');
    selectionOverlay.appendChild(shape);
  }
  function clearAreaSelection(){
    areaSelectionCallback=null;areaSelectionMode='';areaSelectionStart=null;areaSelectionPointerId=null;areaSelectionPath=[];
    renderAreaSelection([]);
  }
  function finishAreaSelection(event,cancelled=false){
    if(!areaSelectionCallback||areaSelectionPointerId!==event.pointerId)return false;
    const callback=areaSelectionCallback,mode=areaSelectionMode;
    let polygon=areaSelectionPath;
    if(mode==='rectangle'&&areaSelectionStart){
      const end=selectionPosition(event),start=areaSelectionStart;
      polygon=[start,[end[0],start[1]],end,[start[0],end[1]]];
    }else if(mode==='lasso'&&areaSelectionPath.length<512){
      const end=selectionPosition(event),previous=areaSelectionPath[areaSelectionPath.length-1];
      if(!previous||Math.hypot(end[0]-previous[0],end[1]-previous[1])>1)polygon=[...areaSelectionPath,end];
    }
    clearAreaSelection();
    if(cancelled||polygon.length<3){draw();return true;}
    const rect=canvas.getBoundingClientRect(),width=canvas.clientWidth||rect.width||960,height=canvas.clientHeight||rect.height||330;
    const selected=window.Scan2CADViewerPicking.pickProjectedPointsInPolygon(points,point=>{
      return projectToCanvas(point,width,height);
    },polygon,areaSelectionLimit,8);
    callback(selected);draw();return true;
  }
  function startAreaSelection(mode,callback,limit=256){
    if(!['rectangle','lasso'].includes(mode)||typeof callback!=='function'||!points.length||!layerVisibility.scan||
       !Number.isSafeInteger(limit)||limit<1||limit>512)return false;
    clearAreaSelection();window.scan2cadViewer?.cancelPointSelection();caliperMode=false;
    areaSelectionMode=mode;areaSelectionCallback=callback;areaSelectionLimit=limit;draw();return true;
  }
  function cancelAreaSelection(){clearAreaSelection();draw();}

  canvas.addEventListener('click',e=>{
    if(cadFeaturePickCallback){
      if(pointerMoved)return;
      const rect=canvas.getBoundingClientRect(),width=canvas.clientWidth||rect.width||960,height=canvas.clientHeight||rect.height||330;
      const project=point=>projectToCanvas(point,width,height),x=e.clientX-rect.left,y=e.clientY-rect.top;
      let picked=layerVisibility.cad?window.Scan2CADViewerPicking.pickProjectedBoundTriangle(cadTriangles,cadFaceBindings,project,x,y):null;
      let sourceKind='CAD_FACE';
      if(layerVisibility.scan&&scanFrameId&&scanFrameId===cadFrameId&&scanUnits==='mm'&&cadUnits==='mm'&&
         Number.isFinite(scanSamplingResolution)&&scanSamplingResolution>0&&Number.isFinite(cadSamplingResolution)&&cadSamplingResolution>0){
        const scanPoint=window.Scan2CADViewerPicking.pickProjectedPoint(points,project,x,y,12);
        if(scanPoint){
          const [scanX,scanY]=project(scanPoint),scanSurface=window.Scan2CADViewerPicking.pickProjectedBoundTriangle(cadTriangles,cadFaceBindings,project,scanX,scanY);
          const tolerance=Math.max(scanSamplingResolution,cadSamplingResolution)*3;
          if(scanSurface&&Math.hypot(...scanPoint.map((value,index)=>value-scanSurface.point[index]))<=tolerance){picked=scanSurface;sourceKind='SCAN_POINT';}
        }
      }
      if(!picked){status.textContent='Na této viditelné ploše ani v odpovídajícím bodu skenu není jednoznačná vazba na upravitelný parametr.';return;}
      const callback=cadFeaturePickCallback;selectCadFeature(picked.binding.feature_id);
      const keepSelecting=callback({...picked.binding,face_index:picked.face_index,source_kind:sourceKind})===true;
      if(!keepSelecting)cadFeaturePickCallback=null;draw();return;
    }
    if(pickCallback){
      if(pointerMoved)return;
      if(!layerVisibility.scan){status.textContent='Sken je skrytý; zapněte vrstvu skenu pro výběr bodu.';return;}
      const rect=canvas.getBoundingClientRect(),width=canvas.clientWidth||rect.width||960,height=canvas.clientHeight||rect.height||330;
      const picked=window.Scan2CADViewerPicking.pickProjectedPoint(points,p=>{
        return projectToCanvas(p,width,height);
      },e.clientX-rect.left,e.clientY-rect.top,12);
      if(!picked){status.textContent='Žádný bod nebyl poblíž. Klikněte blíže ke skenu.';return;}
      selectedPoint=[...picked];
      if(gl&&selectionBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,selectionBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(selectedPoint),gl.STATIC_DRAW);}
      const callback=pickCallback;const keepSelecting=callback([...picked])===true;
      if(!keepSelecting)pickCallback=null;draw();return;
    }
    if(!caliperMode)return;
    const picked=pickPoint(e.clientX,e.clientY);
    if(!picked)return;
    caliperPoints.push(picked);
    if(caliperPoints.length===1){
      status.textContent='První bod vybrán. Klikněte na druhý bod pro odhad vzdálenosti.';
    }else if(caliperPoints.length>=2){
      const [first,second]=caliperPoints;
      const p1=first.point,p2=second.point;
      const d=Math.hypot(p1[0]-p2[0],p1[1]-p2[1],p1[2]-p2[2]);
      const dx=Math.abs(p1[0]-p2[0]),dy=Math.abs(p1[1]-p2[1]),dz=Math.abs(p1[2]-p2[2]);
      const units=first.units;
      const sampling=[first.sampling_resolution_mm,second.sampling_resolution_mm].filter(Number.isFinite);
      const resolution=sampling.length?` · odhad rozlišení vzorku ~${Math.max(...sampling).toFixed(3)} mm`:' · rozlišení vzorku neznámé';
      status.textContent=window.Scan2CADCleaningUnits.formatCaliperResult(d,[dx,dy,dz],units)+
        ` · zdroj ${first.source_kind} → ${second.source_kind}${resolution}`;
      caliperPoints=[];
    }
  });

 document.getElementById('scan-view-reset')?.addEventListener('click',()=>{yaw=.65;pitch=.38;zoom=1;draw()});
 window.scan2cadViewer={setPreview,setCadPreview,setProposalPreview,setUncertaintyPreview,setBoundaryPreview,setAxisGizmo,setFixtureComparison,showFixtureComparison,setSymmetryHeatmap,clearSymmetryHeatmap,setDeviationHeatmap,setDeviationAvailable,clearDeviationHeatmap,
   startCadFeatureSelection(callback){
     if(!gl||cadFaceBindings.length!==cadTriangles.length||!cadFaceBindings.some(Boolean)||typeof callback!=='function')return false;
     pickCallback=null;caliperMode=false;cadFeaturePickCallback=callback;selectedCadFaceIndex=null;selectedCadFeatureId=null;featureScanPoints=[];draw();return true;
   },
   cancelCadFeatureSelection(){cadFeaturePickCallback=null;selectedCadFaceIndex=null;selectedCadFeatureId=null;featureScanPoints=[];draw();},
   selectCadFeature,
   getFeatureScanSelectionCount(){return featureScanPoints.length;},
   startAreaSelection,cancelAreaSelection,
 setProtectedRegions(regions){
   if(!Array.isArray(regions)||regions.length>32||regions.some(r=>!Array.isArray(r.center)||r.center.length!==3||!r.center.every(Number.isFinite)||!Number.isFinite(r.radius)||r.radius<=0))throw Error('Neplatné chráněné oblasti');
   protectedRegions=regions.map(r=>({center:[...r.center],radius:r.radius}));draw();
 },
   setGeometryEvidence(record){
   if(record===null||record===undefined){geometryEvidence=null;draw();return}
   if(record.schema_version!==1||!Array.isArray(record.observed_regions)||!Array.isArray(record.inferred_regions)||!Array.isArray(record.unknown_regions)||!Array.isArray(record.completed_regions))throw Error('Neplatné důkazy geometrie');
   if(record.observed_regions.some(region=>
    !(Number.isSafeInteger(region?.triangle_count)&&region.triangle_count>=0)&&
    !(Number.isSafeInteger(region?.point_count)&&region.point_count>0)))throw Error('Neplatné důkazy geometrie');
   geometryEvidence={observed_regions:record.observed_regions.map(region=>({triangle_count:region.triangle_count||0,point_count:region.point_count||0})),
    inferred_regions:record.inferred_regions.map(()=>({})),unknown_regions:record.unknown_regions.map(()=>({})),completed_regions:record.completed_regions.map(()=>({}))};draw();
  },
  setUnknownRegions(regions){
   if(!Array.isArray(regions)||regions.length>32)throw Error('Neplatné neznámé oblasti');
   unknownRegionCount=regions.length;
   unknownRegions=regions.filter(region=>{
     const hasMin=Array.isArray(region?.min),hasMax=Array.isArray(region?.max);
     if(!hasMin&&!hasMax)return false;
     if(!hasMin||!hasMax)throw Error('Neplatná neznámá oblast');
     return true;
   }).map(region=>{
     window.Scan2CADUnknownRegionGeometry.boxEdges(region);
     return {min:[...region.min],max:[...region.max],reason:typeof region.reason==='string'?region.reason:''};
   });draw();
 },
  setObservedOpenBoundaries(regions){
   if(!Array.isArray(regions)||regions.length>32)throw Error('Neplatné hranice skenu');
   observedOpenBoundaries=regions.map(region=>{
     window.Scan2CADUnknownRegionGeometry.boxEdges(region);
     if(!Number.isSafeInteger(region.edge_count)||region.edge_count<1)throw Error('Neplatné hranice skenu');
     return {min:[...region.min],max:[...region.max],edge_count:region.edge_count};
   });draw();
  },
 startPointSelection(callback){if(!points.length||typeof callback!=='function')return false;caliperMode=false;caliperPoints=[];if(caliperBtn){caliperBtn.classList.remove('is-active');caliperBtn.textContent='Měřit vzdálenost';}pickCallback=callback;status.textContent='Klikněte na bod skenu. Vybraný bod je pouze vzorek; ověřte jeho polohu.';return true},
 startMultiPointSelection(callback){if(typeof callback!=='function')return false;return this.startPointSelection(point=>callback(point)===false?false:true)},
 cancelPointSelection(){pickCallback=null;selectedPoint=null;draw()},
  clearAxisGizmo(){axisGizmo=null;axisGizmoMove=null;clearSymmetryHeatmap();draw()},clearProposalPreview(message){if(fixtureComparison)showFixtureComparison('before');proposalPoints=[];uncertaintyPoints=[];fixtureComparison=null;status.textContent=message||'Návrh odstraněn; původní sken zůstává zachován.';draw()},clear(){clearSymmetryHeatmap();clearDeviationHeatmap();points=[];cadPoints=[];proposalPoints=[];uncertaintyPoints=[];unknownRegions=[];unknownRegionCount=0;observedOpenBoundaries=[];geometryEvidence=null;protectedRegions=[];pickCallback=null;selectedPoint=null;fixtureComparison=null;axisGizmo=null;axisGizmoMove=null;status.textContent='Náhled skenu není načten.';draw()},get scanUnits(){return scanUnits},get scanSamplingResolution(){return scanSamplingResolution},get symmetryAxis(){return axisGizmo?{origin:[...axisGizmo.origin],direction:[...axisGizmo.direction],gizmo:axisGizmo.gizmo,directions:axisGizmo.directions?.map(v=>[...v])||null}:null},get displayedCount(){return points.length},get cadCount(){return cadPoints.length},get proposalCount(){return proposalPoints.length},get uncertaintyCount(){return uncertaintyPoints.length},get unknownRegionCount(){return unknownRegionCount}};
 draw();
})();
