'use strict';
const $=id=>document.getElementById(id);
const state={project:null,projects:[],asset:null,proposal:null,candidate:null,designProposal:null,frame:null,cleanWorkflow:null,cadReconstructionAvailable:null,smartGpuReconstructionAvailable:null,pendingMultiscanAssetIds:null,pendingMultiscanCalibratedIds:null};
const photoAnnotationState={photoId:null,projectId:null,annotations:[],points:[],image:null};
let designGeneration=0;
let savedProjectGeneration=0;
const plateKeys=['length','width','thickness','hole_diameter','pitch_x','pitch_y'];
const sleeveKeys=['outer_radius','bore_radius','height'];
const bracketKeys=['arm_length_x','arm_length_z','width','thickness','hole_diameter'];
const generalKeys=['bbox_x','bbox_y','bbox_z','point_count'];
const organicKeys=['overall_length_mm','profile_height_mm','extrusion_depth_mm','control_points_count'];
const rotaryKeys=['total_length_mm','stage_count','max_diameter_mm','min_diameter_mm'];
function parameterKeys(family){
 if(family==='COAXIAL_THROUGH_BORE_SLEEVE')return sleeveKeys;
 if(family==='ANGLE_BRACKET_L')return bracketKeys;
 if(family==='GENERAL_ARBITRARY')return generalKeys;
 if(family==='ORGANIC_SPLINE_PROFILE')return organicKeys;
 if(family==='STEPPED_ROTARY_SHAFT')return rotaryKeys;
 return plateKeys;
}
const labels={length:'Délka [mm]',width:'Šířka [mm]',thickness:'Tloušťka [mm]',hole_diameter:'Průměr otvoru [mm]',pitch_x:'Rozteč X [mm]',pitch_y:'Rozteč Y [mm]',outer_radius:'Vnější poloměr [mm]',bore_radius:'Poloměr průchozího otvoru [mm]',height:'Výška pouzdra [mm]',arm_length_x:'Délka ramene X [mm]',arm_length_z:'Délka ramene Z [mm]',bbox_x:'Rozměr X [mm]',bbox_y:'Rozměr Y [mm]',bbox_z:'Rozměr Z [mm]',point_count:'Počet bodů skenu',overall_length_mm:'Celková délka [mm]',profile_height_mm:'Výška profilu [mm]',extrusion_depth_mm:'Hloubka vytažení [mm]',control_points_count:'Počet řídicích bodů',total_length_mm:'Celková délka hřídele [mm]',stage_count:'Počet stupňů',max_diameter_mm:'Max. průměr [mm]',min_diameter_mm:'Min. průměr [mm]'};
function candidateHasEditableParameters(doc){
 if(!doc?.cad_ir)return false;
 const family=doc.cad_ir.family||'PLATE_FOUR_HOLES';
 if(!['PLATE_FOUR_HOLES','COAXIAL_THROUGH_BORE_SLEEVE','ANGLE_BRACKET_L','GENERAL_ARBITRARY','ORGANIC_SPLINE_PROFILE','STEPPED_ROTARY_SHAFT'].includes(family))return false;
 return parameterKeys(family).every(key=>Number.isFinite(Number(doc.cad_ir?.parameters?.[key]?.value)));
}
function report(message){$('log').textContent=message+'\n'+new Date().toLocaleTimeString()}
function controls(){
 const compare=$('reference-compare');
 if(compare&&compare.dataset.projectId!==(state.project?.id||'')){
  compare.hidden=true;compare.open=false;compare.dataset.projectId='';
  $('reference-compare-choices').replaceChildren();$('reference-compare-image').removeAttribute('src');
 }
 const derived=state.asset?.source_kind==='DERIVED_CAD';
 $('upload').disabled=!state.project;
 $('scan-view-load').disabled=!state.project||!state.asset;
 $('calibrate').disabled=!state.asset||!!state.asset.calibrated;
 $('calibrate-multi').disabled=!state.asset||!!state.asset.calibrated;
 $('load-calibration').disabled=!state.asset||derived;
 $('frame-register').disabled=!state.asset||derived||!state.asset.calibrated||!!state.frame;
 $('frame-load').disabled=!state.asset||derived||!state.asset.calibrated;
 $('analyze').disabled=!state.asset||derived;
 $('load-proposal').disabled=!state.asset||derived;
 $('build').disabled=!state.proposal;
 $('load-exports').disabled=!state.project;
 $('refresh-candidates').disabled=!state.project;
 $('load-candidate').disabled=!state.project||!$('candidate-list').value;
 $('continue-candidate').disabled=!state.project||!$('candidate-list').value;
 $('rebuild').disabled=!candidateHasEditableParameters(state.candidate);
 $('da-propose').disabled=!state.asset||derived||!state.asset.calibrated;
 $('da-load-proposal').disabled=!state.asset||derived;
 $('da-build').disabled=!state.designProposal||state.designProposal.collision_result==='POSSIBLE_COLLISION';
 $('da-load-exports').disabled=!state.project;
 $('cad-view-load').disabled=!state.project||(!state.candidate&&!$('candidate-list').value);
 if($('cad-dxf-export'))$('cad-dxf-export').disabled=!state.project||(!state.candidate&&!$('candidate-list').value)||state.candidate?.validation?.status==='OPEN_SURFACE';
 if($('metrology-cert-view'))$('metrology-cert-view').disabled=!state.project||(!state.candidate&&!$('candidate-list').value)||state.candidate?.validation?.status==='OPEN_SURFACE';
 if($('const-add'))$('const-add').disabled=!state.project;
 applyCleaningCoordinateSpace(state.asset?.calibrated?'MM':'SOURCE_UNITS');
 if($('const-list'))$('const-list').disabled=!state.project;
 if($('const-solve'))$('const-solve').disabled=!state.project;
 if($('compiler-build'))$('compiler-build').disabled=!state.project;
 updateWizardRunAvailability();
}
function clearDraft(){designGeneration++;state.proposal=null;state.candidate=null;state.designProposal=null;state.cleanWorkflow=null;
 $('da-report').textContent='Návrh ještě nebyl načten.';$('da-mounts').value='';
 $('da-build-confirm').checked=false;$('da-unknown-ack').checked=false;
 $('da-validation').textContent='Bez potvrzení se CAD nevytvoří.';$('da-downloads').replaceChildren();
 $('candidate-list').replaceChildren(new Option('Vyberte uložený model…',''));
 $('rebuild-params').replaceChildren();$('lineage').textContent='Historie není načtena.';
 $('unlock-edited').checked=false;$('rebuild-confirm').checked=false;$('proposal').textContent='Návrh není načten.';$('params').replaceChildren();
 if($('clean-review'))$('clean-review').textContent='Nejdřív vyberte projekt a skeny.';
 if($('clean-comparison'))$('clean-comparison').hidden=true;
 if($('clean-confirm-faces'))$('clean-confirm-faces').checked=false;
 if($('clean-mask-controls')){$('clean-mask-controls').hidden=true;$('clean-mask-controls').replaceChildren()}
 if($('clean-confirm-wrap'))$('clean-confirm-wrap').hidden=true;
 if($('clean-confirm'))$('clean-confirm').checked=false;
 if($('clean-download'))$('clean-download').replaceChildren();
 cleanState.axisOrigin=null;cleanState.axisDirection=null;cleanState.crossNormals=null;cleanState.basePlanePoint=null;cleanState.basePlaneNormal=null;cleanState.exclusions=[];
 $('validation').textContent='Validace dosud neproběhla.';$('downloads').replaceChildren();controls()}
function clearAsset(){window.scan2cadViewer?.clear();state.frame=null;state.asset=null;$('asset').textContent='Dosud není vybrán žádný sken.';
 $('asset-list').replaceChildren(new Option('Vyberte uložený sken…',''));clearDraft()}
function cleaningInputValue(value,digits=3){if(value===null||value===undefined||value==='')return '';const number=Number(value);return Number.isFinite(number)?number.toFixed(digits):''}
function revision(){if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');return state.project.revision}
function updateRevision(value){state.project.revision=value;
 $('project').textContent=state.project.name+' · revize '+value;
 const projects=$('project-list'),selected=projects?.selectedOptions?.[0];
 if(selected&&projects.value===state.project.id)selected.textContent=projectChoiceLabel(state.project)}
async function api(path,method='GET',body=null,binary=false,timeoutMs=0){
 const headers={};
 if(body&&!binary)headers['Content-Type']='application/json';
 const controller=timeoutMs>0?new AbortController():null;
 const timeout=controller?setTimeout(()=>controller.abort(),timeoutMs):null;
 try{
  const r=await fetch('/api/v1'+path,{method,headers,credentials:'same-origin',body:body?(binary?body:JSON.stringify(body)):undefined,signal:controller?.signal});
  let data;try{data=await r.json()}catch{data={}};
  if(!r.ok){const error=Error('API request failed');error.status=r.status;error.data=data;throw error}return data;
 }catch(error){
  if(controller?.signal.aborted){const timeoutError=Error('API request timed out');timeoutError.name='TimeoutError';throw timeoutError}
  throw error;
 }finally{if(timeout!==null)clearTimeout(timeout)}
}
async function run(action){try{await action()}catch(e){
 if($('wizard-upload-progress'))$('wizard-upload-progress').style.display='none';
 const failedStep=$('wizard-step-3');
 if(failedStep&&failedStep.style.display!=='none'){
  setWizardStep(2);
   resetWizardProgress();
 }
 report(window.Scan2CADErrorCopy?.friendlyErrorMessage(e)||'Nepodařilo se dokončit tento krok. Zkuste to znovu.')
}}
function projectChoiceName(project){
 const current=state.projects.find(item=>item.id===project.id)||project;
 const same=state.projects.filter(item=>item.name===current.name);
 let distinct='';
 if(same.length>1){
  const createdAt=Date.parse(current.created_at);
  const timestamp=Number.isFinite(createdAt)?new Intl.DateTimeFormat('cs-CZ',{dateStyle:'short',timeStyle:'medium'}).format(createdAt):'datum neznámé';
  const ordinal=same.findIndex(item=>item.id===current.id)+1;
  distinct=` · založeno ${timestamp} · projekt ${ordinal}`;
 }
 return `${current.name}${distinct}`
}
function projectChoiceLabel(project){return `${projectChoiceName(project)} · rev ${project.revision}`}
async function refreshProjects(){const list=await api('/projects');state.projects=list;const menu=$('project-list');
 menu.replaceChildren(new Option('Vyberte uložený projekt…',''));
 for(const p of list)menu.add(new Option(projectChoiceLabel(p),p.id));return list}
async function refreshAssets(){const projectId=state.project.id;const list=await api(`/projects/${projectId}/assets`);if(state.project?.id!==projectId)return [];const menu=$('asset-list');
 menu.replaceChildren(new Option('Vyberte uložený sken…',''));
 for(const a of list)menu.add(new Option(a.original_name,a.asset_id));
 fillCleaningAssetSelectors(list);return list}
async function refreshReferencePhotos(){
 if(!state.project||!$('wizard-reference-photos'))return [];
 const projectId=state.project.id,result=await api(`/projects/${projectId}/reference-photos`);
 if(state.project?.id!==projectId)return [];
 const gallery=$('wizard-reference-photos');gallery.replaceChildren();
 const compare=$('reference-compare'),choices=$('reference-compare-choices'),preview=$('reference-compare-image');
 const photos=result.photos||[];
 const previous=compare.dataset.projectId===projectId?compare.dataset.photoId:'';
 compare.dataset.projectId=projectId;choices.replaceChildren();
 compare.hidden=!photos.length;
 if(!photos.length){compare.open=false;compare.dataset.photoId='';preview.removeAttribute('src');preview.alt=''}
 function selectPhoto(photo){
  compare.dataset.photoId=photo.photo_id;preview.src=photo.url;preview.alt=`Referenční fotka: ${photo.original_name}`;
  for(const button of choices.children)button.setAttribute('aria-pressed',String(button.dataset.photoId===photo.photo_id));
  loadPhotoAnnotationEditor(projectId,photo).catch(error=>setPhotoAnnotationStatus(error.message||'Označení fotky se nepodařilo načíst.'));
 }
 for(const [index,photo] of photos.entries()){
  const button=document.createElement('button');button.type='button';button.dataset.photoId=photo.photo_id;
  button.textContent=`Fotka ${index+1}`;button.title=photo.original_name;
  button.setAttribute('aria-label',`Zobrazit fotku ${index+1}: ${photo.original_name}`);
  button.onclick=()=>selectPhoto(photo);choices.append(button);
 }
 if(photos.length)selectPhoto(photos.find(photo=>photo.photo_id===previous)||photos[0]);
 for(const photo of result.photos||[]){
  const figure=document.createElement('figure');figure.style.cssText='margin:0;width:92px';
  const image=document.createElement('img');image.src=photo.url;image.alt=`Referenční fotka: ${photo.original_name}`;
  image.loading='lazy';image.style.cssText='width:92px;height:92px;object-fit:cover;border-radius:6px;border:1px solid #334a66';
  const caption=document.createElement('figcaption');caption.textContent=photo.original_name;caption.style.cssText='font-size:.7rem;color:#cbd5e1;overflow-wrap:anywhere';
  figure.append(image,caption);gallery.append(figure);
 }
 if(!result.photos?.length){const note=document.createElement('span');note.className='muted';note.textContent='Zatím bez fotek.';gallery.append(note)}
 return result.photos||[];
}
function setPhotoAnnotationStatus(message){const status=$('photo-annotation-status');if(status)status.textContent=message}
function photoAnnotationTypeLabel(type){return ({target_part:'Díl k zachování',fixture:'Přípravek nebo stojan',intentional_feature:'Záměrný detail',unknown:'Nejistá oblast'})[type]||'Oblast'}
function drawPhotoAnnotationCanvas(){
 const canvas=$('photo-annotation-canvas'),ctx=canvas?.getContext('2d');if(!canvas||!ctx)return;
 const {image,annotations,points}=photoAnnotationState;if(!image||!canvas.width||!canvas.height)return;
 ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(image,0,0,canvas.width,canvas.height);
 const colors={target_part:'#34d399',fixture:'#fb923c',intentional_feature:'#60a5fa',unknown:'#facc15'};
 function paint(polygon,color,dashed=false){
  if(!polygon?.length)return;ctx.beginPath();polygon.forEach((point,index)=>{const x=Number(point.x)*canvas.width,y=Number(point.y)*canvas.height;index?ctx.lineTo(x,y):ctx.moveTo(x,y)});
  if(polygon.length>=3)ctx.closePath();ctx.strokeStyle=color;ctx.lineWidth=Math.max(2,canvas.width/360);ctx.setLineDash(dashed?[8,5]:[]);ctx.stroke();ctx.setLineDash([]);
  for(const point of polygon){ctx.beginPath();ctx.arc(Number(point.x)*canvas.width,Number(point.y)*canvas.height,Math.max(3,canvas.width/220),0,Math.PI*2);ctx.fillStyle=color;ctx.fill()}
 }
 for(const annotation of annotations)paint(annotation.polygon,colors[annotation.region_type]||'#fff');
 paint(points,'#e879f9',true);
 $('photo-annotation-save').disabled=points.length<3;
}
function renderPhotoAnnotationList(){
 const list=$('photo-annotation-list');if(!list)return;list.replaceChildren();
 if(!photoAnnotationState.annotations.length){list.textContent='Zatím bez označených oblastí.';return}
 for(const item of photoAnnotationState.annotations){const row=document.createElement('div');row.textContent=`${photoAnnotationTypeLabel(item.region_type)}${item.note?`: ${item.note}`:''} · pouze fotka`;list.append(row)}
}
async function loadPhotoAnnotationEditor(projectId,photo){
 photoAnnotationState.projectId=projectId;photoAnnotationState.photoId=photo.photo_id;photoAnnotationState.points=[];photoAnnotationState.annotations=[];
 $('photo-annotation-note').value='';
 const canvas=$('photo-annotation-canvas');canvas.style.cssText='display:block;width:100%;height:auto;max-height:270px;margin:8px 0;background:#0e1827;border-radius:8px;cursor:crosshair;touch-action:none';
 if(!canvas.dataset.bound){
  canvas.dataset.bound='true';
  canvas.addEventListener('click',event=>{
   if(!photoAnnotationState.image)return;const rect=canvas.getBoundingClientRect();
   photoAnnotationState.points.push([Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width)),Math.max(0,Math.min(1,(event.clientY-rect.top)/rect.height))]);drawPhotoAnnotationCanvas();
   setPhotoAnnotationStatus(`${photoAnnotationState.points.length} bodů. Přidejte alespoň 3 a uložte obrys.`);
  });
  $('photo-annotation-undo').onclick=()=>{photoAnnotationState.points.pop();drawPhotoAnnotationCanvas();setPhotoAnnotationStatus('Poslední bod vrácen.')};
  $('photo-annotation-clear').onclick=()=>{photoAnnotationState.points=[];drawPhotoAnnotationCanvas();setPhotoAnnotationStatus('Obrys zrušen.')};
  $('photo-annotation-save').onclick=savePhotoAnnotation;
 }
 const result=await api(`/projects/${projectId}/reference-photos/${photo.photo_id}/annotations`);
 if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId)return;
 photoAnnotationState.annotations=result.annotations||[];renderPhotoAnnotationList();
 const image=new Image();image.onload=()=>{
  if(photoAnnotationState.photoId!==photo.photo_id)return;const scale=Math.min(1,1200/image.naturalWidth,900/image.naturalHeight);
  canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
  photoAnnotationState.image=image;drawPhotoAnnotationCanvas();setPhotoAnnotationStatus('Klikáním označte oblast. Označení zůstává jen ve fotce.');
 };image.onerror=()=>setPhotoAnnotationStatus('Fotku se nepodařilo načíst.');image.src=photo.url;
}
async function savePhotoAnnotation(){
 const {projectId,photoId,points}=photoAnnotationState;if(!projectId||!photoId||points.length<3)return;
 const project=await api(`/projects/${projectId}`);const button=$('photo-annotation-save');button.disabled=true;
 try{
  await api(`/projects/${projectId}/reference-photos/${photoId}/annotations`,{method:'POST',body:JSON.stringify({
   expected_revision:project.revision,region_type:$('photo-annotation-type').value,
   polygon:points,note:$('photo-annotation-note').value
  })});
  photoAnnotationState.points=[];$('photo-annotation-note').value='';
  const photo={photo_id:photoId,url:`/api/v1/projects/${projectId}/reference-photos/${photoId}`};
  await loadPhotoAnnotationEditor(projectId,photo);
  setPhotoAnnotationStatus('Označení uloženo. Je jen ve fotce; geometrie se nezměnila.');
 }catch(error){setPhotoAnnotationStatus(error.message||'Označení se nepodařilo uložit.');button.disabled=points.length<3}
}
async function uploadReferencePhotos(files){
 if(!state.project)throw Error('Nejprve nahrajte sken.');
 for(const file of files){
  const result=await api(`/projects/${state.project.id}/reference-photos?expected_revision=${revision()}&filename=${encodeURIComponent(file.name)}`,'POST',await file.arrayBuffer(),true);
  updateRevision(result.revision);
 }
 await refreshReferencePhotos();
 report(`Přidáno fotek: ${files.length}. Jde o vizuální podklady, ne měřítko.`);
}
function selectAsset(a){window.scan2cadViewer?.clear();state.frame=null;state.asset=a;state.pendingMultiscanAssetIds=null;state.pendingMultiscanCalibratedIds=null;clearDraft();
 document.querySelectorAll('.scale-preset-btn').forEach(btn=>{btn.style.background='#1e293b';btn.setAttribute('aria-pressed','false')});
 for(const id of ['wizard-scale-input','wizard-scale-reference','wizard-custom-scale-input','wizard-custom-scale-reference'])if($(id))$(id).value='';
 if($('wizard-custom-scale-panel'))$('wizard-custom-scale-panel').hidden=true;
 $('frame-report').textContent='Zarovnání modelu není potvrzené.';$('frame-confirm').checked=false;
 $('calibration-report').textContent=a.source_kind==='DERIVED_CAD'?'Jednotky odvozeného modelu: mm. Nejde o nové měření.':a.calibrated?'Měřítko je uložené v projektu.':'Měřítko není potvrzené.';
 $('asset').textContent=a.original_name;controls();updateWizardRunAvailability()}
function renderDraft(doc){state.proposal=doc;
 $('proposal').textContent=JSON.stringify(doc,null,2);$('params').replaceChildren();
 $('cad-confirm-label').textContent=doc.family==='COAXIAL_THROUGH_BORE_SLEEVE'?
  'Potvrzuji souosé pouzdro, průchozí otvor, orientaci osy a upravené rozměry.':
  (doc.family==='ANGLE_BRACKET_L'?
  'Potvrzuji úhlový L-držák, otvory na ramenou a upravené rozměry.':
  (doc.family==='GENERAL_ARBITRARY'?
  'Potvrzuji návrh obecného tělesa a jeho rozměry.':
  (doc.family==='ORGANIC_SPLINE_PROFILE'?
  'Potvrzuji organický spline profil a upravené rozměry.':
  (doc.family==='STEPPED_ROTARY_SHAFT'?
  'Potvrzuji stupňovitou rotační hřídel a upravené rozměry.':
  'Potvrzuji destičku se čtyřmi průchozími otvory a upravené rozměry.'))));
 for(const k of parameterKeys(doc.family)){const label=document.createElement('label');label.textContent=labels[k]||k;
  const input=document.createElement('input');input.id='value-'+k;input.type='number';input.step='any';input.min='0.000001';
  input.value=String(doc.parameters[k]);label.append(input);$('params').append(label)}
 $('cad-confirm').checked=false;controls();
}
async function refreshCandidates(){
 if(!state.project)return [];
 const projectId=state.project.id,list=await api(`/projects/${projectId}/cad/candidates`);
 if(state.project?.id!==projectId)return [];
 const menu=$('candidate-list'),keep=menu.value;
 menu.replaceChildren(new Option('Vyberte uložený model…',''));
 for(const [index,candidate] of list.entries()){
  const comparison=candidate.geometry_comparison;
  const previousIndex=comparison?.same_as_candidate_id
   ?list.findIndex(item=>item.candidate_id===comparison.same_as_candidate_id)+1:0;
  const label=comparison?.status==='IDENTICAL_FILE'&&previousIndex>0
   ?`Návrh ${index+1} · stejný povrch jako návrh ${previousIndex}`
   :`Návrh ${index+1}`;
  menu.add(new Option(label,candidate.candidate_id));
 }
 if(list.some(c=>c.candidate_id===keep))menu.value=keep;
 controls();return list;
}
const savedProjects=$('wizard-saved-projects');
if(savedProjects)savedProjects.addEventListener('toggle',()=>{
 if(!savedProjects.open){savedProjectGeneration++;return}
 $('wizard-saved-models').hidden=true;$('wizard-saved-scans').hidden=true;$('wizard-saved-cleaning').hidden=true;
 $('wizard-open-model').disabled=true;$('wizard-open-scan').disabled=true;$('wizard-open-cleaning').disabled=true;
 $('wizard-saved-status').textContent='Načítám projekty…';
 run(async()=>{
  const generation=++savedProjectGeneration,projects=await api('/projects');
  if(generation!==savedProjectGeneration)return;
  state.projects=projects;
  const menu=$('wizard-project-select');menu.replaceChildren(new Option('Vyberte projekt…',''));
  const advanced=$('project-list'),previous=advanced.value;
  advanced.replaceChildren(new Option('Vyberte uložený projekt…',''));
  for(const project of projects){menu.add(new Option(projectChoiceName(project),project.id));advanced.add(new Option(projectChoiceLabel(project),project.id));}
  if(projects.some(project=>project.id===previous))advanced.value=previous;
  $('wizard-saved-status').textContent=projects.length?'':'Zatím nemáte žádný uložený projekt.';
 });
});
if($('wizard-project-select'))$('wizard-project-select').onchange=()=>run(async()=>{
 const generation=++savedProjectGeneration,id=$('wizard-project-select').value;
 $('wizard-saved-models').hidden=true;$('wizard-saved-scans').hidden=true;$('wizard-saved-cleaning').hidden=true;$('wizard-saved-multiscan').hidden=true;
 $('wizard-open-model').disabled=true;$('wizard-open-scan').disabled=true;$('wizard-open-cleaning').disabled=true;$('wizard-open-multiscan').disabled=true;
 if(!id){$('wizard-saved-status').textContent='';return}
 $('wizard-saved-status').textContent='Načítám projekt…';
 const project=await api('/projects/'+id);
 if(generation!==savedProjectGeneration)return;
 invalidateCleaningReview();clearCleaningExclusions();clearCleaningHistory();
 state.project=project;state.multiscan=null;clearAsset();updateRevision(project.revision);$('project-list').value=id;
 const assets=await refreshAssets();if(generation!==savedProjectGeneration||state.project?.id!==id)return;
 const candidates=await refreshCandidates();if(generation!==savedProjectGeneration||state.project?.id!==id)return;
 await refreshReferencePhotos();if(generation!==savedProjectGeneration||state.project?.id!==id)return;
 const workflows=await api(`/projects/${id}/workflows`);if(generation!==savedProjectGeneration||state.project?.id!==id)return;
 const models=$('wizard-model-select');models.replaceChildren(new Option('Vyberte model…',''));
 for(const [index,candidate] of candidates.entries())models.add(new Option(`Návrh ${index+1}`,candidate.candidate_id));
 const scans=$('wizard-scan-select');scans.replaceChildren(new Option('Vyberte sken…',''));
 for(const asset of assets)scans.add(new Option(asset.original_name,asset.asset_id));
 const cleanings=$('wizard-cleaning-select');cleanings.replaceChildren(new Option('Vyberte úpravu…',''));
 for(const item of cleaningHistoryOptions(workflows))cleanings.add(new Option(item.label,item.id));
 const multiscanReviews=window.Scan2CADMultiscanReview.listPendingMultiscanReviews(workflows);
 const multiscanMenu=$('wizard-multiscan-select');multiscanMenu.replaceChildren(new Option('Vyberte zarovnání…',''));
 for(const item of multiscanReviews){
  const sources=item.sourceNames.length?item.sourceNames.join(' + '):'Více skenů';
  const updated=Number.isFinite(Date.parse(item.updatedAt))?` · ${new Date(item.updatedAt).toLocaleString('cs-CZ')}`:'';
  multiscanMenu.add(new Option(`${sources}${updated}`,item.id));
 }
 $('wizard-saved-models').hidden=!candidates.length;$('wizard-saved-scans').hidden=!assets.length;
 $('wizard-saved-cleaning').hidden=cleanings.options.length===1;
 $('wizard-saved-multiscan').hidden=!multiscanReviews.length;
 $('wizard-saved-status').textContent=multiscanReviews.length?'V projektu čeká kontrola zarovnání více skenů.':cleanings.options.length>1?'Vyberte model, sken nebo rozpracovanou úpravu.':candidates.length?'Vyberte model ke kontrole.':assets.length?'Projekt zatím nemá model. Pokračujte se skenem.':'Projekt zatím neobsahuje sken.';
});
if($('wizard-model-select'))$('wizard-model-select').onchange=()=>{
 savedProjectGeneration++;$('wizard-open-model').disabled=!$('wizard-model-select').value;
};
if($('wizard-scan-select'))$('wizard-scan-select').onchange=()=>{
 savedProjectGeneration++;$('wizard-open-scan').disabled=!$('wizard-scan-select').value;
};
if($('wizard-multiscan-select'))$('wizard-multiscan-select').onchange=()=>{
 savedProjectGeneration++;$('wizard-open-multiscan').disabled=!$('wizard-multiscan-select').value;
};
if($('wizard-cleaning-select'))$('wizard-cleaning-select').onchange=()=>{
 savedProjectGeneration++;$('wizard-open-cleaning').disabled=!$('wizard-cleaning-select').value;
};
if($('wizard-open-cleaning'))$('wizard-open-cleaning').onclick=()=>run(async()=>{
 const id=$('wizard-cleaning-select').value;if(!state.project||!id)throw Error('Vyberte rozpracovanou úpravu.');
 const projectId=state.project.id,generation=++savedProjectGeneration;
 $('advanced-tools-section').open=true;$('scan-cleaning-panel').open=true;
 await openCleaningWorkflow(id);
 if(generation===savedProjectGeneration&&state.project?.id===projectId)$('scan-cleaning-panel').scrollIntoView({block:'start'});
});
if($('wizard-open-scan'))$('wizard-open-scan').onclick=()=>run(async()=>{
 const id=$('wizard-scan-select').value;if(!state.project||!id)throw Error('Vyberte uložený sken.');
 savedProjectGeneration++;$('asset-list').value=id;await $('asset-list').onchange();
});
if($('wizard-open-multiscan'))$('wizard-open-multiscan').onclick=()=>run(async()=>{
 const workflowId=$('wizard-multiscan-select').value,projectId=state.project?.id;
 if(!projectId||!workflowId)throw Error('Vyberte rozpracované zarovnání skenů.');
 const generation=++savedProjectGeneration,button=$('wizard-open-multiscan');button.disabled=true;
 try{
  const status=await api(`/projects/${projectId}/multiscan/${workflowId}`);
  if(generation!==savedProjectGeneration||state.project?.id!==projectId)return;
  if(status.status!=='REVIEW_REQUIRED')throw Error('Tento návrh již není čekající kontrola. Načtěte projekt znovu.');
  const savedPreview=await api(`/projects/${projectId}/multiscan/${workflowId}/preview`);
  if(generation!==savedProjectGeneration||state.project?.id!==projectId)return;
  if(savedPreview.status!=='REVIEW_REQUIRED'||savedPreview.revision!==status.revision)
   throw Error('Projekt se při obnově návrhu změnil. Načtěte projekt znovu a zkontrolujte aktuální stav.');
  updateRevision(status.revision);
  renderMultiscanReview({...status,...savedPreview,workflow_id:workflowId});
  setWizardStep(1);
  $('wizard-saved-status').textContent='Obnovený návrh zarovnání čeká na vaši kontrolu.';
 }catch(error){button.disabled=false;throw error;}
});
if($('wizard-open-model'))$('wizard-open-model').onclick=()=>run(async()=>{
 const projectId=state.project?.id,id=$('wizard-model-select').value,generation=++savedProjectGeneration;
 if(!projectId||!id)throw Error('Vyberte uložený model.');
 $('wizard-open-model').disabled=true;$('wizard-saved-status').textContent='Načítám uložený model…';
 try{
  const doc=await api(`/projects/${projectId}/cad/candidates/${id}`,'GET',null,false,15_000);
  doc.validation=await api(`/projects/${projectId}/cad/candidates/${id}/validate`,'GET',null,false,30_000);
  if(generation!==savedProjectGeneration||state.project?.id!==projectId||$('wizard-model-select').value!==id)return;
  const storedCheck=window.Scan2CADErrorCopy?.savedCandidateValidation(doc);
  if(!storedCheck){
    $('wizard-saved-status').textContent='Model se nepodařilo načíst nebo ověřit. Zkuste jiný návrh nebo pokračujte se skenem.';return;
  }
  const checked=storedCheck;
  if(!['VALID','OPEN_SURFACE'].includes(checked.status)){
   $('wizard-saved-status').textContent='Model se nepodařilo ověřit. Zkuste jiný návrh nebo pokračujte se skenem.';return;
  }
  doc.validation={...doc.validation,...checked,volume_mm3:checked.status==='OPEN_SURFACE'?null:doc.validation?.volume_mm3};
  const metrology=doc.lineage?.metrology||{},rms=typeof metrology.rms_deviation_mm==='number'?metrology.rms_deviation_mm:NaN;
  if($('m-stat-grade'))$('m-stat-grade').textContent=window.Scan2CADErrorCopy?.metrologyStatusLabel(metrology)||'Neověřeno';
  if($('m-stat-rms'))$('m-stat-rms').textContent=Number.isFinite(rms)?`${rms.toFixed(3)} mm`:'Nezměřeno';
  if($('m-stat-volume'))$('m-stat-volume').textContent=doc.validation.volume_mm3!=null?`${Math.round(doc.validation.volume_mm3).toLocaleString()} mm³`:'—';
  if($('m-stat-prims'))$('m-stat-prims').textContent=Number.isFinite(doc.lineage?.primitives_detected_count)?`${doc.lineage.primitives_detected_count} prvků`:'Nezjištěno';
  $('candidate-list').value=id;renderCandidate(doc);setWizardResultCopy(doc);renderWizardDownloads(doc);setWizardStep(4);
  $('wizard-saved-status').textContent=checked.status==='OPEN_SURFACE'
   ?'Otevřený povrch načten ke kontrole; není to uzavřené těleso.'
   :'Kandidát načten ke kontrole.';
  void loadSavedCandidatePreviews(doc,projectId,id,generation);
 }catch(error){
  if(generation===savedProjectGeneration&&state.project?.id===projectId)$('wizard-saved-status').textContent=error.name==='TimeoutError'
   ?'Server neodpověděl včas. Zkuste model načíst znovu.'
   :'Model se nepodařilo načíst nebo ověřit. Zkuste jiný návrh nebo pokračujte se skenem.';
  throw error;
 }finally{
  if(generation===savedProjectGeneration)$('wizard-open-model').disabled=!$('wizard-model-select').value;
 }
});
async function loadSavedCandidatePreviews(doc,projectId,id,generation){
 const sourceAssetId=window.Scan2CADErrorCopy?.candidateSourceAssetId(doc,state.project?.assets);
 const results=await Promise.allSettled([
  sourceAssetId?loadAssetPreview(sourceAssetId):Promise.resolve(null),
  api(`/projects/${projectId}/cad/candidates/${id}/preview`),
 ]);
 if(generation!==savedProjectGeneration||state.project?.id!==projectId||$('wizard-model-select').value!==id)return;
 if(results[1].status==='fulfilled')window.scan2cadViewer?.setCadPreview(results[1].value);
 window.scan2cadViewer?.setUnknownRegions(window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(doc)||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(doc)||[]);
 const scanMissing=!!sourceAssetId&&results[0].status!=='fulfilled';
 const cadMissing=results[1].status!=='fulfilled';
 if(scanMissing||cadMissing)$('wizard-saved-status').textContent=`Model načten ke kontrole.${scanMissing?' Původní sken se nepodařilo načíst.':''}${cadMissing?' 3D náhled modelu se nepodařilo načíst.':''}`;
}
function renderCandidate(doc){
 state.candidate=doc;
 window.scan2cadViewer?.setUnknownRegions(window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(doc)||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(doc)||[]);
 const open=doc.validation?.status==='OPEN_SURFACE', deviation=doc.validation?.simplification_deviation?.max_mm;
 const planarFitDeviation=doc.validation?.planar_patch_aggregation?.max_projection_mm;
 const qualityReview=doc.validation?.simplification_quality_review?.status==='REVIEW_REQUIRED';
 $('lineage').textContent=(open?'Model je otevřený povrch; chybějící místa zůstávají neznámá. Nejde o uzavřené těleso.':
  'Model je uložený jako kandidát ke kontrole. Rozměry a úplnost skenu ověřte před použitím.')+
  (doc.lineage?.parent_candidate_id?' Vznikl úpravou předchozího modelu.':' Původní sken zůstává zachován.')+
  (Number.isFinite(deviation)?` Odhad největší odchylky zjednodušení ze vzorku: ${deviation.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} mm; nejde o kalibrované měření.`:'')+
  (Number.isFinite(planarFitDeviation)&&planarFitDeviation>0?` Odhad odchylky fitu ploch: ${planarFitDeviation.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} mm; nejde o kalibrované měření.`:'')+
  (qualityReview?' Odhad odchylky překročil limit zjednodušení; před použitím zkontrolujte náhled.':'')+
  (!candidateHasEditableParameters(doc)?' Tuto síť nelze měnit úpravou rozměrů; pokračujte v úpravě modelu pomocí nástrojů čištění.':'');
 $('rebuild-params').replaceChildren();
 for(const key of candidateHasEditableParameters(doc)?parameterKeys(doc.cad_ir.family):[]){
  const label=document.createElement('label');label.textContent=labels[key]+' · zamčeno';
  const input=document.createElement('input');input.id='edit-'+key;input.type='number';input.step='any';
  input.min='0.000001';input.value=String(doc.cad_ir.parameters[key].value);
  label.append(input);$('rebuild-params').append(label);
 }
 $('unlock-edited').checked=false;$('rebuild-confirm').checked=false;controls();
}
function showDownloads(artifacts,target='downloads'){$(target).replaceChildren();
 for(const [name,artifact] of Object.entries(artifacts)){
  const a=document.createElement('a');a.href='#';a.textContent=name;
  a.onclick=async event=>{event.preventDefault();try{
    await downloadFileFromUrl(artifact.url,name,artifact.sha256,true);
  }catch(e){report(window.Scan2CADErrorCopy?.friendlyErrorMessage(e)||'Stažení se nepodařilo bezpečně ověřit. Zkuste to znovu.')}};
  $(target).append(a);
 }
}
$('backup-export').onclick=()=>run(async()=>{
 if(!$('backup-confirm').checked)throw Error('Výslovně potvrďte, že export není šifrovaný.');
 $('backup-export').disabled=true;
 try {
   const response=await fetch('/api/v1/workspace/backup',{method:'POST',
     credentials:'same-origin',headers:{'Content-Type':'application/json'},
     body:JSON.stringify({acknowledge_unencrypted:true})});
   if(!response.ok)throw Error('Export odmítnut: HTTP '+response.status+' '+await response.text());
   const payload=await response.blob();
   const uri=URL.createObjectURL(payload);const link=document.createElement('a');
   link.href=uri;link.download='scan2cad-workspace.s2cbak';link.click();
   setTimeout(()=>URL.revokeObjectURL(uri),30000);
   $('backup-confirm').checked=false;report('Záloha stažena: nešifrovaný archiv všech projektů.');
 }finally{$('backup-export').disabled=false;}
});
$('scan-view-load').onclick=()=>run(async()=>{
 if(!state.project||!state.asset)throw Error('Zvolte nejprve sken.');
 await loadAssetPreview(state.asset.asset_id);
 report('Náhled skenu: '+window.scan2cadViewer.displayedCount+' bodů. Rozměry jsou orientační.');
});
async function loadAssetPreview(assetId, options={}){
 if(!state.project||!assetId)throw Error('Zvolte nejprve sken.');
 if(!options.cleaning)invalidateCleaningReview();
 const doc=await api(`/projects/${state.project.id}/assets/${assetId}/preview?max_points=3000${options.cleaning?'&scan_frame=true':''}`);
 if(options.generation!==undefined&&options.generation!==cleanGeneration)return null;
 window.scan2cadViewer.setPreview(doc);
 return doc;
}
$('create').onclick=()=>run(async()=>{
 const name=$('name').value.trim();if(!name)throw Error('Vyplňte název projektu.');
 clearCleaningHistory();
 state.project=await api('/projects','POST',{name});clearAsset();updateRevision(0);
 await refreshProjects();$('project-list').value=state.project.id;report('Projekt založen a uložen do SQLite.');
});
$('refresh-projects').onclick=()=>run(async()=>{const list=await refreshProjects();report('Nalezených projektů: '+list.length)});
$('project-list').onchange=()=>run(async()=>{
 savedProjectGeneration++;
 invalidateCleaningReview();clearCleaningExclusions();clearCleaningHistory();
 const id=$('project-list').value;if(!id)return;
 state.project=await api('/projects/'+id);clearAsset();updateRevision(state.project.revision);await refreshAssets();await refreshReferencePhotos();setWizardStep(1);
 report('Projekt obnoven. Vyberte uložený sken.');
});
$('upload').onclick=()=>run(async()=>{
 const file=$('file').files[0];if(!file)throw Error('Vyberte PLY/OBJ/STL.');
 const output=await api(`/projects/${state.project.id}/upload?expected_revision=${revision()}&filename=${encodeURIComponent(file.name)}`,
  'POST',await file.arrayBuffer(),true);
 updateRevision(output.revision);await refreshAssets();$('asset-list').value=output.asset_id;
 selectAsset({asset_id:output.asset_id,sha256:output.sha256,original_name:file.name,calibrated:false});
 report('RAW originál neměnně uložen; počet vzorků: '+output.point_count);
});
$('asset-list').onchange=()=>run(async()=>{
 invalidateCleaningReview();clearCleaningExclusions();
 const id=$('asset-list').value;if(!id)return;
 const list=await refreshAssets();$('asset-list').value=id;
 const a=list.find(x=>x.asset_id===id);if(!a)throw Error('Sken nebyl nalezen.');
 selectAsset(a);
 $('wizard-stat-name').textContent='Sken: '+a.original_name;
 $('wizard-stat-details').textContent=a.source_kind==='DERIVED_CAD'?'Odvozený model v mm; nejde o nový sken. Neznámá místa zůstávají neznámá.':a.calibrated?'Měřítko je uložené v projektu.':'Měřítko zatím není potvrzené.';
 setWizardStep(2);
 const photos=await refreshReferencePhotos();
 await loadAssetPreview(id);
 report('Načtený sken a jeho podklady. Referenčních fotek: '+photos.length+'.');
});
$('calibrate').onclick=()=>run(async()=>{
 if(!state.asset)throw Error('Vyberte sken.');
 if(!$('cal-confirm').checked)throw Error('Měřítko je nutné výslovně potvrdit.');
 const scale=Number($('scale').value);if(!Number.isFinite(scale)||scale<=0)throw Error('Neplatné měřítko.');
 const doc=await api(`/projects/${state.project.id}/calibrate`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,scale_mm_per_source_unit:scale,
  reference_id:$('reference').value.trim(),user_confirmed:true});
 updateRevision(doc.revision);invalidateSymmetryForCalibration(state.asset.asset_id);state.asset.calibrated=true;$('cal-confirm').checked=false;controls();
 report('Měřítko potvrzeno; originál se nezměnil.');
});
$('calibrate-multi').onclick=()=>run(async()=>{
 if(!state.asset||!$('cal-multi-confirm').checked)throw Error('Potvrďte měření a nejistoty každé reference.');
 const lines=$('calibration-references').value.trim().split(/\r?\n/).filter(x=>x.trim());
 if(lines.length<3||lines.length>12)throw Error('Vyžadují se 3 až 12 měřených referencí.');
 const references=lines.map((line,i)=>{
  const parts=line.split(',').map(x=>x.trim());
  if(parts.length!==4||!parts[0])throw Error('Řádek '+(i+1)+': očekává se ID,d_scan,d_mm,sigma_mm');
  const [scan_distance,physical_distance_mm,sigma_mm]=parts.slice(1).map(Number);
  if([scan_distance,physical_distance_mm,sigma_mm].some(v=>!Number.isFinite(v)||v<=0))
    throw Error('Neplatná vzdálenost nebo sigma na řádku '+(i+1));
  return {reference_id:parts[0],scan_distance,physical_distance_mm,sigma_mm};
 });
 const result=await api(`/projects/${state.project.id}/calibrate/references`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,
  reference_id:$('reference').value.trim(),references,user_confirmed:true});
 updateRevision(result.revision);invalidateSymmetryForCalibration(state.asset.asset_id);state.asset.calibrated=true;
 $('cal-multi-confirm').checked=false;$('calibration-report').textContent=JSON.stringify(result,null,2);
 controls();report('Více referencí potvrzeno. Měřítko='+result.scale_mm_per_source_unit+' mm/jednotku. Nejistota jen podle zadaných sigma.');
});
$('load-calibration').onclick=()=>run(async()=>{
 const result=await api(`/projects/${state.project.id}/calibration/${state.asset.asset_id}`);
 $('calibration-report').textContent=JSON.stringify(result,null,2);
 report('Uložené důkazy kalibrace načteny.');
});
function renderFrame(doc){
 state.frame=doc.status==='USER_CONFIRMED'?doc:null;
 $('frame-report').textContent=JSON.stringify(doc,null,2);
 $('frame-confirm').checked=false;controls();
}
$('frame-load').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw Error('Nejdříve potvrďte měřítko.');
 renderFrame(await api(`/projects/${state.project.id}/frame/${state.asset.asset_id}`));
 report(state.frame?'Zarovnání modelu načteno a potvrzeno.':'Zarovnání modelu není potvrzené.');
});
$('frame-register').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw Error('Nejdříve potvrďte měřítko.');
 if(state.frame)throw Error('Registrace je neměnná; pro jiný rámec znovu importujte RAW.');
 if(!$('frame-confirm').checked)throw Error('Je vyžadováno výslovné potvrzení orientace.');
 const values=['rx','ry','rz','tx','ty','tz'].map(a=>Number($('frame-'+a).value));
 if(values.some(v=>!Number.isFinite(v)))throw Error('Neplatná rotace nebo posun.');
 const reference=$('frame-reference').value.trim();
 if(reference.length<3)throw Error('Zadejte ID reference souřadnicového rámce.');
 const result=await api(`/projects/${state.project.id}/frame/register`,'POST',{
   expected_revision:revision(),asset_id:state.asset.asset_id,
   rotation_deg:values.slice(0,3),translation_mm:values.slice(3),
   reference_id:reference,user_confirmed:true});
 updateRevision(result.revision);clearDraft();window.scan2cadViewer?.clear();renderFrame(result);
 report('Zarovnání modelu uloženo.');
});
$('analysis-family').onchange=()=>{clearDraft();};
$('analyze').onclick=()=>run(async()=>{
 if(!state.asset)throw Error('Vyberte sken.');
 const family=$('analysis-family').value;
 if(family==='COAXIAL_THROUGH_BORE_SLEEVE'&&!state.frame)throw Error('Pro pouzdro musíte nejdříve načíst a potvrdit PART_LOCAL.');
 const doc=await api(`/projects/${state.project.id}/analyze`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,family});
 updateRevision(doc.revision);renderDraft(doc);
 report('Návrh k revizi: REVIEW_REQUIRED. Žádný CAD dosud nevznikl.');
});
$('load-proposal').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/proposals?asset_id=${state.asset.asset_id}`);
 if(!list.length)throw Error('K tomuto skenu neexistuje uložený návrh.');
 renderDraft(list[0]);report('Uložený hashově ověřený návrh načten k další revizi.');
});
$('build').onclick=()=>run(async()=>{
 if(!state.proposal||!$('cad-confirm').checked)throw Error('Musíte potvrdit topologii a rozměry.');
 const params={};for(const k of parameterKeys(state.proposal.family)){params[k]=Number($('value-'+k).value);
   if(!Number.isFinite(params[k])||params[k]<=0)throw Error('Neplatná hodnota: '+k)}
 const endpoint=state.proposal.family==='COAXIAL_THROUGH_BORE_SLEEVE'?'cad/build/sleeve':(state.proposal.family==='ANGLE_BRACKET_L'?'cad/build/bracket':(state.proposal.family==='GENERAL_ARBITRARY'?'cad/build/general':'cad/build'));
 const doc=await api(`/projects/${state.project.id}/${endpoint}`,'POST',{
   expected_revision:revision(),asset_id:state.asset.asset_id,proposal_id:state.proposal.proposal_id,
   user_confirmed:true,...params});
 updateRevision(doc.revision);$('cad-confirm').checked=false;
 $('validation').textContent=JSON.stringify(doc.validation,null,2);
 showDownloads(doc.artifacts);await refreshCandidates();
 report('Native STEP round-trip dokončen. Observability stále nedoložena.');
});
$('load-exports').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/cad/candidates`);
 if(!list.length)throw Error('Projekt neobsahuje uložené exporty.');
 showDownloads(list[list.length-1].artifacts);await refreshCandidates();
 report('Uložené exporty obnoveny z projektových artefaktů.');
});
$('refresh-candidates').onclick=()=>run(async()=>{
 const list=await refreshCandidates();report('Načteno '+list.length+' neměnných CAD kandidátů.');
});
$('candidate-list').onchange=()=>{state.candidate=null;$('rebuild-params').replaceChildren();controls()};
$('continue-candidate').onclick=()=>run(async()=>{
 const id=$('candidate-list').value;if(!id)throw Error('Vyberte model k další úpravě.');
 await useCandidateForCleaning(id);
});
$('load-candidate').onclick=()=>run(async()=>{
 const id=$('candidate-list').value;if(!id)throw Error('Vyberte rodičovský model.');
 const model=await api(`/projects/${state.project.id}/cad/candidates/${id}`);
 renderCandidate(model);report('Model načten. Bez dalšího potvrzení se nemění.');
});
$('rebuild').onclick=()=>run(async()=>{
 if(!state.candidate||!$('rebuild-confirm').checked||!$('unlock-edited').checked)
   throw Error('Vyžaduje se výslovné odemknutí změněných parametrů a potvrzení konstrukce.');
 const changes={};for(const key of parameterKeys(state.candidate.cad_ir.family)){
  const value=Number($('edit-'+key).value),previous=Number(state.candidate.cad_ir.parameters[key].value);
  if(!Number.isFinite(value)||value<=0)throw Error('Neplatný rozměr: '+key);
  if(Math.abs(value-previous)>1e-8)changes[key]=value;
 }
 if(!Object.keys(changes).length)throw Error('Žádný parametr není změněn.');
 const parent=state.candidate.candidate_id;
 const result=await api(`/projects/${state.project.id}/cad/candidates/${parent}/rebuild`,'POST',{
   expected_revision:revision(),changes,unlock_parameters:Object.keys(changes),user_confirmed:true});
 updateRevision(result.revision);$('rebuild-confirm').checked=false;$('unlock-edited').checked=false;
 $('validation').textContent=JSON.stringify(result.validation,null,2);
 showDownloads(result.artifacts);await refreshCandidates();
 $('candidate-list').value=result.candidate_id;
 renderCandidate(await api(`/projects/${state.project.id}/cad/candidates/${result.candidate_id}`));
 report('Nový CAD model '+result.candidate_id+' vytvořen; původní '+parent+' zachován.');
});
function invalidateDesign(){
 designGeneration++;state.designProposal=null;
 $('da-report').textContent='Nastavení se změnilo. Zobrazte návrh znovu.';
 $('da-mounts').value='';$('da-build-confirm').checked=false;$('da-unknown-ack').checked=false;
 $('da-validation').textContent='Po změně nastavení je potřeba nový návrh.';$('da-downloads').replaceChildren();controls();
}
for(const id of ['da-clearance','da-wall','da-height','da-hole','da-travel','da-forbidden'])
 $(id).addEventListener('input',invalidateDesign);
$('da-mounts').addEventListener('input',()=>{designGeneration++;$('da-build-confirm').checked=false});
function renderDesignProposal(doc){
 state.designProposal=doc;
 const collision=doc.collision_result==='POSSIBLE_COLLISION';
 const geometry=doc.geometry||{};
 const values={'da-clearance':doc.constraints?.clearance_mm,'da-wall':geometry.wall_mm,
  'da-height':geometry.guard_height_mm,'da-hole':geometry.hole_diameter_mm,'da-travel':geometry.assembly_travel_mm};
 for(const [id,value] of Object.entries(values))if(Number.isFinite(value))$(id).value=String(value);
 if(Array.isArray(doc.constraints?.forbidden_volumes))$('da-forbidden').value=JSON.stringify(doc.constraints.forbidden_volumes);
 const size=[geometry.outer_length_mm,geometry.outer_width_mm,geometry.guard_height_mm];
 const dimensions=size.every(Number.isFinite)?`Navržený vnější rozměr: ${size.map(v=>Number(v.toFixed(2))).join(' × ')} mm.\n`:'';
 const path=doc.assembly_sweep?.path_start_offset_z_mm;
 const travel=Number.isFinite(path)?`Kontrolovaná délka montážní dráhy: ${Number(path.toFixed(2))} mm.\n`:'';
 $('da-report').textContent=(collision?'Pozor: na navržené montážní dráze může dojít ke kolizi. Rám zatím nelze vytvořit.\n':'Návrh je připravený ke kontrole.\n')+
  'Kvůli neúplnému pokrytí (neúplný sken) nelze ověřit celou vůli ani montáž.\n'+dimensions+travel+
  'Kontrola počítá s přímým nasazením shora a pouze se zadanými překážkami. Navržené montážní body nejsou ověřené. Zkontrolujte jejich polohu a neznámé oblasti před vytvořením rámu.';
 $('da-mounts').value=doc.suggested_mounting_points.map(p=>p.x_mm+','+p.y_mm).join('\n');
 $('da-unknown-ack').checked=false;$('da-build-confirm').checked=false;
 controls();
}
$('da-propose').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw Error('Kalibrovaný sken je povinný.');
 if(!$('da-frame-confirm').checked)throw Error('Nejprve potvrďte orientaci PART_LOCAL.');
 let forbidden;try{forbidden=JSON.parse($('da-forbidden').value)}catch{throw Error('Zakázané oblasti nejsou platný JSON.');}
 if(!Array.isArray(forbidden))throw Error('Zakázané oblasti musejí být pole JSON.');
 const p={expected_revision:revision(),asset_id:state.asset.asset_id,reference_frame_confirmed:true,
  clearance_mm:Number($('da-clearance').value),wall_mm:Number($('da-wall').value),
  guard_height_mm:Number($('da-height').value),hole_diameter_mm:Number($('da-hole').value),
  assembly_travel_mm:Number($('da-travel').value),assembly_direction:'APPROACH_NEG_Z',forbidden_volumes:forbidden};
 if([p.clearance_mm,p.wall_mm,p.guard_height_mm,p.hole_diameter_mm,p.assembly_travel_mm].some(x=>!Number.isFinite(x)||x<=0))
  throw Error('Rozměry nejsou platná kladná čísla.');
 invalidateDesign();const generation=designGeneration,projectId=state.project.id,assetId=state.asset.asset_id;
 const doc=await api(`/projects/${projectId}/design-around/propose`,'POST',p);
 if(state.project?.id!==projectId)return;
 updateRevision(doc.revision);
 if(generation!==designGeneration||state.asset?.asset_id!==assetId){report('Nastavení se změnilo během výpočtu. Zobrazte návrh znovu.');return}
 renderDesignProposal(doc);$('da-frame-confirm').checked=false;
 report(doc.collision_result==='POSSIBLE_COLLISION'?'Návrh upozorňuje na možnou kolizi. Rám zatím nevznikl.':'Návrh je připravený ke kontrole. Rám zatím nevznikl.');
});
$('da-load-proposal').onclick=()=>run(async()=>{
 invalidateDesign();
 const projectId=state.project.id,assetId=state.asset.asset_id,generation=designGeneration;
 const list=await api(`/projects/${projectId}/design-around/proposals?asset_id=${assetId}`);
 if(state.project?.id!==projectId||state.asset?.asset_id!==assetId||generation!==designGeneration)return;
 if(!list.length)throw Error('Pro vybraný sken není uložen návrh rámu.');
 renderDesignProposal(list[0]);report('Uložený návrh ochranného rámu byl načten.');
});
$('da-build').onclick=()=>run(async()=>{
 if(!state.designProposal||!$('da-build-confirm').checked||!$('da-unknown-ack').checked)
  throw Error('Je nutné potvrdit montážní body i neznámé oblasti.');
 if(state.designProposal.collision_result==='POSSIBLE_COLLISION')throw Error('Kolize po montážní dráze blokuje CAD.');
 const lines=$('da-mounts').value.trim().split(/\r?\n/).filter(x=>x.trim());
 if(lines.length!==4)throw Error('Potřebujete čtyři výslovně potvrzené montážní body.');
 const points=lines.map((line,i)=>{
  const xy=line.split(',').map(Number);
  if(xy.length!==2||xy.some(x=>!Number.isFinite(x)))throw Error('Neplatný montážní bod na řádku '+(i+1));
  return {x_mm:xy[0],y_mm:xy[1]};
 });
 const generation=designGeneration,projectId=state.project.id,assetId=state.asset.asset_id;
 const result=await api(`/projects/${projectId}/design-around/build`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,
  design_proposal_id:state.designProposal.design_proposal_id,
  mounting_points:points,user_confirmed:true,acknowledge_incomplete_scan:true});
 if(state.project?.id!==projectId)return;
 updateRevision(result.revision);
 if(generation!==designGeneration||state.asset?.asset_id!==assetId){report('Rám vznikl z předchozího nastavení. Najdete ho v uložených exportech.');return}
 $('da-build-confirm').checked=false;$('da-unknown-ack').checked=false;
 $('da-validation').textContent=result.validation?.step_reimport&&result.validation?.solid_count===1
  ?'STEP byl znovu načten a obsahuje jedno těleso. Kvůli neúplnému skenu nelze ověřit skutečnou vůli ani montáž.'
  :'Výsledek se nepodařilo úplně ověřit. Před použitím zkontrolujte geometrii i montáž.';
 showDownloads(result.artifacts,'da-downloads');
 report('Rám byl vytvořen. Skutečnou vůli a montáž je nutné ověřit samostatně.');
});
$('da-load-exports').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/design-around/candidates`);
 if(!list.length)throw Error('Neexistuje uložený CAD rám.');
 showDownloads(list[list.length-1].artifacts,'da-downloads');
 report('Načteno '+list.length+' neměnných Design Around exportů.');
});
$('cad-view-load').onclick=()=>run(async()=>{
 const cid=state.candidate?.candidate_id||$('candidate-list').value;
 if(!cid)throw Error('Vyberte nejprve CAD model.');
 const data=await api(`/projects/${state.project.id}/cad/candidates/${cid}/preview`);
 window.scan2cadViewer?.setCadPreview(data);
 report('3D CAD náhled modelu '+cid+' načten.');
});
if($('cad-dxf-export'))$('cad-dxf-export').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vyberte nejprve projekt.');
 const res=await fetch(`/api/v1/projects/${state.project.id}/cad/dxf`,{credentials:'same-origin'});
 if(!res.ok)throw Error('Chyba při exportu DXF: '+res.status);
 const blob=await res.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download=`project-${state.project.id}-model.dxf`;a.click();URL.revokeObjectURL(url);
 report('2D DXF výkres úspěšně exportován.');
});
if($('metrology-cert-view'))$('metrology-cert-view').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vyberte nejprve projekt.');
 const res=await fetch(`/api/v1/projects/${state.project.id}/metrology/certificate`,{credentials:'same-origin'});
 if(!res.ok)throw Error('Chyba při generování protokolu: '+res.status);
 const html=await res.text(),w=window.open('','_blank');
 if(w){w.document.write(html);w.document.close();}
 report('Metrologický protokol ISO 2768 otevřen v novém okně.');
});
$('ai-check-status').onclick=()=>run(async()=>{
 const [aiData,mcpData]=await Promise.all([api('/ai/models'),api('/mcp/status')]);
 $('ai-model-list').replaceChildren();
 for(const m of aiData.models){
  const opt=new Option(`${m.model_id} (${m.runtime})`,m.model_id);
  if(m.model_id===aiData.active_model)opt.selected=true;
  $('ai-model-list').appendChild(opt);
 }
 const ollamaText=aiData.ollama_probe?.online?`Ollama v${aiData.ollama_probe.version} aktivní`:'Ollama offline (fallback)';
  const agentText='Připojení agenta neověřeno';
 const vramText=aiData.vram_budget?` · GPU: ${aiData.vram_budget.device_name} (${aiData.vram_budget.usable_budget_mb} MiB VRAM)`:'';
 $('ai-status-badge').textContent=`Model: ${aiData.active_model} · ${ollamaText}${vramText} · ${agentText} (${mcpData.tools_count} MCP nástrojů)`;
  $('ai-report').textContent=`Aplikace nabízí ${mcpData.tools_count} MCP nástrojů. Zda je agent připojený, zde nelze ověřit.`;
  report('Načten stav AI a nabídka MCP nástrojů. Připojení agenta nebylo ověřeno.');
});
$('ai-interpret-btn').onclick=()=>run(async()=>{
 const text=$('ai-intent-text').value.trim();
 if(!text)throw Error('Zadejte text záměru.');
 const res=await api('/ai/interpret','POST',{text});
 $('ai-report').textContent=JSON.stringify(res,null,2);
 if(res.family){
  $('analysis-family').value=res.family;
  if(res.parameters){
   renderDraft({family:res.family,parameters:res.parameters,proposal_id:'ai-intent-draft',confidence:res.confidence,intent:res.intent});
  }
 }
 report(`Záměr rozpoznán: ${res.family} (spolehlivost ${(res.confidence*100).toFixed(0)} %)`);
});
$('ai-hypotheses-btn').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 const assetId=state.asset?.asset_id||null;
 const list=await api(`/projects/${state.project.id}/ai/hypotheses`,'POST',{asset_id:assetId});
 if(list.length){
  $('ai-report').textContent=JSON.stringify(list,null,2);
  report(`Vygenerováno ${list.length} konstrukčních hypotéz.`);
 }else{
  $('ai-report').textContent='Zatím nemáme dost podkladů pro návrh konstrukce. Nejdřív nahrajte a analyzujte sken.';
  report('Z projektu nelze bezpečně určit konstrukční hypotézu.');
 }
});
$('ai-repair-btn').onclick=()=>run(async()=>{
 const family=$('analysis-family').value;
 const currentParams={};
 for(const k of parameterKeys(family)){
  const inp=$('value-'+k);
  if(inp)currentParams[k]=Number(inp.value);
 }
 if(!Object.keys(currentParams).length){
  $('ai-report').textContent='Nejdřív zadejte rozměry nebo vytvořte návrh z konkrétního skenu.';
  report('Pro kontrolu parametrů jsou potřeba skutečné rozměry.');
  return;
 }
 const rep=await api('/ai/repair','POST',{family,parameters:currentParams});
 $('ai-report').textContent=JSON.stringify(rep,null,2);
 if(rep.status==='NEEDS_USER_INPUT'){
  const needed=[...(rep.missing_parameters||[]),...(rep.invalid_parameters||[])];
  report(needed.length?`Doplňte nebo opravte rozměry: ${needed.join(', ')}.`:'Opravu nelze z dostupných rozměrů bezpečně určit.');
  return;
 }
 if(rep.status==='UNSUPPORTED_FAMILY'){
  report('Tento typ tělesa kontrola parametrů nepodporuje.');
  return;
 }
 if(rep.repaired_parameters){
  for(const [k,v] of Object.entries(rep.repaired_parameters)){
   const inp=$('value-'+k);
   if(inp)inp.value=v;
  }
 }
 report(rep.status==='PROPOSAL'?'Návrh opravy připraven. Zkontrolujte rozměry před sestavením.':'Parametry nevyžadují opravu.');
});
if($('const-add'))$('const-add').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 const type=$('const-type').value;
 const target=$('const-target').value.trim();
 const operator=$('const-op').value;
 let value=$('const-val').value.trim();
 if(!isNaN(Number(value))&&value!=='')value=Number(value);
 const description=$('const-desc').value.trim();
 const res=await api(`/projects/${state.project.id}/constraints`,'POST',{type,target,operator,value,description});
 $('const-report').textContent=JSON.stringify(res,null,2);
 report(`Vazba ${res.id} přidána.`);
});
if($('const-list'))$('const-list').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 const list=await api(`/projects/${state.project.id}/constraints`);
 $('const-report').textContent=JSON.stringify(list,null,2);
 report(`Načteno ${list.length} vazeb projektu.`);
});
if($('const-solve'))$('const-solve').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 const sol=await api(`/projects/${state.project.id}/constraints/solve`,'POST');
 $('const-report').textContent=JSON.stringify(sol,null,2);
 report(`Vazby vyřešeny: stav ${sol.status}.`);
});
if($('compiler-build'))$('compiler-build').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 if(!$('compiler-confirm').checked)throw Error('Výslovně potvrďte sestavení CAD modelu.');
 const raw=$('compiler-ir-json').value.trim();
 const cad_ir=JSON.parse(raw);
 const res=await api(`/projects/${state.project.id}/cad/compile`,'POST',{
  expected_revision:revision(),
  cad_ir,
  user_confirmed:true
 });
 updateRevision(res.revision);
 $('compiler-validation').textContent=JSON.stringify(res.validation,null,2);
 const links=$('compiler-downloads');links.replaceChildren();
 for(const [name,meta] of Object.entries(res.artifacts||{})){
  const a=document.createElement('a');
  a.href='/api/v1'+meta.url;
  a.textContent=name+' ('+meta.sha256.slice(0,8)+')';
  links.appendChild(a);
 }
 report(`CAD model ${res.candidate_id} úspěšně zkompilován a ověřen.`);
});

let termWs=null;
function termConnect(){
 if(termWs){termWs.close();termWs=null;}
 const proto=location.protocol==='https:'?'wss:':'ws:';
 const url=`${proto}//${location.host}/api/v1/terminal/ws`;
 $('terminal-status').textContent='Připojování…';
 $('terminal-status').style.borderColor='#e2b340';
 termWs=new WebSocket(url);
 termWs.onopen=()=>{
  $('terminal-status').textContent='Připojeno';
  $('terminal-status').style.borderColor='#33ff66';
  $('terminal-connect-btn').textContent='Odpojit terminál';
  $('terminal-screen').textContent='';
 };
 termWs.onmessage=(e)=>{
  const screen=$('terminal-screen');
  screen.textContent+=e.data;
  screen.scrollTop=screen.scrollHeight;
 };
 termWs.onclose=()=>{
  $('terminal-status').textContent='Odpojeno';
  $('terminal-status').style.borderColor='#7eb3e9';
  $('terminal-connect-btn').textContent='Připojit terminál';
  termWs=null;
 };
 termWs.onerror=()=>{
  $('terminal-status').textContent='Chyba připojení';
  $('terminal-status').style.borderColor='#f55';
 };
}

function termSend(){
 if(!termWs||termWs.readyState!==WebSocket.OPEN){
  report('Terminál není připojen.');
  return;
 }
 const inp=$('terminal-input');
 const val=inp.value;
 if(val){
  termWs.send(val+'\n');
  inp.value='';
 }
}

if($('terminal-connect-btn'))$('terminal-connect-btn').onclick=()=>{
 if(termWs)termWs.close();
 else termConnect();
};
if($('terminal-clear-btn'))$('terminal-clear-btn').onclick=()=>{
 $('terminal-screen').textContent='';
};
if($('terminal-send-btn'))$('terminal-send-btn').onclick=termSend;
if($('terminal-input'))$('terminal-input').onkeydown=(e)=>{
 if(e.key==='Enter')termSend();
};

controls();


/* ========================================================
   INTEGROVANÝ PRŮVODCE SCAN-TO-CAD
   ======================================================== */
let currentWizardStep = 1;
function setWizardStep(n) {
 currentWizardStep = n;
 for (let i = 1; i <= 4; i++) {
  const node = $('step-node-' + i);
  const view = $('wizard-step-' + i);
  if (node) {
   node.classList.remove('active', 'completed');
   if (i < n) node.classList.add('completed');
   else if (i === n) node.classList.add('active');
  }
  if (view) {
   view.style.display = (i === n) ? 'block' : 'none';
  }
 }
 const badges = {
  1: 'Krok 1 / 4: Sken',
  2: 'Krok 2 / 4: Měřítko',
  3: 'Krok 3 / 4: Tvorba modelu',
  4: 'Krok 4 / 4: Výsledek'
 };
 if ($('wizard-badge')) $('wizard-badge').textContent = badges[n] || `Krok ${n} / 4`;
}
window.jumpToWizardStep = (n) => {
 if (n === 1) setWizardStep(1);
 else if (n === 2 && state.asset) setWizardStep(2);
 else if (n === 4 && state.candidate) setWizardStep(4);
};

async function downloadFileFromUrl(url, filename, expectedSha256, integrityRequired = false) {
 try {
  const res = await fetch(url, { credentials: 'same-origin' });
  if (!res.ok) {
   const error = Error(`HTTP ${res.status}`);
   error.status = res.status;
   throw error;
  }
  const blob = await res.blob();
  if (integrityRequired) {
   await window.Scan2CADDownloadIntegrity.verifyArtifactDigest(
    await blob.arrayBuffer(), expectedSha256, window.crypto?.subtle,
   );
  }
  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = objUrl;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(objUrl), 30000);
  report(`Soubor ${filename} úspěšně stažen.`);
 } catch (err) {
  report(window.Scan2CADErrorCopy?.friendlyErrorMessage(err)||'Stažení se nepodařilo dokončit. Zkuste to znovu.');
 }
}

const dropzone = $('wizard-dropzone');
const wizardFileInput = $('wizard-file-input');

if (dropzone && wizardFileInput) {
 dropzone.onclick = () => wizardFileInput.click();
 dropzone.ondragover = (e) => { e.preventDefault(); dropzone.classList.add('dragover'); };
 dropzone.ondragleave = () => dropzone.classList.remove('dragover');
 dropzone.ondrop = (e) => {
  e.preventDefault();
  dropzone.classList.remove('dragover');
  if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
   uploadScanFiles(Array.from(e.dataTransfer.files));
  }
 };
 wizardFileInput.onchange = () => {
  if (wizardFileInput.files && wizardFileInput.files.length > 0) {
   const files=Array.from(wizardFileInput.files);wizardFileInput.value='';uploadScanFiles(files);
  }
 };
}

if ($('wizard-change-file-btn')) {
 $('wizard-change-file-btn').onclick = () => setWizardStep(1);
}

async function uploadScanFile(file) {
 savedProjectGeneration++;
 document.querySelectorAll('.scale-preset-btn').forEach(btn => {
  btn.style.background = '#1e293b';
  btn.setAttribute('aria-pressed', 'false');
 });
 if ($('wizard-scale-input')) $('wizard-scale-input').value = '';
 if ($('wizard-scale-reference')) $('wizard-scale-reference').value = '';
 if ($('wizard-custom-scale-input')) $('wizard-custom-scale-input').value = '';
 if ($('wizard-custom-scale-reference')) $('wizard-custom-scale-reference').value = '';
 if ($('wizard-custom-scale-panel')) $('wizard-custom-scale-panel').hidden = true;
 run(async () => {
  report(`Zahajuji nahrávání ${file.name}...`);
  if ($('wizard-upload-progress')) {
   $('wizard-upload-progress').style.display = 'block';
   $('wizard-upload-filename').textContent = `Nahrávám: ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
   $('wizard-upload-bar').style.width = '30%';
   $('wizard-upload-percent').textContent = '30%';
  }

  // Auto-create project if none exists
  if (!state.project) {
   const projName = 'Projekt ' + file.name.replace(/\.[^/.]+$/, '');
   state.project = await api('/projects', 'POST', { name: projName });
   updateRevision(0);
   $('project').textContent = `${state.project.name} · revize 0`;
  }

  if ($('wizard-upload-bar')) {
   $('wizard-upload-bar').style.width = '60%';
   $('wizard-upload-percent').textContent = '60%';
  }

  const data = await file.arrayBuffer();
  const assetDoc = await api(
   `/projects/${state.project.id}/upload?expected_revision=${revision()}&filename=${encodeURIComponent(file.name)}`,
   'POST',
   data,
   true,
  );
  updateRevision(assetDoc.revision);
  selectAsset(assetDoc);
  if($('wizard-reference-photos'))await refreshReferencePhotos();
  const metadataScaleDetected = !!(assetDoc.calibrated && assetDoc.unit_metadata);

  if ($('wizard-upload-bar')) {
   $('wizard-upload-bar').style.width = '100%';
   $('wizard-upload-percent').textContent = '100%';
  }

  // Load 3D preview
  report(`Načítám 3D náhled mračna bodů...`);
  let extentsStr = '—';
  try {
   const pv = await api(`/projects/${state.project.id}/assets/${assetDoc.asset_id}/preview?max_points=3500`);
   window.scan2cadViewer?.setPreview(pv);
   if (pv.bounds && pv.bounds.extents) {
   extentsStr = pv.bounds.extents.map(x => Number(x).toFixed(1)).join(' × ') + (pv.units === 'mm' ? ' mm' : ' (jednotky zdroje)');
   }
  } catch (e) {
   console.warn('Preview error:', e);
  }

  if ($('wizard-stat-name')) $('wizard-stat-name').textContent = `Sken: ${file.name}`;
  if ($('wizard-stat-details')) {
   const unitEvidence = metadataScaleDetected ? ` · Jednotky ${assetDoc.unit_metadata.unit} jsou uvedeny v hlavičce souboru` : '';
   $('wizard-stat-details').textContent = `Bodů: ${(assetDoc.point_count || 0).toLocaleString()} · Orientační rozměry: ${extentsStr}${unitEvidence}`;
  }

  setTimeout(() => {
   if ($('wizard-upload-progress')) $('wizard-upload-progress').style.display = 'none';
   setWizardStep(2);
   if (metadataScaleDetected) {
    report(`Jednotky ${assetDoc.unit_metadata.unit} jsou uvedeny v souboru. Připravuji CAD kandidáta…`);
    updateWizardRunAvailability();
    $('wizard-run-btn')?.click();
   }
  }, 400);
 });
}

function renderMultiscanAdjustmentControls(proposal) {
 const host=$('wizard-multiscan-adjust-controls');
 host.replaceChildren();
 const sources=Array.isArray(proposal.sources)?proposal.sources:[];
 const unresolved=new Set(Array.isArray(proposal.unresolved_asset_ids)?proposal.unresolved_asset_ids:[]);
 const unit=proposal.preview?.units==='mm'?'mm':'jednotek skenu';
 for(const source of sources.slice(1)){
  const fieldset=document.createElement('fieldset');fieldset.dataset.assetId=source.asset_id||'';
  fieldset.style.cssText='border:1px solid #405872;border-radius:7px;margin:10px 0;padding:10px';
  const legend=document.createElement('legend');legend.textContent=source.original_name||'Další sken';fieldset.append(legend);
  if(unresolved.has(source.asset_id)){
   const acceptLabel=document.createElement('label');acceptLabel.style.cssText='display:flex;align-items:center;gap:7px';
   const accept=document.createElement('input');accept.type='checkbox';accept.dataset.acceptCurrent='true';
   acceptLabel.append(accept,document.createTextNode('Ponechat navrženou polohu tohoto skenu'));
   fieldset.append(acceptLabel);
  }
  const grid=document.createElement('div');grid.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));gap:6px';
  for(const [kind,axes,labels,step] of [
   ['translation',['x','y','z'],['Posun X','Posun Y','Posun Z'],'0.1'],
   ['rotation',['x','y','z'],['Otočení X','Otočení Y','Otočení Z'],'0.1'],
  ])for(let i=0;i<axes.length;i++){
   const label=document.createElement('label');label.textContent=`${labels[i]} (${kind==='translation'?unit:'°'})`;
   const input=document.createElement('input');input.type='number';input.step=step;input.value='0';
   input.dataset.kind=kind;input.dataset.axis=axes[i];label.append(input);grid.append(label);
  }
  fieldset.append(grid);host.append(fieldset);
 }
}

function renderMultiscanReview(proposal) {
 if(proposal.status!=='REVIEW_REQUIRED')throw Error('Návrh zarovnání už není připravený ke kontrole.');
 if(!proposal.preview||proposal.preview.status!=='PREVIEW_ONLY'||!Number.isInteger(proposal.revision))
  throw Error('Kontrolní náhled nelze obnovit bezpečně. Původní skeny zůstaly beze změny.');
 setWizardStep(1);
 if($('wizard-upload-progress'))$('wizard-upload-progress').style.display='none';
 const workflowId=proposal.workflow_id||proposal.id;
 if(!workflowId)throw Error('Chybí identifikace návrhu zarovnání.');
 window.scan2cadViewer?.setPreview(proposal.preview);
 state.multiscan={workflowId,revision:proposal.revision,sources:proposal.sources||[],proposal};
 const sources=Array.isArray(proposal.sources)?proposal.sources:[];
 const names=new Map(sources.map(item=>[item.asset_id,item.original_name]));
 const pairs=Array.isArray(proposal.pairwise)?proposal.pairwise:[];
 const pairText=pairs.map(item=>{
  const overlap=Number.isFinite(item.overlap_fraction)?`${Math.round(item.overlap_fraction*100)} % překryv`:'překryv nezměřen';
  const rms=Number.isFinite(item.rms_mm_estimate)?`${item.rms_mm_estimate.toFixed(2)} mm odchylka (odhad)`:
   Number.isFinite(item.rms_source_units_estimate)?`${item.rms_source_units_estimate.toFixed(3)} jednotek skenu odchylka (odhad)`:'odchylka neurčena';
  const state=item.status==='ALIGNED'?'návrh automatického zarovnání':'nejisté zarovnání';
  return `${names.get(item.reference_asset_id)||'Sken'} ↔ ${names.get(item.moving_asset_id)||'Sken'}: ${state}, ${overlap}, ${rms}`;
 }).join(' · ');
 const certainty=Number.isFinite(proposal.confidence_estimate)?`Jistota zarovnání (odhad): ${Math.round(proposal.confidence_estimate*100)} %.`:'';
 const sourceText=sources.map(item=>item.original_name).filter(Boolean).join(', ');
 $('wizard-multiscan-summary').textContent=`${sources.length} skenů${sourceText?`: ${sourceText}`:''}. ${certainty} Jde o bodový náhled, ne hotový CAD model.`;
 $('wizard-multiscan-pairs').textContent=pairText||'Pro sousední pohledy nebyl zjištěn spolehlivý překryv.';
 const surface=proposal.surface_mesh||{};
 const faceCount=Number.isFinite(surface.source_face_count)?surface.source_face_count:0;
 const surfaceNote=surface.status==='READY'
  ?`Všech ${surface.source_scan_count} skenů obsahuje povrchovou síť (${faceCount.toLocaleString('cs-CZ')} trojúhelníků); síť zůstane zachována.`
  :surface.status==='MIXED_INPUTS'
   ?'Některé skeny obsahují jen body. Zarovnání lze zkontrolovat, ale pro společný povrchový model nahrajte všechny pohledy jako síť STL, OBJ nebo PLY.'
   :'Skeny obsahují jen body bez trojúhelníkové sítě. Zarovnání lze zkontrolovat, ale z těchto souborů zatím nelze vytvořit CAD model. Znovu je vyexportujte jako síť STL, OBJ nebo PLY.';
 $('wizard-multiscan-unknown').textContent=`${proposal.unknown_regions||'Zakryté nebo nenaskenované plochy zůstávají neznámé.'} ${surfaceNote}`;
 const needsUserInput=proposal.needs_user_input===true||proposal.alignment_state==='NEEDS_USER_INPUT';
 const question=$('wizard-multiscan-question');
 question.textContent=needsUserInput?(proposal.next_question||'Zarovnání potřebuje vaši kontrolu.'):'';
 question.hidden=!needsUserInput;
 const adjust=$('wizard-multiscan-adjust');adjust.hidden=sources.length<2;adjust.open=needsUserInput;
 if($('wizard-multiscan-adjust-help'))$('wizard-multiscan-adjust-help').textContent=
  `Posun je v ${proposal.preview.units==='mm'?'mm':'jednotkách skenu'}, otočení ve stupních. Úprava ovlivní jen vybraný náhled.`;
 renderMultiscanAdjustmentControls(proposal);
 $('wizard-multiscan-confirm').disabled=needsUserInput;
 $('wizard-multiscan-review').hidden=false;
 if($('wizard-upload-bar'))$('wizard-upload-bar').style.width='100%';
 if($('wizard-upload-percent'))$('wizard-upload-percent').textContent='100%';
 report(needsUserInput?'Zarovnání je nejisté. Dolaďte polohy nebo přidejte překrývající se sken; sloučení zatím není povoleno.':
  'Zkontrolujte náhled. Potvrzení vytvoří nový zdroj; při ověřeném měřítku a povrchové síti připraví i první návrh CAD. Původní skeny zůstávají uložené.');
}

function uploadScanFiles(files) {
 if (files.length > 1) return uploadMultipleScans(files);
 if (files.length === 1) return uploadScanFile(files[0]);
}

async function refreshPendingMultiscanReview(current,projectId){
 const [saved,preview]=await Promise.all([
  api(`/projects/${projectId}/multiscan/${current.workflowId}`),
  api(`/projects/${projectId}/multiscan/${current.workflowId}/preview`),
 ]);
 if(saved.status!=='REVIEW_REQUIRED'||preview.status!=='REVIEW_REQUIRED'||
    !preview.preview||!Number.isInteger(preview.revision))
  throw Error('Aktuální náhled zarovnání se nepodařilo obnovit.');
 renderMultiscanReview({...saved,...preview,workflow_id:current.workflowId});
}

if($('wizard-multiscan-adjust-apply'))$('wizard-multiscan-adjust-apply').onclick=()=>run(async()=>{
 const current=state.multiscan,projectId=state.project?.id;
 if(!current||!projectId)throw Error('Návrh zarovnání už není dostupný.');
 if(revision()!==current.revision)throw Error('Projekt se změnil. Načtěte čekající návrh znovu před úpravou.');
 const button=$('wizard-multiscan-adjust-apply');button.disabled=true;
 let lastResult=null,requiresReload=false;
 try{
  for(const fieldset of $('wizard-multiscan-adjust-controls').querySelectorAll('fieldset')){
   const assetId=fieldset.dataset.assetId;
   const read=(kind)=>['x','y','z'].map(axis=>Number(fieldset.querySelector(`input[data-kind="${kind}"][data-axis="${axis}"]`)?.value||0));
   const rotation=read('rotation'),translation=read('translation');
   const acceptCurrent=fieldset.querySelector('input[data-accept-current]')?.checked===true;
   const changed=[...rotation,...translation].some(value=>value!==0);
   if(!changed&&!acceptCurrent)continue;
   lastResult=await api(`/projects/${projectId}/multiscan/${current.workflowId}/adjust`,'POST',{
    expected_revision:current.revision,asset_id:assetId,
    rotation_delta_deg:rotation,translation_delta:translation,
   });
   if(lastResult.status==='REFUSED'||!Number.isInteger(lastResult.revision))
    throw Error(lastResult.error||'Server změnu zarovnání nepotvrdil.');
   updateRevision(lastResult.revision);current.revision=lastResult.revision;
  }
  if(!lastResult)throw Error('Upravte polohu alespoň jednoho skenu nebo výslovně ponechte jeho navrženou polohu.');
  const proposal={...current.proposal,...lastResult,sources:current.sources,
   pairwise:current.proposal.pairwise,workflow_id:current.workflowId};
  renderMultiscanReview(proposal);
 }catch(error){
  if(lastResult){
   try{
    await refreshPendingMultiscanReview(current,projectId);
   }catch{
    requiresReload=true;
    if(state.multiscan)state.multiscan.revision=-1;
    $('wizard-multiscan-confirm').disabled=true;
    throw Error('Část úprav se uložila, ale náhled se nepodařilo obnovit. Znovu načtěte rozpracované zarovnání.');
   }
   throw Error('Část úprav se uložila a náhled byl obnoven. Zkontrolujte jej a zbývající změny zadejte znovu.');
  }
  throw error;
 }finally{button.disabled=requiresReload;}
});

const confirmedMultiscanScale = window.Scan2CADMultiscanReview.confirmedCommonScanScale;

async function showCandidateResult(recDoc, reportMessage) {
 updateRevision(recDoc.revision);
 state.candidate=recDoc;
 if ($('chk-ransac')) $('chk-ransac').className = recDoc.primitives||recDoc.primitives_detected_count!=null?'done':'';
 if ($('chk-sdf')) $('chk-sdf').className = recDoc.candidate_id?'done':'';
 if ($('chk-vision')) $('chk-vision').className = $('wizard-design-intent')?.checked?'done':'';
 if ($('chk-brep')) $('chk-brep').className = recDoc.validation?'done':'';
 if ($('chk-metrology')) $('chk-metrology').className = recDoc.metrology?'done':'';
 if (recDoc.candidate_id) {
  try {
   const cadPv = await api(`/projects/${state.project.id}/cad/candidates/${recDoc.candidate_id}/preview`);
   window.scan2cadViewer?.setCadPreview(cadPv);
  } catch (error) { console.warn('CAD preview error:', error); }
 }
 window.scan2cadViewer?.setUnknownRegions(window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(recDoc)||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(recDoc)||[]);
 const m = recDoc.metrology || {};
 const rms=Number(m.rms_deviation_mm);
 const primitiveCount=recDoc.primitives_detected_count??recDoc.primitives?.length;
 if ($('m-stat-grade')) {
  const trustedMetrology=m.calibrated === true && m.certified === true;
  $('m-stat-grade').textContent = window.Scan2CADErrorCopy?.metrologyStatusLabel(m) || 'Neověřeno';
  $('m-stat-grade').style.color = trustedMetrology ? '#34d399' : Number.isFinite(rms) ? '#fbbf24' : '#94a3b8';
 }
 if ($('m-stat-rms')) $('m-stat-rms').textContent = Number.isFinite(rms) ? `${rms.toFixed(3)} mm` : 'Nezměřeno';
 if ($('m-stat-volume')) $('m-stat-volume').textContent = recDoc.validation?.volume_mm3 != null ? `${Math.round(recDoc.validation.volume_mm3).toLocaleString()} mm³` : '—';
 if ($('m-stat-prims')) $('m-stat-prims').textContent = primitiveCount==null?'Nezjištěno':`${primitiveCount} prvků`;
 if(recDoc.validation?.status==='OPEN_SURFACE'){
  if($('cad-dxf-export'))$('cad-dxf-export').disabled=true;
  if($('metrology-cert-view'))$('metrology-cert-view').disabled=true;
 }
 setWizardResultCopy(recDoc);
 renderWizardDownloads(recDoc);
 await refreshCandidates();
 setWizardStep(4);
 report(reportMessage);
}

async function uploadMultipleScans(files) {
 savedProjectGeneration++;
 const review=$('wizard-multiscan-review');
 if(review)review.hidden=true;
 run(async()=>{
  if(!files.length)return;
  let serverVersion;
  try{serverVersion=await api('/version')}catch(error){
   if($('wizard-upload-progress'))$('wizard-upload-progress').style.display='none';
   report(error?.status===404?'Běžící server nepodporuje zarovnání více skenů. Skeny nebyly nahrány; spusťte aktuální verzi Scan2CAD.'
    :'Nelze ověřit verzi serveru. Skeny nebyly nahrány; spusťte Scan2CAD znovu a zkuste to ještě jednou.');
   return;
  }
  if(serverVersion.capabilities?.multiscan_registration!==true){
   if($('wizard-upload-progress'))$('wizard-upload-progress').style.display='none';
   report('Běžící Scan2CAD neumí zarovnat více skenů. Skeny nebyly nahrány; spusťte aktuální verzi aplikace.');
   return;
  }
  if($('wizard-upload-progress'))$('wizard-upload-progress').style.display='block';
  if(!state.project){
   const name='Projekt '+files[0].name.replace(/\.[^/.]+$/,'');
   state.project=await api('/projects','POST',{name});updateRevision(0);
   $('project').textContent=`${state.project.name} · revize 0`;
  }
  const existingAssets=await refreshAssets();
  const existingWorkflows=await api(`/projects/${state.project.id}/workflows`);
  const ids=window.Scan2CADMultiscanReview.originalScanAssetIds(existingAssets,existingWorkflows);
  const firstBatch=ids.length===0;
  if(ids.length+files.length>8)throw Error(`Projekt může obsahovat nejvýše 8 skenů. Už obsahuje ${ids.length}.`);
  const reuseSharedScale=$('wizard-multiscan-scale-confirm')?.checked===true;
  let sharedScale=null;
  if(ids.length){
   if(!reuseSharedScale)throw Error('Před přidáním skenů potvrďte, zda mají stejné měřítko jako dosavadní pohledy.');
   sharedScale=confirmedMultiscanScale(existingAssets,ids,ids[0]);
   if(!sharedScale)throw Error('Dosavadní skeny nemají jedno společné potvrzené měřítko. Nejprve ověřte jejich nastavení. Soubory jsme nenahráli.');
  }
  const uploadedAssets=[];
  for(let i=0;i<files.length;i++){
   const file=files[i];
   if($('wizard-upload-filename'))$('wizard-upload-filename').textContent=`Nahrávám sken ${i+1} z ${files.length}: ${file.name}`;
   if($('wizard-upload-percent'))$('wizard-upload-percent').textContent=`${Math.round(i/files.length*100)}%`;
   if($('wizard-upload-bar'))$('wizard-upload-bar').style.width=`${Math.round(i/files.length*100)}%`;
   const doc=await api(`/projects/${state.project.id}/upload?expected_revision=${revision()}&filename=${encodeURIComponent(file.name)}`,
                      'POST',await file.arrayBuffer(),true);
   updateRevision(doc.revision);ids.push(doc.asset_id);uploadedAssets.push(doc);
   if(sharedScale){
    const calibration=await api(`/projects/${state.project.id}/calibrate`,'POST',{
     expected_revision:revision(),asset_id:doc.asset_id,
     scale_mm_per_source_unit:sharedScale.scale_mm_per_source_unit,
     reference_id:`USER_CONFIRMED_SAME_SCALE_AS:${sharedScale.source_asset_id}`,
     user_confirmed:true,
    });
    if(!Number.isInteger(calibration.revision))throw Error('Server nepotvrdil měřítko nového skenu. Původní skeny zůstaly uložené.');
    updateRevision(calibration.revision);
   }
  }
  if(firstBatch){
   selectAsset(uploadedAssets[0]);state.pendingMultiscanAssetIds=[...ids];state.pendingMultiscanCalibratedIds=new Set();
   const preview=await api(`/projects/${state.project.id}/assets/${uploadedAssets[0].asset_id}/preview?max_points=5000`);
   window.scan2cadViewer?.setPreview(preview);
   $('wizard-run-btn')?.querySelector('span')&&($('wizard-run-btn').querySelector('span').textContent='Zarovnat skeny');
   setWizardStep(2);updateWizardRunAvailability();
   if($('wizard-upload-progress'))$('wizard-upload-progress').style.display='none';
   report(`Nahrány ${files.length} skeny. Zvolte jejich jednotky; potom porovnáme překryv a nejisté oblasti.`);
   return;
  }
  if($('wizard-upload-filename'))$('wizard-upload-filename').textContent='Počítám vzájemné zarovnání…';
  const proposal=await api(`/projects/${state.project.id}/multiscan/propose`,'POST',
                            {expected_revision:revision(),asset_ids:ids});
  if(proposal.revision)updateRevision(proposal.revision);
  if(proposal.status!=='REVIEW_REQUIRED'){
   const reasons={CALIBRATION_MISSING:'Každý sken musí mít potvrzené stejné měřítko.',SCALE_CONFLICT:'Skeny mají rozdílné měřítko.',
    AMBIGUOUS_ALIGNMENT:'Tvar neumožňuje bezpečné automatické zarovnání.',LOW_OVERLAP:'Skeny nemají dost společné geometrie.',
    SCALE_CONFLICT:'Měřítko nebo tvar skenů si odporují.',INSUFFICIENT_GEOMETRY:'Některý sken obsahuje příliš málo geometrie.'};
   throw Error(reasons[proposal.reason]||'Skeny se nepodařilo bezpečně zarovnat. Pořiďte překrývající se pohledy nebo upravte sadu.');
  }
  renderMultiscanReview({...proposal,workflow_id:proposal.workflow_id||proposal.id});
 });
}

if($('wizard-multiscan-confirm'))$('wizard-multiscan-confirm').onclick=()=>run(async()=>{
 const current=state.multiscan;if(!current||!state.project)throw Error('Návrh zarovnání už není dostupný.');
 if(revision()!==current.revision)throw Error('Projekt se od kontroly změnil. Načtěte návrh znovu před potvrzením.');
 const result=await api(`/projects/${state.project.id}/multiscan/${current.workflowId}/confirm`,'POST',
                       {expected_revision:current.revision,confirmed:true});
 updateRevision(result.revision);
 const assets=await api(`/projects/${state.project.id}/assets`);
 const asset=window.Scan2CADMultiscanReview.resolveConfirmedMultiscanAsset(result,assets);
 if(!assets.some(item=>item.asset_id===asset.asset_id))$('asset-list').add(new Option(asset.original_name,asset.asset_id));
 $('asset-list').value=asset.asset_id;
 selectAsset(asset);
 const preview=await api(`/projects/${state.project.id}/assets/${asset.asset_id}/preview?max_points=5000`);
 window.scan2cadViewer?.setPreview(preview);
 $('wizard-multiscan-review').hidden=true;state.multiscan=null;setWizardStep(2);
 const readiness=window.Scan2CADMultiscanReview.confirmedMultiscanCandidateReadiness(result);
 if(readiness==='READY'){
  report('Zarovnání potvrzené. Vytvářím první návrh CAD z potvrzených skenů.');
  const recDoc=await api(`/projects/${state.project.id}/smart-gpu/reconstruct`,'POST',{
   expected_revision:revision(),asset_id:asset.asset_id,user_confirmed:true,
   enable_design_intent:$('wizard-design-intent')?.checked||false,
  });
  await showCandidateResult(recDoc,'První návrh z více skenů je připraven. Zkontrolujte náhled, neznámé plochy a stav geometrie.');
 }else if(readiness==='SCALE_REQUIRED'){
  report('Zarovnání je potvrzené. Před návrhem CAD ještě potvrďte měřítko; původní skeny zůstaly zachované.');
 }else if(readiness==='SURFACE_MESH_REQUIRED'){
  report('Zarovnání je potvrzené. Pro automatický návrh nahrajte všechny pohledy jako povrchovou síť STL, OBJ nebo PLY.');
 }else{
  throw Error('Server nepotvrdil neměnný sloučený sken. Načtěte projekt a zkontrolujte stav.');
 }
});
if($('wizard-multiscan-cancel'))$('wizard-multiscan-cancel').onclick=()=>{
 $('wizard-multiscan-review').hidden=true;state.multiscan=null;window.scan2cadViewer?.clear();
 report('Návrh zarovnání zůstává uložený. Původní skeny zůstávají v projektu; můžete se k němu vrátit.');
};

const referencePhotoInput=$('wizard-reference-photo-input');
if(referencePhotoInput)referencePhotoInput.onchange=()=>{
 const files=Array.from(referencePhotoInput.files||[]);referencePhotoInput.value='';
 if(files.length)run(()=>uploadReferencePhotos(files));
};

const additionalScansInput=$('wizard-add-scans-input');
if(additionalScansInput)additionalScansInput.onchange=()=>{
 const files=Array.from(additionalScansInput.files||[]);additionalScansInput.value='';
 if(files.length)uploadMultipleScans(files);
};

document.querySelectorAll('.scale-preset-btn').forEach(btn => {
 btn.onclick = () => {
  document.querySelectorAll('.scale-preset-btn').forEach(b => {
   b.style.background = '#1e293b';
   b.setAttribute('aria-pressed', 'false');
  });
  btn.style.background = '#2563eb';
  btn.setAttribute('aria-pressed', 'true');
  if ($('wizard-scale-input')) $('wizard-scale-input').value = btn.dataset.scale;
  if ($('wizard-scale-reference')) $('wizard-scale-reference').value = `Uživatel potvrdil jednotky: ${btn.dataset.unit}`;
  if ($('wizard-custom-scale-panel')) $('wizard-custom-scale-panel').hidden = true;
  if ($('wizard-custom-scale-input')) $('wizard-custom-scale-input').value = '';
  if ($('wizard-custom-scale-reference')) $('wizard-custom-scale-reference').value = '';
  updateWizardRunAvailability();
 };
});

if ($('wizard-custom-scale-toggle')) $('wizard-custom-scale-toggle').onclick = () => {
 const panel = $('wizard-custom-scale-panel');
 if (!panel) return;
 panel.hidden = !panel.hidden;
 document.querySelectorAll('.scale-preset-btn').forEach(btn => {
  btn.style.background = '#1e293b';
  btn.setAttribute('aria-pressed', 'false');
 });
 if (panel.hidden) {
  if ($('wizard-custom-scale-input')) $('wizard-custom-scale-input').value = '';
  if ($('wizard-custom-scale-reference')) $('wizard-custom-scale-reference').value = '';
 } else {
  if ($('wizard-custom-scale-input')) $('wizard-custom-scale-input').value = '';
  if ($('wizard-custom-scale-reference')) $('wizard-custom-scale-reference').value = '';
  if ($('wizard-scale-input')) $('wizard-scale-input').value = '';
  if ($('wizard-scale-reference')) $('wizard-scale-reference').value = '';
  $('wizard-custom-scale-input')?.focus();
 }
 updateWizardRunAvailability();
};

function updateCustomScale(){
 if (!$('wizard-custom-scale-panel') || $('wizard-custom-scale-panel').hidden) return;
 if ($('wizard-scale-input')) $('wizard-scale-input').value = $('wizard-custom-scale-input')?.value || '';
 if ($('wizard-scale-reference')) $('wizard-scale-reference').value = $('wizard-custom-scale-reference')?.value.trim() || '';
 updateWizardRunAvailability();
}
if ($('wizard-custom-scale-input')) $('wizard-custom-scale-input').addEventListener('input', updateCustomScale);
if ($('wizard-custom-scale-reference')) $('wizard-custom-scale-reference').addEventListener('input', updateCustomScale);

function referenceIsEstimated(reference){
 const normalized=String(reference||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 return /approx|estimate|odhad|pribliz|\bcca\b/.test(normalized);
}
function updateWizardRunAvailability(){
 const button=$('wizard-run-btn');
 if(!button)return;
 const multiscan=Array.isArray(state.pendingMultiscanAssetIds)&&state.pendingMultiscanAssetIds.length>1;
 const actionLabel=button.querySelector('span');if(actionLabel)actionLabel.textContent=multiscan?'Zarovnat skeny':'Vytvořit model';
 if($('wizard-scale-entry'))$('wizard-scale-entry').hidden=!!state.asset?.calibrated;
 const scale=Number($('wizard-scale-input')?.value);
 const scaleValid=Number.isFinite(scale)&&scale>0;
 const reference=$('wizard-scale-reference')?.value.trim()||'';
 const estimateOnly=!state.asset?.calibrated&&referenceIsEstimated(reference);
 if($('wizard-scale-estimate-warning'))$('wizard-scale-estimate-warning').hidden=!estimateOnly;
 const unitSelected=!!document.querySelector('.scale-preset-btn[aria-pressed="true"]');
 const customSelected=!!$('wizard-custom-scale-panel')&&!$('wizard-custom-scale-panel').hidden&&!!reference;
 button.disabled=(!multiscan&&state.cadReconstructionAvailable!==true)||!state.asset||state.asset.source_kind==='DERIVED_CAD'||estimateOnly||(!state.asset.calibrated&&(!scaleValid||(!unitSelected&&!customSelected)));
}
updateWizardRunAvailability();

async function checkMultiscanCapability(){
 const notice=$('wizard-multiscan-capability');
 const cadNotice=$('wizard-cad-capability');
 if(!notice&&!cadNotice)return;
 try{
  const server=await api('/version');
  state.cadReconstructionAvailable=server.capabilities?.cad_reconstruction===true;
  state.smartGpuReconstructionAvailable=server.capabilities?.smart_gpu_reconstruction===true;
  if(cadNotice){
   if(state.cadReconstructionAvailable){cadNotice.hidden=true;}
   else if(server.capabilities?.cad_reconstruction===false){
    cadNotice.textContent='Tvorba modelu teď není dostupná. Sken můžete bezpečně uložit a prohlédnout; nic se neztratí.';
    cadNotice.hidden=false;
   }else{
    cadNotice.textContent='Dostupnost tvorby modelu se nepodařilo ověřit. Sken můžete nahrát a prohlédnout; tvorba modelu je do ověření vypnutá.';
    cadNotice.hidden=false;
   }
  }
  if(server.capabilities?.multiscan_registration===true){notice.hidden=true;report('Aplikace připravena. Vyberte sken nebo projekt.');updateWizardRunAvailability();return;}
  notice.textContent='Tento server neumí spojit více skenů. Jeden sken můžete nahrát běžně; při výběru více souborů se nahrávání zastaví.';
  report('Server nepodporuje zarovnání více skenů. Jeden sken lze nahrát běžně.');
 }catch(_error){
  state.cadReconstructionAvailable=null;
  state.smartGpuReconstructionAvailable=null;
  if(cadNotice){cadNotice.textContent='Dostupnost tvorby modelu se nepodařilo ověřit. Sken můžete nahrát a prohlédnout; tvorba modelu je do ověření vypnutá.';cadNotice.hidden=false;}
  notice.textContent='Podporu více skenů se nepodařilo ověřit. Před výběrem více souborů ověřte připojení k serveru.';
  report('Podporu více skenů se nepodařilo ověřit.');
 }
 if(notice)notice.hidden=false;
 updateWizardRunAvailability();
}
checkMultiscanCapability();

function resetWizardProgress(){
 ['chk-pc','chk-ransac','chk-sdf','chk-vision','chk-brep','chk-metrology'].forEach(id=>{
  $(id)?.classList.remove('active','done');
 });
}

if ($('wizard-run-btn')) {
 $('wizard-run-btn').onclick = () => run(async () => {
  if (!state.project || !state.asset) throw Error('Chybí načtený sken.');
  const pendingMultiscan=Array.isArray(state.pendingMultiscanAssetIds)&&state.pendingMultiscanAssetIds.length>1;
  if(!pendingMultiscan&&state.cadReconstructionAvailable!==true)throw Error('Tvorba CAD návrhu teď není dostupná. Sken zůstává bezpečně uložený.');
  const scale = state.asset.calibrated ? null : Number($('wizard-scale-input')?.value);
  if(!state.asset.calibrated&&(!Number.isFinite(scale)||scale<=0))throw Error('Zvolte jednotky skenu nebo zadejte známý rozměr.');
  const reference=$('wizard-scale-reference')?.value.trim()||'';
  if(!state.asset.calibrated&&referenceIsEstimated(reference))
   throw Error('Přibližné rozměry nelze použít jako kalibraci. Zadejte fyzicky ověřený rozměr nebo zvolte jednotky uvedené ve skenu.');
  const unitSelected=!!document.querySelector('.scale-preset-btn[aria-pressed="true"]');
  const customSelected=!!$('wizard-custom-scale-panel')&&!$('wizard-custom-scale-panel').hidden;
  if(!state.asset.calibrated&&(!reference||(!unitSelected&&!customSelected)))
   throw Error('Vyberte jednotky nebo popište ověřený rozměr.');
  if(pendingMultiscan){
   const calibrated=state.pendingMultiscanCalibratedIds||new Set();
   state.pendingMultiscanCalibratedIds=calibrated;
   report(`Potvrzuji měřítko ${state.pendingMultiscanAssetIds.length} skenů a počítám jejich překryv…`);
   for(const assetId of state.pendingMultiscanAssetIds){
    if(calibrated.has(assetId))continue;
    const result=await api(`/projects/${state.project.id}/calibrate`,'POST',{
     expected_revision:revision(),asset_id:assetId,
     scale_mm_per_source_unit:scale,reference_id:reference,user_confirmed:true,
    });
    if(!Number.isInteger(result.revision))throw Error('Měřítko se nepodařilo uložit. Původní skeny zůstaly zachované.');
    updateRevision(result.revision);calibrated.add(assetId);
   }
   const proposal=await api(`/projects/${state.project.id}/multiscan/propose`,'POST',{
    expected_revision:revision(),asset_ids:[...state.pendingMultiscanAssetIds],
   });
   if(Number.isInteger(proposal.revision))updateRevision(proposal.revision);
   if(proposal.status!=='REVIEW_REQUIRED'){
    const reasons={CALIBRATION_MISSING:'Každý sken musí mít potvrzené stejné měřítko.',
     SCALE_CONFLICT:'Skeny mají rozdílné měřítko.',AMBIGUOUS_ALIGNMENT:'Tvar neumožňuje bezpečné automatické zarovnání.',
     LOW_OVERLAP:'Skeny nemají dost společné geometrie.',INSUFFICIENT_GEOMETRY:'Některý sken obsahuje příliš málo geometrie.'};
    throw Error(reasons[proposal.reason]||proposal.question||'Skeny se nepodařilo bezpečně zarovnat. Původní skeny zůstaly zachované.');
   }
   setWizardStep(1);
   renderMultiscanReview({...proposal,workflow_id:proposal.workflow_id||proposal.id});
   return;
  }
  const previousCandidate=state.candidate;
  setWizardStep(3);
  report('Spouštím rekonstrukci skenu…');

  try {
  // Step A: Calibration
  if ($('chk-pc')) $('chk-pc').className = 'active';
  if (!state.asset.calibrated) {
   const calDoc = await api(`/projects/${state.project.id}/calibrate`, 'POST', {
    expected_revision: revision(),
    asset_id: state.asset.asset_id,
    scale_mm_per_source_unit: scale,
    reference_id: reference,
    user_confirmed: true,
   });
   updateRevision(calDoc.revision);
   invalidateSymmetryForCalibration(state.asset.asset_id);
   state.asset.calibrated = true;
  }
  if ($('chk-pc')) $('chk-pc').className = 'done';
  if ($('chk-ransac')) $('chk-ransac').className = 'active';

  // Step B: Smart GPU Reconstruction
  if ($('chk-sdf')) $('chk-sdf').className = 'active';
  if ($('chk-vision')) $('chk-vision').className = $('wizard-design-intent')?.checked ? 'active' : '';
  const recDoc = await api(`/projects/${state.project.id}/smart-gpu/reconstruct`, 'POST', {
   expected_revision: revision(),
   asset_id: state.asset.asset_id,
   user_confirmed: true,
   enable_design_intent: $('wizard-design-intent')?.checked||false,
  });
  await showCandidateResult(recDoc,'Rekonstrukce skončila. Před použitím ověřte stav geometrie a dostupné metrologické výsledky.');
  } catch(error) {
   resetWizardProgress();
   const detail=error?.data?.detail;
   if(detail?.code==='OPEN_SURFACE' && Array.isArray(detail.surface_topology?.boundary_preview_mm)){
    try {
     const boundary=window.Scan2CADCleaningUnits.boundaryPointsForPreview(detail.surface_topology.boundary_preview_mm,window.scan2cadViewer?.scanUnits,detail.scale_mm_per_source_unit);
     window.scan2cadViewer?.setBoundaryPreview(boundary);
    } catch (_) { /* Keep the original error visible if the overlay is unavailable. */ }
   }
   if(previousCandidate?.candidate_id){
    state.candidate=previousCandidate;
    renderWizardDownloads(previousCandidate);
    setWizardStep(4);
   } else {
    setWizardStep(2);
   }
   throw error;
  }
 });
}

function setWizardResultCopy(recDoc){
 if(!$('wizard-success-desc'))return;
 const copy=window.Scan2CADErrorCopy?.candidateResultCopy(recDoc)||{
  state:'candidate',title:'Model připraven ke kontrole',
  description:'Výstup je kandidát. Kvalitu geometrie a rozměry zkontrolujte; tento přehled není certifikace ani výrobní schválení.'};
 if($('wizard-success-title'))$('wizard-success-title').textContent=copy.title;
 if($('wizard-success-icon'))$('wizard-success-icon').textContent=copy.state==='open_surface'?'!':'✓';
 if($('wizard-success-banner'))$('wizard-success-banner').dataset.state=copy.state;
 const deviation=recDoc.validation?.simplification_deviation?.max_mm;
 $('wizard-success-desc').textContent=copy.description+
  (Number.isFinite(deviation)?` Zjednodušení sítě: největší odchylka ze vzorku je odhad ${deviation.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} mm, nikoli kalibrované měření.`:'');
}

function renderWizardDownloads(recDoc) {
 const grid = $('wizard-downloads-grid');
 if (!grid) return;
 grid.replaceChildren();
 const pid = state.project.id;
 const cid = recDoc.candidate_id;
 const arts = recDoc.artifacts || {};

 const items = [
  {
   icon: '📐',
   title: recDoc.validation?.status==='OPEN_SURFACE' ? 'Otevřený povrch (STEP)' : 'CAD model (STEP)',
   desc: recDoc.validation?.status==='OPEN_SURFACE' ? 'Povrch není uzavřené těleso; chybějící místa zůstávají neznámá.' : 'Hlavní soubor pro otevření a další úpravy v CAD aplikaci.',
   url: arts['model.step'] ? `/api/v1/projects/${pid}/artifacts/${arts['model.step'].id}` : '',
   sha256: arts['model.step']?.sha256,
   integrityRequired: Boolean(arts['model.step']),
   filename: 'model.step',
   primary: true,
  },
  {
   icon: '📦',
   title: 'Všechny soubory (ZIP)',
   desc: 'Model, doplňkové exporty a kontrolní zprávy.',
   url: `/api/v1/projects/${pid}/cad/candidates/${cid}/bundle.zip`,
   filename: `cad-model-${cid}.zip`,
  },
  {
   icon: '🖨️',
   title: 'STL Síť (.stl)',
   desc: 'Triangulovaný export modelu. Před tiskem ověřte rozlišení a geometrii.',
   url: arts['model.stl'] ? `/api/v1/projects/${pid}/artifacts/${arts['model.stl'].id}` : '',
   sha256: arts['model.stl']?.sha256,
   integrityRequired: Boolean(arts['model.stl']),
   filename: 'model.stl',
  },
  {
   icon: '📄',
   title: '2D DXF Výkres (.dxf)',
   desc: '2D projekce v DXF. Před CNC ověřte měřítko, pohledy a rozměry.',
   url: `/api/v1/projects/${pid}/cad/dxf`,
   filename: 'model.dxf',
  },
  {
   icon: '🌈',
   title: 'PLY Mapa odchylek (.ply)',
   desc: 'Mapa rozdílů z enginu; nejde o CMM protokol ani certifikované měření.',
   url: arts['deviation_heatmap.ply'] ? `/api/v1/projects/${pid}/artifacts/${arts['deviation_heatmap.ply'].id}` : '',
   sha256: arts['deviation_heatmap.ply']?.sha256,
   integrityRequired: Boolean(arts['deviation_heatmap.ply']),
   filename: 'deviation_heatmap.ply',
  },
  {
   icon: '🐍',
   title: 'CadQuery Skript (.py)',
   desc: recDoc.validation?.status==='OPEN_SURFACE' ? 'Ukázka načtení STEP v CadQuery; nejde o parametrický model.' : 'Python parametrický kód modelu',
   url: arts['model.py'] ? `/api/v1/projects/${pid}/artifacts/${arts['model.py'].id}` : '',
   sha256: arts['model.py']?.sha256,
   integrityRequired: Boolean(arts['model.py']),
   filename: 'model.py',
  },
 ];

 for (const it of items) {
  if (!it.url) continue;
  if (recDoc.validation?.status==='OPEN_SURFACE'&&it.title==='2D DXF Výkres (.dxf)') continue;
  const card = document.createElement('button');
  card.type = 'button';
  card.className = 'dl-card';
  card.setAttribute('aria-label', it.title);
  if (it.primary) {
   card.style.borderColor = '#10b981';
   card.style.background = '#0f2922';
  }
  card.innerHTML = `
   <div class="dl-icon">${it.icon}</div>
   <div>
    <div class="dl-title">${it.title}</div>
    <div class="dl-desc">${it.desc}</div>
   </div>
  `;
  card.onclick = () => downloadFileFromUrl(it.url, it.filename, it.sha256, it.integrityRequired);
  grid.appendChild(card);
 }
}

if ($('wizard-new-scan-btn')) {
 $('wizard-new-scan-btn').onclick = () => {
  if ($('wizard-file-input')) $('wizard-file-input').value = '';
  setWizardStep(1);
 };
}
if ($('wizard-inspect-cad-btn')) {
 $('wizard-inspect-cad-btn').onclick = () => {
  const canvas = $('scan-viewport');
  if (canvas) canvas.scrollIntoView({ behavior: 'smooth' });
 };
}


/* ========================================================
   LOKÁLNÍ AI CAD CO-PILOT & INTERAKTIVNÍ LADĚNÍ (RTX 5070 Ti)
   ======================================================== */
async function sendCopilotMessage() {
 const inp = $('copilot-input');
 if (!inp) return;
 const msg = inp.value.trim();
 if (!msg) return;
 if (!state.project) {
  report('Vyberte nebo vytvořte nejprve projekt.');
  return;
 }

 const history = $('copilot-chat-history');
 if (history) {
  const userDiv = document.createElement('div');
  userDiv.style.cssText = 'background:#1e3a5f;padding:8px 12px;border-radius:6px;align-self:flex-end;max-width:85%;color:#fff;border-right:3px solid #60a5fa';
  userDiv.innerHTML = `<strong>👤 Vy:</strong> ${msg}`;
  history.appendChild(userDiv);

  const thinkingDiv = document.createElement('div');
  thinkingDiv.id = 'copilot-thinking';
  thinkingDiv.style.cssText = 'background:#132338;padding:8px 12px;border-radius:6px;align-self:flex-start;max-width:90%;color:#93c5fd;font-style:italic;border-left:3px solid #f59e0b';
  thinkingDiv.innerHTML = '🤖 <strong>AI Inženýr:</strong> Přemýšlím a analyzuji CAD geometrii na RTX 5070 Ti...';
  history.appendChild(thinkingDiv);
  history.scrollTop = history.scrollHeight;
 }

 inp.value = '';

 run(async () => {
  try {
   const res = await api(`/projects/${state.project.id}/ai/copilot-tune`, 'POST', {
    message: msg,
    candidate_id: state.candidate?.candidate_id || $('candidate-list')?.value || null,
    expected_revision: revision(),
   });

   const thinking = $('copilot-thinking');
   if (thinking) thinking.remove();

   if (history) {
    const aiDiv = document.createElement('div');
    aiDiv.style.cssText = 'background:#132338;padding:8px 12px;border-radius:6px;align-self:flex-start;max-width:90%;border-left:3px solid #10b981';
    aiDiv.innerHTML = `<strong>🤖 AI Inženýr:</strong> ${res.reply.replace(/\n/g, '<br>')}`;
    history.appendChild(aiDiv);
    history.scrollTop = history.scrollHeight;
   }

   if (res.action === 'MODEL_UPDATED') {
    updateRevision(res.revision);
    state.candidate = {
     ...state.candidate,
     candidate_id: res.candidate_id,
     artifacts: res.artifacts,
     validation: res.validation,
    };

    // Reload 3D CAD Preview
    try {
     const cadPv = await api(`/projects/${state.project.id}/cad/candidates/${res.candidate_id}/preview`);
     window.scan2cadViewer?.setCadPreview(cadPv);
    } catch (e) {
     console.warn('CAD preview reload error:', e);
    }

    // Update downloads grid
    renderWizardDownloads({
     candidate_id: res.candidate_id,
     artifacts: res.artifacts,
    });

    // Update metrology stats card if volume exists
    if (res.validation?.volume_mm3 && $('m-stat-volume')) {
     $('m-stat-volume').textContent = `${Math.round(res.validation.volume_mm3).toLocaleString()} mm³`;
    }

    await refreshCandidates();
    report('⚡ CAD model byl AI asistentem úspěšně přeladěn na novou revizi.');
   } else {
    report('💡 AI konzultace dokončena.');
   }
  } catch (err) {
   const thinking = $('copilot-thinking');
   if (thinking) thinking.remove();
   report(`Chyba AI asistentu: ${err.message}`);
  }
 });
}

document.querySelectorAll('.copilot-quick-btn').forEach(btn => {
 btn.onclick = () => {
  if ($('copilot-input')) {
   $('copilot-input').value = btn.dataset.prompt;
   sendCopilotMessage();
  }
 };
});

if ($('copilot-send-btn')) $('copilot-send-btn').onclick = sendCopilotMessage;
if ($('copilot-input')) $('copilot-input').onkeydown = (e) => {
 if (e.key === 'Enter') sendCopilotMessage();
};

const cleanState={axisOrigin:null,axisDirection:null,crossNormals:null,basePlanePoint:null,basePlaneNormal:null,exclusions:[]};
const cleanRegionState={remove:[],keep:[]};
let cleanGeneration=0;
function renderCleaningRegionStrokes(){
 const list=$('clean-region-strokes');if(!list)return;list.replaceChildren();
 for(const role of ['remove','keep'])cleanRegionState[role].forEach((stroke,index)=>{
  const item=document.createElement('li'),button=document.createElement('button');
  item.append(`${role==='remove'?'Odebrat':'Zachovat'} · ${fmtCleanVector(stroke.center)} · r ${stroke.radius}`);
  button.type='button';button.textContent='Odebrat označení';button.setAttribute('aria-label',`Odebrat označení ${index+1}`);
  button.onclick=()=>{cleanRegionState[role].splice(index,1);invalidateManualRegionReview();renderCleaningRegionStrokes();};
  item.append(' ',button);list.appendChild(item);
 });
 const count=cleanRegionState.remove.length+cleanRegionState.keep.length;
 $('clean-region-status').textContent=count?`Označeno ploch: ${cleanRegionState.remove.length} k odebrání, ${cleanRegionState.keep.length} k zachování. Nejisté plochy zůstanou nezměněné.`:'Zatím nic neoznačeno.';
 window.scan2cadViewer?.setProposalPreview(cleanRegionState.remove.map(x=>x.center));
 window.scan2cadViewer?.setProtectedRegions(cleanRegionState.keep);
}
function invalidateManualRegionReview({keepPicker=false}={}){
 cleanGeneration++;
 if(!keepPicker)window.scan2cadViewer?.cancelPointSelection();
 if(state.cleanWorkflow&&state.cleanWorkflow.kind!=='MANUAL_FIXTURE_REGION'){
  invalidateCleaningReview({keepPicker});return;
 }
 if(state.cleanWorkflow?.kind!=='MANUAL_FIXTURE_REGION')return;
 state.cleanWorkflow.mesh_review=null;state.cleanWorkflow.status='NEEDS_REVIEW';
 $('clean-confirm').checked=false;$('clean-confirm-faces').checked=false;$('clean-accept').disabled=true;$('clean-confirm-wrap').hidden=true;
 $('clean-comparison').hidden=true;$('clean-review').textContent='Výběr změněn. Znovu zobrazte návrh a zkontrolujte nové hranice.';
 window.scan2cadViewer?.clearProposalPreview();
}
function clearCleaningHistory(){
 $('clean-history')?.replaceChildren(new Option('Vyberte návrh…',''));
}
function invalidateCleaningReview({keepPicker=false}={}){
 cleanGeneration++;
 if(!keepPicker)window.scan2cadViewer?.cancelPointSelection();
 if(!state.cleanWorkflow)return;
 state.cleanWorkflow=null;
 $('clean-confirm').checked=false;$('clean-accept').disabled=true;$('clean-confirm-wrap').hidden=true;
 $('clean-mask-controls').hidden=true;$('clean-mask-controls').replaceChildren();
 $('clean-comparison').hidden=true;
 $('clean-adjust').hidden=true;$('clean-axis-controls').hidden=true;$('clean-plane-controls').hidden=true;
 cleanState.axisOrigin=null;cleanState.axisDirection=null;cleanState.crossNormals=null;
 $('clean-review').textContent='Výběr se změnil. Pro kontrolu vytvořte nový návrh.';
 window.scan2cadViewer?.clearProposalPreview();window.scan2cadViewer?.clearAxisGizmo();
}
function invalidateSymmetryForCalibration(assetId){
 const proposal=state.cleanWorkflow;
 if(!proposal||proposal.asset_id!==assetId||!['MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS','MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION'].includes(proposal.kind))return;
 invalidateCleaningReview();clearCleaningExclusions();
 $('clean-review').textContent='Měřítko se změnilo. Vytvořte nový návrh a znovu označte chráněné oblasti.';
}
function fillCleaningAssetSelectors(list){
 for(const id of ['clean-part','clean-fixture']){
  const menu=$(id);if(!menu)return;const selected=menu.value;
  menu.replaceChildren(new Option(id==='clean-part'?'Vyberte sken dílu…':'Vyberte samostatný sken stojanu…',''));
  for(const asset of list)menu.add(new Option(asset.original_name,asset.asset_id));
  if(list.some(asset=>asset.asset_id===selected))menu.value=selected;
 }
 if($('clean-fixture-upload'))$('clean-fixture-upload').disabled=!state.project;
 if($('clean-propose'))$('clean-propose').disabled=!state.project;
}
function cleaningModeChanged(){
 const kind=$('cleaning-kind')?.value;
 $('cleaning-fixture-fields').hidden=kind!=='fixture';$('cleaning-manual-fields').hidden=kind!=='manual';
 $('cleaning-region-fields').hidden=kind!=='region';
 if(kind==='region')applyCleaningCoordinateSpace(state.asset?.calibrated?'MM':'SOURCE_UNITS');
 $('cleaning-symmetry-fields').hidden=kind!=='symmetry';
 if(kind==='symmetry')cleaningSymmetryChanged();else window.scan2cadViewer?.clearAxisGizmo();
}
function cleaningSymmetryChanged(){
 const mode=$('clean-symmetry-mode')?.value,mirror=mode==='MIRROR_PLANE',mirrorCross=mode==='MIRROR_CROSS';
 $('clean-axis-controls').hidden=mirror;$('clean-plane-controls').hidden=!mirror;$('clean-axis-gizmo').disabled=mirror||mirrorCross;
 $('clean-axis-gizmo-label').hidden=mirror||mirrorCross;
 $('clean-axis-gizmo-label').style.display=mirror||mirrorCross?'none':'';
 $('clean-axis-heading').textContent=mirrorCross?'Upravit polohu a natočení kříže':'Upravit polohu a natočení osy';
 const cross=mirrorCross||$('clean-axis-gizmo')?.value==='cross';
 $('clean-axis-cross-view').style.display=mirror||!cross?'none':'block';
 $('clean-axis-line-view').style.display=mirror||cross?'none':'block';
 if(mirror)window.scan2cadViewer?.clearAxisGizmo();else updateAxisGizmoPreview();
}
function fmtCleanVector(vector){return Array.isArray(vector)?vector.map(v=>Number(v).toLocaleString('cs-CZ',{maximumFractionDigits:3})).join(', '):'neznámá'}
function applyCleaningCoordinateSpace(space){
 const unit=window.Scan2CADCleaningUnits.coordinateUnitLabel(space);
 document.querySelectorAll('[data-clean-unit]').forEach(node=>node.textContent=unit);
 if($('clean-coordinate-space'))$('clean-coordinate-space').textContent=space==='MM'
  ?'Měřítko je potvrzené. Souřadnice návrhu jsou v milimetrech.'
  :'Měřítko není potvrzené. Souřadnice jsou v jednotkách skenu; nejde o rozměry v mm.';
 return unit;
}
function renderAxisProposal(result){
 const initial=result.initial_axis||result.gizmo_center||result.axis;
 if(!initial)return false;
 cleanState.axisOrigin=initial.origin;cleanState.axisDirection=initial.direction;cleanState.crossNormals=null;
 const unit=applyCleaningCoordinateSpace(result.coordinate_space||'SOURCE_UNITS');
 $('clean-axis-center').textContent=`${result.gizmo==='line'?'Bod osy':'Střed kříže'} (${unit}): ${fmtCleanVector(initial.origin)}. `+
  `Návrh po doladění: ${fmtCleanVector(result.axis?.origin||initial.origin)}.`;
 const adjustment=result.suggested_adjustment||{};
 const translation=adjustment.translation||[0,0,0],rotation=adjustment.rotation_degrees||[0,0,0];
 ['tx','ty','tz'].forEach((k,i)=>$('clean-axis-'+k).value=Number(translation[i]||0).toFixed(4));
 ['rx','ry','rz'].forEach((k,i)=>$('clean-axis-'+k).value=Number(rotation[i]||0).toFixed(3));
 updateAxisGizmoPreview();
 renderFourPartReview(result.sector_point_counts||[],result.sector_profile_similarity||[]);
 return true;
}
function renderFourPartReview(counts,similarities){
 $('clean-sector-review').replaceChildren();
 ['Část 1','Část 2','Část 3','Část 4'].forEach((label,i)=>{
  const card=document.createElement('div');card.className='wizard-card';
  const score=similarities[i]==null?null:Math.round(similarities[i]*100);
  card.textContent=`${label}: ${score==null?'bez podkladu':score+' % podobnost'}${counts[i]==null?'':` · ${counts[i]} bodů`}`;
  $('clean-sector-review').appendChild(card);
 });
}
function renderCrossProposal(result){
 const cross=result.cross;if(!cross)return false;
 cleanState.axisOrigin=cross.origin;cleanState.axisDirection=cross.axis;cleanState.crossNormals=cross.normals;
 const unit=applyCleaningCoordinateSpace(result.coordinate_space||'SOURCE_UNITS');
 $('clean-axis-center').textContent=`Střed kříže (${unit}): ${fmtCleanVector(cross.origin)}. Kolmé směry: ${fmtCleanVector(cross.normals[0])} a ${fmtCleanVector(cross.normals[1])}.`;
 ['tx','ty','tz','rx','ry','rz'].forEach(k=>$('clean-axis-'+k).value='0');
 renderFourPartReview(result.quadrant_counts||[],result.quadrant_similarity||[]);
 let consensus=$('clean-consensus-review');
 if(!consensus){consensus=document.createElement('p');consensus.id='clean-consensus-review';$('clean-sector-review').after(consensus);}
 const groups=result.consensus?.group_count??0, unknown=result.consensus?.unknown_source_count??0;
 const partial=result.consensus?.partial_group_count??0;
 consensus.textContent=`Nalezeno ${groups} společných čtveřic bodů; ${unknown} bodů nepatří do úplných čtveřic. Dalších ${partial} míst lze orientačně odhadnout ze tří částí; jejich povrch zůstává neznámý. Nejde o hotový model.`;
 const mesh=result.mesh_review;
 if(['PREVIEW_ONLY','REVIEW_REQUIRED'].includes(mesh?.status))consensus.textContent+=` Shoda trojúhelníků ukazuje počet možných ploch: ${mesh.added_face_count}. Jde o odhad; povrch zůstává neznámý.`;
 else if(mesh?.status==='UNAVAILABLE')consensus.textContent+=' Plochy nelze z tohoto skenu spolehlivě porovnat.';
 consensus.hidden=false;
 const faceEstimates=['PREVIEW_ONLY','REVIEW_REQUIRED'].includes(mesh?.status)&&mesh.added_face_count>0;
 const estimates=faceEstimates?mesh.added_preview:(result.consensus?.partial_preview_points||[]);
 window.scan2cadViewer?.setProposalPreview(estimates,faceEstimates
  ?`Oranžově: odhad středů možných ploch (${estimates.length}) ze tří částí. Povrch zůstává neznámý; nejde o naskenovaná data.`
  :`Oranžově: odhad možného umístění ${estimates.length} bodů ze tří částí. Povrch zůstává neznámý; nejde o naskenovaná data.`);
 $('clean-axis-cross-view').style.display='block';$('clean-axis-line-view').style.display='none';
 $('clean-axis-heading').textContent='Upravit polohu a natočení kříže';
 updateAxisGizmoPreview();return true;
}
function renderCleaningReview(result){
 if($('clean-consensus-review'))$('clean-consensus-review').hidden=true;
 window.scan2cadViewer?.showFixtureComparison('before');
 $('clean-comparison').hidden=true;
 $('clean-confirm-faces').checked=false;
 state.cleanWorkflow=result;updateRevision(result.revision??revision());
 cleanState.axisDirty=false;
 const unit=applyCleaningCoordinateSpace(result.coordinate_space||(state.asset?.calibrated?'MM':'SOURCE_UNITS'));
 if(!((result.kind==='ROTATIONAL_AXIS'&&result.axis)||(result.kind==='MIRROR_CROSS'&&result.cross)))window.scan2cadViewer?.clearAxisGizmo();
 $('clean-confirm').checked=false;$('clean-download').replaceChildren();
 if(result.status!=='REVIEW_REQUIRED'){
   const limitedCutPreview=result.kind==='MANUAL_FIXTURE_CUT'&&result.mesh_review?.after_preview;
   if(limitedCutPreview){
    const mesh=result.mesh_review,deviation=mesh.after_preview.deviation;
    const formatMm=value=>Number.isFinite(value)?`${value.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} mm`:null;
    const deviationText=Number.isFinite(deviation?.max_mm)
     ?` Odchylka vzorku: odhad ${formatMm(deviation.max_mm)}; limit ${formatMm(deviation.allowed_deviation_mm)}. Nejde o kalibrované měření.`:'';
    window.scan2cadViewer?.setUnknownRegions(result.unknown_regions||[]);
    window.scan2cadViewer?.setProposalPreview(mesh.removed_preview||result.removed_preview||[],
     'Oranžově: plochy k odebrání. Náhled překračuje limit odchylky; návrh nelze potvrdit.');
    window.scan2cadViewer?.setUncertaintyPreview(mesh.uncertain_preview||result.uncertain_preview||[]);
    window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);$('clean-comparison').hidden=false;
    $('clean-face-label').textContent='Náhled řezu překračuje limit odchylky; potvrzení CAD kandidáta je zablokované.';
    $('clean-review').textContent=[result.message||mesh.message,
     deviationText,result.question, result.next_step].filter(Boolean).join(' ');
    $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
    $('clean-adjust').hidden=!result.workflow_id;$('clean-axis-controls').hidden=true;
    return;
   }
  window.scan2cadViewer?.clearProposalPreview();
  const confidence=' '+window.Scan2CADErrorCopy.cleaningScoreLabel(result.confidence)+'.';
  if(result.reason==='AUTO_FIT_HIDES_MISSING_SECTORS'){
   window.scan2cadViewer?.setProposalPreview(result.added_preview||[]);
   $('clean-review').textContent=`Před: původní sken. Oranžově: odhad ${result.added_count||0} doplněných bodů z původního středu osy. `+
    `Automatický posun by tuto oblast skryl. Je sken neúplný, nebo jde o záměrnou nesouměrnost?${confidence}`;
  }else if(result.kind==='MANUAL_FIXTURE_CUT'){
   const messages={NO_FACES_SELECTED:'Za hranicí nejsou žádné plochy k odebrání. Posuňte hranici nebo změňte stranu.',
    CUT_REMOVES_ALL_FACES:'Hranice by označila celý sken. Posuňte ji tak, aby část dílu zůstala zachovaná.',
    CALIBRATION_REQUIRED:'Nejdřív potvrďte jednotky skenu.',CALIBRATION_CHANGED:'Měřítko se změnilo. Vytvořte nový návrh.',MESH_REQUIRED:'Pro tento postup použijte sken STL nebo OBJ.',
    NONMANIFOLD_MESH:'Síť má nejednoznačné spoje. Opravte sken těchto míst nebo použijte jiný podklad.'};
   $('clean-review').textContent=messages[result.reason]||'Návrh nelze připravit. Zkontrolujte hranici a sken.';
  }else {
   const guidance=['FOUR_SECTOR_IMBALANCE','ROTATIONAL_INTENT_UNCLEAR'].includes(result.reason)
    ?' Pokud jde o záměrný tvar, označte jej jako chráněnou oblast a návrh znovu zobrazte.':'';
   $('clean-review').textContent=(result.question||result.uncertainty?.[0]||result.reason||'Návrh nelze bezpečně potvrdit.')+guidance+confidence;
  }
  if(result.kind==='MIRROR_CROSS'&&result.cross){
   renderCrossProposal(result);$('clean-axis-controls').hidden=false;$('clean-adjust').hidden=!result.workflow_id;
  }else if(result.kind==='ROTATIONAL_AXIS'&&result.axis){
   renderAxisProposal(result);$('clean-axis-controls').hidden=false;$('clean-adjust').hidden=!result.workflow_id;
  }else if(result.kind==='MIRROR_PLANE'&&result.plane){
   $('clean-axis-controls').hidden=true;$('clean-plane-controls').hidden=false;
   cleanState.basePlanePoint=result.plane.point;cleanState.basePlaneNormal=result.plane.normal;
   ['px','py','pz'].forEach((k,i)=>$('clean-plane-'+k).value=result.plane.point[i]);
   ['nx','ny','nz'].forEach((k,i)=>$('clean-plane-'+k).value=result.plane.normal[i]);
   $('clean-adjust').hidden=!result.workflow_id;
  }else $('clean-axis-controls').hidden=true;
  $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
  $('clean-adjust').hidden=!result.workflow_id||result.reason==='CALIBRATION_CHANGED';return;
 }
 const confidence=window.Scan2CADErrorCopy.cleaningScoreLabel(result.confidence);
 const unknown=(result.unknown_regions||[]).length;
 const unknownBounds=(result.unknown_regions||[]).map(r=>`${fmtCleanVector(r.min||[])} až ${fmtCleanVector(r.max||[])}`).join('; ')||'nezjištěný';
 window.scan2cadViewer?.setUnknownRegions(result.unknown_regions||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(result.observed_open_boundaries||[]);
 if(result.kind==='MANUAL_FIXTURE_CUT'){
  const mesh=result.mesh_review;
  const deviation=mesh.after_preview?.deviation;
  const deviationText=Number.isFinite(deviation?.max_mm)
   ?` Síť je zjednodušená; největší odchylka ve vzorku je odhad ${deviation.max_mm.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} mm, nikoli kalibrované měření.`:'';
  const preservedText=mesh.remaining_geometry_preserved
   ?' Zjednodušení by překročilo bezpečný limit, proto zůstaly zachovány všechny zbývající naskenované plochy.':'';
  $('clean-review').textContent=`Oranžově je vzorek ${mesh.removed_face_count} označených ploch. Oblast může obsahovat část dílu. `+
   `${mesh.uncertain_face_count} ploch poblíž hranice zůstává zachováno; zakrytý povrch je neznámý. Jistotu rozlišení stojanu nelze určit.${deviationText}${preservedText} `+
   'Otázka: Jsou oranžové plochy pouze spodní přípravek, bez části svislého dílu? Pokud si nejste jistí, návrh nepotvrzujte; upravte hranici nebo vyčkejte na další sken.';
  window.scan2cadViewer?.setProposalPreview(mesh.removed_preview||[], 'Oranžově: plochy k odebrání. Žlutě: nejistá hranice. Mohou obsahovat i část dílu.');
  window.scan2cadViewer?.setUncertaintyPreview(mesh.uncertain_preview||[]);
  updateManualCutGizmo();
  if(mesh.after_preview&&mesh.mask_sha256){
   window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);$('clean-comparison').hidden=false;
   $('clean-face-label').textContent='Potvrzuji: oranžově označené plochy jsou pouze přípravek, nikoli svislý díl.';
  }
 $('clean-adjust').hidden=false;
 }else if(result.kind==='MANUAL_FIXTURE_REGION'){
  const mesh=result.mesh_review,ready=mesh?.status==='REVIEW_REQUIRED'&&mesh.after_preview&&mesh.mask_sha256;
  const deviation=mesh?.deviation;
  const deviationText=Number.isFinite(deviation?.max_mm)
   ?` Síť byla zjednodušena; odhad největší odchylky ve vzorku je ${deviation.max_mm.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} mm.`:'';
 const preservedText=mesh?.remaining_geometry_preserved
  ?' Zjednodušení by překročilo bezpečný limit, proto jsou všechny zbývající naskenované plochy zachovány.':'';
 $('clean-review').textContent=`Před: původní sken. Oranžově: ${mesh?.removed_face_count||0} ploch navržených k odebrání; žlutě: ${mesh?.uncertain_face_count||0} nejistých ploch; modře: ${mesh?.protected_face_count||0} chráněných ploch. Jde o uživatelský výběr, ne rozpoznání stojanu. Zakrytý povrch zůstává neznámý. ${confidence}.${deviationText}${preservedText}`;
  window.scan2cadViewer?.setProposalPreview(mesh?.removed_preview||[]);
  window.scan2cadViewer?.setUncertaintyPreview(mesh?.uncertain_preview||[]);
  if(ready){window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);$('clean-comparison').hidden=false;
   $('clean-face-label').textContent='Potvrzuji označené plochy k odebrání, chráněné plochy i neznámá zakrytá místa.';}
  $('clean-confirm-wrap').hidden=!ready;$('clean-adjust').hidden=!result.workflow_id;
 }else if(result.kind==='FIXTURE_REMOVAL'){
  $('clean-face-label').textContent='Chci vytvořit kandidáta podle zobrazeného návrhu ploch a chráněných oblastí.';
  $('clean-review').textContent=`V orientačním vzorku odpovídá stojanu ${result.removed_count||0} bodů. ${confidence}. `+
   `Chráněno bodů: ${result.protected_count||0}. Shoda sama nezaručuje, že označené body patří stojanu. Neznámé/zakryté oblasti: ${unknown}. Skrytou geometrii nedoplňujeme.`+
   window.Scan2CADErrorCopy.fixtureMeshReviewLabel(result.mesh_review);
  const list=$('clean-mask-controls');list.replaceChildren();const preview=result.removed_preview||[];
  window.scan2cadViewer?.setProposalPreview(preview.map(item=>item.point).filter(Array.isArray));
  if(result.mesh_review?.after_preview){
   window.scan2cadViewer?.setFixtureComparison(result.mesh_review.after_preview);
   $('clean-comparison').hidden=false;
  }
  if(!result.mesh_review?.after_preview||!result.mesh_review?.mask_sha256)
   $('clean-review').textContent+=' Z tohoto návrhu zatím nelze vytvořit CAD model. Zkuste síť STL nebo OBJ s dostatečným podkladem.';
  $('clean-adjust').hidden=!result.workflow_id;
 }else if(result.kind==='MIRROR_CROSS'&&result.cross){
  const mesh=result.mesh_review,ready=mesh?.status==='REVIEW_REQUIRED'&&mesh.after_preview&&mesh.mask_sha256;
  const deviation=mesh?.simplification_deviation;
  const difference=deviation?.max_mm??deviation?.max_source_units;
  const simplification=Number.isFinite(difference)
   ?` Síť byla zjednodušena z ${mesh.original_face_count} ploch. Největší odchylka ze vzorku je odhad ${difference.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} ${deviation.max_mm!==undefined?'mm':'jednotek skenu'}, nikoli kalibrované měření.`:'';
  $('clean-review').textContent=`Porovnání čtyř částí dvěma kolmými zrcadlovými rovinami. ${confidence}. `+
   (ready?`Před: původní sken. Po: odhad doplnění ploch ze tří částí (počet: ${mesh.added_face_count}). Jejich tvar ani dosud nezachycený povrch nejsou změřené. Zkontrolujte obě roviny a případné záměrné asymetrie. Patří označené plochy k dílu?`:
    'Výsledek je orientační; podle tohoto návrhu zatím nelze vytvořit CAD model.')+simplification;
  renderCrossProposal(result);$('clean-axis-controls').hidden=false;$('clean-adjust').hidden=false;
  if(ready){window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);
   $('clean-face-label').textContent='Potvrzuji obě roviny a zobrazené doplnění ploch; neznámá místa a záměrné asymetrie jsem zkontroloval(a).';
   $('clean-comparison').hidden=false;}
 }else if(result.plane){
  const mesh=['PREVIEW_ONLY','REVIEW_REQUIRED'].includes(result.mesh_review?.status)?result.mesh_review:null;
  const ready=mesh?.status==='REVIEW_REQUIRED'&&mesh.after_preview&&mesh.mask_sha256;
  const deviation=mesh?.simplification_deviation;
  const difference=deviation?.max_mm??deviation?.max_source_units;
  const simplification=Number.isFinite(difference)
   ?` Síť byla zjednodušena z ${mesh.original_face_count} ploch. Odhad největší odchylky ze vzorku: ${difference.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} ${deviation.max_mm!==undefined?'mm':'jednotek skenu'}; nejde o kalibrované měření.`:'';
  const originalSupport=deviation&&Number.isFinite(mesh?.original_support_ratio)
   ?` Shoda s původním skenem ${Math.round(mesh.original_support_ratio*100)} %.`:'';
  const originalOverlap=mesh?.original_overlap_face_count>0
   ?` ${mesh.original_overlap_face_count} ploch nebylo doplněno kvůli možnému překryvu s původním skenem.`:'';
  $('clean-review').textContent=`Před: původní sken. Po: návrh odrazu přes rovinu. Bod (${unit}): ${fmtCleanVector(result.plane.point)}; `+
   `normála: ${fmtCleanVector(result.plane.normal)}. Doplnění je odhad, ne naskenovaná data. `+
   (mesh?`Navrženo ${mesh.added_face_count} ploch; oranžově je jejich vzorek. Orientační shoda porovnaných ploch ${Math.round((mesh.support_ratio||0)*100)} %, hledání není úplné. `:
    `Oranžově je vzorek ${result.added_preview?.length||0} bodů. `)+
   `${mesh?'':confidence+'. '}Nenaskenovaný rozsah: ${unknownBounds}. `+
   (ready?'Odraz doplňuje odhad, nenahrazuje další sken.': 'Podle tohoto návrhu zatím nelze vytvořit CAD.')+
   originalSupport+simplification+originalOverlap+(result.mesh_review?.status==='UNAVAILABLE'?' Náhled ploch nelze bezpečně připravit; původní síť zůstává zachována.':'');
  window.scan2cadViewer?.setProposalPreview(mesh?.added_preview||result.added_preview||[]);
  if(ready){
   window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);
   $('clean-face-label').textContent='Potvrzuji rovinu a doplnění podle zobrazeného návrhu ploch a chráněných oblastí.';
   $('clean-comparison').hidden=false;
  }
  cleanState.basePlanePoint=result.plane.point;cleanState.basePlaneNormal=result.plane.normal;
  ['px','py','pz'].forEach((k,i)=>$('clean-plane-'+k).value=result.plane.point[i]);
  ['nx','ny','nz'].forEach((k,i)=>$('clean-plane-'+k).value=result.plane.normal[i]);$('clean-adjust').hidden=false;
 }else if(result.axis){
  const mesh=result.mesh_review,ready=mesh?.status==='REVIEW_REQUIRED'&&mesh.after_preview&&mesh.mask_sha256;
  const deviation=mesh?.simplification_deviation;
  const difference=deviation?.max_mm??deviation?.max_source_units;
  const simplification=Number.isFinite(difference)
   ?` Síť byla zjednodušena z ${mesh.original_face_count} ploch. Největší odchylka ze vzorku je odhad ${difference.toLocaleString('cs-CZ',{maximumSignificantDigits:4})} ${deviation.max_mm!==undefined?'mm':'jednotek skenu'}, nikoli kalibrované měření.`:'';
  const supportMessage=mesh?.reason==='FULL_RESOLUTION_SUPPORT_REQUIRED'
   ?' Shodu podpůrných ploch nelze po zjednodušení dostatečně ověřit. Zkuste export méně husté povrchové sítě.' : '';
  $('clean-review').textContent=ready
   ?`Před: původní sken. Po: odhad ${mesh.added_face_count} doplněných ploch podle rotační osy. ${confidence}. Zkontrolujte osu, záměrné asymetrie a neznámá místa. Doplnění není naskenovaný povrch.${simplification}`
   :!result.repair_available
   ?`Osa byla navržena, ale sken neukazuje chybějící části k doplnění. Oprava nepřidá žádné body; kandidát nevznikne. ${confidence}. `+
    `Původní sken zůstává zachován.`
   :`Před: původní sken. Po: návrh rotační opravy. Osa: bod ${fmtCleanVector(result.axis.origin)} (${unit}); `+
   `směr ${fmtCleanVector(result.axis.direction)}. Celková shoda čtyř částí ${Math.round((result.four_sector_similarity||0)*100)} %, `+
   `doplnění odhadem ${result.added_count||0} bodů, nejde o měření. Oranžově zobrazen vzorek ${result.added_preview?.length||0}. `+
   `${confidence}. Nenaskenovaný rozsah: ${unknownBounds}. Podle tohoto návrhu zatím nelze vytvořit CAD.`;
  $('clean-review').textContent+=supportMessage;
  window.scan2cadViewer?.setProposalPreview(ready?mesh.added_preview:(result.added_preview||[]));
  renderAxisProposal(result);$('clean-axis-controls').hidden=false;$('clean-adjust').hidden=false;
  if(ready){window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);
   $('clean-face-label').textContent='Potvrzuji osu a zobrazené doplnění ploch; neznámá místa a záměrné asymetrie jsem zkontroloval(a).';
   $('clean-comparison').hidden=false;}
 }
 $('clean-mask-controls').hidden=true;
 $('clean-confirm-wrap').hidden=['MIRROR_CROSS','ROTATIONAL_AXIS'].includes(result.kind)&&!(result.mesh_review?.status==='REVIEW_REQUIRED'&&result.mesh_review?.mask_sha256&&result.mesh_review?.after_preview);$('clean-accept').disabled=true;
}
function rotateCleanVector(vector,angles){
 const [x,y,z]=angles.map(v=>Number(v)*Math.PI/180),[vx,vy,vz]=vector;
 const ax=[vx,Math.cos(x)*vy-Math.sin(x)*vz,Math.sin(x)*vy+Math.cos(x)*vz];
 const by=[Math.cos(y)*ax[0]+Math.sin(y)*ax[2],ax[1],-Math.sin(y)*ax[0]+Math.cos(y)*ax[2]];
 return [Math.cos(z)*by[0]-Math.sin(z)*by[1],Math.sin(z)*by[0]+Math.cos(z)*by[1],by[2]];
}
function updateManualCutGizmo(){
 if($('cleaning-kind')?.value!=='manual')return;
 const fields=['px','py','pz','nx','ny','nz'].map(key=>$('clean-cut-'+key).value.trim());
 if(fields.some(value=>value==='')){window.scan2cadViewer?.clearAxisGizmo();return;}
 const values=fields.map(Number),origin=values.slice(0,3),normal=values.slice(3);
 const normSquared=normal.reduce((sum,value)=>sum+value*value,0);
 if(!values.every(Number.isFinite)||normSquared<1e-18){window.scan2cadViewer?.clearAxisGizmo();return;}
 window.scan2cadViewer?.setAxisGizmo({origin,direction:normal,gizmo:'cross',
  label:'Přetáhnout hranici odebrání',description:'Upravitelná hranice odebrání v náhledu skenu'},moved=>{
   const distance=moved.reduce((sum,value,i)=>sum+(value-origin[i])*normal[i],0)/normSquared;
   ['px','py','pz'].forEach((key,i)=>$('clean-cut-'+key).value=(origin[i]+distance*normal[i]).toFixed(4));
   markCleaningChanged();updateManualCutGizmo();
  });
}
function updateAxisGizmoPreview(){
 const base=cleanState.axisOrigin,direction=cleanState.axisDirection;
 const mode=$('clean-symmetry-mode')?.value;
 if(!base||!direction||!['ROTATIONAL_AXIS','MIRROR_CROSS'].includes(mode))return;
 const translation=['tx','ty','tz'].map(k=>Number($('clean-axis-'+k).value||0));
 const rotation=['x','y','z'].map(k=>Number($('clean-axis-r'+k).value||0));
 const origin=base.map((value,i)=>value+translation[i]);
 const rotated=rotateCleanVector(direction,rotation);
 const directions=mode==='MIRROR_CROSS'?cleanState.crossNormals?.map(v=>rotateCleanVector(v,rotation)):undefined;
 if(mode==='MIRROR_CROSS'&&!directions)return;
 window.scan2cadViewer?.setAxisGizmo({origin,direction:rotated,gizmo:mode==='MIRROR_CROSS'?'cross':$('clean-axis-gizmo').value,directions},moved=>{
  markAxisChanged();
  ['tx','ty','tz'].forEach((key,i)=>$('clean-axis-'+key).value=(moved[i]-base[i]).toFixed(4));
  $('clean-axis-center').textContent=`Střed osy: ${fmtCleanVector(moved)}. Přetažení upraví návrh; přepočet je nutný před potvrzením.`;
 });
}
function markCrossPreviewStale(){
 if(state.cleanWorkflow?.kind!=='MIRROR_CROSS')return;
 window.scan2cadViewer?.clearProposalPreview('Kříž nebo chráněná oblast se změnila. Návrh je nutné znovu přepočítat.');
 if($('clean-consensus-review'))$('clean-consensus-review').textContent='Po změně je nutné porovnání znovu přepočítat.';
 $('clean-review').textContent='Po změně je nutné návrh znovu přepočítat.';
}
function markAxisChanged(){
 cleanGeneration++;cleanState.axisDirty=true;$('clean-confirm').checked=false;$('clean-accept').disabled=true;
 markCrossPreviewStale();
}
function selectedCleaningExclusions(){return cleanState.exclusions.map(x=>({center:[...x.center],radius:x.radius}))}
function renderCleaningExclusions(){
 const regions=selectedCleaningExclusions(),list=$('clean-exclusions-list');
 $('clean-exclusions').textContent=regions.length?`Vyloučeno oblastí: ${regions.length}. Fialové obrysy jsou orientační.`:'Žádná oblast není vyloučena.';
 list.replaceChildren();
 regions.forEach((region,index)=>{
  const item=document.createElement('li'),label=document.createElement('span'),button=document.createElement('button');
  label.textContent=`Oblast ${index+1}: střed ${fmtCleanVector(region.center)}, poloměr ${region.radius}. `;
  button.type='button';button.textContent='Odebrat';button.setAttribute('aria-label',`Odebrat chráněnou oblast ${index+1}`);
  button.onclick=()=>{cleanState.exclusions.splice(index,1);renderCleaningExclusions();markCleaningChanged()};
  item.append(label,button);list.append(item);
 });
 window.scan2cadViewer?.setProtectedRegions?.(regions);
}
function clearCleaningExclusions(){cleanState.exclusions=[];renderCleaningExclusions()}
function markCleaningChanged(){
 cleanGeneration++;
 if(!state.cleanWorkflow)return;
 cleanState.axisDirty=true;$('clean-confirm').checked=false;$('clean-accept').disabled=true;
 markCrossPreviewStale();
 if(state.cleanWorkflow.kind==='MANUAL_FIXTURE_CUT'){
  window.scan2cadViewer?.clearProposalPreview('Hranice se změnila. Návrh je nutné znovu přepočítat.');
  $('clean-comparison').hidden=true;
 }
 $('clean-adjust').hidden=false;$('clean-review').textContent='Oblast se změnila. Znovu zobrazte návrh před potvrzením.';
}
if($('cleaning-kind'))$('cleaning-kind').onchange=()=>{invalidateCleaningReview();clearCleaningExclusions();cleaningModeChanged()};
function cleaningHistoryOptions(items){
 const labels={MANUAL_FIXTURE_CUT:'Označení stojanu',FIXTURE_REMOVAL:'Stojan ze samostatného skenu',
  MANUAL_FIXTURE_REGION:'Ruční výběr oblastí',MIRROR_PLANE:'Zrcadlení',MIRROR_CROSS:'Kříž souměrnosti',ROTATIONAL_AXIS:'Rotační souměrnost'};
 const options=[];
 for(const item of items){
  const payload=item.payload||{}, label=labels[payload.kind];
  if(!label||payload.candidate_id||!['REVIEW_REQUIRED','NEEDS_CLARIFICATION','NEEDS_REVIEW'].includes(item.status))continue;
  const when=new Date(item.updated_at);const date=Number.isNaN(when.getTime())?'':` · ${when.toLocaleString('cs-CZ')}`;
  options.push({label:label+date,id:item.id});
 }
 return options;
}
if($('clean-history-refresh'))$('clean-history-refresh').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Nejdřív vyberte projekt.');
 const projectId=state.project.id,generation=cleanGeneration,items=await api(`/projects/${projectId}/workflows`);
 if(state.project?.id!==projectId||generation!==cleanGeneration)return;
 const menu=$('clean-history');menu.replaceChildren(new Option('Vyberte návrh…',''));
 for(const item of cleaningHistoryOptions(items))menu.add(new Option(item.label,item.id));
 report(menu.options.length>1?'Vyberte rozpracovaný návrh.':'V projektu nejsou rozpracované návrhy.');
});
async function openCleaningWorkflow(workflowId){
 const projectId=state.project?.id;
 if(!projectId||!workflowId)throw Error('Nejdřív vyberte rozpracovaný návrh.');
 invalidateCleaningReview();clearCleaningExclusions();const generation=cleanGeneration;
 const stored=await api(`/projects/${projectId}/scan-cleaning/${workflowId}`);
 if(generation!==cleanGeneration||state.project?.id!==projectId)return;
 const payload=stored.proposal||{},kind=payload.kind;
 if(payload.candidate_id||!['MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION','FIXTURE_REMOVAL','MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS'].includes(kind))
  throw Error('Tento návrh již nelze otevřít k úpravě.');
 const assetId=kind==='FIXTURE_REMOVAL'?payload.part_asset_id:payload.asset_id;
 const assets=await refreshAssets();if(generation!==cleanGeneration||state.project?.id!==projectId)return;
 const asset=assets.find(a=>a.asset_id===assetId);if(!asset)throw Error('Zdrojový sken návrhu není dostupný.');
 $('asset-list').value=assetId;selectAsset(asset);$('wizard-stat-name').textContent='Sken: '+asset.original_name;
 $('wizard-stat-details').textContent=asset.source_kind==='DERIVED_CAD'?'Odvozený model v mm; nejde o nový sken. Neznámá místa zůstávají neznámá.':asset.calibrated?'Měřítko je uložené v projektu.':'Měřítko zatím není potvrzené.';setWizardStep(2);
 $('cleaning-kind').value=kind==='MANUAL_FIXTURE_CUT'?'manual':kind==='MANUAL_FIXTURE_REGION'?'region':kind==='FIXTURE_REMOVAL'?'fixture':'symmetry';
 if(kind==='FIXTURE_REMOVAL'){$('clean-part').value=assetId;$('clean-fixture').value=payload.fixture_asset_id||'';}
 if(['MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS'].includes(kind))$('clean-symmetry-mode').value=kind;
 if(kind==='ROTATIONAL_AXIS'&&['line','cross'].includes(payload.gizmo))$('clean-axis-gizmo').value=payload.gizmo;
 cleaningModeChanged();
 if(kind==='MANUAL_FIXTURE_CUT'){
  ['px','py','pz'].forEach((key,i)=>$('clean-cut-'+key).value=cleaningInputValue(payload.plane_point?.[i],3));
  ['nx','ny','nz'].forEach((key,i)=>$('clean-cut-'+key).value=cleaningInputValue(payload.plane_normal?.[i],4));
  $('clean-cut-side').value=String(payload.removed_side);$('clean-cut-margin').value=cleaningInputValue(payload.margin??0,3);
 }
 if(kind==='MANUAL_FIXTURE_REGION'){
  cleanRegionState.remove=Array.isArray(payload.remove_strokes)?payload.remove_strokes.map(x=>({center:[...x.center],radius:x.radius})):[];
  cleanRegionState.keep=Array.isArray(payload.keep_strokes)?payload.keep_strokes.map(x=>({center:[...x.center],radius:x.radius})):[];
  renderCleaningRegionStrokes();
 }
 cleanState.exclusions=Array.isArray(payload.excluded_regions)?payload.excluded_regions.map(x=>({center:[...x.center],radius:x.radius})):[];
 renderCleaningExclusions();$('clean-review').textContent='Návrh znovu kontrolujeme podle aktuálního skenu.';
 const result=await api(`/projects/${projectId}/scan-cleaning/${workflowId}/resume`,'POST',{expected_revision:revision()});
 if(state.project?.id!==projectId)return;
 if(result.revision!==undefined)updateRevision(result.revision);
 if(generation!==cleanGeneration)return;
 if(!await loadAssetPreview(assetId,{cleaning:true,generation}))return;
 if(generation!==cleanGeneration)return;
 result.kind=kind;renderCleaningReview(result);
}
if($('clean-history-load'))$('clean-history-load').onclick=()=>run(()=>openCleaningWorkflow($('clean-history').value));
if($('clean-symmetry-mode'))$('clean-symmetry-mode').onchange=()=>{invalidateCleaningReview();cleaningSymmetryChanged()};
if($('clean-axis-gizmo'))$('clean-axis-gizmo').onchange=()=>{invalidateCleaningReview();cleaningSymmetryChanged()};
for(const id of ['clean-part','clean-fixture'])if($(id))$(id).onchange=()=>{invalidateCleaningReview();clearCleaningExclusions()};
['px','py','pz','nx','ny','nz'].forEach(key=>$('clean-cut-'+key)?.addEventListener('input',()=>{markCleaningChanged();updateManualCutGizmo()}));
for(const id of ['clean-cut-side','clean-cut-margin'])$(id)?.addEventListener('change',invalidateCleaningReview);
if($('clean-cut-suggest'))$('clean-cut-suggest').onclick=()=>run(async()=>{
 const asset=$('asset-list').value;if(!state.project||!asset)throw Error('Nejdřív vyberte projekt a sken dílu.');
 invalidateCleaningReview();const generation=cleanGeneration,projectId=state.project.id;
 const result=await api(`/projects/${projectId}/scan-cleaning/manual-cut/suggest`,'POST',{
  asset_id:asset,expected_revision:revision()});
 if(generation!==cleanGeneration||state.project?.id!==projectId||$('asset-list').value!==asset)return;
 if(result.status!=='REVIEW_REQUIRED'){
  $('clean-review').textContent=result.question||'Automatickou hranici nelze spolehlivě navrhnout. Vyberte ji ve skenu.';return;
 }
 ['px','py','pz'].forEach((key,i)=>$('clean-cut-'+key).value=cleaningInputValue(result.point[i],3));
 ['nx','ny','nz'].forEach((key,i)=>$('clean-cut-'+key).value=cleaningInputValue(result.normal[i],4));
 $('clean-cut-side').value=String(result.removed_side);$('clean-cut-margin').value=cleaningInputValue(result.margin,3);
 $('clean-review').textContent='Navrženou hranici nyní porovnáváme se skenem.';
 $('clean-propose').click();
});
if($('clean-cut-pick'))$('clean-cut-pick').onclick=()=>run(async()=>{
 const asset=$('asset-list').value;if(!asset)throw Error('Nejdřív vyberte sken dílu.');
 const generation=cleanGeneration;
 if(!await loadAssetPreview(asset,{cleaning:true,generation}))return;
 if(!window.scan2cadViewer?.startPointSelection(point=>{
  ['px','py','pz'].forEach((key,i)=>$('clean-cut-'+key).value=point[i].toFixed(3));markCleaningChanged();updateManualCutGizmo();
 }))throw Error('Náhled skenu není dostupný.');
 $('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'});
});
['clean-axis-tx','clean-axis-ty','clean-axis-tz','clean-axis-rx','clean-axis-ry','clean-axis-rz']
 .forEach(id=>$(id)?.addEventListener('input',()=>{
  markAxisChanged();updateAxisGizmoPreview();
 }));
if($('clean-add-exclusion'))$('clean-add-exclusion').onclick=()=>run(async()=>{
 const fields=['x','y','z','radius'].map(k=>$('clean-ex-'+k).value.trim());
 if(fields.some(value=>value===''))throw Error('Vyplňte střed a poloměr oblasti.');
 const center=fields.slice(0,3).map(Number),radius=Number(fields[3]);
 if(!center.every(Number.isFinite)||!Number.isFinite(radius)||radius<=0)throw Error('Zadejte střed a kladný poloměr v uvedených souřadnicích.');
 if(cleanState.exclusions.length>=32)throw Error('Lze přidat nejvýše 32 oblastí.');
 cleanState.exclusions.push({center,radius});renderCleaningExclusions();markCleaningChanged();
});
if($('clean-pick-exclusion'))$('clean-pick-exclusion').onclick=()=>run(async()=>{
 const current=state.cleanWorkflow,generation=cleanGeneration;
 if(!current?.workflow_id)throw Error('Nejdřív zobrazte návrh nad skenem.');
 window.scan2cadViewer?.showFixtureComparison('before');
 const started=window.scan2cadViewer?.startPointSelection(point=>{
  if(state.cleanWorkflow!==current||cleanGeneration!==generation)return;
  ['x','y','z'].forEach((key,i)=>$('clean-ex-'+key).value=Number(point[i].toFixed(6)));
  $('clean-exclusions').textContent='Střed je vybraný ve skenu. Zkontrolujte jej, zadejte poloměr a přidejte oblast.';
  $('clean-ex-radius').focus();
 });
 if(!started)throw Error('Nejdřív načtěte náhled skenu.');
 report('Klikněte na bod skenu v náhledu. Vyberete přibližný střed oblasti.');
});
if($('clean-region-pick'))$('clean-region-pick').onclick=()=>run(async()=>{
 const assetId=$('asset-list').value,projectId=state.project?.id;
 const radius=Number($('clean-region-radius').value);
 if(!projectId||!assetId)throw Error('Vyberte projekt a sken dílu.');
 if(state.asset?.asset_id!==assetId||!state.asset?.calibrated)throw Error('Nejdřív potvrďte měřítko vybraného skenu.');
 if(!Number.isFinite(radius)||radius<=0)throw Error('Zadejte kladný poloměr štětce.');
 const generation=cleanGeneration;if(!await loadAssetPreview(assetId,{cleaning:true,generation}))return;
 const started=window.scan2cadViewer?.startMultiPointSelection(point=>{
  if(state.project?.id!==projectId)return false;
  const role=$('clean-region-role').value==='keep'?'keep':'remove',strokes=cleanRegionState[role];
  if(strokes.length>=32){$('clean-region-status').textContent='Lze označit nejvýše 32 míst každého typu.';return true;}
  strokes.push({center:point,radius});
  invalidateManualRegionReview({keepPicker:true});renderCleaningRegionStrokes();
  return true;
 });
 if(!started)throw Error('Náhled skenu není dostupný.');
 $('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'});
 report('Klikáním označte místa na povrchu. Režim změňte pro ochranu části dílu; tlačítkem Ukončit označování skončíte.');
});
if($('clean-region-stop'))$('clean-region-stop').onclick=()=>{window.scan2cadViewer?.cancelPointSelection();report('Označování ukončeno.');};
if($('clean-region-clear'))$('clean-region-clear').onclick=()=>{
 cleanRegionState.remove=[];cleanRegionState.keep=[];invalidateManualRegionReview();renderCleaningRegionStrokes();
};
if($('clean-clear-exclusions'))$('clean-clear-exclusions').onclick=()=>{clearCleaningExclusions();markCleaningChanged()};
if($('clean-show-before'))$('clean-show-before').onclick=()=>window.scan2cadViewer?.showFixtureComparison('before');
if($('clean-show-after'))$('clean-show-after').onclick=()=>window.scan2cadViewer?.showFixtureComparison('after');
if($('clean-confirm-faces'))$('clean-confirm-faces').onchange=()=>{
 $('clean-confirm').checked=false;$('clean-accept').disabled=true;
};
if($('clean-fixture-upload'))$('clean-fixture-upload').onclick=()=>run(async()=>{
 const file=$('clean-fixture-file').files[0];if(!state.project||!file)throw Error('Vyberte sken stojanu a projekt.');
 const part=$('clean-part').value,selectedAsset=$('asset-list').value;
 const output=await api(`/projects/${state.project.id}/upload?expected_revision=${revision()}&filename=${encodeURIComponent(file.name)}`,'POST',await file.arrayBuffer(),true);
 updateRevision(output.revision);await refreshAssets();$('clean-fixture').value=output.asset_id;$('clean-part').value=part;$('asset-list').value=selectedAsset;
 report('Sken stojanu je uložen v projektu. Potvrďte také jeho měřítko.');
});
if($('clean-propose'))$('clean-propose').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Nejdřív vyberte projekt.');invalidateCleaningReview();
 const generation=cleanGeneration,expected_revision=revision(),projectId=state.project.id;let result;
 if($('cleaning-kind').value==='manual'){
  const asset_id=$('asset-list').value;if(!asset_id)throw Error('Vyberte nejprve sken dílu.');
  const fields=['px','py','pz','nx','ny','nz'].map(key=>$('clean-cut-'+key).value.trim());
  if(fields.some(value=>value===''))throw Error('Vyberte bod hranice a její směr.');
  const values=fields.map(Number), margin=Number($('clean-cut-margin').value);
  if(!values.every(Number.isFinite)||!Number.isFinite(margin)||margin<0)throw Error('Zkontrolujte bod, směr a odstup.');
  result=await api(`/projects/${state.project.id}/scan-cleaning/manual-cut/propose`,'POST',{
   asset_id,expected_revision,point:values.slice(0,3),normal:values.slice(3),removed_side:Number($('clean-cut-side').value),margin,excluded_regions:selectedCleaningExclusions()});
  result.kind='MANUAL_FIXTURE_CUT';
 }else if($('cleaning-kind').value==='region'){
  const asset_id=$('asset-list').value,remove_strokes=cleanRegionState.remove,keep_strokes=cleanRegionState.keep;
  if(!asset_id)throw Error('Vyberte nejprve sken dílu.');
  if(!remove_strokes.length)throw Error('Označte alespoň jedno místo k odebrání.');
  result=await api(`/projects/${projectId}/scan-cleaning/manual-region/propose`,'POST',
   {asset_id,expected_revision,remove_strokes,keep_strokes});
  result.kind='MANUAL_FIXTURE_REGION';
 }else if($('cleaning-kind').value==='fixture'){
  const part_asset_id=$('clean-part').value,fixture_asset_id=$('clean-fixture').value;
  if(!part_asset_id||!fixture_asset_id||part_asset_id===fixture_asset_id)throw Error('Vyberte dva různé skeny.');
  result=await api(`/projects/${state.project.id}/scan-cleaning/fixture/propose`,'POST',{part_asset_id,fixture_asset_id,expected_revision,excluded_regions:selectedCleaningExclusions()});result.kind='FIXTURE_REMOVAL';
 }else{
  const asset_id=$('asset-list').value;if(!asset_id)throw Error('Vyberte nejprve sken dílu.');
  const mode=$('clean-symmetry-mode').value;
  result=await api(`/projects/${state.project.id}/scan-cleaning/symmetry/propose`,'POST',{
   asset_id,mode,expected_revision,gizmo:$('clean-axis-gizmo').value,excluded_regions:selectedCleaningExclusions()});result.kind=mode;
 }
 if(state.project?.id!==projectId)return;
 if(result.revision!==undefined)updateRevision(result.revision);
 if(generation!==cleanGeneration)return;
 const previewAssetId=result.kind==='FIXTURE_REMOVAL'?result.part_asset_id:$('asset-list').value;
 if(previewAssetId&&!await loadAssetPreview(previewAssetId,{cleaning:true,generation}))return;
 if(generation!==cleanGeneration)return;
 renderCleaningReview(result);
});
if($('clean-adjust'))$('clean-adjust').onclick=()=>run(async()=>{
 const current=state.cleanWorkflow;if(!state.project||!current?.workflow_id)throw Error('Nejdřív zobrazte návrh.');
 const generation=cleanGeneration,projectId=state.project.id;
 const body={expected_revision:revision(),excluded_regions:selectedCleaningExclusions()};
 if(current.kind==='FIXTURE_REMOVAL'){
  // Only the protected areas change; registration is re-evaluated by the server.
 }else if(current.kind==='MANUAL_FIXTURE_CUT'){
  const fields=['px','py','pz','nx','ny','nz'].map(key=>$('clean-cut-'+key).value.trim());
  if(fields.some(value=>value===''))throw Error('Vyberte bod hranice a její směr.');
  const values=fields.map(Number);if(!values.every(Number.isFinite))throw Error('Zkontrolujte bod a směr hranice.');
  body.plane_point=values.slice(0,3);body.plane_normal=values.slice(3);
 }else if(current.kind==='MANUAL_FIXTURE_REGION'){
  body.remove_strokes=cleanRegionState.remove;body.keep_strokes=cleanRegionState.keep;
  if(!body.remove_strokes.length)throw Error('Označte alespoň jedno místo k odebrání.');
 }else if(current.kind==='MIRROR_PLANE'){
  body.plane_point=['px','py','pz'].map(k=>Number($('clean-plane-'+k).value));
  body.plane_normal=['nx','ny','nz'].map(k=>Number($('clean-plane-'+k).value));
  if(![...body.plane_point,...body.plane_normal].every(Number.isFinite))throw Error('Zadejte bod a normálu roviny.');
 }else if(current.kind==='MIRROR_CROSS'){
  const base=cleanState.axisOrigin,normals=cleanState.crossNormals;if(!base||!normals)throw Error('Návrh kříže není dostupný.');
  const rotation=['x','y','z'].map(k=>$('clean-axis-r'+k).value||0);
  body.cross_origin=base.map((v,i)=>v+Number($('clean-axis-t'+['x','y','z'][i]).value||0));
  body.normal_u=rotateCleanVector(normals[0],rotation);body.normal_v=rotateCleanVector(normals[1],rotation);
 }else{
  const base=cleanState.axisOrigin,direction=cleanState.axisDirection;if(!base||!direction)throw Error('Návrh osy není dostupný.');
  body.axis_origin=base.map((v,i)=>v+Number($('clean-axis-t'+['x','y','z'][i]).value||0));
  body.axis_direction=rotateCleanVector(direction,['x','y','z'].map(k=>$('clean-axis-r'+k).value||0));
 }
 const result=await api(`/projects/${state.project.id}/scan-cleaning/${current.workflow_id}/resume`,'POST',body);
 if(state.project?.id!==projectId)return;
 if(result.revision!==undefined)updateRevision(result.revision);
 if(generation!==cleanGeneration)return;
 result.kind=current.kind;renderCleaningReview(result);
});
if($('clean-confirm'))$('clean-confirm').onchange=()=>{$('clean-accept').disabled=!$('clean-confirm').checked||!state.cleanWorkflow||state.cleanWorkflow.status!=='REVIEW_REQUIRED'||cleanState.axisDirty||!['FIXTURE_REMOVAL','MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS','MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION'].includes(state.cleanWorkflow.kind)||!$('clean-confirm-faces').checked||!state.cleanWorkflow.mesh_review?.mask_sha256};
async function useCandidateForCleaning(candidateId){
 const projectId=state.project.id,sourceAssetId=state.asset?.asset_id;
 const derived=await api(`/projects/${projectId}/cad/candidates/${candidateId}/derived-source`,'POST',{expected_revision:revision()});
 if(state.project?.id!==projectId)return;
 if(!['CREATED','ALREADY_EXISTS'].includes(derived.status))throw Error('Model nelze připravit pro další úpravu. Zkontrolujte jeho stav.');
 updateRevision(derived.revision);
 if(state.asset?.asset_id!==sourceAssetId){report('Model je uložený v projektu. Vyberte ho pro další úpravu.');return}
 invalidateCleaningReview();const assets=await refreshAssets();
 if(state.project?.id!==projectId||state.asset?.asset_id!==sourceAssetId)return;
 const asset=assets.find(x=>x.asset_id===derived.asset_id);
 if(!asset)throw Error('Odvozený model nebyl nalezen.');$('asset-list').value=asset.asset_id;selectAsset(asset);
 $('wizard-stat-name').textContent='Model: '+asset.original_name;$('wizard-stat-details').textContent='Odvozený model v mm; nejde o nový sken. Neznámá místa zůstávají neznámá.';
 $('cleaning-kind').value='manual';cleaningModeChanged();setWizardStep(2);$('scan-cleaning-panel').open=true;
 $('scan-cleaning-panel').scrollIntoView({behavior:'smooth',block:'start'});
 $('clean-review').textContent='Navrhněte nebo vyberte hranici další úpravy.';
 const generation=cleanGeneration;
 try{await loadAssetPreview(asset.asset_id,{cleaning:true,generation})}
 catch{if(generation===cleanGeneration)report('Model je připravený, ale náhled se nepodařilo načíst. Zkuste jej načíst znovu.');return}
 if(generation===cleanGeneration)report('Model je připravený pro další ruční úpravu. Neznámá místa zůstávají zachována.');
}
if($('clean-accept'))$('clean-accept').onclick=()=>run(async()=>{
 const current=state.cleanWorkflow;if(!state.project||!current?.workflow_id||!$('clean-confirm').checked||cleanState.axisDirty)throw Error('Nejdřív zkontrolujte a znovu zobrazte upravený návrh.');
 const body={expected_revision:revision(),confirmed:true};
 if(['FIXTURE_REMOVAL','MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS','MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION'].includes(current.kind)){
  if(!$('clean-confirm-faces').checked||!current.mesh_review?.mask_sha256)throw Error('Nejdřív potvrďte zobrazený návrh ploch.');
  body.mesh_mask_sha256=current.mesh_review.mask_sha256;
 }
 const result=await api(`/projects/${state.project.id}/scan-cleaning/${current.workflow_id}/confirm`,'POST',body);
 if(result.revision!==undefined)updateRevision(result.revision);
 const outcome=window.Scan2CADErrorCopy.cleaningConfirmationOutcome(result);
 const valid=outcome.valid;
 $('clean-review').textContent=outcome.message;
 if(!valid){
  $('clean-confirm').checked=false;$('clean-accept').disabled=true;
  if(result.reason==='CALIBRATION_CHANGED'){
   $('clean-adjust').hidden=true;$('clean-axis-controls').hidden=true;$('clean-plane-controls').hidden=true;
   window.scan2cadViewer?.clearProposalPreview();window.scan2cadViewer?.clearAxisGizmo();
  }
  report(outcome.message);return;
 }
 window.scan2cadViewer?.clearProposalPreview();
 $('clean-download').replaceChildren();const step=result.artifacts?.['model.step'];
 if(valid&&step?.id){const a=document.createElement('a');a.href=`/api/v1/projects/${state.project.id}/artifacts/${step.id}`;a.textContent=result.validation?.status==='OPEN_SURFACE'?'Stáhnout STEP: otevřený povrch':'Stáhnout ověřený STEP';a.className='dl-card';$('clean-download').appendChild(a);await refreshCandidates();
  if(result.candidate_id){const button=document.createElement('button');button.type='button';button.textContent='Pokračovat v úpravě tohoto modelu';button.onclick=()=>run(()=>useCandidateForCleaning(result.candidate_id));$('clean-download').appendChild(button)}
 }
 $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
 report(valid?'Vytvořen nový CAD kandidát. Původní sken i předchozí model zůstaly zachovány.':'Návrh zastaven: výsledek není bezpečně ověřen.');
});
cleaningModeChanged();renderCleaningExclusions();

export { renderCleaningReview, state };
