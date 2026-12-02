// Localized presentation uses the same service as the desktop shell.
(function(){
const { t, localizedError, getLocale, getIntlLocale, onLocaleChange, bindText, appendText, bindAttribute, bindMarkup, translatedOption, setupLocalization } = typeof module === 'object' && module.exports
  ? require('./app/i18n-core.js') : globalThis.Scan2CADI18n;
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
 const coverageDetails=document.getElementById('viewer-geometry-details');
 const coverageNote=document.getElementById('viewer-geometry-note');
 const coverageCounts=document.getElementById('viewer-geometry-counts');
 let displayedCoverage=null,coverageNoteKey='';
 const caliperOverlay=document.getElementById('scan-caliper-overlay');
 const triadOverlay=document.getElementById('scan-triad-overlay');
 const layerVisibility={scan:true,cad:true,proposal:true,uncertainty:true,unknown:true,protected:true,axis:true};
 const layerControls=[...document.querySelectorAll('[data-view-layer]')];
 const previewModeControls=[...document.querySelectorAll('[data-view-mode]')];
 const fitViewBtn=document.getElementById('scan-view-reset');
 const caliperBtn=document.getElementById('caliper-toggle');
 let protectedRegions=[],unknownRegions=[],unknownRegionCount=0,observedOpenBoundaries=[],geometryEvidence=null;
 let points=[],cadPoints=[],proposalPoints=[],uncertaintyPoints=[],center=[0,0,0],extent=1,yaw=.65,pitch=.38,zoom=1;
 let scanPreviewCaption=null,cadPreviewCaption=null;
 let scanUnits='source_units',cadUnits='source_units';
 let scanSourceKind='SCAN_POINT_CLOUD',cadSourceKind='CAD_PREVIEW';
 let scanSamplingResolution=null,cadSamplingResolution=null,scanFrameId=null,cadFrameId=null;
 let symmetryHeatmap=null,deviationHeatmap=null,symmetryHeatmapEnabled=false;
 const heatmapModeSelect=document.getElementById('viewer-heatmap-mode');
 const heatmapLegend=document.getElementById('viewer-heatmap-legend');
 const heatmapBuffers=[];
 let axisGizmo=null,axisGizmoMove=null,axisPointer=null;
 let caliperMode=false,caliperPoints=[],lastCaliperMeasurement=null;
 let dragging=false,last=null,pointerStart=null,pointerMoved=false;
 let pickCallback=null,selectedPoint=null,fixtureComparison=null;
 let areaSelectionCallback=null,areaSelectionMode='',areaSelectionStart=null,areaSelectionPointerId=null,areaSelectionPath=[],areaSelectionLimit=256;
  let gl=null,software=null,contextLost=false,statusBeforeContextLoss='',program=null,buffer=null,cadBuffer=null,cadSurfaceBuffer=null,cadIndexBuffer=null,proposalBuffer=null,uncertaintyBuffer=null,selectionBuffer=null,cadFeatureSelectionBuffer=null,featureScanBuffer=null,ghostBuffer=null,ghostLines=[],u={};
  const contextLossMessage=()=>(t("viewer.module.3d.graphics.connection.lost.waiting.for.recovery"));
 let cadMeshVertices=[],cadMeshFaces=[],cadTriangles=[],cadFaceBindings=[],selectedCadFaceIndex=null,selectedCadFeatureId=null,cadFeaturePickCallback=null,featureScanPoints=[];
 let cachedFeatureId=null,cachedFeatureFaces=null,cachedFeatureBuffer=null,cachedFeatureCount=0;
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
     buffer=gl.createBuffer();cadBuffer=gl.createBuffer();cadSurfaceBuffer=gl.createBuffer();cadIndexBuffer=gl.createBuffer();proposalBuffer=gl.createBuffer();uncertaintyBuffer=gl.createBuffer();selectionBuffer=gl.createBuffer();cadFeatureSelectionBuffer=gl.createBuffer();featureScanBuffer=gl.createBuffer();ghostBuffer=gl.createBuffer();
     heatmapBuffers.length=0;while(heatmapBuffers.length<6)heatmapBuffers.push(gl.createBuffer());
     u.center=gl.getUniformLocation(program,'u_center');
     u.scale=gl.getUniformLocation(program,'u_scale');u.yaw=gl.getUniformLocation(program,'u_yaw');
     u.pitch=gl.getUniformLocation(program,'u_pitch');u.zoom=gl.getUniformLocation(program,'u_zoom');
     u.pointSize=gl.getUniformLocation(program,'u_point_size');
     u.aspect=gl.getUniformLocation(program,'u_aspect');
     u.color=gl.getUniformLocation(program,'u_color');
     u.surfaceMode=gl.getUniformLocation(program,'u_surface_mode');
      return true;
    }catch(error){bindText(status,()=>t("copy.the.3d.shader.could.not.be.initialized")+String(error));gl=null;return false;}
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
   const project=window.Scan2CADCameraProjection?.createProjector?.(currentCamera(),width,height);
   protectedOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   protectedOverlay.classList.add('is-visible');
   for(const region of protectedRegions){
     for(const ring of region.rings){
       const line=document.createElementNS('http://www.w3.org/2000/svg','polyline');
       const projected=[];
       for(const point of ring)projected.push((project?project(point):projectToCanvas(point,width,height)).join(','));
       line.setAttribute('points',projected.join(' '));protectedOverlay.appendChild(line);
     }
   }
 }
 function renderUnknownRegions(){
   if(!unknownOverlay)return;
   unknownOverlay.replaceChildren();
   const visible=Boolean(layerVisibility.unknown&&(unknownRegionCount||observedOpenBoundaries.length||geometryEvidence)&&
     (points.length||cadPoints.length||cadMeshFaces.length));
   if(coverageDetails&&coverageDetails.hidden===visible)coverageDetails.hidden=!visible;
   if(!visible){
     unknownOverlay.classList.remove('is-visible');return;
   }
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   unknownOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   unknownOverlay.classList.add('is-visible');
   if(coverageCounts&&displayedCoverage!==geometryEvidence){
     displayedCoverage=geometryEvidence;
     coverageCounts.hidden=!geometryEvidence;
     if(geometryEvidence){
       const evidence=geometryEvidence;
       const observedPoints=evidence.observed_regions.reduce((sum,region)=>sum+(region.point_count||0),0);
       const observedTriangles=evidence.observed_regions.reduce((sum,region)=>sum+(region.triangle_count||0),0);
       bindText(coverageCounts,()=>t("viewer.renderUnknownRegions.observed.estimated.unknown.occluded.undetermined.added",{
         p1:observedPoints?t("app.describeIntake.points",{p1:observedPoints}):t("app.uploadScanFile.triangles",{p1:observedTriangles}),
         p2:evidence.inferred_regions.length,p3:evidence.unknown_regions.length,p4:evidence.completed_regions.length,
       }));
     }
   }
   const noteKey=observedOpenBoundaries.length?'viewer.renderUnknownRegions.edges.mark.the.end.of.the.observed.scan'
     :unknownRegions.length?'viewer.renderUnknownRegions.approximate.boundary.of.an.area.without.reliable.data'
     :unknownRegionCount?'viewer.renderUnknownRegions.unknown.surface.its.boundary.has.not.been.determined':'';
   if(coverageNote&&coverageNoteKey!==noteKey){
     coverageNoteKey=noteKey;
     coverageNote.hidden=!noteKey;
     if(noteKey)bindText(coverageNote,noteKey);
   }
   for(const region of unknownRegions){
     const group=document.createElementNS('http://www.w3.org/2000/svg','g');
     const title=document.createElementNS('http://www.w3.org/2000/svg','title');
     bindText(title,()=>t("viewer.renderUnknownRegions.approximate.boundary.of.an.area.without.reliable.data"));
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
     bindText(title,()=>t("viewer.renderUnknownRegions.observed.scan.boundary.edges.the.surface.beyond.the",{p1:boundary.edge_count}));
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
 function renderCaliperOverlay(){
   if(!caliperOverlay)return;
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   caliperOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   caliperOverlay.replaceChildren();
   if(!caliperMode&&!lastCaliperMeasurement){caliperOverlay.classList.remove('is-visible');return;}
   caliperOverlay.classList.add('is-visible');
   if(caliperPoints.length===1){
     const p1=caliperPoints[0].point;
     const [x1,y1]=projectToCanvas(p1,width,height);
     if(Number.isFinite(x1)&&Number.isFinite(y1)){
       const ring=document.createElementNS('http://www.w3.org/2000/svg','circle');
       ring.setAttribute('cx',String(x1));ring.setAttribute('cy',String(y1));
       ring.setAttribute('r','8');ring.setAttribute('fill','none');
       ring.setAttribute('stroke','#38bdf8');ring.setAttribute('stroke-width','2');
       ring.setAttribute('stroke-dasharray','3 2');
       caliperOverlay.appendChild(ring);
       const dot=document.createElementNS('http://www.w3.org/2000/svg','circle');
       dot.setAttribute('cx',String(x1));dot.setAttribute('cy',String(y1));
       dot.setAttribute('r','4');dot.setAttribute('fill','#38bdf8');
       caliperOverlay.appendChild(dot);
       const label=document.createElementNS('http://www.w3.org/2000/svg','text');
       label.setAttribute('x',String(x1+12));label.setAttribute('y',String(y1-8));
       label.setAttribute('fill','#38bdf8');label.setAttribute('font-size','11');
       label.setAttribute('font-weight','bold');
       bindText(label,()=>t("copy.point.1"));
       caliperOverlay.appendChild(label);
     }
   }else if(lastCaliperMeasurement){
     const [x1,y1]=projectToCanvas(lastCaliperMeasurement.p1,width,height);
     const [x2,y2]=projectToCanvas(lastCaliperMeasurement.p2,width,height);
     if(Number.isFinite(x1)&&Number.isFinite(y1)&&Number.isFinite(x2)&&Number.isFinite(y2)){
       const line=document.createElementNS('http://www.w3.org/2000/svg','line');
       line.setAttribute('x1',String(x1));line.setAttribute('y1',String(y1));
       line.setAttribute('x2',String(x2));line.setAttribute('y2',String(y2));
       line.setAttribute('stroke','#38bdf8');line.setAttribute('stroke-width','2');
       line.setAttribute('stroke-dasharray','4 2');
       caliperOverlay.appendChild(line);
       for(const [x,y] of [[x1,y1],[x2,y2]]){
         const dot=document.createElementNS('http://www.w3.org/2000/svg','circle');
         dot.setAttribute('cx',String(x));dot.setAttribute('cy',String(y));
         dot.setAttribute('r','4');dot.setAttribute('fill','#38bdf8');
         caliperOverlay.appendChild(dot);
       }
       const mx=(x1+x2)/2,my=(y1+y2)/2;
       const textStr=`${lastCaliperMeasurement.distance.toFixed(2)} mm`;
       const badgeWidth=textStr.length*7+14;
       const rect=document.createElementNS('http://www.w3.org/2000/svg','rect');
       rect.setAttribute('x',String(mx-badgeWidth/2));rect.setAttribute('y',String(my-18));
       rect.setAttribute('width',String(badgeWidth));rect.setAttribute('height','18');
       rect.setAttribute('rx','4');rect.setAttribute('fill','rgba(15,23,42,0.9)');
       rect.setAttribute('stroke','#38bdf8');rect.setAttribute('stroke-width','1');
       caliperOverlay.appendChild(rect);
       const text=document.createElementNS('http://www.w3.org/2000/svg','text');
       text.setAttribute('x',String(mx));text.setAttribute('y',String(my-5));
       text.setAttribute('fill','#f8fafc');text.setAttribute('font-size','11');
       text.setAttribute('font-weight','bold');text.setAttribute('text-anchor','middle');
       bindText(text,()=>textStr);
       caliperOverlay.appendChild(text);
     }
   }
 }
 function renderTriadOverlay(){
   if(!triadOverlay)return;
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   triadOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   triadOverlay.classList.add('is-visible');
   triadOverlay.replaceChildren();
   const cx=45,cy=height-45,L=28;
   const ax=Math.cos(yaw),az=-Math.sin(yaw);
   const ay=Math.sin(pitch)*Math.sin(yaw);
   const dx_x=ax*L,dy_x=-ay*L,depth_x=-Math.cos(pitch)*az;

   const ay_y=Math.cos(pitch);
   const dx_y=0,dy_y=-ay_y*L,depth_y=Math.sin(pitch);

   const bx=Math.sin(yaw),bz=Math.cos(yaw);
   const by=-Math.sin(pitch)*bz;
   const dx_z=bx*L,dy_z=-by*L,depth_z=Math.cos(pitch)*bz;

   const axes=[
     {name:'X',color:'#ef4444',dx:dx_x,dy:dy_x,depth:depth_x},
     {name:'Y',color:'#22c55e',dx:dx_y,dy:dy_y,depth:depth_y},
     {name:'Z',color:'#38bdf8',dx:dx_z,dy:dy_z,depth:depth_z}
   ];
   axes.sort((a,b)=>a.depth-b.depth);

   const centerDot=document.createElementNS('http://www.w3.org/2000/svg','circle');
   centerDot.setAttribute('cx',String(cx));centerDot.setAttribute('cy',String(cy));
   centerDot.setAttribute('r','3');centerDot.setAttribute('fill','#94a3b8');
   triadOverlay.appendChild(centerDot);

   for(const axis of axes){
     const line=document.createElementNS('http://www.w3.org/2000/svg','line');
     line.setAttribute('x1',String(cx));line.setAttribute('y1',String(cy));
     line.setAttribute('x2',String(cx+axis.dx));line.setAttribute('y2',String(cy+axis.dy));
     line.setAttribute('stroke',axis.color);line.setAttribute('stroke-width','2.5');
     line.setAttribute('stroke-linecap','round');
     triadOverlay.appendChild(line);

     const head=document.createElementNS('http://www.w3.org/2000/svg','circle');
     head.setAttribute('cx',String(cx+axis.dx));head.setAttribute('cy',String(cy+axis.dy));
     head.setAttribute('r','2.5');head.setAttribute('fill',axis.color);
     triadOverlay.appendChild(head);

     const text=document.createElementNS('http://www.w3.org/2000/svg','text');
     text.setAttribute('x',String(cx+axis.dx*1.35));text.setAttribute('y',String(cy+axis.dy*1.35+3));
     text.setAttribute('fill',axis.color);text.setAttribute('font-size','10');
     text.setAttribute('font-weight','bold');text.setAttribute('text-anchor','middle');
     bindText(text,()=>axis.name);
     triadOverlay.appendChild(text);
   }
 }
 function syncLayerControls(){
   const available={scan:points.length>0,cad:cadPoints.length>0||cadMeshFaces.length>0,proposal:proposalPoints.length>0,
     uncertainty:uncertaintyPoints.length>0,unknown:unknownRegionCount>0,
     protected:protectedRegions.length>0,axis:Boolean(axisGizmo)};
   for(const control of layerControls){
     const layer=control.dataset.viewLayer;
     if(!Object.prototype.hasOwnProperty.call(layerVisibility,layer))continue;
     control.checked=layerVisibility[layer];
     control.disabled=!available[layer];
   }
   const scanVisible=available.scan&&layerVisibility.scan;
   const modelVisible=available.cad&&layerVisibility.cad;
   const canFit=available.scan||available.cad;
   const canMeasure=Boolean(scanVisible||modelVisible);
   if(fitViewBtn&&fitViewBtn.disabled===canFit)fitViewBtn.disabled=!canFit;
   if(caliperBtn&&caliperBtn.disabled===canMeasure)caliperBtn.disabled=!canMeasure;
   if(!canMeasure&&caliperMode)setCaliperMode(false);
   for(const control of previewModeControls){
     const mode=control.dataset.viewMode;
     const availableForMode=mode==='scan'?available.scan:mode==='model'?available.cad:available.scan&&available.cad;
     const selected=mode==='scan'?scanVisible&&!modelVisible:mode==='model'?modelVisible&&!scanVisible:scanVisible&&modelVisible;
     control.disabled=!availableForMode;
     control.setAttribute('aria-pressed',String(Boolean(selected)));
     if(availableForMode)control.removeAttribute('title');
     else control.setAttribute('title',t(mode==='scan'?'viewer.needScanPreview':mode==='model'?'viewer.needModelPreview':'viewer.needBothPreviews'));
   }
 }
 function setPreviewMode(mode){
   if(!['scan','model','compare'].includes(mode))return false;
   if((mode!=='model'&&!points.length)||(mode!=='scan'&&!cadPoints.length&&!cadMeshFaces.length))return false;
   // These buttons only display already loaded layers. They never fetch data or
   // alter measurements, evidence overlays, the camera, or a saved model.
   layerVisibility.scan=mode!=='model';
   layerVisibility.cad=mode!=='scan';
   updatePreviewCaption();
   draw();
   return true;
 }
 function updatePreviewCaption(){
   const modelVisible=layerVisibility.cad&&(cadPoints.length>0||cadMeshFaces.length>0);
   const scanVisible=layerVisibility.scan&&points.length>0;
   const caption=modelVisible&&cadPreviewCaption?cadPreviewCaption:scanVisible&&scanPreviewCaption?scanPreviewCaption:
     ()=>t(points.length||cadPoints.length||cadMeshFaces.length?'viewer.noPrimaryLayers':'viewer.clear.no.scan.preview.loaded');
   if(contextLost){statusBeforeContextLoss=caption();return;}
   bindText(status,caption);
 }
 for(const control of previewModeControls){
   control.addEventListener('click',()=>setPreviewMode(control.dataset.viewMode));
 }
 onLocaleChange(syncLayerControls);
 window.addEventListener('DOMContentLoaded',syncLayerControls);
 for(const control of layerControls){
   const layer=control.dataset.viewLayer;
   if(!Object.prototype.hasOwnProperty.call(layerVisibility,layer))continue;
   layerVisibility[layer]=control.checked;
   control.addEventListener('change',()=>{
     layerVisibility[layer]=control.checked;
     if(layer==='scan'||layer==='cad')updatePreviewCaption();
     draw();
   });
 }
 function packHeatmapPoints(group){
   const values=new Float32Array(group.length*3);
   for(let i=0;i<group.length;i++){
     const point=group[i];
     if(!(i in group)||!Array.isArray(point)||point.length!==3||!(0 in point)||!(1 in point)||!(2 in point))
       return new Float32Array(group.flat());
     const offset=i*3;
     values[offset]=point[0];values[offset+1]=point[1];values[offset+2]=point[2];
   }
   return values;
 }
 function draw(){
   syncLayerControls();
   const w=canvas.clientWidth||640,h=canvas.clientHeight||340;
   const dpr=Math.min(2,window.devicePixelRatio||1);
   if(canvas.width!==Math.ceil(w*dpr)||canvas.height!==Math.ceil(h*dpr)){
     canvas.width=Math.ceil(w*dpr);canvas.height=Math.ceil(h*dpr);
   }
    if(gl&&program&&!contextLost){
     gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(.075,.114,.169,1);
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
         gl.bufferData(gl.ARRAY_BUFFER,packHeatmapPoints(group),gl.DYNAMIC_DRAW);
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
         if(cachedFeatureId!==selectedCadFeatureId||cachedFeatureFaces!==cadMeshFaces||cachedFeatureBuffer!==cadFeatureSelectionBuffer){
           const featureTriangles=cadMeshFaces.filter((_,index)=>cadFaceBindings[index]?.feature_id===selectedCadFeatureId);
           if(featureTriangles.length){
             gl.bindBuffer(gl.ARRAY_BUFFER,cadFeatureSelectionBuffer);
             gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(featureTriangles.flatMap(face=>face.flatMap(i=>cadMeshVertices[i]))),gl.DYNAMIC_DRAW);
           }
           cachedFeatureId=selectedCadFeatureId;cachedFeatureFaces=cadMeshFaces;cachedFeatureBuffer=cadFeatureSelectionBuffer;
           cachedFeatureCount=featureTriangles.length;
         }
         if(cachedFeatureCount){
           gl.uniform3f(u.color,1.0,0.55,0.12);gl.uniform1i(u.surfaceMode,1);
           gl.bindBuffer(gl.ARRAY_BUFFER,cadFeatureSelectionBuffer);
           gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.TRIANGLES,0,cachedFeatureCount*3);gl.uniform1i(u.surfaceMode,0);
         }
       }else if(selectedCadFaceIndex!==null&&cadFeatureSelectionBuffer){
         cachedFeatureId=null;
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
     if(ghostLines.length>0&&ghostBuffer){
       gl.uniform1f(u.pointSize,2.0);
       gl.uniform3f(u.color,0.22,0.88,1.0);
       gl.bindBuffer(gl.ARRAY_BUFFER,ghostBuffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);
       gl.drawArrays(gl.LINES,0,ghostLines.length/3);
     }
   }else if(software){
     software.fillStyle='#161c1d';software.fillRect(0,0,canvas.width,canvas.height);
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
     if(ghostLines.length>0){
       software.strokeStyle='#38bdf8';software.lineWidth=2;
       for(let i=0;i<ghostLines.length;i+=6){
         const p1=projectToCanvas([ghostLines[i],ghostLines[i+1],ghostLines[i+2]],canvas.width,canvas.height);
         const p2=projectToCanvas([ghostLines[i+3],ghostLines[i+4],ghostLines[i+5]],canvas.width,canvas.height);
         if(Number.isFinite(p1[0])&&Number.isFinite(p2[0])){
           software.beginPath();software.moveTo(p1[0],p1[1]);software.lineTo(p2[0],p2[1]);software.stroke();
         }
       }
     }
   }
   renderProtectedRegions();renderUnknownRegions();renderAxisOverlay();renderCaliperOverlay();renderTriadOverlay();
 }
 function setPreview(data){
   if(data.status!=='PREVIEW_ONLY'||!Array.isArray(data.display_points)||data.display_points.length>5000)
     throw localizedError(()=>(t("viewer.setPreview.invalid.preview.proposal")));
   const clean=data.display_points.map(p=>{if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw localizedError(()=>(t("viewer.setPreview.invalid.3d.points")));return p;});
   points=clean;
   layerVisibility.scan=true;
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
   let badge=()=>(t("viewer.setPreview.sampled.preview"));
   if(data.representation==='RAW'||data.source_kind==='ORIGINAL_RAW'||(data.total_sampled_surface_points&&points.length>=data.total_sampled_surface_points)){
     badge = ()=>(t("viewer.setPreview.original.scan"));
   }else if(data.source_kind==='MERGED_MULTISCAN'||data.representation==='MERGED_MULTISCAN'||(data.representation==='SAMPLED_POINT_CLOUD'&&data.origin_workflow==='MULTISCAN')){
     badge = ()=>(t("viewer.setPreview.merged.scans"));
   }else if(data.total_sampled_surface_points>points.length){
     badge = ()=>(t("viewer.setPreview.sampled.preview.k",{p1:Math.round(points.length/1000)}));
   }
   const isSampled=Number(data.total_sampled_surface_points)>points.length;
   const warningText=()=>(isSampled?t("viewer.setPreview.a.reduced.preview.keeps.interaction.smooth.measurements.use"):'');
   scanPreviewCaption=()=>t("viewer.setPreview.scan.preview.of.points.approximate.dimensions",{p1:badge(),p2:points.length,p3:data.total_sampled_surface_points,p4:data.bounds.extents.map(x=>Number(x).toFixed(2)).join(' × '),p5:data.units === 'mm' ? 'mm' : t("viewer.setPreview.in.scan.units"),p6:warningText()});
   updatePreviewCaption();
   draw();
   if(data.open_boundary?.edge_count>0 && Array.isArray(data.open_boundary.display_points))
     setBoundaryPreview(data.open_boundary.display_points);
 }
 const heatmapColors=['#2563eb','#06b6d4','#22c55e','#facc15','#ef4444','#9ca3af'];
 function clearSymmetryHeatmap(){
   symmetryHeatmap=null;symmetryHeatmapEnabled=false;
   if(heatmapModeSelect){heatmapModeSelect.value='scan';heatmapModeSelect.querySelector('option[value="symmetry"]')?.setAttribute('disabled','');}
   if(heatmapLegend){heatmapLegend.hidden=true;bindText(heatmapLegend,()=>'');}
   draw();
 }
 function clearDeviationHeatmap(){
   deviationHeatmap=null;
   if(heatmapModeSelect){heatmapModeSelect.value=heatmapModeSelect.value==='deviation'?'scan':heatmapModeSelect.value;heatmapModeSelect.querySelector('option[value="deviation"]')?.setAttribute('disabled','');}
   if(heatmapLegend&&heatmapModeSelect?.value==='scan'){heatmapLegend.hidden=true;bindText(heatmapLegend,()=>'');}
   draw();
 }
 function setDeviationHeatmap(data){
   if(!data||!Array.isArray(data.points)||data.points.length>5000||data.points.some(point=>!Array.isArray(point)||point.length!==3||point.some(value=>!Number.isFinite(value)))||!Array.isArray(data.groups)||data.groups.length!==5||!Number.isSafeInteger(data.totalCount)||
      !Number.isFinite(data.maxDeviationMm)||data.groups.some(group=>!Array.isArray(group)||group.length>5000||group.some(point=>!Array.isArray(point)||point.length!==3||point.some(value=>!Number.isFinite(value)))))
     throw localizedError(()=>(t("viewer.setDeviationHeatmap.invalid.ply.deviation.map")));
   deviationHeatmap=data;
   heatmapModeSelect?.querySelector('option[value="deviation"]')?.removeAttribute('disabled');
   if(heatmapModeSelect){heatmapModeSelect.value='deviation';symmetryHeatmapEnabled=false;}
   if(heatmapLegend){heatmapLegend.hidden=false;bindText(heatmapLegend,()=>t("viewer.setDeviationHeatmap.cad.scan.mm.0.to.sample.approximate.map",{p1:data.maxDeviationMm.toFixed(3),p2:data.points.length,p3:data.totalCount}));}
   draw();
 }
 function setDeviationAvailable(available){
   clearDeviationHeatmap();
   if(available)heatmapModeSelect?.querySelector('option[value="deviation"]')?.removeAttribute('disabled');
 }
 function setSymmetryHeatmap(options){
   if(scanUnits!=='mm'||!Number.isFinite(scanSamplingResolution)||scanSamplingResolution<=0)
     throw localizedError(()=>(t("viewer.setSymmetryHeatmap.a.symmetry.map.requires.confirmed.mm.scale.and")));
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
     bindText(heatmapLegend,()=>t("viewer.setSymmetryHeatmap.symmetry.mm.to.gray.unknown.compared.unknown",{p1:result.legend.minMm?.toFixed(3)??'—',p2:result.legend.maxMm?.toFixed(3)??'—',p3:result.measuredCount,p4:result.unknownCount}));
   }
   draw();return result;
 }
 heatmapModeSelect?.addEventListener('change',()=>{
   symmetryHeatmapEnabled=heatmapModeSelect.value==='symmetry'&&Boolean(symmetryHeatmap);
   if(heatmapLegend)heatmapLegend.hidden=!symmetryHeatmapEnabled;
   if(heatmapModeSelect.value==='deviation'&&deviationHeatmap&&heatmapLegend){heatmapLegend.hidden=false;bindText(heatmapLegend,()=>t("viewer.setDeviationHeatmap.cad.scan.mm.0.to.sample.approximate.map",{p1:deviationHeatmap.maxDeviationMm.toFixed(3),p2:deviationHeatmap.points.length,p3:deviationHeatmap.totalCount}));}
   window.dispatchEvent(new CustomEvent('scan2cad-heatmap-change',{detail:{mode:heatmapModeSelect.value}}));
   draw();
 });
 function setProposalPreview(data,description){
   if(!Array.isArray(data)||data.length>5000)throw localizedError(()=>(t("viewer.setProposalPreview.invalid.proposal.preview")));
   proposalPoints=data.map(p=>{if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw localizedError(()=>(t("viewer.setProposalPreview.invalid.proposal.points")));return p;});
   uncertaintyPoints=[];
   if(gl&&proposalBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,proposalBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(proposalPoints.flat()),gl.STATIC_DRAW);}
   if(proposalPoints.length){
     bindText(status,()=>(typeof description==='function'?description():description)||t("viewer.setProposalPreview.proposal.in.orange.displayed.points.original.scan.in",{p1:proposalPoints.length}));
   }else if(description){
     bindText(status,()=>typeof description==='function'?description():description);
   }
   draw();
 }
 function setUncertaintyPreview(data){
   if(!Array.isArray(data)||data.length>5000||data.some(p=>!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v))))
     throw localizedError(()=>(t("viewer.setUncertaintyPreview.invalid.uncertain.boundary.points")));
   uncertaintyPoints=data.map(p=>[...p]);
   if(gl&&uncertaintyBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,uncertaintyBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(uncertaintyPoints.flat()),gl.STATIC_DRAW);}
   draw();
 }
 function setBoundaryPreview(data){
   setProposalPreview(data);
   bindText(status,()=>data.length?t("viewer.setBoundaryPreview.orange.points.show.some.open.scan.edges.occluded"):t("viewer.setBoundaryPreview.open.edges.are.unavailable.in.the.preview"));
 }
 function setFixtureComparison(data){
   const valid=arr=>Array.isArray(arr)&&arr.length<=5000&&arr.every(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite));
   if(!data||!valid(data.display_points)||!valid(data.new_boundary_preview)||!data.display_points.length||
      (data.added_preview!==undefined&&!valid(data.added_preview)))
     throw localizedError(()=>(t("viewer.setFixtureComparison.invalid.face.preview")));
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
   bindText(status,()=>mode==='before'?t("viewer.showFixtureComparison.before.editing.scan.in.blue.proposed.change.in",{p1:uncertaintyPoints.length?t("viewer.showFixtureComparison.the.uncertain.boundary.is.yellow"):''}):
     (fixtureComparison.isMirror?t("viewer.showFixtureComparison.possible.result.scan.in.blue.estimated.added.faces"):
     t("viewer.showFixtureComparison.possible.result.sampled.remaining.faces.in.blue.new")));
   draw();return true;
 }
 function setAxisGizmo(data,onMove){
   if(!data||!Array.isArray(data.origin)||data.origin.length!==3||
      !Array.isArray(data.direction)||data.direction.length!==3||
      [...data.origin,...data.direction].some(value=>!Number.isFinite(value))||
      !['line','cross'].includes(data.gizmo))throw localizedError(()=>(t("viewer.setAxisGizmo.invalid.symmetry.axis")));
   if(data.directions!==undefined&&(!Array.isArray(data.directions)||data.directions.length!==2||
      data.directions.some(v=>!Array.isArray(v)||v.length!==3||v.some(x=>!Number.isFinite(x)))))
     throw localizedError(()=>(t("viewer.setAxisGizmo.invalid.cross.directions")));
   if(symmetryHeatmap)clearSymmetryHeatmap();
   axisGizmo={origin:[...data.origin],direction:[...data.direction],gizmo:data.gizmo,
              directions:data.directions?.map(v=>[...v])||null};
   bindAttribute(axisHandle,'aria-label',()=>data.label||t("viewer.setAxisGizmo.drag.the.symmetry.axis.center"));
   bindAttribute(axisOverlay,'aria-label',()=>data.description||t("viewer.setAxisGizmo.adjustable.symmetry.axis.in.the.scan.preview"));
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
   if(data.status!=='PREVIEW_ONLY'||(!Array.isArray(data.display_points)&&!hasMesh))throw localizedError(()=>(t("viewer.setCadPreview.invalid.cad.preview")));
   if(Array.isArray(data.display_points)&&data.display_points.length>5000)throw localizedError(()=>(t("viewer.setCadPreview.the.cad.preview.is.too.large")));
   cadMeshVertices=[];cadMeshFaces=[];cadTriangles=[];cadFaceBindings=[];selectedCadFaceIndex=null;selectedCadFeatureId=null;cadFeaturePickCallback=null;featureScanPoints=[];
   cachedFeatureId=null;cachedFeatureFaces=null;cachedFeatureBuffer=null;cachedFeatureCount=0;
   if(hasMesh){
     if(data.display_vertices.length>30000||data.display_faces.length>20000||!data.display_faces.length)
       throw localizedError(()=>(t("viewer.setCadPreview.the.cad.surface.preview.is.too.large")));
     cadMeshVertices=data.display_vertices.map(p=>{
       if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw localizedError(()=>(t("viewer.setCadPreview.invalid.cad.surface.vertices")));
       return [...p];
     });
     cadMeshFaces=data.display_faces.map(face=>{
       if(!Array.isArray(face)||face.length!==3||face.some(i=>!Number.isSafeInteger(i)||i<0||i>=cadMeshVertices.length))
         throw localizedError(()=>(t("viewer.setCadPreview.invalid.cad.surface.triangles")));
       return [...face];
     });
     cadTriangles=cadMeshFaces.map(face=>face.map(index=>cadMeshVertices[index]));
     if(Array.isArray(data.display_face_bindings)&&data.display_face_bindings.length===cadMeshFaces.length){
       cadFaceBindings=data.display_face_bindings.map(binding=>{
         if(binding===null)return null;
         if(!binding||typeof binding.parameter_key!=='string'||typeof binding.feature_id!=='string')throw localizedError(()=>(t("viewer.setCadPreview.invalid.cad.face.bindings")));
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
     if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw localizedError(()=>(t("viewer.setCadPreview.invalid.cad.preview.points")));
     return [...p];
   }):cadMeshVertices.map(p=>[...p]);
   layerVisibility.cad=true;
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
   const unitLabel=()=>(data.units === 'mm' ? 'mm' : t("ui.span.scan.units"));
   const cadBadge=()=>(t("viewer.setCadPreview.cad.candidate"));
   cadPreviewCaption=()=>cadBadge()+(points.length===0
     ? t("viewer.setCadPreview.comparison.unavailable.no.scan.is.loaded")
       : cadPoints.length===0&&cadMeshFaces.length===0
       ? t("viewer.setCadPreview.comparison.unavailable.the.model.has.no.displayable.points")
       : cadMeshFaces.length&&gl
         ? t("viewer.setCadPreview.model.surface.sampled.source.triangles",{p1:cadMeshFaces.length,p2:unitLabel()})
       : cadMeshFaces.length
         ? t("viewer.setCadPreview.3d.surface.rendering.is.unavailable.the.model.shows",{p1:unitLabel()})
         : t("viewer.setCadPreview.comparison.scan.points.blue.model.points.green",{p1:points.length,p2:cadPoints.length,p3:unitLabel()}));
   updatePreviewCaption();
   draw();
 }
 function selectCadFeature(featureId){
   if(typeof featureId!=='string'||!cadFaceBindings.some(binding=>binding?.feature_id===featureId))return false;
   selectedCadFeatureId=featureId;selectedCadFaceIndex=null;featureScanPoints=[];
   if(scanFrameId&&scanFrameId===cadFrameId&&scanUnits==='mm'&&cadUnits==='mm'&&
      Number.isFinite(scanSamplingResolution)&&scanSamplingResolution>0&&
      Number.isFinite(cadSamplingResolution)&&cadSamplingResolution>0){
     const tolerance=Math.max(scanSamplingResolution,cadSamplingResolution)*3;
     const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];
     for(let index=0;index<cadTriangles.length;index++){
       if(cadFaceBindings[index]?.feature_id!==featureId)continue;
       for(const point of cadTriangles[index])for(let axis=0;axis<3;axis++){
         min[axis]=Math.min(min[axis],point[axis]);max[axis]=Math.max(max[axis],point[axis]);
       }
     }
     // Restrict costly visibility picks to points inside this mapped feature's 3D bounds.
     const candidates=points.filter(point=>point.every((value,axis)=>value>=min[axis]-tolerance&&value<=max[axis]+tolerance));
     featureScanPoints=window.Scan2CADViewerPicking.pickProjectedFeaturePoints(candidates,cadTriangles,cadFaceBindings,
       point=>projectToCanvas(point,canvas.clientWidth||960,canvas.clientHeight||330),tolerance,featureId,true);
   }
   draw();return true;
 }
 canvas.addEventListener('pointerdown',e=>{
   cancelViewAnimation();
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
 canvas.addEventListener('wheel',e=>{if(e.ctrlKey||e.metaKey||e.altKey)return;cancelViewAnimation();e.preventDefault();zoom=Math.max(.2,Math.min(6,zoom*Math.exp(-e.deltaY*.002)));draw();},{passive:false});
 canvas.addEventListener('keydown',e=>{if(e.ctrlKey||e.metaKey||e.altKey)return;if(e.key==='ArrowLeft')yaw-=.1;
   else if(e.key==='ArrowRight')yaw+=.1;
   else if(e.key==='ArrowUp')pitch=Math.max(-1.5,pitch-.1);
   else if(e.key==='ArrowDown')pitch=Math.min(1.5,pitch+.1);
   else if(e.key==='+')zoom=Math.min(6,zoom*1.2);
   else if(e.key==='-')zoom=Math.max(.2,zoom/1.2);
   else return;cancelViewAnimation();e.preventDefault();draw();});
  function setCaliperMode(active){
    caliperMode=active;
    caliperPoints=[];
    lastCaliperMeasurement=null;
    caliperBtn?.classList.toggle('is-active',active);
    caliperBtn?.setAttribute('aria-pressed',String(active));
  }
  if(caliperBtn){
    caliperBtn.addEventListener('click',()=>{
      pickCallback=null;
      setCaliperMode(!caliperMode);
      bindText(status,()=>caliperMode?t("viewer.module.measuring.click.2.points"):t("viewer.module.measurement.finished"));
      draw();
    });
  }
  function restoreWebGL(){
    contextLost=false;
    if(!initializeWebGL()){
      contextLost=true;
      bindText(status,()=>t("viewer.restoreWebGL.3d.graphics.could.not.be.restarted.after.recovery"));
      return;
    }
    if(status.textContent===contextLossMessage())bindText(status,()=>statusBeforeContextLoss);
    const upload=(target,data)=>{gl.bindBuffer(gl.ARRAY_BUFFER,target);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(data.flat()),gl.STATIC_DRAW);};
    upload(buffer,points);upload(cadBuffer,cadPoints);upload(proposalBuffer,proposalPoints);upload(uncertaintyBuffer,uncertaintyPoints);
    if(cadMeshVertices.length&&cadMeshFaces.length){
      upload(cadSurfaceBuffer,cadMeshVertices);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,cadIndexBuffer);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint32Array(cadMeshFaces.flat()),gl.STATIC_DRAW);
    }
    if(selectedPoint)upload(selectionBuffer,[selectedPoint]);
    if(ghostLines.length&&ghostBuffer)upload(ghostBuffer,ghostLines);
    draw();
  }
  window.Scan2CADViewerLifecycle?.attachViewerLifecycle(canvas,draw,
    ()=>{contextLost=true;statusBeforeContextLoss=status.textContent;bindText(status,()=>contextLossMessage());},restoreWebGL,window);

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
    },polygon,areaSelectionLimit,8,true);
    callback(selected);draw();return true;
  }
  function startAreaSelection(mode,callback,limit=256){
    if(!['rectangle','lasso'].includes(mode)||typeof callback!=='function'||!points.length||!layerVisibility.scan||
       !Number.isSafeInteger(limit)||limit<1||limit>512)return false;
    clearAreaSelection();window.scan2cadViewer?.cancelPointSelection();setCaliperMode(false);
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
      if(!picked){bindText(status,()=>t("viewer.module.this.visible.face.or.matching.scan.point.has"));return;}
      const callback=cadFeaturePickCallback;selectCadFeature(picked.binding.feature_id);
      const keepSelecting=callback({...picked.binding,face_index:picked.face_index,source_kind:sourceKind})===true;
      if(!keepSelecting)cadFeaturePickCallback=null;draw();return;
    }
    if(pickCallback){
      if(pointerMoved)return;
      if(!layerVisibility.scan){bindText(status,()=>t("viewer.module.the.scan.is.hidden.show.its.layer.to"));return;}
      const rect=canvas.getBoundingClientRect(),width=canvas.clientWidth||rect.width||960,height=canvas.clientHeight||rect.height||330;
      const picked=window.Scan2CADViewerPicking.pickProjectedPoint(points,p=>{
        return projectToCanvas(p,width,height);
      },e.clientX-rect.left,e.clientY-rect.top,12);
      if(!picked){bindText(status,()=>t("viewer.module.no.nearby.point.found.click.closer.to.the"));return;}
      selectedPoint=[...picked];
      if(gl&&selectionBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,selectionBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(selectedPoint),gl.STATIC_DRAW);}
      const callback=pickCallback;const keepSelecting=callback([...picked])===true;
      if(!keepSelecting)pickCallback=null;draw();return;
    }
    if(!caliperMode)return;
    const picked=pickPoint(e.clientX,e.clientY);
    if(!picked)return;
    if(lastCaliperMeasurement&&caliperPoints.length===0){
      lastCaliperMeasurement=null;
    }
    caliperPoints.push(picked);
    if(caliperPoints.length===1){
      bindText(status,()=>t("viewer.module.first.point.selected.click.a.second.point.to"));
      draw();
    }else if(caliperPoints.length>=2){
      const [first,second]=caliperPoints;
      const p1=first.point,p2=second.point;
      const d=Math.hypot(p1[0]-p2[0],p1[1]-p2[1],p1[2]-p2[2]);
      const dx=Math.abs(p1[0]-p2[0]),dy=Math.abs(p1[1]-p2[1]),dz=Math.abs(p1[2]-p2[2]);
      const units=first.units;
      const sampling=[first.sampling_resolution_mm,second.sampling_resolution_mm].filter(Number.isFinite);
      const resolution=()=>(sampling.length?t("viewer.module.estimated.sampling.resolution.mm",{p1:Math.max(...sampling).toFixed(3)}):t("viewer.module.sampling.resolution.unknown"));
      bindText(status,()=>window.Scan2CADCleaningUnits.formatCaliperResult(d,[dx,dy,dz],units)+
        t("copy.source",{p1:first.source_kind,p2:second.source_kind,p3:resolution()}));
      lastCaliperMeasurement={p1,p2,distance:d,dx,dy,dz};
      caliperPoints=[];
      draw();
    }
  });

  function buildGhostWireframe(type,params){
    const lines=[];
    const p=params||{};
    if(type==='lines'||type==='LINES'){
      return Array.isArray(p.segments)?p.segments:(Array.isArray(p.lines)?p.lines:[]);
    }
    if(type==='cylinder'||type==='sleeve'){
      const r=Number(p.radius||p.outer_radius||20),h=Number(p.height||40);
      const z0=-h/2,z1=h/2,segs=24;
      for(let i=0;i<segs;i++){
        const a1=(i*2*Math.PI)/segs,a2=((i+1)*2*Math.PI)/segs;
        lines.push(r*Math.cos(a1),r*Math.sin(a1),z0, r*Math.cos(a2),r*Math.sin(a2),z0);
        lines.push(r*Math.cos(a1),r*Math.sin(a1),z1, r*Math.cos(a2),r*Math.sin(a2),z1);
      }
      for(let i=0;i<4;i++){
        const a=(i*Math.PI)/2;
        lines.push(r*Math.cos(a),r*Math.sin(a),z0, r*Math.cos(a),r*Math.sin(a),z1);
      }
      if(type==='sleeve'&&p.bore_radius){
        const br=Number(p.bore_radius);
        for(let i=0;i<segs;i++){
          const a1=(i*2*Math.PI)/segs,a2=((i+1)*2*Math.PI)/segs;
          lines.push(br*Math.cos(a1),br*Math.sin(a1),z0, br*Math.cos(a2),br*Math.sin(a2),z0);
          lines.push(br*Math.cos(a1),br*Math.sin(a1),z1, br*Math.cos(a2),br*Math.sin(a2),z1);
        }
        for(let i=0;i<4;i++){
          const a=(i*Math.PI)/2;
          lines.push(br*Math.cos(a),br*Math.sin(a),z0, br*Math.cos(a),br*Math.sin(a),z1);
        }
      }
    }else if(type==='box'){
      const lx=Number(p.length||p.x||30)/2,ly=Number(p.width||p.y||30)/2,lz=Number(p.height||p.z||20)/2;
      const edges=[
        [-lx,-ly,-lz, lx,-ly,-lz], [lx,-ly,-lz, lx,ly,-lz], [lx,ly,-lz, -lx,ly,-lz], [-lx,ly,-lz, -lx,-ly,-lz],
        [-lx,-ly,lz, lx,-ly,lz], [lx,-ly,lz, lx,ly,lz], [lx,ly,lz, -lx,ly,lz], [-lx,ly,lz, -lx,-ly,lz],
        [-lx,-ly,-lz, -lx,-ly,lz], [lx,-ly,-lz, lx,-ly,lz], [lx,ly,-lz, lx,ly,lz], [-lx,ly,-lz, -lx,ly,lz]
      ];
      for(const e of edges)lines.push(...e);
    }
    return lines;
  }
  function setGhostWireframe(spec){
    if(!spec){ghostLines=[];draw();return;}
    ghostLines=buildGhostWireframe(spec.type,spec.params);
    if(gl&&ghostBuffer){
      gl.bindBuffer(gl.ARRAY_BUFFER,ghostBuffer);
      gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(ghostLines),gl.DYNAMIC_DRAW);
    }
    draw();
  }
  function setNbvOverlay(nbvData){
    if(!nbvData){setGhostWireframe(null);return;}
    if(window.Scan2CADNbvOverlay&&typeof window.Scan2CADNbvOverlay.buildNbvLineSegments==='function'){
      try{
        const segs=window.Scan2CADNbvOverlay.buildNbvLineSegments(nbvData);
        setGhostWireframe({type:'lines',params:{segments:segs}});
      }catch(e){
        setGhostWireframe(null);
      }
    }
  }
  let viewAnimId=null;
  function cancelViewAnimation(){
    if(viewAnimId&&typeof cancelAnimationFrame==='function')cancelAnimationFrame(viewAnimId);
    viewAnimId=null;
  }
  function animateView(targetYaw,targetPitch,targetZoom=1){
    cancelViewAnimation();
    if(typeof requestAnimationFrame!=='function'){
      yaw=targetYaw;pitch=targetPitch;zoom=targetZoom;draw();return;
    }
    const startYaw=yaw,startPitch=pitch,startZoom=zoom;
    let dy=(targetYaw-startYaw)%(Math.PI*2);
    if(dy>Math.PI)dy-=Math.PI*2;
    if(dy<-Math.PI)dy+=Math.PI*2;
    const dp=targetPitch-startPitch;
    const dz=targetZoom-startZoom;
    const duration=160;
    const startTime=(typeof performance!=='undefined'&&performance.now)?performance.now():Date.now();
    function step(now){
      const t=Math.min(1,(now-startTime)/duration);
      const ease=1-Math.pow(1-t,3);
      yaw=startYaw+dy*ease;
      pitch=startPitch+dp*ease;
      zoom=startZoom+dz*ease;
      draw();
      if(t<1){
        viewAnimId=requestAnimationFrame(step);
      }else{
        viewAnimId=null;
        yaw=targetYaw;pitch=targetPitch;zoom=targetZoom;draw();
      }
    }
    viewAnimId=requestAnimationFrame(step);
  }
  function setView(name){
    let tYaw=.65,tPitch=.38,tZoom=1;
    if(name==='top'){tYaw=0;tPitch=1.55;}
    else if(name==='front'){tYaw=0;tPitch=0;}
    else if(name==='right'){tYaw=Math.PI/2;tPitch=0;}
    else if(name==='isometric'||name==='reset'){tYaw=.65;tPitch=.38;}
    animateView(tYaw,tPitch,tZoom);
  }
  function setDeviationTolerance(tolMm){
    if(!deviationHeatmap||!window.Scan2CADDeviationHeatmap?.rebinDeviation)return;
    deviationHeatmap=window.Scan2CADDeviationHeatmap.rebinDeviation(deviationHeatmap,tolMm);
    if(heatmapLegend){
      heatmapLegend.hidden=false;
      bindText(heatmapLegend,()=>t("viewer.setDeviationTolerance.cad.scan.tolerance.mm.green.within.tolerance.red",{p1:Number(tolMm).toFixed(3),p2:deviationHeatmap.points.length}));
    }
    draw();
  }
  document.querySelectorAll('[data-cad-view]').forEach(btn=>{
    btn.addEventListener('click',()=>setView(btn.dataset.cadView));
  });
  window.addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.ctrlKey||e.metaKey||e.altKey||e.isComposing)return;
    if(document.querySelector('dialog[open]'))return;
    // A focused control owns its keys. In particular, Space activates buttons
    // and disclosures instead of unexpectedly moving the 3D camera.
    if(document.activeElement?.closest('input, textarea, select, button, a[href], summary, [role="button"], [role="textbox"], [contenteditable]:not([contenteditable="false"])'))return;
    if(e.key==='0')setView('isometric');
    else if(e.key==='1')setView('top');
    else if(e.key==='2')setView('front');
    else if(e.key==='3')setView('right');
    else if(e.key===' '){e.preventDefault();setView('reset');}
  });
 function resetCadPreviewData(){
   cadPoints=[];
   cadMeshVertices=[];cadMeshFaces=[];cadTriangles=[];cadFaceBindings=[];
   cachedFeatureId=null;cachedFeatureFaces=null;cachedFeatureBuffer=null;cachedFeatureCount=0;
   selectedCadFaceIndex=null;selectedCadFeatureId=null;cadFeaturePickCallback=null;featureScanPoints=[];
   cadUnits='source_units';cadSourceKind='CAD_PREVIEW';cadFrameId=null;cadSamplingResolution=null;cadPreviewCaption=null;
 }
 function clearCadPreview(){
   resetCadPreviewData();
   unknownRegions=[];unknownRegionCount=0;observedOpenBoundaries=[];geometryEvidence=null;ghostLines=[];
   setCaliperMode(false);
   layerVisibility.scan=true;layerVisibility.cad=true;
   // The scan and its editing overlays remain usable while a different model loads.
   clearDeviationHeatmap();
   updatePreviewCaption();
   draw();
 }
 function clearPreview(){
   setGhostWireframe(null);clearSymmetryHeatmap();clearDeviationHeatmap();
   points=[];proposalPoints=[];uncertaintyPoints=[];
   resetCadPreviewData();
   unknownRegions=[];unknownRegionCount=0;observedOpenBoundaries=[];geometryEvidence=null;protectedRegions=[];
   pickCallback=null;selectedPoint=null;fixtureComparison=null;axisGizmo=null;axisGizmoMove=null;
   layerVisibility.scan=true;layerVisibility.cad=true;
   scanPreviewCaption=null;cadPreviewCaption=null;
   updatePreviewCaption();
   draw();
 }
 fitViewBtn?.addEventListener('click',()=>{yaw=.65;pitch=.38;zoom=1;draw()});
 window.scan2cadViewer={setPreview,setCadPreview,clearCadPreview,setProposalPreview,setUncertaintyPreview,setBoundaryPreview,setAxisGizmo,setFixtureComparison,showFixtureComparison,setSymmetryHeatmap,clearSymmetryHeatmap,setDeviationHeatmap,setDeviationAvailable,clearDeviationHeatmap,setGhostWireframe,clearGhostWireframe:()=>setGhostWireframe(null),setNbvOverlay,clearNbvOverlay:()=>setNbvOverlay(null),setView,setDeviationTolerance,
   startCadFeatureSelection(callback){
     if(!gl||cadFaceBindings.length!==cadTriangles.length||!cadFaceBindings.some(Boolean)||typeof callback!=='function')return false;
     pickCallback=null;setCaliperMode(false);cadFeaturePickCallback=callback;selectedCadFaceIndex=null;selectedCadFeatureId=null;featureScanPoints=[];draw();return true;
   },
   cancelCadFeatureSelection(){cadFeaturePickCallback=null;selectedCadFaceIndex=null;selectedCadFeatureId=null;featureScanPoints=[];draw();},
   selectCadFeature,
   getFeatureScanSelectionCount(){return featureScanPoints.length;},
   startAreaSelection,cancelAreaSelection,
 setProtectedRegions(regions){
   if(!Array.isArray(regions)||regions.length>32||regions.some(r=>!Array.isArray(r.center)||r.center.length!==3||!r.center.every(Number.isFinite)||!Number.isFinite(r.radius)||r.radius<=0))throw localizedError(()=>(t("viewer.setProtectedRegions.invalid.protected.regions")));
   protectedRegions=regions.map(r=>({rings:[[0,1],[0,2],[1,2]].map(([a,b])=>Array.from({length:49},(_,i)=>{
     const angle=i*2*Math.PI/48,point=[...r.center];
     point[a]+=r.radius*Math.cos(angle);point[b]+=r.radius*Math.sin(angle);
     return point;
   }))}));draw();
 },
   setGeometryEvidence(record){
   if(record===null||record===undefined){geometryEvidence=null;draw();return}
   if(record.schema_version!==1||!Array.isArray(record.observed_regions)||!Array.isArray(record.inferred_regions)||!Array.isArray(record.unknown_regions)||!Array.isArray(record.completed_regions))throw localizedError(()=>(t("viewer.setGeometryEvidence.invalid.geometry.evidence")));
   if(record.observed_regions.some(region=>
    !(Number.isSafeInteger(region?.triangle_count)&&region.triangle_count>=0)&&
    !(Number.isSafeInteger(region?.point_count)&&region.point_count>0)))throw localizedError(()=>(t("viewer.setGeometryEvidence.invalid.geometry.evidence")));
   geometryEvidence={observed_regions:record.observed_regions.map(region=>({triangle_count:region.triangle_count||0,point_count:region.point_count||0})),
    inferred_regions:record.inferred_regions.map(()=>({})),unknown_regions:record.unknown_regions.map(()=>({})),completed_regions:record.completed_regions.map(()=>({}))};draw();
  },
  setUnknownRegions(regions){
   if(!Array.isArray(regions)||regions.length>32)throw localizedError(()=>(t("viewer.setUnknownRegions.invalid.unknown.regions")));
   unknownRegionCount=regions.length;
   unknownRegions=regions.filter(region=>{
     const hasMin=Array.isArray(region?.min),hasMax=Array.isArray(region?.max);
     if(!hasMin&&!hasMax)return false;
     if(!hasMin||!hasMax)throw localizedError(()=>(t("viewer.setUnknownRegions.invalid.unknown.region")));
     return true;
   }).map(region=>{
     window.Scan2CADUnknownRegionGeometry.boxEdges(region);
     return {min:[...region.min],max:[...region.max],reason:typeof region.reason==='string'?region.reason:''};
   });draw();
 },
  setObservedOpenBoundaries(regions){
   if(!Array.isArray(regions)||regions.length>32)throw localizedError(()=>(t("viewer.setObservedOpenBoundaries.invalid.scan.boundaries")));
   observedOpenBoundaries=regions.map(region=>{
     window.Scan2CADUnknownRegionGeometry.boxEdges(region);
     if(!Number.isSafeInteger(region.edge_count)||region.edge_count<1)throw localizedError(()=>(t("viewer.setObservedOpenBoundaries.invalid.scan.boundaries")));
     return {min:[...region.min],max:[...region.max],edge_count:region.edge_count};
   });draw();
  },
 startPointSelection(callback){if(!points.length||typeof callback!=='function')return false;setCaliperMode(false);pickCallback=callback;bindText(status,()=>t("viewer.startPointSelection.click.a.scan.point.it.is.only.a"));return true},
 startMultiPointSelection(callback){if(typeof callback!=='function')return false;return this.startPointSelection(point=>callback(point)===false?false:true)},
 cancelPointSelection(){pickCallback=null;selectedPoint=null;draw()},
  clearAxisGizmo(){axisGizmo=null;axisGizmoMove=null;clearSymmetryHeatmap();draw()},clearProposalPreview(message){if(fixtureComparison)showFixtureComparison('before');proposalPoints=[];uncertaintyPoints=[];fixtureComparison=null;bindText(status,()=>(typeof message==='function'?message():message)||t("viewer.clearProposalPreview.proposal.removed.the.original.scan.is.preserved"));draw()},clear:clearPreview,get scanUnits(){return scanUnits},get scanSamplingResolution(){return scanSamplingResolution},get symmetryAxis(){return axisGizmo?{origin:[...axisGizmo.origin],direction:[...axisGizmo.direction],gizmo:axisGizmo.gizmo,directions:axisGizmo.directions?.map(v=>[...v])||null}:null},get displayedCount(){return points.length},get cadCount(){return cadPoints.length},get proposalCount(){return proposalPoints.length},get uncertaintyCount(){return uncertaintyPoints.length},get unknownRegionCount(){return unknownRegionCount}};
 draw();
})();

})();
