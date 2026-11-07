'use strict';
// Offline native WebGL2 point-cloud and CAD surface viewer [D].
// Read-only VISUAL preview, not independent visibility/registration/measurement evidence.
(()=>{
 const canvas=document.getElementById('scan-viewport');
 if(!canvas)return;
 const status=document.getElementById('scan-viewport-status');
 let points=[],cadPoints=[],center=[0,0,0],extent=1,yaw=.65,pitch=.38,zoom=1;
 let dragging=false,last=null;
 let gl=null,software=null,program=null,buffer=null,cadBuffer=null,u={};
 try {gl=canvas.getContext('webgl2',{antialias:true,alpha:false});}catch(_){gl=null}
 if(gl){
   const vertex=`#version 300 es
     in vec3 a_position;
     uniform vec3 u_center;
     uniform float u_scale,u_yaw,u_pitch,u_zoom;
     out float v_depth;
     void main(){
       vec3 p=(a_position-u_center)*u_scale;
       float sy=sin(u_yaw),cy=cos(u_yaw),sp=sin(u_pitch),cp=cos(u_pitch);
       vec3 y=vec3(cy*p.x+sy*p.z,p.y,-sy*p.x+cy*p.z);
       vec3 v=vec3(y.x,cp*y.y-sp*y.z,sp*y.y+cp*y.z);
       float distance=3.4/u_zoom;
       float denom=max(.2,distance-v.z);
       gl_Position=vec4(v.xy*2.0,0.0,denom);
       gl_PointSize=clamp(8.0/denom,1.5,8.0);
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
     buffer=gl.createBuffer();cadBuffer=gl.createBuffer();u.center=gl.getUniformLocation(program,'u_center');
     u.scale=gl.getUniformLocation(program,'u_scale');u.yaw=gl.getUniformLocation(program,'u_yaw');
     u.pitch=gl.getUniformLocation(program,'u_pitch');u.zoom=gl.getUniformLocation(program,'u_zoom');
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
 function draw(){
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
     if(points.length>0&&buffer){
       gl.uniform3f(u.color,0.49,0.77,0.98);
       gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,points.length);
     }
     if(cadPoints.length>0&&cadBuffer){
       gl.uniform3f(u.color,0.20,0.83,0.60);
       gl.bindBuffer(gl.ARRAY_BUFFER,cadBuffer);
       gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.POINTS,0,cadPoints.length);
     }
   }else if(software){
     software.fillStyle='#0e1827';software.fillRect(0,0,canvas.width,canvas.height);
     software.fillStyle='#7fc6fb';
     for(const point of points){const [x,y,z,d]=projection(point);
       const px=(x*2/d*.5+.5)*canvas.width,py=(.5-y*2/d*.5)*canvas.height;
       software.beginPath();software.arc(px,py,Math.max(1,3/d*dpr),0,Math.PI*2);software.fill();}
     software.fillStyle='#34d399';
     for(const point of cadPoints){const [x,y,z,d]=projection(point);
       const px=(x*2/d*.5+.5)*canvas.width,py=(.5-y*2/d*.5)*canvas.height;
       software.beginPath();software.arc(px,py,Math.max(1,3/d*dpr),0,Math.PI*2);software.fill();}
   }
 }
 function setPreview(data){
   if(data.status!=='PREVIEW_ONLY'||!Array.isArray(data.display_points)||data.display_points.length>5000)
     throw Error('Neplatný návrh náhledu');
   const clean=data.display_points.map(p=>{if(!Array.isArray(p)||p.length!==3||p.some(v=>!Number.isFinite(v)))throw Error('Neplatné 3D body');return p;});
   points=clean;
   const lo=data.bounds.min,hi=data.bounds.max;
   center=lo.map((v,i)=>(v+hi[i])/2);extent=Math.max(1e-9,...hi.map((v,i)=>v-lo[i]));
   if(gl&&buffer){gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(points.flat()),gl.STATIC_DRAW);}
   zoom=1;yaw=.65;pitch=.38;
   status.textContent=`PREVIEW_ONLY · ${points.length} z ${data.total_sampled_surface_points} bodů · ${data.frame_id} · jednotka ${data.units} · obal ${data.bounds.extents.map(x=>Number(x).toFixed(2)).join(' × ')} · bez mapy pozorovatelnosti`;
   draw();
 }
 function setCadPreview(data){
   if(data.status!=='PREVIEW_ONLY'||!Array.isArray(data.display_points))throw Error('Neplatný CAD náhled');
   cadPoints=data.display_points.filter(p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite));
   if(points.length===0&&data.bounds){
     const lo=data.bounds.min,hi=data.bounds.max;
     center=lo.map((v,i)=>(v+hi[i])/2);extent=Math.max(1e-9,...hi.map((v,i)=>v-lo[i]));
   }
   if(gl&&cadBuffer){gl.bindBuffer(gl.ARRAY_BUFFER,cadBuffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(cadPoints.flat()),gl.STATIC_DRAW);}
   status.textContent=`PREVIEW_ONLY · Sken: ${points.length} b (modře) · CAD: ${cadPoints.length} b (zeleně) · ${data.frame_id||'PART_LOCAL'} · jednotka ${data.units||'mm'}`;
   draw();
 }
 canvas.addEventListener('pointerdown',e=>{dragging=true;last=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)});
 canvas.addEventListener('pointerup',()=>{dragging=false;last=null});
 canvas.addEventListener('pointercancel',()=>{dragging=false;last=null});
 canvas.addEventListener('pointermove',e=>{if(!dragging||!last)return;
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
    if(!caliperMode)return;
    const picked=pickPoint(e.clientX,e.clientY);
    if(!picked)return;
    caliperPoints.push(picked);
    if(caliperPoints.length===1){
      status.textContent=`CALIPER: 1. bod [${picked.map(v=>v.toFixed(2)).join(', ')}]. Klikněte na 2. bod pro změření vzdálenosti.`;
    }else if(caliperPoints.length>=2){
      const [p1,p2]=caliperPoints;
      const d=Math.hypot(p1[0]-p2[0],p1[1]-p2[1],p1[2]-p2[2]);
      const dx=Math.abs(p1[0]-p2[0]),dy=Math.abs(p1[1]-p2[1]),dz=Math.abs(p1[2]-p2[2]);
      status.textContent=`CALIPER VÝSLEDEK: vzdálenost = ${d.toFixed(3)} mm (dx=${dx.toFixed(2)}, dy=${dy.toFixed(2)}, dz=${dz.toFixed(2)} mm)`;
      caliperPoints=[];
    }
  });

 document.getElementById('scan-view-reset')?.addEventListener('click',()=>{yaw=.65;pitch=.38;zoom=1;draw()});
 window.scan2cadViewer={setPreview,setCadPreview,clear(){points=[];cadPoints=[];status.textContent='Náhled skenu není načten.';draw()},get displayedCount(){return points.length},get cadCount(){return cadPoints.length}};
 draw();
})();
