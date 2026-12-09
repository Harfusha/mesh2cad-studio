// Localized presentation uses the same service as the desktop shell.
(function(){
const { t, localizedError, onLocaleChange, bindText, bindAttribute } = window.Scan2CADI18n!;
// Offline native WebGL2 point-cloud and CAD surface viewer [D].
// Read-only VISUAL preview, not independent visibility/registration/measurement evidence.
(()=>{
 type Point3 = [number, number, number];
  type GhostWireframeSpec = { type: 'lines' | 'LINES'; params: { segments?: readonly number[]; lines?: readonly number[] } } | { type: 'cylinder' | 'sleeve' | 'box'; params?: Readonly<Record<string, number>> };
  function isPoint3(value: unknown): value is Point3 {
    return Array.isArray(value) && value.length === 3 && value.every((coordinate: unknown) => typeof coordinate === 'number' && Number.isFinite(coordinate));
  }
 type Triangle3 = [Point3, Point3, Point3];
 type Projection4 = [number, number, number, number];
 type DeviationHeatmap = ReturnType<NonNullable<Window['Scan2CADDeviationHeatmap']>['parseDeviationPly']>;
 type RegionBox = { min: Point3; max: Point3; reason: string };
 type OpenBoundary = { min: Point3; max: Point3; edge_count: number };
 type ProtectedRegion = { rings: readonly (readonly Point3[])[] };
 type GeometryEvidence = {
   schema_version: 1;
   observed_regions: { triangle_count?: number; point_count?: number }[];
   inferred_regions: unknown[];
   unknown_regions: unknown[];
   completed_regions: unknown[];
 };
 type SymmetryHeatmap = {
   groups: Point3[][];
   result: {
     mode: 'MIRROR_PLANE' | 'MIRROR_CROSS' | 'ROTATIONAL_AXIS';
     deviationMm: (number | null)[];
     measuredCount: number;
     unknownCount: number;
     legend: { unit: 'mm'; minMm: number | null; maxMm: number | null };
   };
 };
 type AxisGizmo = { origin: Point3; direction: Point3; gizmo: 'line' | 'cross'; directions: [Point3, Point3] | null };
 type CaliperPoint = { point: Point3; source_kind: string; sampling_resolution_mm: number | null; units: string };
 type CaliperMeasurement = { p1: Point3; p2: Point3; distance: number; dx: number; dy: number; dz: number };
 type FaceBinding = { feature_id: string; parameter_key: string; label: string } | null;
 type TriangleIndices = [number, number, number];
 type CadFeaturePick = { feature_id: string; parameter_key: string; label: string; face_index: number; source_kind: string };
 interface Uniforms {
   center: WebGLUniformLocation | null;
   scale: WebGLUniformLocation | null;
   yaw: WebGLUniformLocation | null;
   pitch: WebGLUniformLocation | null;
   zoom: WebGLUniformLocation | null;
   pointSize: WebGLUniformLocation | null;
   aspect: WebGLUniformLocation | null;
   color: WebGLUniformLocation | null;
   surfaceMode: WebGLUniformLocation | null;
 }
  const canvasElement=document.querySelector<HTMLCanvasElement>('#scan-viewport');
  const axisSegments=document.querySelector<SVGElement>('#scan-axis-segments');
  if(!canvasElement||!axisSegments)return;
  const canvas: HTMLCanvasElement=canvasElement;
 const selectionOverlay=document.getElementById('scan-selection-overlay');
 const status=document.getElementById('scan-viewport-status');
  const axisOverlay=document.querySelector<SVGSVGElement>('#scan-axis-overlay');
  const axisHandle=axisOverlay?.querySelector('[data-axis-drag-handle]') ?? null;
  const protectedOverlay=document.querySelector<SVGSVGElement>('#scan-protected-regions');
  const unknownOverlay=document.querySelector<SVGSVGElement>('#scan-unknown-regions');
 const coverageDetails=document.getElementById('viewer-geometry-details');
 const coverageNote=document.getElementById('viewer-geometry-note');
 const coverageCounts=document.getElementById('viewer-geometry-counts');
  const caliperOverlay=document.querySelector<SVGSVGElement>('#scan-caliper-overlay');
  const triadOverlay=document.querySelector<SVGSVGElement>('#scan-triad-overlay');
 const layerVisibility={scan:true,cad:true,proposal:true,uncertainty:true,unknown:true,protected:true,axis:true};
  const layerControls=[...document.querySelectorAll<HTMLInputElement>('[data-view-layer]')];
  const previewModeControls=[...document.querySelectorAll<HTMLButtonElement>('[data-view-mode]')];
  const fitViewBtn=document.querySelector<HTMLButtonElement>('#scan-view-reset');
  const caliperBtn=document.querySelector<HTMLButtonElement>('#caliper-toggle');
  let protectedRegions: ProtectedRegion[]=[];
  let unknownRegions: RegionBox[]=[];
  let unknownRegionCount=0;
  let observedOpenBoundaries: OpenBoundary[]=[];
  let geometryEvidence: GeometryEvidence | null=null;
  let points: Point3[]=[],cadPoints: Point3[]=[],proposalPoints: Point3[]=[],uncertaintyPoints: Point3[]=[],center: Point3=[0,0,0],extent=1,yaw=.65,pitch=.38,zoom=1;
  let scanPreviewCaption: (() => string) | null=null,cadPreviewCaption: (() => string) | null=null;
 let scanUnits='source_units',cadUnits='source_units';
 let scanSourceKind='SCAN_POINT_CLOUD',cadSourceKind='CAD_PREVIEW';
  let scanSamplingResolution: number | null=null,cadSamplingResolution: number | null=null,scanFrameId: string | null=null,cadFrameId: string | null=null;
  let symmetryHeatmap: SymmetryHeatmap | null=null,deviationHeatmap: DeviationHeatmap | null=null,symmetryHeatmapEnabled=false;
  const heatmapModeSelect=document.querySelector<HTMLSelectElement>('#viewer-heatmap-mode');
 const heatmapLegend=document.getElementById('viewer-heatmap-legend');
 const symmetryController=window.Scan2CADViewerSymmetryController.create({
   modeSelect:heatmapModeSelect,legend:heatmapLegend,getPoints:()=>points,getUnits:()=>scanUnits,
   getSamplingResolution:()=>scanSamplingResolution,setHeatmap:value=>{symmetryHeatmap=value},
   setEnabled:value=>{symmetryHeatmapEnabled=value},
   build:(scanPoints,options)=>window.Scan2CADSymmetryHeatmap.buildSymmetryHeatmap(scanPoints,options),
   localizedError,translate:(key,values)=>t(key,values),bindText,draw
 });
 const {clear:clearSymmetryHeatmap,set:setSymmetryHeatmap}=symmetryController;
 const deviationController=window.Scan2CADViewerDeviationController.create({
   modeSelect:heatmapModeSelect,legend:heatmapLegend,getHeatmap:()=>deviationHeatmap,
   setHeatmap:value=>{deviationHeatmap=value},setSymmetryEnabled:value=>{symmetryHeatmapEnabled=value},
   localizedError,translate:(key,values)=>t(key,values),bindText,draw,
   rebin:(heatmap,tolerance)=>window.Scan2CADDeviationHeatmap?.rebinDeviation(heatmap,tolerance)
 });
 const {clear:clearDeviationHeatmap,set:setDeviationHeatmap,setAvailable:setDeviationAvailable,
   setTolerance:setDeviationTolerance,renderLegend:renderDeviationLegend}=deviationController;
  const heatmapBuffers: WebGLBuffer[]=[];
 const fixtureComparisonController=window.Scan2CADViewerFixtureComparison.create({
   getScanPoints:()=>points,getProposalPoints:()=>proposalPoints,getUncertaintyPoints:()=>uncertaintyPoints,
   setScanPoints:value=>{points=value},setProposalPoints:value=>{proposalPoints=value},
   setUncertaintyPoints:value=>{uncertaintyPoints=value},clearSelection:()=>{selectedPoint=null;pickCallback=null},
   uploadBuffers:()=>{
     if(gl&&buffer){gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(points.flat()),gl.STATIC_DRAW)}
     if(gl&&proposalBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,proposalBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(proposalPoints.flat()),gl.STATIC_DRAW)}
     if(gl&&uncertaintyBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,uncertaintyBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(uncertaintyPoints.flat()),gl.STATIC_DRAW)}
   },
   statusElement:status,localizedError,translate:(key,values)=>t(key,values),bindText,draw
 });
 const {set:setFixtureComparison,show:showFixtureComparison,clear:clearFixtureComparison,
   has:hasFixtureComparison}=fixtureComparisonController;
  let axisGizmo: AxisGizmo | null=null;
 const axisGizmoController=window.Scan2CADViewerAxisGizmo.create({
   hasSymmetryHeatmap:()=>Boolean(symmetryHeatmap),clearSymmetryHeatmap,
   setAxisGizmo:axis=>{axisGizmo=axis},getAxisGizmo:()=>axisGizmo,
    setAxisOrigin:origin=>{if(axisGizmo)axisGizmo.origin=origin},getCamera:()=>({extent,yaw,pitch}),
   getViewport:()=>({width:canvas.clientWidth,height:canvas.clientHeight}),
    projectDepth:origin=>projection(origin)[3],axisHandle,axisOverlay,
   axisSegments,getLayerVisible:()=>layerVisibility.axis,hasGeometry:()=>Boolean(points.length||cadPoints.length),
   getExtent:()=>extent,
   buildSegments:(origin,direction,gizmo,radius,directions)=>window.Scan2CADSymmetryGizmo.buildAxisGizmoSegments(origin,direction,gizmo,radius,directions),
    projectToCanvas:(point,width,height)=>{const [x,y]=projectToCanvas(point,width,height);return [x,y]},
   createSvgLine:()=>document.createElementNS('http://www.w3.org/2000/svg','line'),
   localizedError,translate:key=>t(key),bindAttribute,draw
 });
  let caliperMode=false,caliperPoints: CaliperPoint[]=[],lastCaliperMeasurement: CaliperMeasurement | null=null;
 const caliperOverlayController=window.Scan2CADViewerCaliperOverlay.create({
   overlay:caliperOverlay,getViewport:()=>({width:canvas.clientWidth,height:canvas.clientHeight}),
   isActive:()=>caliperMode,getPoints:()=>caliperPoints,getMeasurement:()=>lastCaliperMeasurement,
    project:(point,width,height)=>{const [x,y]=projectToCanvas(point,width,height);return [x,y]},createElement:name=>document.createElementNS('http://www.w3.org/2000/svg',name),
   bindText,translate:key=>t(key)
 });
 const triadOverlayController=window.Scan2CADViewerTriadOverlay.create({
   overlay:triadOverlay,getViewport:()=>({width:canvas.clientWidth,height:canvas.clientHeight}),
   getOrientation:()=>({yaw,pitch}),createElement:name=>document.createElementNS('http://www.w3.org/2000/svg',name),bindText
 });
 const protectedRegionsRenderer=window.Scan2CADViewerProtectedRegions.create({
   overlay:protectedOverlay,getLayerVisible:()=>layerVisibility.protected,hasPoints:()=>Boolean(points.length),
   getRegions:()=>protectedRegions,getViewport:()=>({width:canvas.clientWidth,height:canvas.clientHeight}),
   setRegions:regions=>{protectedRegions=regions},
   createProjector:(width,height)=>window.Scan2CADCameraProjection?.createProjector?.(currentCamera(),width,height)||null,
   project:(point,width,height)=>projectToCanvas(point,width,height),
   createElement:()=>document.createElementNS('http://www.w3.org/2000/svg','polyline'),
   localizedError,translate:key=>t(key),draw
 });
 const unknownRegionsRenderer=window.Scan2CADViewerUnknownRegions.create({
   overlay:unknownOverlay,coverageDetails,coverageCounts,coverageNote,
   getLayerVisible:()=>layerVisibility.unknown,getUnknownRegionCount:()=>unknownRegionCount,
   getUnknownRegions:()=>unknownRegions,getObservedOpenBoundaries:()=>observedOpenBoundaries,
   getEvidence:()=>geometryEvidence,
   hasGeometry:()=>Boolean(points.length||cadPoints.length||cadMeshFaces.length),
   getViewport:()=>({width:canvas.clientWidth,height:canvas.clientHeight}),
   boxEdges:region=>window.Scan2CADUnknownRegionGeometry.boxEdges(region),
   project:(point,width,height)=>projectToCanvas(point,width,height),
   createElement:name=>document.createElementNS('http://www.w3.org/2000/svg',name),
   bindText,translate:(key,values)=>t(key,values)
 });
  let dragging=false,last: [number, number] | null=null,pointerStart: [number, number] | null=null,pointerMoved=false;
  let pickCallback: ((point: Point3) => boolean) | null=null,selectedPoint: Point3 | null=null;
  let areaSelectionCallback: ((points: Point3[]) => void) | null=null;
  let areaSelectionMode: '' | 'rectangle' | 'lasso'='';
  let areaSelectionStart: [number, number] | null=null,areaSelectionPointerId: number | null=null,areaSelectionPath: [number, number][]=[],areaSelectionLimit=256;
   let gl: WebGL2RenderingContext | null=null,software: CanvasRenderingContext2D | null=null,contextLost=false,statusBeforeContextLoss='',program: WebGLProgram | null=null,buffer: WebGLBuffer | null=null,cadBuffer: WebGLBuffer | null=null,cadSurfaceBuffer: WebGLBuffer | null=null,cadIndexBuffer: WebGLBuffer | null=null,proposalBuffer: WebGLBuffer | null=null,uncertaintyBuffer: WebGLBuffer | null=null,selectionBuffer: WebGLBuffer | null=null,cadFeatureSelectionBuffer: WebGLBuffer | null=null,featureScanBuffer: WebGLBuffer | null=null,ghostBuffer: WebGLBuffer | null=null,ghostLines: number[]=[],u: Uniforms={center:null,scale:null,yaw:null,pitch:null,zoom:null,pointSize:null,aspect:null,color:null,surfaceMode:null};
  const contextLossMessage=()=>(t("viewer.module.3d.graphics.connection.lost.waiting.for.recovery"));
   let cadMeshVertices: Point3[]=[],cadMeshFaces: TriangleIndices[]=[],cadTriangles: Triangle3[]=[],cadFaceBindings: FaceBinding[]=[],selectedCadFaceIndex: number | null=null,selectedCadFeatureId: string | null=null,cadFeaturePickCallback: ((picked: CadFeaturePick) => boolean) | null=null,featureScanPoints: Point3[]=[];
  let cachedFeatureId: string | null=null,cachedFeatureFaces: TriangleIndices[] | null=null,cachedFeatureBuffer: WebGLBuffer | null=null,cachedFeatureCount=0;
 const featureSelectionController=window.Scan2CADViewerFeatureSelection.create({
   getData:()=>({points,triangles:cadTriangles,bindings:cadFaceBindings,scanFrameId,cadFrameId,scanUnits,cadUnits,scanSamplingResolution,cadSamplingResolution}),
   setSelection:featureId=>{selectedCadFeatureId=featureId;selectedCadFaceIndex=null},
   setFeatureScanPoints:value=>{featureScanPoints=value},
   pickFeaturePoints:(candidates,tolerance,featureId)=>window.Scan2CADViewerPicking.pickProjectedFeaturePoints(
     candidates,cadTriangles,cadFaceBindings,point=>projectToCanvas(point,canvas.clientWidth||960,canvas.clientHeight||330),tolerance,featureId,true),
   draw
 });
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
  function initializeWebGL(): boolean {
    try {gl=canvas.getContext('webgl2',{antialias:true,alpha:false});}catch{gl=null}
    const context=gl;
    if(!context)return false;
    const compile=(type: GLenum,source: string): WebGLShader=>{
      const shader=context.createShader(type);
      if(!shader)throw new Error('WebGL shader allocation failed.');
      context.shaderSource(shader,source);
      context.compileShader(shader);
    if(!context.getShaderParameter(shader,context.COMPILE_STATUS))throw Error(context.getShaderInfoLog(shader) ?? 'Shader compilation failed.');
      return shader;
    };
   try{
      const linkedProgram=context.createProgram();
      if(!linkedProgram)throw new Error('WebGL program allocation failed.');
      program=linkedProgram;
      context.attachShader(linkedProgram,compile(context.VERTEX_SHADER,vertex));
      context.attachShader(linkedProgram,compile(context.FRAGMENT_SHADER,fragment));
      context.linkProgram(linkedProgram);
      if(!context.getProgramParameter(linkedProgram,context.LINK_STATUS))throw Error(context.getProgramInfoLog(linkedProgram) ?? 'WebGL program linking failed.');
      buffer=context.createBuffer();cadBuffer=context.createBuffer();cadSurfaceBuffer=context.createBuffer();cadIndexBuffer=context.createBuffer();proposalBuffer=context.createBuffer();uncertaintyBuffer=context.createBuffer();selectionBuffer=context.createBuffer();cadFeatureSelectionBuffer=context.createBuffer();featureScanBuffer=context.createBuffer();ghostBuffer=context.createBuffer();
      if(!buffer||!cadBuffer||!cadSurfaceBuffer||!cadIndexBuffer||!proposalBuffer||!uncertaintyBuffer||!selectionBuffer||!cadFeatureSelectionBuffer||!featureScanBuffer||!ghostBuffer)throw new Error('WebGL buffer allocation failed.');
      heatmapBuffers.length=0;while(heatmapBuffers.length<6){const heatmapBuffer=context.createBuffer();if(!heatmapBuffer)throw new Error('WebGL heatmap buffer allocation failed.');heatmapBuffers.push(heatmapBuffer)}
      u.center=context.getUniformLocation(linkedProgram,'u_center');
      u.scale=context.getUniformLocation(linkedProgram,'u_scale');u.yaw=context.getUniformLocation(linkedProgram,'u_yaw');
      u.pitch=context.getUniformLocation(linkedProgram,'u_pitch');u.zoom=context.getUniformLocation(linkedProgram,'u_zoom');
      u.pointSize=context.getUniformLocation(linkedProgram,'u_point_size');
      u.aspect=context.getUniformLocation(linkedProgram,'u_aspect');
      u.color=context.getUniformLocation(linkedProgram,'u_color');
      u.surfaceMode=context.getUniformLocation(linkedProgram,'u_surface_mode');
      return true;
    }catch(error){bindText(status,()=>t("copy.the.3d.shader.could.not.be.initialized")+String(error));gl=null;return false;}
 }
   initializeWebGL();
 if(!gl)software=canvas.getContext('2d');
 function currentCamera() {
   return { center, extent, yaw, pitch, zoom, nearClip: 0.1, farClip: 100.0 };
 }
  function fitVisibleGeometryZoom(targetYaw: number=yaw,targetPitch: number=pitch,pointSets: readonly (readonly Point3[])[] | null=null): number{
   return window.Scan2CADViewerFit.fitVisibleGeometryZoom({
     layerVisibility,points,cadMeshVertices,cadPoints,proposalPoints,uncertaintyPoints,
     unknownRegions,observedOpenBoundaries,camera:currentCamera(),canvas,targetYaw,targetPitch,
     ...(pointSets ? {pointSets} : {}),
   })||1;
 }
  function projection(p: Point3): Projection4 {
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
  function projectToCanvas(point: Point3,width: number,height: number): ViewerProjectedPoint {
   const w = width || canvas.clientWidth || 960;
   const h = height || canvas.clientHeight || 330;
   if (window.Scan2CADCameraProjection) {
     return window.Scan2CADCameraProjection.projectPointToScreen(point, currentCamera(), w, h);
   }
    const [x,y,,d]=projection(point);
   if (!Number.isFinite(d) || d < 0.1 || d > 100.0) return [NaN, NaN, -1];
   const aspect = (w && h) ? w / h : 1.0;
   return [(x/(d*aspect)+.5)*w,(.5-y/d)*h,d];
 }
 function renderProtectedRegions(){
  protectedRegionsRenderer.render();
 }
 function renderUnknownRegions(){
   unknownRegionsRenderer.render();
 }
 function renderAxisOverlay(){
   axisGizmoController.render();
 }
 function renderCaliperOverlay(){
   caliperOverlayController.render();
 }
 function renderTriadOverlay(){
  triadOverlayController.render();
 }
 function syncLayerControls(){
   const available={scan:points.length>0,cad:cadPoints.length>0||cadMeshFaces.length>0,proposal:proposalPoints.length>0,
     uncertainty:uncertaintyPoints.length>0,unknown:unknownRegionCount>0,
     protected:protectedRegions.length>0,axis:Boolean(axisGizmo)};
   window.Scan2CADViewerLayers?.syncLayerControls({availability:available,visibility:layerVisibility,layerControls,previewModeControls,fitViewButton:fitViewBtn,caliperButton:caliperBtn,caliperMode,disableCaliperMode:()=>setCaliperMode(false),translate:key=>t(key)});
   const navigationHint=document.getElementById('viewer-navigation-hint');
   if(navigationHint)navigationHint.hidden=!available.scan&&!available.cad;
 }
  function setPreviewMode(mode: string | undefined): boolean{
   const visibility=window.Scan2CADViewerLayers?.choosePreviewMode(mode,points.length>0,cadPoints.length>0||cadMeshFaces.length>0);
   if(!visibility)return false;
   // These buttons only display already loaded layers. They never fetch data or
   // alter measurements, evidence overlays, the camera, or a saved model.
   layerVisibility.scan=visibility.scan;
   layerVisibility.cad=visibility.cad;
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
    control.addEventListener('click',()=>setPreviewMode(control.dataset['viewMode']));
 }
 onLocaleChange(syncLayerControls);
 window.addEventListener('DOMContentLoaded',syncLayerControls);
 for(const control of layerControls){
    const layer=control.dataset['viewLayer'];
    if(layer!=='scan'&&layer!=='cad'&&layer!=='proposal'&&layer!=='uncertainty'&&layer!=='unknown'&&layer!=='protected'&&layer!=='axis')continue;
      layerVisibility[layer]=control.checked;
   control.addEventListener('change',()=>{
     layerVisibility[layer]=control.checked;
     if(layer==='scan'||layer==='cad')updatePreviewCaption();
     draw();
   });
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
          const context=gl;
          if(!context)return;
         const group=activeHeatmap.groups[index];
          const color=heatmapColors[index];
          if(!group?.length||!color)return;
          context.uniform3f(u.color,parseInt(color.slice(1,3),16)/255,parseInt(color.slice(3,5),16)/255,parseInt(color.slice(5,7),16)/255);
          context.bindBuffer(context.ARRAY_BUFFER,target);
          context.bufferData(context.ARRAY_BUFFER,window.Scan2CADDeviationHeatmap.packHeatmapPoints(group),context.DYNAMIC_DRAW);
          context.vertexAttribPointer(a,3,context.FLOAT,false,0,0);context.drawArrays(context.POINTS,0,group.length);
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
              gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(featureTriangles.flatMap(face=>face.flatMap(i=>cadMeshVertices[i] ?? []))),gl.DYNAMIC_DRAW);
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
          const selectedFace=cadMeshFaces[selectedCadFaceIndex];
          if(selectedFace){
            gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(selectedFace.flatMap(i=>cadMeshVertices[i] ?? [])),gl.DYNAMIC_DRAW);
            gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.TRIANGLES,0,3);gl.uniform1i(u.surfaceMode,0);
          }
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
        .forEach(({color,size,proj:[px,py,d]})=>{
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
          const p1=projectToCanvas([ghostLines[i]!,ghostLines[i+1]!,ghostLines[i+2]!],canvas.width,canvas.height);
          const p2=projectToCanvas([ghostLines[i+3]!,ghostLines[i+4]!,ghostLines[i+5]!],canvas.width,canvas.height);
         if(Number.isFinite(p1[0])&&Number.isFinite(p2[0])){
           software.beginPath();software.moveTo(p1[0],p1[1]);software.lineTo(p2[0],p2[1]);software.stroke();
         }
       }
     }
   }
   renderProtectedRegions();renderUnknownRegions();renderAxisOverlay();renderCaliperOverlay();renderTriadOverlay();
 }
  function setPreview(data: unknown): void{
   const preview=window.Scan2CADViewerScanPreview.prepare(data);
   points=preview.points;
   layerVisibility.scan=true;
   clearSymmetryHeatmap();
   clearDeviationHeatmap();
   scanSourceKind=preview.sourceKind;
   scanSamplingResolution=preview.samplingResolution;
   pickCallback=null;selectedPoint=null;clearFixtureComparison();unknownRegions=[];unknownRegionCount=0;
   scanUnits=preview.units;
   scanFrameId=preview.frameId;featureScanPoints=[];
   axisGizmo=null;axisGizmoController.clear();
   proposalPoints=[];uncertaintyPoints=[];
   const {min:lo,max:hi}=preview.bounds;
    center=[(lo[0]+hi[0])/2,(lo[1]+hi[1])/2,(lo[2]+hi[2])/2];extent=Math.max(1e-9,hi[0]-lo[0],hi[1]-lo[1],hi[2]-lo[2]);
   if(gl&&buffer){gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(points.flat()),gl.STATIC_DRAW);}
   yaw=.65;pitch=.38;zoom=fitVisibleGeometryZoom(yaw,pitch,[points]);
   const badge=()=>preview.badge==='original'?t("viewer.setPreview.original.scan")
     :preview.badge==='merged'?t("viewer.setPreview.merged.scans")
     :preview.badge==='sampled-k'?t("viewer.setPreview.sampled.preview.k",{p1:Math.round(points.length/1000)})
     :t("viewer.setPreview.sampled.preview");
   const isSampled=preview.totalSamples>points.length;
   const warningText=()=>(isSampled?t("viewer.setPreview.a.reduced.preview.keeps.interaction.smooth.measurements.use"):'');
   scanPreviewCaption=()=>t("viewer.setPreview.scan.preview.of.points.approximate.dimensions",{p1:badge(),p2:points.length,p3:preview.totalSamples,p4:preview.bounds.extents.map(x=>x.toFixed(2)).join(' × '),p5:preview.units === 'mm' ? 'mm' : t("viewer.setPreview.in.scan.units"),p6:warningText()});
   updatePreviewCaption();
   draw();
   if(preview.openBoundaryPoints)setBoundaryPreview(preview.openBoundaryPoints);
 }
 const heatmapColors=['#2563eb','#06b6d4','#22c55e','#facc15','#ef4444','#9ca3af'];
 heatmapModeSelect?.addEventListener('change',()=>{
   symmetryHeatmapEnabled=heatmapModeSelect.value==='symmetry'&&Boolean(symmetryHeatmap);
   if(heatmapLegend)heatmapLegend.hidden=!symmetryHeatmapEnabled;
   renderDeviationLegend();
   window.dispatchEvent(new CustomEvent('scan2cad-heatmap-change',{detail:{mode:heatmapModeSelect.value}}));
   draw();
 });
 const viewerEvidence=window.Scan2CADViewerEvidence.createPreviewController({
   status,setProposalPoints:next=>{proposalPoints=next;if(gl&&proposalBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,proposalBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(next.flat()),gl.STATIC_DRAW);}},
   setUncertaintyPoints:next=>{uncertaintyPoints=next;if(gl&&uncertaintyBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,uncertaintyBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(next.flat()),gl.STATIC_DRAW);}},
   bindText,translate:(key,values)=>t(key,values),localizedError,draw
 });
  function setProposalPreview(data: unknown,description?: string | (() => string)): void{viewerEvidence.setProposalPreview(data,description)}
  function setUncertaintyPreview(data: unknown): void{viewerEvidence.setUncertaintyPreview(data)}
  function setBoundaryPreview(data: unknown): void{viewerEvidence.setBoundaryPreview(data)}
  function setAxisGizmo(data: unknown,onMove?: (origin: Point3) => void): void{axisGizmoController.set(data,onMove)}
  function setCadPreview(data: unknown): void{
   const preview=window.Scan2CADViewerCadPreview.prepare(data);
   const hasMesh=preview.hasMesh;
   selectedCadFaceIndex=null;selectedCadFeatureId=null;cadFeaturePickCallback=null;featureScanPoints=[];
   cachedFeatureId=null;cachedFeatureFaces=null;cachedFeatureBuffer=null;cachedFeatureCount=0;
   cadMeshVertices=preview.vertices;cadMeshFaces=preview.faces;cadTriangles=preview.triangles;cadFaceBindings=preview.faceBindings;
   cadUnits=preview.units;
   cadFrameId=preview.frameId;
   cadSourceKind=preview.sourceKind;
   cadSamplingResolution=preview.samplingResolution;
   cadPoints=preview.points;
   layerVisibility.cad=true;
   if(points.length===0&&preview.bounds){
     const {min:lo,max:hi}=preview.bounds;
      center=[(lo[0]+hi[0])/2,(lo[1]+hi[1])/2,(lo[2]+hi[2])/2];extent=Math.max(1e-9,hi[0]-lo[0],hi[1]-lo[1],hi[2]-lo[2]);
     yaw=.65;pitch=.38;zoom=fitVisibleGeometryZoom(yaw,pitch,[cadMeshVertices.length?cadMeshVertices:cadPoints]);
   }
   if(gl&&cadBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,cadBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(cadPoints.flat()),gl.STATIC_DRAW);}
   if(gl&&cadSurfaceBuffer&&cadIndexBuffer&&hasMesh){
     gl.bindBuffer(gl.ARRAY_BUFFER,cadSurfaceBuffer);
     gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(cadMeshVertices.flat()),gl.STATIC_DRAW);
     gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,cadIndexBuffer);
     gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint32Array(cadMeshFaces.flat()),gl.STATIC_DRAW);
   }
   const unitLabel=()=>(preview.units === 'mm' ? 'mm' : t("ui.span.scan.units"));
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
  function selectCadFeature(featureId: string): boolean{
   return featureSelectionController.select(featureId);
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
   function setCaliperMode(active: boolean): void{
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
    if(status?.textContent===contextLossMessage())bindText(status,()=>statusBeforeContextLoss);
    const context=gl;
    if(!context){contextLost=true;return;}
    const uploadPoints=(target: WebGLBuffer | null,data: readonly Point3[]): void=>{if(!target)return;context.bindBuffer(context.ARRAY_BUFFER,target);context.bufferData(context.ARRAY_BUFFER,new Float32Array(data.flat()),context.STATIC_DRAW);};
    const uploadFloats=(target: WebGLBuffer | null,data: readonly number[]): void=>{if(!target)return;context.bindBuffer(context.ARRAY_BUFFER,target);context.bufferData(context.ARRAY_BUFFER,new Float32Array(data),context.STATIC_DRAW);};
    uploadPoints(buffer,points);uploadPoints(cadBuffer,cadPoints);uploadPoints(proposalBuffer,proposalPoints);uploadPoints(uncertaintyBuffer,uncertaintyPoints);
    if(cadMeshVertices.length&&cadMeshFaces.length){
      uploadPoints(cadSurfaceBuffer,cadMeshVertices);
      if(cadIndexBuffer){context.bindBuffer(context.ELEMENT_ARRAY_BUFFER,cadIndexBuffer);context.bufferData(context.ELEMENT_ARRAY_BUFFER,new Uint32Array(cadMeshFaces.flat()),context.STATIC_DRAW);}
    }
    if(selectedPoint)uploadPoints(selectionBuffer,[selectedPoint]);
    if(ghostLines.length&&ghostBuffer)uploadFloats(ghostBuffer,ghostLines);
    draw();
  }
   window.Scan2CADViewerLifecycle?.attachViewerLifecycle(canvas,draw,
     ()=>{contextLost=true;statusBeforeContextLoss=status?.textContent ?? '';bindText(status,()=>contextLossMessage());},restoreWebGL,window);

   function pickPoint(clientX: number,clientY: number): CaliperPoint | null{
    const rect=canvas.getBoundingClientRect();
     const pool: CaliperPoint[]=[];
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

   function selectionPosition(event: PointerEvent): [number,number]{
    const rect=canvas.getBoundingClientRect();
    return [event.clientX-rect.left,event.clientY-rect.top];
  }
   function renderAreaSelection(pointsToDraw: [number,number][],closed=false): void{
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
   function finishAreaSelection(event: PointerEvent,cancelled=false): boolean{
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
   function startAreaSelection(mode: 'rectangle'|'lasso',callback: (selected: Point3[])=>void,limit=256): boolean{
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
       const project=(point: Point3)=>projectToCanvas(point,width,height),x=e.clientX-rect.left,y=e.clientY-rect.top;
      let picked=layerVisibility.cad?window.Scan2CADViewerPicking.pickProjectedBoundTriangle(cadTriangles,cadFaceBindings,project,x,y):null;
      let sourceKind='CAD_FACE';
      if(layerVisibility.scan&&scanFrameId&&scanFrameId===cadFrameId&&scanUnits==='mm'&&cadUnits==='mm'&&
          scanSamplingResolution!==null&&Number.isFinite(scanSamplingResolution)&&scanSamplingResolution>0&&cadSamplingResolution!==null&&Number.isFinite(cadSamplingResolution)&&cadSamplingResolution>0){
        const scanPoint=window.Scan2CADViewerPicking.pickProjectedPoint(points,project,x,y,12);
        if(scanPoint){
          const [scanX,scanY]=project(scanPoint),scanSurface=window.Scan2CADViewerPicking.pickProjectedBoundTriangle(cadTriangles,cadFaceBindings,project,scanX,scanY);
          const tolerance=Math.max(scanSamplingResolution,cadSamplingResolution)*3;
      if(scanSurface&&Math.hypot(scanPoint[0]-scanSurface.point[0],scanPoint[1]-scanSurface.point[1],scanPoint[2]-scanSurface.point[2])<=tolerance){picked=scanSurface;sourceKind='SCAN_POINT';}
        }
      }
      if(!picked){bindText(status,()=>t("viewer.module.this.visible.face.or.matching.scan.point.has"));return;}
      const { feature_id: featureId, parameter_key: parameterKey, label } = picked.binding;
      if(typeof featureId!=='string'||typeof parameterKey!=='string'||typeof label!=='string')return;
       const callback=cadFeaturePickCallback;selectCadFeature(featureId);
      const keepSelecting=callback({feature_id:featureId,parameter_key:parameterKey,label,
        face_index:picked.face_index,source_kind:sourceKind})===true;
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
       const [first,second]=caliperPoints as [CaliperPoint,CaliperPoint];
      const p1=first.point,p2=second.point;
      const d=Math.hypot(p1[0]-p2[0],p1[1]-p2[1],p1[2]-p2[2]);
      const dx=Math.abs(p1[0]-p2[0]),dy=Math.abs(p1[1]-p2[1]),dz=Math.abs(p1[2]-p2[2]);
      const units=first.units;
       const sampling=[first.sampling_resolution_mm,second.sampling_resolution_mm].filter((value): value is number=>value!==null&&Number.isFinite(value));
      const resolution=()=>(sampling.length?t("viewer.module.estimated.sampling.resolution.mm",{p1:Math.max(...sampling).toFixed(3)}):t("viewer.module.sampling.resolution.unknown"));
      bindText(status,()=>window.Scan2CADCleaningUnits!.formatCaliperResult(d,[dx,dy,dz],units)+
        t("copy.source",{p1:first.source_kind,p2:second.source_kind,p3:resolution()}));
      lastCaliperMeasurement={p1,p2,distance:d,dx,dy,dz};
      caliperPoints=[];
      draw();
    }
  });

  function setGhostWireframe(spec: GhostWireframeSpec | null): void{
    if(!spec){ghostLines=[];draw();return;}
    ghostLines=window.Scan2CADGhostWireframe?.buildGhostWireframe(spec.type,spec.params)||[];
    if(gl&&ghostBuffer){
      gl.bindBuffer(gl.ARRAY_BUFFER,ghostBuffer);
      gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(ghostLines),gl.DYNAMIC_DRAW);
    }
    draw();
  }
   function setNbvOverlay(nbvData: unknown): void{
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
   let viewAnimId: number | null=null;
  function cancelViewAnimation(){
    if(viewAnimId&&typeof cancelAnimationFrame==='function')cancelAnimationFrame(viewAnimId);
    viewAnimId=null;
  }
   function animateView(targetYaw: number,targetPitch: number,targetZoom=1): void{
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
     function step(now: number): void{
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
   function setView(name: string): void{
    let tYaw=.65,tPitch=.38,tZoom=1;
    if(name==='top'){tYaw=0;tPitch=1.55;}
    else if(name==='front'){tYaw=0;tPitch=0;}
    else if(name==='right'){tYaw=Math.PI/2;tPitch=0;}
    else if(name==='isometric'||name==='reset'){tYaw=.65;tPitch=.38;}
    tZoom=fitVisibleGeometryZoom(tYaw,tPitch);
    animateView(tYaw,tPitch,tZoom);
  }
   document.querySelectorAll<HTMLButtonElement>('[data-cad-view]').forEach(btn=>{
    btn.addEventListener('click',()=>{const name=btn.dataset['cadView'];if(name)setView(name)});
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
   pickCallback=null;selectedPoint=null;clearFixtureComparison();axisGizmo=null;axisGizmoController.clear();
   layerVisibility.scan=true;layerVisibility.cad=true;
   scanPreviewCaption=null;cadPreviewCaption=null;
   updatePreviewCaption();
   draw();
 }
 fitViewBtn?.addEventListener('click',()=>{cancelViewAnimation();zoom=fitVisibleGeometryZoom();draw()});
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
  protectedRegionsRenderer.set(regions);
 },
   setGeometryEvidence(value){
    if(value===null||value===undefined){geometryEvidence=null;draw();return}
    const record=typeof value==='object'&&value!==null&&!Array.isArray(value)?value as Record<string,unknown>:null;
    const observed=record?.['observed_regions'],inferred=record?.['inferred_regions'],unknown=record?.['unknown_regions'],completed=record?.['completed_regions'];
    if(!record||record['schema_version']!==1||!Array.isArray(observed)||!Array.isArray(inferred)||!Array.isArray(unknown)||!Array.isArray(completed))throw localizedError(()=>(t("viewer.setGeometryEvidence.invalid.geometry.evidence")));
    const observedRegions=observed.map((value:unknown)=>typeof value==='object'&&value!==null&&!Array.isArray(value)?value as Record<string,unknown>:null);
    if(observedRegions.some(region=>!region||!(Number.isSafeInteger(region['triangle_count'])&&typeof region['triangle_count']==='number'&&region['triangle_count']>=0)&&!(Number.isSafeInteger(region['point_count'])&&typeof region['point_count']==='number'&&region['point_count']>0)))throw localizedError(()=>(t("viewer.setGeometryEvidence.invalid.geometry.evidence")));
    geometryEvidence={schema_version:1,observed_regions:observedRegions.map(region=>({triangle_count:typeof region?.['triangle_count']==='number'?region['triangle_count']:0,point_count:typeof region?.['point_count']==='number'?region['point_count']:0})),
     inferred_regions:inferred,unknown_regions:unknown,completed_regions:completed};draw();
  },
  setUnknownRegions(regions){
   if(!Array.isArray(regions)||regions.length>32)throw localizedError(()=>(t("viewer.setUnknownRegions.invalid.unknown.regions")));
   unknownRegionCount=regions.length;
    unknownRegions=regions.filter((value:unknown)=>{
      const region=typeof value==='object'&&value!==null&&!Array.isArray(value)?value as Record<string,unknown>:null;
      const hasMin=Array.isArray(region?.['min']),hasMax=Array.isArray(region?.['max']);
     if(!hasMin&&!hasMax)return false;
     if(!hasMin||!hasMax)throw localizedError(()=>(t("viewer.setUnknownRegions.invalid.unknown.region")));
     return true;
    }).map((value:unknown)=>{
      const region=value as Record<string,unknown>,minimum=region['min'],maximum=region['max'];
     window.Scan2CADUnknownRegionGeometry.boxEdges(region);
      if(!isPoint3(minimum)||!isPoint3(maximum))throw localizedError(()=>(t("viewer.setUnknownRegions.invalid.unknown.region")));
      return {min:minimum,max:maximum,reason:typeof region['reason']==='string'?region['reason']:''};
   });draw();
 },
  setObservedOpenBoundaries(regions){
   if(!Array.isArray(regions)||regions.length>32)throw localizedError(()=>(t("viewer.setObservedOpenBoundaries.invalid.scan.boundaries")));
    observedOpenBoundaries=regions.map((value:unknown)=>{
      const region=typeof value==='object'&&value!==null&&!Array.isArray(value)?value as Record<string,unknown>:null;
      if(!region)throw localizedError(()=>(t("viewer.setObservedOpenBoundaries.invalid.scan.boundaries")));
     window.Scan2CADUnknownRegionGeometry.boxEdges(region);
      const minimum=region['min'],maximum=region['max'],edgeCount=region['edge_count'];
      if(!isPoint3(minimum)||!isPoint3(maximum)||!Number.isSafeInteger(edgeCount)||typeof edgeCount!=='number'||edgeCount<1)throw localizedError(()=>(t("viewer.setObservedOpenBoundaries.invalid.scan.boundaries")));
      return {min:minimum,max:maximum,edge_count:edgeCount};
   });draw();
  },
 startPointSelection(callback){if(!points.length||typeof callback!=='function')return false;setCaliperMode(false);pickCallback=callback;bindText(status,()=>t("viewer.startPointSelection.click.a.scan.point.it.is.only.a"));return true},
 startMultiPointSelection(callback){if(typeof callback!=='function')return false;return this.startPointSelection(point=>callback(point)===false?false:true)},
 cancelPointSelection(){pickCallback=null;selectedPoint=null;draw()},
   clearAxisGizmo(){axisGizmo=null;axisGizmoController.clear();clearSymmetryHeatmap();draw()},clearProposalPreview(message){if(hasFixtureComparison())showFixtureComparison('before');proposalPoints=[];uncertaintyPoints=[];clearFixtureComparison();bindText(status,()=>(typeof message==='function'?message():message)||t("viewer.clearProposalPreview.proposal.removed.the.original.scan.is.preserved"));draw()},clear:clearPreview,get scanUnits(){return scanUnits},get scanSamplingResolution(){return scanSamplingResolution},get symmetryAxis(){return axisGizmo?{origin:[...axisGizmo.origin] as Point3,direction:[...axisGizmo.direction] as Point3,gizmo:axisGizmo.gizmo,directions:axisGizmo.directions?([[...axisGizmo.directions[0]] as Point3,[...axisGizmo.directions[1]] as Point3] as [Point3,Point3]):null}:null},get displayedCount(){return points.length},get cadCount(){return cadPoints.length},get proposalCount(){return proposalPoints.length},get uncertaintyCount(){return uncertaintyPoints.length},get unknownRegionCount(){return unknownRegionCount}};
 draw();
  window.dispatchEvent(new Event('scan2cad:viewer-ready'));
})();

})();
