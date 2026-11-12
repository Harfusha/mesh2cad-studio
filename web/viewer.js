'use strict';
// Offline native WebGL2 point-cloud and CAD surface viewer [D].
// Read-only VISUAL preview, not independent visibility/registration/measurement evidence.
(()=>{
 const canvas=document.getElementById('scan-viewport');
 if(!canvas)return;
 const status=document.getElementById('scan-viewport-status');
 const axisOverlay=document.getElementById('scan-axis-overlay');
 const axisSegments=document.getElementById('scan-axis-segments');
 const axisHandle=axisOverlay?.querySelector('[data-axis-drag-handle]');
 const protectedOverlay=document.getElementById('scan-protected-regions');
 const unknownOverlay=document.getElementById('scan-unknown-regions');
 const layerVisibility={scan:true,cad:true,proposal:true,uncertainty:true,unknown:true,protected:true,axis:true};
 const layerControls=[...document.querySelectorAll('[data-view-layer]')];
 let protectedRegions=[],unknownRegions=[],unknownRegionCount=0,observedOpenBoundaries=[];
 let points=[],cadPoints=[],proposalPoints=[],uncertaintyPoints=[],center=[0,0,0],extent=1,yaw=.65,pitch=.38,zoom=1;
 let scanUnits='source_units',cadUnits='source_units';
 let axisGizmo=null,axisGizmoMove=null,axisPointer=null;
 let dragging=false,last=null,pointerStart=null,pointerMoved=false;
 let pickCallback=null,selectedPoint=null,fixtureComparison=null;
 let gl=null,software=null,program=null,buffer=null,cadBuffer=null,proposalBuffer=null,uncertaintyBuffer=null,selectionBuffer=null,u={};
 try {gl=canvas.getContext('webgl2',{antialias:true,alpha:false});}catch(_){gl=null}
 if(gl){
   const vertex=`#version 300 es
     in vec3 a_position;
     uniform vec3 u_center;
     uniform float u_scale,u_yaw,u_pitch,u_zoom,u_point_size;
     out float v_depth;
     void main(){
       vec3 p=(a_position-u_center)*u_scale;
       float sy=sin(u_yaw),cy=cos(u_yaw),sp=sin(u_pitch),cp=cos(u_pitch);
       vec3 y=vec3(cy*p.x+sy*p.z,p.y,-sy*p.x+cy*p.z);
       vec3 v=vec3(y.x,cp*y.y-sp*y.z,sp*y.y+cp*y.z);
       float distance=3.4/u_zoom;
       float denom=max(.2,distance-v.z);
       gl_Position=vec4(v.xy*2.0,0.0,denom);
       gl_PointSize=clamp(u_point_size/denom,1.5,16.0);
       v_depth=v.z;
     }`;
   const fragment=`#version 300 es
     precision highp float;
     in float v_depth;
     uniform vec3 u_color;
     out vec4 pixel;
     void main(){
       vec2 d=gl_PointCoord-vec2(.5);
       if(dot(d,d)>.25)discard;
       float t=clamp(v_depth*.42+.55,0.,1.);
       pixel=vec4(mix(u_color*0.75,min(vec3(1.0),u_color*1.25),t),1.);
     }`;
   const compile=(type,source)=>{const sh=gl.createShader(type);gl.shaderSource(sh,source);
      gl.compileShader(sh);if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));return sh;};
   try{
     program=gl.createProgram();gl.attachShader(program,compile(gl.VERTEX_SHADER,vertex));
     gl.attachShader(program,compile(gl.FRAGMENT_SHADER,fragment));gl.linkProgram(program);
     if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
     buffer=gl.createBuffer();cadBuffer=gl.createBuffer();proposalBuffer=gl.createBuffer();uncertaintyBuffer=gl.createBuffer();selectionBuffer=gl.createBuffer();u.center=gl.getUniformLocation(program,'u_center');
     u.scale=gl.getUniformLocation(program,'u_scale');u.yaw=gl.getUniformLocation(program,'u_yaw');
     u.pitch=gl.getUniformLocation(program,'u_pitch');u.zoom=gl.getUniformLocation(program,'u_zoom');
     u.pointSize=gl.getUniformLocation(program,'u_point_size');
     u.color=gl.getUniformLocation(program,'u_color');
   }catch(error){status.textContent='WebGL shader nelze inicializovat: '+String(error);gl=null;}
 }
 if(!gl)software=canvas.getContext('2d');
 function projection(p){
   const a=(p[0]-center[0])*2/extent,b=(p[1]-center[1])*2/extent,c=(p[2]-center[2])*2/extent;
   const x=Math.cos(yaw)*a+Math.sin(yaw)*c;
   const z=-Math.sin(yaw)*a+Math.cos(yaw)*c;
   const y=Math.cos(pitch)*b-Math.sin(pitch)*z;
   const zz=Math.sin(pitch)*b+Math.cos(pitch)*z;
   return [x,y,zz,Math.max(.2,3.4/zoom-zz)];
 }
 function projectToCanvas(point,width,height){
   const [x,y,z,d]=projection(point);
   return [(x/d+.5)*width,(.5-y/d)*height];
 }
 function renderProtectedRegions(){
   if(!protectedOverlay)return;
   protectedOverlay.replaceChildren();
   if(!layerVisibility.protected||!protectedRegions.length||!points.length){protectedOverlay.style.display='none';return}
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   protectedOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   protectedOverlay.style.display='block';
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
   if(!layerVisibility.unknown||(!unknownRegionCount&&!observedOpenBoundaries.length)||(!points.length&&!cadPoints.length)){
     unknownOverlay.style.display='none';return;
   }
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   unknownOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   unknownOverlay.style.display='block';
   if(!unknownRegions.length&&unknownRegionCount){
     const label=document.createElementNS('http://www.w3.org/2000/svg','text');
     label.setAttribute('x','12');label.setAttribute('y','22');label.setAttribute('fill','#94a3b8');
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
       line.style.stroke='#38bdf8';line.style.strokeDasharray='4 3';line.style.strokeWidth='1.5';
       group.appendChild(line);
     }
     unknownOverlay.appendChild(group);
   }
 }
 function renderAxisOverlay(){
   if(!axisOverlay)return;
   if(!layerVisibility.axis||!axisGizmo||(!points.length&&!cadPoints.length)){
     axisOverlay.style.display='none';return;
   }
   const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
   axisOverlay.setAttribute('viewBox',`0 0 ${width} ${height}`);
   axisOverlay.style.display='block';axisSegments.replaceChildren();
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
   if(gl&&program){
     gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(.055,.093,.15,1);gl.clear(gl.COLOR_BUFFER_BIT);
     gl.useProgram(program);gl.uniform3fv(u.center,center);gl.uniform1f(u.scale,2/extent);
     gl.uniform1f(u.yaw,yaw);gl.uniform1f(u.pitch,pitch);gl.uniform1f(u.zoom,zoom);
     const a=gl.getAttribLocation(program,'a_position');gl.enableVertexAttribArray(a);
     if(layerVisibility.scan&&points.length>0&&buffer){
       gl.uniform1f(u.pointSize,8.0);
       gl.uniform3f(u.color,0.49,0.77,0.98);
       gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,points.length);
     }
     if(layerVisibility.cad&&cadPoints.length>0&&cadBuffer){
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
   }else if(software){
     software.fillStyle='#0e1827';software.fillRect(0,0,canvas.width,canvas.height);
     if(layerVisibility.scan){software.fillStyle='#7fc6fb';
       for(const point of points){const [x,y,z,d]=projection(point);
         const px=(x*2/d*.5+.5)*canvas.width,py=(.5-y*2/d*.5)*canvas.height;
         software.beginPath();software.arc(px,py,Math.max(1,3/d*dpr),0,Math.PI*2);software.fill();}}
     if(layerVisibility.cad){software.fillStyle='#34d399';
       for(const point of cadPoints){const [x,y,z,d]=projection(point);
         const px=(x*2/d*.5+.5)*canvas.width,py=(.5-y*2/d*.5)*canvas.height;
         software.beginPath();software.arc(px,py,Math.max(1,3/d*dpr),0,Math.PI*2);software.fill();}}
     if(layerVisibility.proposal){software.fillStyle='#ff7340';
       for(const point of proposalPoints){const [x,y,z,d]=projection(point);
         const px=(x*2/d*.5+.5)*canvas.width,py=(.5-y*2/d*.5)*canvas.height;
         software.beginPath();software.arc(px,py,Math.max(3,10/d*dpr),0,Math.PI*2);software.fill();}}
     if(layerVisibility.uncertainty){software.fillStyle='#facc15';
       for(const point of uncertaintyPoints){const [x,y,z,d]=projection(point);
         const px=(x*2/d*.5+.5)*canvas.width,py=(.5-y*2/d*.5)*canvas.height;
         software.beginPath();software.arc(px,py,Math.max(3,9/d*dpr),0,Math.PI*2);software.fill();}}
     if(layerVisibility.scan&&selectedPoint){const [x,y,z,d]=projection(selectedPoint);
       const px=(x/d+.5)*canvas.width,py=(.5-y/d)*canvas.height;
       software.fillStyle='#ffe626';software.beginPath();software.arc(px,py,Math.max(4,12/d*dpr),0,Math.PI*2);software.fill();}
   }
   renderProtectedRegions();renderUnknownRegions();renderAxisOverlay();
 }
 function setPreview(data){
   if(data.status!=='PREVIEW_ONLY'||!Array.isArray(data.display_points)||data.display_points.length>5000)
     throw Error('Neplatný návrh náhledu');
   const clean=data.display_points.map(p=>{if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw Error('Neplatné 3D body');return p;});
   points=clean;
   pickCallback=null;selectedPoint=null;fixtureComparison=null;unknownRegions=[];unknownRegionCount=0;
   scanUnits=data.units;
   axisGizmo=null;axisGizmoMove=null;
   proposalPoints=[];uncertaintyPoints=[];
   const lo=data.bounds.min,hi=data.bounds.max;
   center=lo.map((v,i)=>(v+hi[i])/2);extent=Math.max(1e-9,...hi.map((v,i)=>v-lo[i]));
   if(gl&&buffer){gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(points.flat()),gl.STATIC_DRAW);}
   zoom=1;yaw=.65;pitch=.38;
   status.textContent=`Náhled skenu · ${points.length} z ${data.total_sampled_surface_points} bodů · orientační rozměry ${data.bounds.extents.map(x=>Number(x).toFixed(2)).join(' × ')} ${data.units === 'mm' ? 'mm' : 'v jednotkách skenu'}`;
   draw();
   if(data.open_boundary?.edge_count>0 && Array.isArray(data.open_boundary.display_points))
     setBoundaryPreview(data.open_boundary.display_points);
 }
 function setProposalPreview(data,description){
   if(!Array.isArray(data)||data.length>5000)throw Error('Neplatný náhled návrhu');
   proposalPoints=data.map(p=>{if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw Error('Neplatné body návrhu');return p;});
   uncertaintyPoints=[];
   if(gl&&proposalBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,proposalBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(proposalPoints.flat()),gl.STATIC_DRAW);}
   status.textContent=proposalPoints.length?(description||`Návrh oranžově: ${proposalPoints.length} zobrazených bodů; původní sken modře.`):'Návrh neobsahuje body k zobrazení.';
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
   if(data.status!=='PREVIEW_ONLY'||!Array.isArray(data.display_points))throw Error('Neplatný CAD náhled');
   cadUnits=data.units;
   cadPoints=data.display_points.filter(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite));
   if(points.length===0&&data.bounds){
     const lo=data.bounds.min,hi=data.bounds.max;
     center=lo.map((v,i)=>(v+hi[i])/2);extent=Math.max(1e-9,...hi.map((v,i)=>v-lo[i]));
   }
   if(gl&&cadBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,cadBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(cadPoints.flat()),gl.STATIC_DRAW);}
   const unitLabel=data.units === 'mm' ? 'mm' : 'jednotky skenu';
   status.textContent=points.length===0
     ? 'Porovnání není k dispozici: sken není načten.'
     : cadPoints.length===0
       ? 'Porovnání není k dispozici: model neobsahuje zobrazitelné body.'
       : `Porovnání: sken ${points.length} bodů (modře), model ${cadPoints.length} bodů (zeleně) · ${unitLabel}`;
   draw();
 }
 canvas.addEventListener('pointerdown',e=>{dragging=true;last=[e.clientX,e.clientY];pointerStart=last;pointerMoved=false;canvas.setPointerCapture(e.pointerId)});
 canvas.addEventListener('pointerup',()=>{dragging=false;last=null});
 canvas.addEventListener('pointercancel',()=>{dragging=false;last=null});
 canvas.addEventListener('pointermove',e=>{if(!dragging||!last)return;
   if(pointerStart&&Math.hypot(e.clientX-pointerStart[0],e.clientY-pointerStart[1])>5)pointerMoved=true;
   yaw+=(e.clientX-last[0])*.008;pitch=Math.max(-1.5,Math.min(1.5,pitch+(e.clientY-last[1])*.008));
   last=[e.clientX,e.clientY];draw();});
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
      caliperBtn.style.background=caliperMode?'#0284c7':'';
      caliperBtn.textContent=caliperMode?'Měření aktivní (klikněte 2 body)':'Měření vzdálenosti (Caliper)';
      if(!caliperMode)status.textContent='Měření ukončeno.';
    });
  }

  function pickPoint(clientX,clientY){
    const rect=canvas.getBoundingClientRect();
    const dpr=Math.min(2,window.devicePixelRatio||1);
    const mx=(clientX-rect.left)*dpr,my=(clientY-rect.top)*dpr;
    let closest=null,minDist=45*dpr;
    const pool=points.length>0?points:cadPoints;
    for(const pt of pool){
      const [x,y,z,d]=projection(pt);
      const px=(x*2/d*.5+.5)*canvas.width,py=(.5-y*2/d*.5)*canvas.height;
      const dist=Math.hypot(mx-px,my-py);
      if(dist<minDist){minDist=dist;closest=pt;}
    }
    return closest;
  }

  canvas.addEventListener('click',e=>{
    if(pickCallback){
      if(pointerMoved)return;
      const rect=canvas.getBoundingClientRect();
      const picked=window.Scan2CADViewerPicking.pickProjectedPoint(points,p=>{
        const [x,y,z,d]=projection(p);return [(x/d+.5)*rect.width,(.5-y/d)*rect.height,d];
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
      const [p1,p2]=caliperPoints;
      const d=Math.hypot(p1[0]-p2[0],p1[1]-p2[1],p1[2]-p2[2]);
      const dx=Math.abs(p1[0]-p2[0]),dy=Math.abs(p1[1]-p2[1]),dz=Math.abs(p1[2]-p2[2]);
      const units=points.length>0?scanUnits:cadUnits;
      status.textContent=window.Scan2CADCleaningUnits.formatCaliperResult(d,[dx,dy,dz],units);
      caliperPoints=[];
    }
  });

 document.getElementById('scan-view-reset')?.addEventListener('click',()=>{yaw=.65;pitch=.38;zoom=1;draw()});
 window.scan2cadViewer={setPreview,setCadPreview,setProposalPreview,setUncertaintyPreview,setBoundaryPreview,setAxisGizmo,setFixtureComparison,showFixtureComparison,
 setProtectedRegions(regions){
   if(!Array.isArray(regions)||regions.length>32||regions.some(r=>!Array.isArray(r.center)||r.center.length!==3||!r.center.every(Number.isFinite)||!Number.isFinite(r.radius)||r.radius<=0))throw Error('Neplatné chráněné oblasti');
   protectedRegions=regions.map(r=>({center:[...r.center],radius:r.radius}));draw();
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
 startPointSelection(callback){if(!points.length||typeof callback!=='function')return false;caliperMode=false;caliperPoints=[];if(caliperBtn){caliperBtn.style.background='';caliperBtn.textContent='Měřit vzdálenost';}pickCallback=callback;status.textContent='Klikněte na bod skenu. Vybraný bod je pouze vzorek; ověřte jeho polohu.';return true},
 startMultiPointSelection(callback){if(typeof callback!=='function')return false;return this.startPointSelection(point=>callback(point)===false?false:true)},
 cancelPointSelection(){pickCallback=null;selectedPoint=null;draw()},
  clearAxisGizmo(){axisGizmo=null;axisGizmoMove=null;draw()},clearProposalPreview(message){if(fixtureComparison)showFixtureComparison('before');proposalPoints=[];uncertaintyPoints=[];fixtureComparison=null;status.textContent=message||'Návrh odstraněn; původní sken zůstává zachován.';draw()},clear(){points=[];cadPoints=[];proposalPoints=[];uncertaintyPoints=[];unknownRegions=[];unknownRegionCount=0;observedOpenBoundaries=[];protectedRegions=[];pickCallback=null;selectedPoint=null;fixtureComparison=null;axisGizmo=null;axisGizmoMove=null;status.textContent='Náhled skenu není načten.';draw()},get scanUnits(){return scanUnits},get displayedCount(){return points.length},get cadCount(){return cadPoints.length},get proposalCount(){return proposalPoints.length},get uncertaintyCount(){return uncertaintyPoints.length},get unknownRegionCount(){return unknownRegionCount}};
 draw();
})();
