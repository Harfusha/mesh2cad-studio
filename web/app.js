'use strict';
import { appendCopilotMessage } from './safe-render.js';
import { mergeCleaningResumeResult } from './cleaning-resume.js';
import { setupDiagnosticsDrawer, setupEditorWorkspace, setupStudioNavigation } from './app/layout.mjs';
const $=id=>document.getElementById(id);
setupEditorWorkspace(document);
setupStudioNavigation(document,window);
setupDiagnosticsDrawer(document,window);
const isOriginalRawCleaningAsset=asset=>window.Scan2CadCleaningSource?.isOriginalRawAsset(asset)===true;
function isOpenSurfaceCandidate(candidate) {
 const validation=candidate?.validation||{};
 const assessment=candidate?.result_assessment||candidate?.lineage?.result_assessment||{};
 return validation.status==='OPEN_SURFACE'||
  validation.candidate_kind==='OPEN_SURFACE'||
  validation.surface_representation==='OPEN_SURFACE'||
  validation.solid_count===0||
  assessment.geometry_status==='OPEN_SURFACE';
}
const state={project:null,projects:[],asset:null,proposal:null,candidate:null,designProposal:null,frame:null,cleanWorkflow:null,cadReconstructionAvailable:null,smartReconstructionAvailable:null,smartGpuReconstructionAvailable:null,pendingMultiscanAssetIds:null,pendingMultiscanCalibratedIds:null,reconstructionJobId:null,reconstructionPrompt:null};
function syncWorkspaceVisibility(){const editor=$('editor-panel');if(editor){editor.dataset.hasProject=String(Boolean(state.project));editor.hidden=!state.project||editor.dataset.active!=='true'}}
syncWorkspaceVisibility();
let projectSelectionGeneration=0;
let candidateSelectionGeneration=0;
window.state = state;
const photoAnnotationState={photoId:null,projectId:null,annotations:[],points:[],correspondences:[],image:null,cameraPoseProposal:null,confirmedPoseWorkflowId:null};
let designGeneration=0;
let savedProjectGeneration=0;
let exportHubGeneration=0;
const plateKeys=['length','width','thickness','hole_diameter','pitch_x','pitch_y'];
const sleeveKeys=['outer_radius','bore_radius','height'];
const bracketKeys=['arm_length_x','arm_length_z','width','thickness','hole_diameter'];
const generalKeys=['bbox_x','bbox_y','bbox_z','point_count'];
const organicKeys=['overall_length_mm','profile_height_mm','extrusion_depth_mm','control_points_count'];
const rotaryKeys=['total_length_mm','stage_count','max_diameter_mm','min_diameter_mm'];
const storedProposalIrFamilies=new Set(['STEPPED_ROTARY_SHAFT','CIRCULAR_FLANGE_BOLT_CIRCLE','SWEPT_PIPE_ELBOW']);
function usesStoredProposalIr(family){return storedProposalIrFamilies.has(family)}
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
 if($('cad-dxf-export'))$('cad-dxf-export').disabled=!state.project||(!state.candidate&&!$('candidate-list').value)||isOpenSurfaceCandidate(state.candidate);
 if($('metrology-cert-view'))$('metrology-cert-view').disabled=!state.project||(!state.candidate&&!$('candidate-list').value)||isOpenSurfaceCandidate(state.candidate);
 if($('const-add'))$('const-add').disabled=!state.project;
 applyCleaningCoordinateSpace(state.asset?.calibrated?'MM':'SOURCE_UNITS');
 if($('const-list'))$('const-list').disabled=!state.project;
 if($('const-solve'))$('const-solve').disabled=!state.project;
 if($('compiler-build'))$('compiler-build').disabled=!state.project;
 updateWizardRunAvailability();
}
function clearDraft(){designGeneration++;exportHubGeneration++;state.proposal=null;state.candidate=null;state.designProposal=null;state.cleanWorkflow=null;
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
 $('validation').textContent='Validace dosud neproběhla.';$('downloads').replaceChildren();
 if($('pro-export-hub'))$('pro-export-hub').hidden=true;
 if($('hub-code-editor'))$('hub-code-editor').value='';
 for(const id of ['hub-export-step','hub-export-stl','hub-export-dxf','hub-export-script','hub-copy-script'])if($(id))$(id).disabled=true;
 for(const id of ['metric-extents','metric-volume','metric-mass','metric-overhangs'])if($(id))$(id).textContent='—';
 controls()}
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
const reconstructionStageLabels={scan_loaded:'Kontrola skenu a měřítka',cpu_general_reconstruction:'CPU rekonstrukce povrchu',point_cloud_analyzed:'Analýza povrchu',primitives_segmented:'Hledání pozorovaných tvarů',design_intent_inferred:'Návrhy geometrických vztahů',mesh_prepared:'Příprava povrchové sítě',solid_exported:'Sestavení CAD podkladu',metrology_complete:'Kontrola odchylek'};
function renderReconstructionProgress(job){
 const status=$('wizard-reconstruction-status'),progress=$('wizard-reconstruction-progress');
 const skeleton=$('wizard-reconstruction-skeleton');
 const stage=job.progress?.stage||job.current_step;
 const currentLabel=reconstructionStageLabels[stage]||'Příprava úlohy';
 if(progress){progress.max=Number(job.progress?.total_stages)||7;progress.value=Number(job.progress?.completed_stages)||0;}
 let index=0;
 for(const key of Object.keys(reconstructionStageLabels)){
  const item=$(`reconstruction-step-${key}`);if(!item)continue;
  item.className=(Number(job.progress?.completed_stages||0)>index)?'done':(key===stage&&job.status==='RUNNING'?'active':'');
  index++;
 }
 if(status){
  const last=reconstructionStageLabels[job.last_saved_stage]||'žádná fáze';
  if(job.status==='RUNNING')status.textContent=`${currentLabel}. Uloženo: ${last}.`;
  else if(job.status==='PAUSE_REQUESTED')status.textContent=`Dobíhá „${currentLabel}“, potom se úloha pozastaví.`;
  else if(job.status==='CANCEL_REQUESTED')status.textContent=`Dobíhá „${currentLabel}“, potom se úloha zruší.`;
  else if(job.status==='PAUSED'||job.status==='INTERRUPTED')status.textContent=`Úloha je přerušena. Poslední uložená fáze: ${last}.`;
  else if(job.status==='FAILED_TERMINAL')status.textContent=`Úlohu se nepodařilo dokončit (${job.error?.code||'chyba'}).`;
  else if(job.status==='CANCELLED')status.textContent='Úloha byla zrušena.';
  else if(job.status==='COMPLETED')status.textContent='Rekonstrukce dokončena. Načítám kandidáta ke kontrole.';
 }
 $('wizard-reconstruction-pause').hidden=job.status!=='RUNNING';
 $('wizard-reconstruction-cancel').hidden=!['RUNNING','PAUSE_REQUESTED','PAUSED','INTERRUPTED'].includes(job.status);
 $('wizard-reconstruction-resume').hidden=!['PAUSED','INTERRUPTED'].includes(job.status);
 $('wizard-reconstruction-pause').disabled=job.status!=='RUNNING';
 $('wizard-reconstruction-cancel').disabled=['PAUSE_REQUESTED','CANCEL_REQUESTED'].includes(job.status);
 $('wizard-reconstruction-resume').disabled=!['PAUSED','INTERRUPTED'].includes(job.status);
 if(skeleton)skeleton.hidden=!['RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED'].includes(job.status);
}
async function pollReconstructionJob(jobId,projectId,isCurrent=()=>state.project?.id===projectId){
 while(true){
  const job=await api(`/projects/${projectId}/smart-gpu/reconstruction-jobs/${jobId}`);
  if(!isCurrent())return null;
  renderReconstructionProgress(job);
  if(job.status==='COMPLETED')return job.result;
  if(['PAUSED','INTERRUPTED','CANCELLED'].includes(job.status))return null;
  if(['FAILED_TERMINAL','CANCELLED'].includes(job.status)){
   const error=Error(job.error?.code||`Rekonstrukce skončila: ${job.status}`);error.data={detail:job.error||{code:job.status}};throw error;
  }
  await new Promise(resolve=>setTimeout(resolve,500));
 }
}
async function startReconstructionJob(body,message){
 const projectId=state.project.id;
 const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration;
 setWizardStep(3);
 if(state.smartReconstructionAvailable===null){
  const server=await api('/version');
  if(!isCurrent())return null;
  state.smartReconstructionAvailable=server.capabilities?.smart_reconstruction===true;
  state.cadReconstructionAvailable=server.capabilities?.cad_reconstruction===true;
 }
 if(state.smartReconstructionAvailable!==true&&state.cadReconstructionAvailable!==true){
  if($('wizard-reconstruction-status'))$('wizard-reconstruction-status').textContent='Běží CPU náhradní cesta bez uložených mezifází; výsledek se zobrazí po dokončení.';
  if($('wizard-reconstruction-skeleton'))$('wizard-reconstruction-skeleton').hidden=false;
  const result=await api(`/projects/${projectId}/smart-gpu/reconstruct`,'POST',body);
  if(result&&isCurrent())await showCandidateResult(result,message);
  return result;
 }
 const job=await api(`/projects/${projectId}/smart-gpu/reconstruction-jobs`,'POST',body);
 if(!isCurrent())return null;
 state.reconstructionJobId=job.id;state.reconstructionPrompt=message;
 renderReconstructionProgress(job);
 const result=await pollReconstructionJob(job.id,projectId,isCurrent);
 if(result&&isCurrent())await showCandidateResult(result,message);
 return result;
}
for(const action of ['pause','resume','cancel']){
 const button=$(`wizard-reconstruction-${action}`);if(!button)continue;
 button.onclick=()=>run(async()=>{
  const id=state.reconstructionJobId,projectId=state.project?.id;if(!id||!projectId)throw Error('Úloha rekonstrukce už není dostupná.');
  const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
  const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration;
  if(action==='pause'){
   await api(`/workflows/${id}/pause`,'POST');if(!isCurrent())return;button.disabled=true;
   const job=await api(`/projects/${projectId}/smart-gpu/reconstruction-jobs/${id}`);
   if(!isCurrent())return;renderReconstructionProgress(job);
   report('Pauza vyžádána; aktuální fáze se bezpečně dokončí.');return;
  }
  if(action==='cancel'){
   await api(`/workflows/${id}/cancel`,'POST');if(!isCurrent())return;button.disabled=true;
   const job=await api(`/projects/${projectId}/smart-gpu/reconstruction-jobs/${id}`);
   if(!isCurrent())return;renderReconstructionProgress(job);
   report('Zrušení vyžádáno; aktuální fáze se bezpečně dokončí.');return;
  }
  await api(`/workflows/${id}/resume`,'POST');
  if(!isCurrent())return;
  report('Výpočet byl znovu spuštěn od zdrojových dat; předchozí checkpointy se neobnovují.');
  button.hidden=true;
  const result=await pollReconstructionJob(id,projectId,isCurrent);
  if(result&&isCurrent())await showCandidateResult(result,state.reconstructionPrompt||'Rekonstrukce skončila. Zkontrolujte návrh a dostupné důkazy.');
 });
}
async function run(action,shouldReport=()=>true){try{await action()}catch(e){
 if(!shouldReport())return;
 if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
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
function renderProjectsOverview(projects){
 const list=$('projects-overview-list'),status=$('projects-overview-status');if(!list||!status)return;
 list.replaceChildren();
 status.textContent=projects.length?`${projects.length} uložených projektů.`:'Zatím nemáte žádný projekt. Vytvořte projekt a nahrajte první sken.';
 for(const project of projects){
  const card=document.createElement('article');card.className='projects-overview-card';
  const title=document.createElement('h3');title.textContent=projectChoiceName(project);card.append(title);
  const detail=document.createElement('p');detail.textContent=`Poslední revize ${project.revision}`;card.append(detail);
  const open=document.createElement('button');open.type='button';open.textContent='Otevřít projekt';open.setAttribute('aria-label',`Otevřít projekt ${projectChoiceName(project)}`);
  open.onclick=()=>run(async()=>{
   const selector=$('wizard-project-select');selector.value=project.id;
   if(!selector.value)throw Error('Projekt se nepodařilo vybrat. Obnovte seznam projektů.');
   await selector.onchange();
   if(state.project?.id===project.id)document.querySelector('#studio-primary-nav a[href="#editor-panel"]')?.click();
  });
  card.append(open);list.append(card);
 }
}
async function refreshProjects(){
 const generation=savedProjectGeneration,list=await api('/projects');state.projects=list;const menu=$('project-list'),saved=$('wizard-project-select');
 const selected=menu.value,savedSelected=saved.value,updateSaved=generation===savedProjectGeneration;
 menu.replaceChildren(new Option('Vyberte uložený projekt…',''));
 if(updateSaved)saved.replaceChildren(new Option('Vyberte projekt…',''));
 for(const project of list){menu.add(new Option(projectChoiceLabel(project),project.id));if(updateSaved)saved.add(new Option(projectChoiceName(project),project.id));}
 if(list.some(project=>project.id===selected))menu.value=selected;
 if(updateSaved&&list.some(project=>project.id===savedSelected))saved.value=savedSelected;
 renderProjectsOverview(list);return list;
}
if($('projects-overview'))run(refreshProjects);
window.addEventListener('scan2cad:projects-view',()=>run(refreshProjects));
async function refreshAssets(){const projectId=state.project.id,selectionGeneration=projectSelectionGeneration;const list=await api(`/projects/${projectId}/assets`);if(state.project?.id!==projectId||projectSelectionGeneration!==selectionGeneration)return [];const menu=$('asset-list');
 menu.replaceChildren(new Option('Vyberte uložený sken…',''));
 for(const a of list)menu.add(new Option(a.original_name,a.asset_id));
 fillCleaningAssetSelectors(list);return list}
async function refreshReferencePhotos(){
 if(!state.project||!$('wizard-reference-photos'))return [];
 const projectId=state.project.id,projectGeneration=projectSelectionGeneration;
 const result=await api(`/projects/${projectId}/reference-photos`);
 if(state.project?.id!==projectId||projectSelectionGeneration!==projectGeneration)return [];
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
  const figure=document.createElement('figure');figure.className='reference-photo-thumbnail';
  const image=document.createElement('img');image.src=photo.url;image.alt=`Referenční fotka: ${photo.original_name}`;
  image.loading='lazy';image.className='reference-photo-thumbnail-image';
  const caption=document.createElement('figcaption');caption.textContent=photo.original_name;caption.className='reference-photo-thumbnail-caption';
  figure.append(image,caption);gallery.append(figure);
 }
 if(!result.photos?.length){const note=document.createElement('span');note.className='muted';note.textContent='Zatím bez fotek.';gallery.append(note)}
 return result.photos||[];
}
let photoScanPointPicked=false;
function setPhotoAnnotationStatus(message){const status=$('photo-annotation-status');if(status)status.textContent=message}
function photoAnnotationTypeLabel(type){return ({target_part:'Díl k zachování',fixture:'Přípravek nebo stojan',intentional_feature:'Záměrný detail',unknown:'Nejistá oblast'})[type]||'Oblast'}
function updatePhotoPoseControls(){
 const button=$('photo-camera-pose-estimate');if(!button)return;
 const tied=photoAnnotationState.annotations.filter(item=>item.scan_correspondences?.length&&item.geometry_link?.asset_id);
 const counts=new Map();for(const item of tied)counts.set(item.geometry_link.asset_id,(counts.get(item.geometry_link.asset_id)||0)+item.scan_correspondences.length);
 const totalCount=[...counts.values()].reduce((sum,count)=>sum+count,0),enough=totalCount>=6,assetId=$('photo-correspondence-asset')?.value||'';
 const registration=$('photo-camera-pose-registration'),registrationLabel=$('photo-camera-pose-registration-label');
 const sourceIds=[...counts.keys()],needsRegistration=sourceIds.length>1;
 const covering=(registration?._registrations||[]).filter(item=>sourceIds.every(id=>item.source_asset_ids.includes(id)));
 if(registrationLabel)registrationLabel.hidden=!needsRegistration;
 if(registration&&!covering.some(item=>item.workflow_id===registration.value))registration.value='';
 const hasRegistration=!needsRegistration||covering.some(item=>item.workflow_id===registration?.value);
 button.hidden=!enough;button.disabled=!enough||!assetId||(needsRegistration?!sourceIds.includes(assetId)||(totalCount<6):((counts.get(assetId)||0)<6))||!hasRegistration;
 const ready=photoAnnotationState.cameraPoseProposal?.status==='READY_FOR_REVIEW';
 const approved=!!photoAnnotationState.confirmedPoseWorkflowId;
 const confirmButton=$('photo-camera-pose-confirm');
 if(confirmButton){
  confirmButton.hidden=!ready||approved;
  confirmButton.disabled=!ready||approved||!photoAnnotationState.cameraPoseProposal?.pose_review_sha256;
 }
 const projectionButton=$('photo-region-project');
 if(projectionButton){
  projectionButton.hidden=!ready||!approved;
  projectionButton.disabled=!ready||!approved||!assetId||!photoAnnotationState.annotations.length;
 }
}
function renderPhotoCameraPoseResult(result){
 const panel=$('photo-camera-pose-result');if(!panel)return;panel.replaceChildren();panel.hidden=false;
 const labels={READY_FOR_REVIEW:'Návrh polohy kamery je připraven ke kontrole.',LOW_CONFIDENCE:'Poloha kamery zůstává nejistá.',
  NEEDS_MORE_CORRESPONDENCES:'Přidejte další odpovídající body.',NEEDS_NONPLANAR_POINTS:'Vyberte body také z hloubky dílu.',
  NEEDS_ASSET_SELECTION:'Vyberte sken, ke kterému body patří.',STALE_SCAN_CALIBRATION:'Kalibrace skenu se změnila. Zkontrolujte označené body.',
  CONFLICTING_CORRESPONDENCES:'Některý bod je spárovaný s více místy. Opravte označení.',
  TOO_MANY_CORRESPONDENCES:'Proveďte odhad z nejvýše 256 vybraných bodů.',
  NEEDS_CORRESPONDENCES:'Označte na fotce a skenu alespoň šest stejných bodů.',
  PHOTO_ASSET_SCALE_UNVERIFIED:'Nejprve potvrďte měřítko skenu.'};
 const title=document.createElement('strong');title.textContent=result.question||labels[result.status]||'Odhad polohy kamery se nepodařil.';panel.append(title);
 if(Number.isFinite(result.confidence)){const confidence=document.createElement('p');confidence.textContent=`Orientační jistota návrhu: ${Math.round(result.confidence*100)} %.`;panel.append(confidence)}
 if(Number.isFinite(result.reprojection_error_px?.rms)){const residual=document.createElement('p');residual.textContent=`Průměrná odchylka označených bodů od odhadu: ${result.reprojection_error_px.rms.toFixed(1)} px.`;panel.append(residual)}
 for(const reason of result.review_reasons||[]){const item=document.createElement('p');item.textContent=reason;panel.append(item)}
 const limitation=document.createElement('p');limitation.textContent='Jde o odhad z ručních bodů. Měřítko ani sken se nezměnily.';panel.append(limitation);
}
function renderPhotoRegionProjectionResult(result){
 const panel=$('photo-region-projection-result');if(!panel)return;panel.replaceChildren();panel.hidden=false;
 const title=document.createElement('strong');
 title.textContent=result.question||({
  READY_FOR_REVIEW:'Projekce oblastí je připravena ke kontrole.',
  NEEDS_POSE_REVIEW:'Nejprve zkontrolujte polohu kamery.',
  NEEDS_SURFACE:'Vybraný sken neobsahuje použitelný povrch.',
  PHOTO_NEAR_PLANE_CLIPPING_REQUIRED:'Některé stěny protínají rovinu kamery; jejich projekci zatím nelze bezpečně ověřit.',
  PHOTO_ROI_INTERSECTION_BUDGET_EXCEEDED:'Příliš mnoho složitých průniků stěn a označené oblasti. Zjednodušte oblast.',
  PHOTO_ROI_PRECHECK_BUDGET_EXCEEDED:'Počet stěn a složitost označených oblastí překračuje bezpečný výpočetní limit.',
  PHOTO_MASK_RLE_LIMIT_EXCEEDED:'Maska obsahuje příliš mnoho oddělených stěn; upravte oblast nebo zjednodušte sken.',
 }[result.status]||`Projekci nelze dokončit (${result.status||'NEZNÁMÝ STAV'}).`);
 panel.append(title);
 const regions=Array.isArray(result.regions)?result.regions:[];
 for(const [index,region] of regions.entries()){
  const row=document.createElement('p');row.className=`photo-projection-region photo-projection-${region.region_type||'unknown'}`;
  const visible=Number.isFinite(region.visible_face_count)?region.visible_face_count:(region.visible_face_indices||[]).length;
  const occluded=Number.isFinite(region.occluded_face_count)?region.occluded_face_count:(region.occluded_face_indices||[]).length;
  const uncertain=Number.isFinite(region.ambiguous_face_count)?region.ambiguous_face_count:(region.ambiguous_face_indices||[]).length;
  row.textContent=`${photoAnnotationTypeLabel(region.region_type)} ${index+1}: viditelné stěny ${visible}, zakryté ${occluded}, nejisté ${uncertain}.`;
  if(region.visible_indices_truncated)row.textContent+=' Seznam viditelných stěn je zkrácen.';
  if(Number.isFinite(region.partial_roi_or_image_face_uncertain)
   &&region.partial_roi_or_image_face_uncertain>0){
   row.textContent+=` Částečně zachycené stěny: ${region.partial_roi_or_image_face_uncertain} (nejisté).`;
  }
  if(region.roi_is_convex===false)row.textContent+=' Oblast má nekonvexní tvar; její průniky jsou hodnocené konzervativně.';
  if(Number.isFinite(region.degenerate_projected_face_uncertain)
   &&region.degenerate_projected_face_uncertain>0){
   row.textContent+=` Bez prokazatelné plochy v obraze: ${region.degenerate_projected_face_uncertain} (nejisté).`;
  }
  panel.append(row);
 }
 const unknown=Number.isFinite(result.unknown_regions)?result.unknown_regions:0;
 const unprojectable=Number.isFinite(result.unprojectable_face_count)?result.unprojectable_face_count:0;
 const summary=document.createElement('p');
 summary.textContent=`Neznámé plochy fotky: ${unknown}; stěny mimo obraz nebo kameru: ${unprojectable}.`;
 panel.append(summary);
 const limitation=document.createElement('p');
 limitation.textContent=result.geometry_changed===false
  ?'Pouze kontrolní projekce. Neznámé oblasti zůstávají neznámé; sken ani kandidát se nezměnily.'
  :'Kontrolní projekce nemění geometrii skenu ani nevytváří kandidát.';
 panel.append(limitation);
}
async function projectPhotoRegions(){
 const {projectId,photoId,cameraPoseProposal,confirmedPoseWorkflowId}=photoAnnotationState;
 const assetId=$('photo-correspondence-asset').value,registrationWorkflowId=$('photo-camera-pose-registration')?.value||null,button=$('photo-region-project');
 if(!projectId||!photoId||!assetId||!confirmedPoseWorkflowId||cameraPoseProposal?.status!=='READY_FOR_REVIEW'||button.disabled)return;
 button.disabled=true;setPhotoAnnotationStatus('Promítám označené oblasti pro kontrolu…');
 try{
  const project=await api(`/projects/${projectId}`);
  const result=await api(`/projects/${projectId}/reference-photos/${photoId}/region-projection`,'POST',
   {expected_revision:project.revision,...(registrationWorkflowId
    ?{registration_workflow_id:registrationWorkflowId}:{asset_id:assetId}),
    confirmed_pose_workflow_id:confirmedPoseWorkflowId});
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId||photoAnnotationState.cameraPoseProposal!==cameraPoseProposal||$('photo-correspondence-asset').value!==assetId||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  renderPhotoRegionProjectionResult(result);
  setPhotoAnnotationStatus(result.status==='READY_FOR_REVIEW'?'Projekce je připravena ke kontrole; geometrie se nezměnila.':'Projekce vyžaduje další kontrolu.');
 }catch(error){
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId||photoAnnotationState.cameraPoseProposal!==cameraPoseProposal||$('photo-correspondence-asset').value!==assetId||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  renderPhotoRegionProjectionResult({status:'FAILED',question:error.message||'Projekci označených oblastí se nepodařilo připravit.'});
  setPhotoAnnotationStatus('Projekci označených oblastí se nepodařilo připravit.');
 }finally{if(photoAnnotationState.projectId===projectId&&photoAnnotationState.photoId===photoId)updatePhotoPoseControls()}
}
async function restoreConfirmedPhotoPose(){
 const {projectId,photoId}=photoAnnotationState;
 const assetId=$('photo-correspondence-asset')?.value||'';
 const registrationWorkflowId=$('photo-camera-pose-registration')?.value||null;
 if(!projectId||!photoId)return;
 try{
  const project=await api(`/projects/${projectId}`);
  // Discover the server-approved source, then validate it against any
  // explicit UI choice below. This also restores a persisted registration
  // when the saved annotations preselect a scan but not a registration.
  const query=new URLSearchParams({expected_revision:String(project.revision)});
  const approval=await api(`/projects/${projectId}/reference-photos/${photoId}/camera-pose/confirmed?${query}`);
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId
   ||$('photo-correspondence-asset')?.value!==assetId
   ||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  if(approval.status==='PHOTO_POSE_CONFIRMED'&&approval.pose?.status==='READY_FOR_REVIEW'){
   const approvedAssetId=approval.asset_id||approval.pose.asset_id;
   const approvedRegistrationId=approval.registration_workflow_id||null;
   const assetMenu=$('photo-correspondence-asset');
   const registrationMenu=$('photo-camera-pose-registration');
   // Never silently replace a user's explicit source selection.
   if(assetId&&approvedAssetId!==assetId)return;
   if(registrationWorkflowId&&approvedRegistrationId!==registrationWorkflowId)return;
   if(!assetId){
    if(!approvedAssetId||!Array.from(assetMenu.options).some(opt=>opt.value===approvedAssetId))return;
    assetMenu.value=approvedAssetId;
   }
   if(!registrationWorkflowId&&approvedRegistrationId){
    if(!Array.from(registrationMenu.options).some(opt=>opt.value===approvedRegistrationId))return;
    registrationMenu.value=approvedRegistrationId;
   }
   photoAnnotationState.cameraPoseProposal=approval.pose;
   photoAnnotationState.confirmedPoseWorkflowId=approval.workflow_id;
   renderPhotoCameraPoseResult(approval.pose);
   setPhotoAnnotationStatus('Pro tuto revizi je uložený potvrzený odhad polohy kamery. Projekce je dostupná.');
  }
 }catch(error){
  if(photoAnnotationState.projectId===projectId&&photoAnnotationState.photoId===photoId)
   setPhotoAnnotationStatus('Dřívější potvrzení nelze ověřit. Vytvořte nový odhad kamery.');
 }finally{
  if(photoAnnotationState.projectId===projectId&&photoAnnotationState.photoId===photoId)updatePhotoPoseControls();
 }
}
async function confirmPhotoCameraPose(){
 const {projectId,photoId,cameraPoseProposal}=photoAnnotationState;
 const assetId=$('photo-correspondence-asset')?.value||'';
 const registrationWorkflowId=$('photo-camera-pose-registration')?.value||null;
 const button=$('photo-camera-pose-confirm');
 if(!projectId||!photoId||!assetId||!cameraPoseProposal?.pose_review_sha256||button?.disabled)return;
 button.disabled=true;setPhotoAnnotationStatus('Potvrzuji přesně zobrazený návrh kamery…');
 try{
  const project=await api(`/projects/${projectId}`);
  if(project.revision!==cameraPoseProposal.project_revision)throw Error('Projekt se změnil. Odhadněte polohu kamery znovu.');
  const confirmation=await api(`/projects/${projectId}/reference-photos/${photoId}/camera-pose/confirm`,'POST',{
   expected_revision:project.revision,pose_review_sha256:cameraPoseProposal.pose_review_sha256,
   user_confirmed:true,...(registrationWorkflowId
    ?{registration_workflow_id:registrationWorkflowId}:{asset_id:assetId}),
  });
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId
   ||photoAnnotationState.cameraPoseProposal!==cameraPoseProposal||$('photo-correspondence-asset').value!==assetId
   ||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  photoAnnotationState.confirmedPoseWorkflowId=confirmation.workflow_id;
  updateRevision(confirmation.revision);
  setPhotoAnnotationStatus('Poloha kamery je potvrzena pro aktuální revizi. Nyní lze promítnout oblasti bez změny geometrie.');
 }catch(error){
  if(photoAnnotationState.projectId===projectId&&photoAnnotationState.photoId===photoId)
   setPhotoAnnotationStatus(error.message||'Potvrzení polohy kamery se nepodařilo.');
 }finally{
  if(photoAnnotationState.projectId===projectId&&photoAnnotationState.photoId===photoId)updatePhotoPoseControls();
 }
}
function drawPhotoAnnotationCanvas(){
 const canvas=$('photo-annotation-canvas'),ctx=canvas?.getContext('2d');if(!canvas||!ctx)return;
 const {image,annotations,points,correspondences}=photoAnnotationState;if(!image||!canvas.width||!canvas.height)return;
 ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(image,0,0,canvas.width,canvas.height);
 const colors={target_part:'#34d399',fixture:'#fb923c',intentional_feature:'#60a5fa',unknown:'#facc15'};
 function paint(polygon,color,dashed=false){
  if(!polygon?.length)return;ctx.beginPath();polygon.forEach((point,index)=>{const x=Number(point.x)*canvas.width,y=Number(point.y)*canvas.height;index?ctx.lineTo(x,y):ctx.moveTo(x,y)});
  if(polygon.length>=3)ctx.closePath();ctx.strokeStyle=color;ctx.lineWidth=Math.max(2,canvas.width/360);ctx.setLineDash(dashed?[8,5]:[]);ctx.stroke();ctx.setLineDash([]);
  for(const point of polygon){ctx.beginPath();ctx.arc(Number(point.x)*canvas.width,Number(point.y)*canvas.height,Math.max(3,canvas.width/220),0,Math.PI*2);ctx.fillStyle=color;ctx.fill()}
 }
 for(const annotation of annotations)paint(annotation.polygon,colors[annotation.region_type]||'#fff');
 paint(points,'#e879f9',true);
 const savedCorrespondences=annotations.flatMap(annotation=>annotation.scan_correspondences||[]);
 for(const [index,item] of [...savedCorrespondences,...correspondences].entries()){
  const [x,y]=item.image_point;ctx.beginPath();ctx.arc(x*canvas.width,y*canvas.height,Math.max(5,canvas.width/180),0,Math.PI*2);
  ctx.fillStyle='#e879f9';ctx.fill();ctx.fillStyle='#111827';ctx.font=`${Math.max(10,canvas.width/60)}px sans-serif`;ctx.fillText(String(index+1),x*canvas.width+4,y*canvas.height-4);
 }
 const hasIncompleteCorrespondences=correspondences.length>0&&correspondences.length<6;
 $('photo-annotation-save').disabled=points.length<3||hasIncompleteCorrespondences;
 const count=$('photo-correspondence-count');if(count)count.textContent=`${correspondences.length} z 6 bodů${correspondences.length>=6?' · připraveno':''}`;
}
function renderPhotoAnnotationList(){
 const list=$('photo-annotation-list');if(!list)return;list.replaceChildren();
 if(!photoAnnotationState.annotations.length){list.textContent='Zatím bez označených oblastí.';return}
 for(const item of photoAnnotationState.annotations){const row=document.createElement('div');const tieCount=item.scan_correspondences?.length||0;row.textContent=`${photoAnnotationTypeLabel(item.region_type)}${item.note?`: ${item.note}`:''} · ${tieCount?`${tieCount} ručních 2D↔3D vazeb`:'pouze fotka'}`;list.append(row)}
 updatePhotoPoseControls();
}
async function loadPhotoAnnotationEditor(projectId,photo){
 window.scan2cadViewer?.cancelPointSelection();photoScanPointPicked=false;$('photo-correspondence-cancel-point').hidden=true;
 photoAnnotationState.projectId=projectId;photoAnnotationState.photoId=photo.photo_id;photoAnnotationState.image=null;photoAnnotationState.points=[];photoAnnotationState.annotations=[];photoAnnotationState.correspondences=[];photoAnnotationState.cameraPoseProposal=null;photoAnnotationState.confirmedPoseWorkflowId=null;
 $('photo-camera-pose-result').hidden=true;
 $('photo-region-projection-result').hidden=true;$('photo-region-project').hidden=true;$('photo-region-project').disabled=true;
 $('photo-annotation-note').value='';
 const canvas=$('photo-annotation-canvas');
 // Do not show the previous photo while the newly selected image downloads.
 canvas.getContext('2d')?.clearRect(0,0,canvas.width,canvas.height);
 if(!canvas.dataset.bound){
  canvas.dataset.bound='true';
  canvas.addEventListener('click',event=>{
   if(!photoAnnotationState.image)return;const rect=canvas.getBoundingClientRect();
   const imagePoint=[Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width)),Math.max(0,Math.min(1,(event.clientY-rect.top)/rect.height))];
   if($('photo-annotation-input-mode').value==='correspondence'){
    const assetId=$('photo-correspondence-asset').value;
    const values=['x','y','z'].map(axis=>$(`photo-correspondence-${axis}`).value.trim());
    const scanPoint=values.map(Number);
    if(!assetId){setPhotoAnnotationStatus('Nejprve vyberte kalibrovaný sken.');return}
    if(values.some(value=>!value)||scanPoint.some(value=>!Number.isFinite(value))){setPhotoAnnotationStatus('Zadejte platné souřadnice X, Y a Z v mm.');return}
    if(photoAnnotationState.correspondences.length>=64){setPhotoAnnotationStatus('Lze uložit nejvýše 64 odpovídajících bodů.');return}
    if(photoAnnotationState.correspondences.some(item=>item.scan_point_mm.every((value,index)=>value===scanPoint[index]))){setPhotoAnnotationStatus('Každý bod skenu musí být jedinečný.');return}
    const usedPickedScanPoint=photoScanPointPicked;
    photoAnnotationState.correspondences.push({image_point:imagePoint,scan_point_mm:scanPoint});drawPhotoAnnotationCanvas();
    if(usedPickedScanPoint){
     for(const axis of ['x','y','z'])$(`photo-correspondence-${axis}`).value='';
     photoScanPointPicked=false;
     $('photo-correspondence-point-status').textContent='Bod spárován. Pro další bod znovu vyberte místo ve 3D náhledu.';
    }
    setPhotoAnnotationStatus(`Přidán bod ${photoAnnotationState.correspondences.length}. Vazba zatím neurčuje kameru ani projekci.`);return;
   }
   photoAnnotationState.points.push(imagePoint);drawPhotoAnnotationCanvas();
   setPhotoAnnotationStatus(`${photoAnnotationState.points.length} bodů obrysu. Přidejte alespoň 3.`);
  });
  $('photo-annotation-input-mode').onchange=event=>{
   const enabled=event.target.value==='correspondence';window.scan2cadViewer?.cancelPointSelection();photoScanPointPicked=false;
   $('photo-correspondence-cancel-point').hidden=true;$('photo-correspondence-controls').hidden=!enabled;drawPhotoAnnotationCanvas();
   canvas.setAttribute('aria-label',enabled?'Fotka. Po výběru bodu v 3D náhledu klikněte na stejné místo.':'Fotka. Klikáním přidejte body obrysu oblasti.');
   if(!enabled)return;
   const menu=$('photo-correspondence-asset');
   setPhotoAnnotationStatus(menu.options.length>1?'Vyberte bod v 3D náhledu a potom stejné místo na fotce.':'Nejprve potvrďte kalibraci alespoň jednoho skenu.');
  };
  for(const axis of ['x','y','z']){
   const field=$(`photo-correspondence-${axis}`);
   if(field&&!field.dataset.pointEditBound){field.dataset.pointEditBound='true';field.addEventListener('input',()=>{photoScanPointPicked=false})}
  }
  $('photo-correspondence-pick-point').onclick=()=>{
   const assetId=$('photo-correspondence-asset').value,pointStatus=$('photo-correspondence-point-status');
   if(!assetId){pointStatus.textContent='Nejprve vyberte kalibrovaný sken.';return}
   if(state.asset?.asset_id!==assetId){pointStatus.textContent='Vyberte stejný sken v seznamu projektu a načtěte ho do 3D náhledu.';return}
   for(const axis of ['x','y','z'])$(`photo-correspondence-${axis}`).value='';
   photoScanPointPicked=false;
   const started=window.scan2cadViewer?.startPointSelection(point=>{
    if(!Array.isArray(point)||point.length!==3||point.some(value=>!Number.isFinite(value))){
     pointStatus.textContent='Bod se nepodařilo přečíst. Zkuste jiné místo ve skenu.';return true;
    }
    if(state.asset?.asset_id!==assetId||$('photo-correspondence-asset').value!==assetId){
     pointStatus.textContent='Výběr zrušen: změnil se vybraný sken.';return true;
    }
    point.forEach((value,index)=>$(`photo-correspondence-${['x','y','z'][index]}`).value=String(value));
    photoScanPointPicked=true;$('photo-correspondence-cancel-point').hidden=true;
    pointStatus.textContent='Bod vybrán. Nyní klikněte na stejné místo na fotce.';
    setPhotoAnnotationStatus('Bod ze skenu vybrán. Klikněte na odpovídající místo na fotce.');
    return true;
   });
   if(!started){pointStatus.textContent='Nejprve načtěte vybraný sken do 3D náhledu.';return}
   $('photo-correspondence-cancel-point').hidden=false;
   pointStatus.textContent='Klikněte na bod ve 3D náhledu. Vybraný bod je pouze vzorek.';
  };
  $('photo-correspondence-cancel-point').onclick=()=>{
   window.scan2cadViewer?.cancelPointSelection();photoScanPointPicked=false;
   $('photo-correspondence-cancel-point').hidden=true;
   $('photo-correspondence-point-status').textContent='Výběr bodu zrušen.';
  };
  $('photo-annotation-undo').onclick=()=>{const correspondence=$('photo-annotation-input-mode').value==='correspondence';(correspondence?photoAnnotationState.correspondences:photoAnnotationState.points).pop();drawPhotoAnnotationCanvas();setPhotoAnnotationStatus('Poslední bod vrácen.')};
  $('photo-annotation-clear').onclick=()=>{const correspondence=$('photo-annotation-input-mode').value==='correspondence';if(correspondence)photoAnnotationState.correspondences=[];else photoAnnotationState.points=[];drawPhotoAnnotationCanvas();setPhotoAnnotationStatus(correspondence?'Vazební body zrušeny.':'Obrys zrušen.')};
  $('photo-annotation-save').onclick=savePhotoAnnotation;
  $('photo-camera-pose-estimate').onclick=estimatePhotoCameraPose;
  $('photo-camera-pose-confirm').onclick=confirmPhotoCameraPose;
  $('photo-region-project').onclick=projectPhotoRegions;
 }
 const result=await api(`/projects/${projectId}/reference-photos/${photo.photo_id}/annotations`);
 if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId)return;
 photoAnnotationState.annotations=result.annotations||[];renderPhotoAnnotationList();
 const assetMenu=$('photo-correspondence-asset');assetMenu.replaceChildren(new Option('Vyberte kalibrovaný sken…',''));
 const assets=await api(`/projects/${projectId}/assets`);
 if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId)return;
 for(const asset of assets.filter(item=>item.calibrated===true))assetMenu.add(new Option(asset.original_name,asset.asset_id));
 const savedAssetIds=[...new Set(photoAnnotationState.annotations.filter(item=>item.scan_correspondences?.length).map(item=>item.geometry_link?.asset_id).filter(Boolean))];
 if(savedAssetIds.length===1)assetMenu.value=savedAssetIds[0];
 assetMenu.onchange=()=>{window.scan2cadViewer?.cancelPointSelection();photoScanPointPicked=false;$('photo-correspondence-cancel-point').hidden=true;$('photo-correspondence-point-status').textContent='Načtěte vybraný sken do 3D náhledu.';photoAnnotationState.cameraPoseProposal=null;photoAnnotationState.confirmedPoseWorkflowId=null;$('photo-camera-pose-result').hidden=true;updatePhotoPoseControls();restoreConfirmedPhotoPose()};updatePhotoPoseControls();
 const registrationMenu=$('photo-camera-pose-registration');registrationMenu.replaceChildren(new Option('Vyberte potvrzené zarovnání…',''));
 const registrations=await api(`/projects/${projectId}/multiscan`);
 if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId)return;
 const assetNames=new Map(assets.map(item=>[item.asset_id,item.original_name]));
 registrationMenu._registrations=registrations.registrations||[];
 for(const registration of registrationMenu._registrations){
  const label=registration.source_asset_ids.map(id=>assetNames.get(id)||id).join(' + ');
  registrationMenu.add(new Option(`${label} — ${registration.workflow_id}`,registration.workflow_id));
 }
 registrationMenu.onchange=()=>{photoAnnotationState.cameraPoseProposal=null;photoAnnotationState.confirmedPoseWorkflowId=null;$('photo-camera-pose-result').hidden=true;$('photo-region-projection-result').hidden=true;$('photo-region-project').hidden=true;updatePhotoPoseControls();restoreConfirmedPhotoPose()};updatePhotoPoseControls();
 await restoreConfirmedPhotoPose();
 if(assetMenu.options.length===1)$('photo-correspondence-controls').querySelector('p').textContent='Nejprve potvrďte kalibraci alespoň jednoho skenu. Souřadnice se ukládají v mm.';
 const image=new Image();await new Promise(resolve=>{
  image.onload=()=>{
   if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId){resolve();return}const scale=Math.min(1,1200/image.naturalWidth,900/image.naturalHeight);
   canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
   photoAnnotationState.image=image;drawPhotoAnnotationCanvas();
   setPhotoAnnotationStatus(photoAnnotationState.confirmedPoseWorkflowId
    ?'Potvrzená poloha kamery byla obnovena pro aktuální revizi.'
    :'Klikáním označte oblast. Označení zůstává jen ve fotce.');
   resolve();
  };
  image.onerror=()=>{if(photoAnnotationState.photoId===photo.photo_id&&photoAnnotationState.projectId===projectId)setPhotoAnnotationStatus('Fotku se nepodařilo načíst.');resolve()};image.src=photo.url;
 });
}
async function estimatePhotoCameraPose(){
 const {projectId,photoId}=photoAnnotationState,assetId=$('photo-correspondence-asset').value,
  registrationWorkflowId=$('photo-camera-pose-registration')?.value||null,button=$('photo-camera-pose-estimate');
 if(!projectId||!photoId||!assetId||button.disabled)return;
 button.disabled=true;setPhotoAnnotationStatus('Odhaduji polohu kamery z uložených bodů…');
 try{
  const project=await api(`/projects/${projectId}`);
  const result=await api(`/projects/${projectId}/reference-photos/${photoId}/camera-pose`,'POST',
   {expected_revision:project.revision,...(registrationWorkflowId
    ?{registration_workflow_id:registrationWorkflowId}:{asset_id:assetId})});
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId
   ||$('photo-correspondence-asset').value!==assetId
   ||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  photoAnnotationState.cameraPoseProposal=result;photoAnnotationState.confirmedPoseWorkflowId=null;renderPhotoCameraPoseResult(result);
  setPhotoAnnotationStatus(result.status==='READY_FOR_REVIEW'?'Odhad je připraven ke kontrole.':'Odhad vyžaduje další kontrolu.');
 }catch(error){
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId
   ||$('photo-correspondence-asset').value!==assetId
   ||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  renderPhotoCameraPoseResult({status:'FAILED',question:error.message||'Odhad polohy kamery se nepodařil.'});
  setPhotoAnnotationStatus('Odhad polohy kamery se nepodařil.');
 }finally{
  if(photoAnnotationState.projectId===projectId&&photoAnnotationState.photoId===photoId
   &&$('photo-correspondence-asset').value===assetId
   &&($('photo-camera-pose-registration')?.value||null)===registrationWorkflowId)updatePhotoPoseControls();
 }
}
async function savePhotoAnnotation(){
 const {projectId,photoId,points,correspondences}=photoAnnotationState;if(!projectId||!photoId||points.length<3||(correspondences.length>0&&correspondences.length<6))return;
 const project=await api(`/projects/${projectId}`);const button=$('photo-annotation-save');button.disabled=true;
 try{
  const assetId=$('photo-correspondence-asset').value;
  if(correspondences.length&&(!assetId||!Array.from($('photo-correspondence-asset').options).some(option=>option.value===assetId)))throw Error('Vyberte kalibrovaný sken stejného projektu.');
  const saved=await api(`/projects/${projectId}/reference-photos/${photoId}/annotations`,'POST',{
   expected_revision:project.revision,region_type:$('photo-annotation-type').value,
   polygon:points,note:$('photo-annotation-note').value,
   ...(correspondences.length?{asset_id:assetId,scan_correspondences:correspondences}:{})
  });
  updateRevision(saved.revision);
  photoAnnotationState.points=[];photoAnnotationState.correspondences=[];$('photo-annotation-note').value='';
  const photo={photo_id:photoId,url:`/api/v1/projects/${projectId}/reference-photos/${photoId}`};
  await loadPhotoAnnotationEditor(projectId,photo);
  setPhotoAnnotationStatus(correspondences.length
   ?'Označení uloženo. Polohu kamery můžete zkusit odhadnout z uložených bodů; geometrie se nezměnila.'
   :'Označení uloženo. Je jen ve fotce; geometrie se nezměnila.');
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
function selectAsset(a){window.scan2cadViewer?.clear();state.frame=null;state.asset=a;
 if(!Array.isArray(state.pendingMultiscanAssetIds)||!state.pendingMultiscanAssetIds.includes(a.asset_id)){state.pendingMultiscanAssetIds=null;state.pendingMultiscanCalibratedIds=null;}clearDraft();
 document.querySelectorAll('.scale-preset-btn').forEach(btn=>{btn.classList.remove('is-selected');btn.setAttribute('aria-pressed','false')});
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
  'Potvrzuji navrženou stupňovitou rotační hřídel.':
  (doc.family==='CIRCULAR_FLANGE_BOLT_CIRCLE'?
  'Potvrzuji navrženou přírubu a rozmístění otvorů.':
  (doc.family==='SWEPT_PIPE_ELBOW'?
  'Potvrzuji navržené koleno včetně úhlu ohybu.':
  'Potvrzuji destičku se čtyřmi průchozími otvory a upravené rozměry.'))))));
 if(usesStoredProposalIr(doc.family)){
  const note=document.createElement('p');note.className='muted';
  note.textContent='CAD se sestaví z přesného uloženého návrhu výše; změny rozměrů zde zatím nejsou podporované.';
  const summary=document.createElement('pre');summary.textContent=JSON.stringify(doc.parameters,null,2);
  $('params').append(note,summary);
 }
 for(const k of (usesStoredProposalIr(doc.family)?[]:parameterKeys(doc.family))){const label=document.createElement('label');label.textContent=labels[k]||k;
  const input=document.createElement('input');input.id='value-'+k;input.type='number';input.step='any';input.min='0.000001';
  input.value=String(doc.parameters[k]);label.append(input);$('params').append(label)}
 $('cad-confirm').checked=false;controls();
}
async function refreshCandidates(){
 if(!state.project)return [];
 const projectId=state.project.id,projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
 const list=await api(`/projects/${projectId}/cad/candidates`);
 if(state.project?.id!==projectId||projectSelectionGeneration!==projectGeneration||candidateSelectionGeneration!==candidateGeneration)return [];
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
function renderSavedSurfaceQuestions(questions,assets,projectId){
 const section=$('wizard-saved-questions'),host=$('wizard-saved-questions-list');
 host.replaceChildren();
 const pending=questions.filter(question=>question.status==='PENDING'&&(question.options?.field==='surface_topology'||Boolean(question.options?.accepted_input_kind)));
 section.hidden=!pending.length;
 if(!pending.length){window.scan2cadViewer?.clearNbvOverlay?.();}
 for(const question of pending){
  if(question.options?.accepted_input_kind){
   const form=document.createElement('form');form.className='wizard-card';
   const kind=question.options.accepted_input_kind;
   const prompt=document.createElement('p');prompt.className='warning';prompt.textContent=question.prompt;form.append(prompt);
   if(question.options?.why){
    const why=document.createElement('p');why.className='muted';why.textContent=`Důvod: ${question.options.why}`;form.append(why);
   }
   if(question.options?.expected_gain||question.options?.expected_reduction){
    const gainVal=question.options.expected_gain||question.options.expected_reduction;
    const gainP=document.createElement('p');gainP.className='muted';
    gainP.textContent=`Očekávaný přínos informace: ${Number(gainVal).toFixed(2)}`;
    form.append(gainP);
   }
   if(question.options?.capture_pose_hint){
    if(window.Scan2CADNbvOverlay?.formatNbvGuidance){
     const nbvInfo=document.createElement('p');nbvInfo.className='muted';
     nbvInfo.textContent=window.Scan2CADNbvOverlay.formatNbvGuidance(question.options.capture_pose_hint);
     form.append(nbvInfo);
    }
    window.scan2cadViewer?.setNbvOverlay?.(question.options.capture_pose_hint);
   }
   const inputContainer=document.createElement('div');inputContainer.className='wizard-typed-input';
   let getAnswer=null;

   if(kind==='PHOTO'||kind==='PHOTO_PAIR'){
    const fileIn=document.createElement('input');fileIn.type='file';fileIn.accept='image/*';fileIn.required=true;
    fileIn.multiple=kind==='PHOTO_PAIR';
    fileIn.setAttribute('aria-label',kind==='PHOTO_PAIR'?'Nahrát dvě referenční fotografie':'Nahrát referenční fotografii');
    const lbl=document.createElement('label');lbl.textContent=kind==='PHOTO_PAIR'?'Vyberte dvě fotografie: ':'Vyberte fotografii: ';lbl.append(fileIn);
    inputContainer.append(lbl);
    getAnswer=async()=>{
     if(!fileIn.files?.length)throw new Error('Vyberte soubor fotografie');
     if(kind==='PHOTO_PAIR'&&fileIn.files.length!==2)throw new Error('Vyberte přesně dvě fotografie');
     let curRev=state.project?.revision;
     const ids=[];
     for(const file of fileIn.files){
      const resp=await fetch(`/api/v1/projects/${encodeURIComponent(projectId)}/photos?expected_revision=${encodeURIComponent(curRev||0)}&name=${encodeURIComponent(file.name)}`,{
       method:'POST',headers:{'Content-Type':file.type||'image/jpeg'},body:file
      });
      if(!resp.ok)throw new Error('Nahrání fotografie selhalo');
      const photoDoc=await resp.json();ids.push(photoDoc.id||photoDoc.photo_id);curRev=photoDoc.revision;
      if(state.project?.id===projectId)updateRevision(curRev);
     }
     return kind==='PHOTO_PAIR'?{photo_ids:ids}:{photo_id:ids[0]};
    };
   }else if(kind==='DIMENSION'){
    const dimIn=document.createElement('input');dimIn.type='number';dimIn.step='any';dimIn.min='0.001';dimIn.required=true;
    dimIn.placeholder='Rozměr v mm';dimIn.setAttribute('aria-label','Kritický rozměr v mm');
    const targetIn=document.createElement('input');targetIn.type='text';targetIn.value='extent_mm';
    targetIn.placeholder='Cíl rozměru';targetIn.setAttribute('aria-label','Název rozměru');
    const lbl=document.createElement('label');lbl.textContent='Rozměr v mm: ';lbl.append(dimIn,targetIn);
    inputContainer.append(lbl);
    getAnswer=()=>({mm:Number(dimIn.value),target:targetIn.value.trim()||'extent_mm'});
   }else if(kind==='MARKER'||kind==='KNOWN_SCALE'||kind==='CALIBRATION'){
    const scaleIn=document.createElement('input');scaleIn.type='number';scaleIn.step='any';scaleIn.min='0.0001';scaleIn.required=true;
    scaleIn.value='1.0';scaleIn.placeholder='Měřítko (mm/jednotka)';scaleIn.setAttribute('aria-label','Měřítko');
    const refIn=document.createElement('input');refIn.type='text';refIn.required=true;refIn.value='cmm_bar_01';
    refIn.placeholder='ID reference / kalibru';refIn.setAttribute('aria-label','ID reference');
    const lbl=document.createElement('label');lbl.textContent='Měřítko: ';lbl.append(scaleIn,refIn);
    inputContainer.append(lbl);
    getAnswer=()=>({scale:Number(scaleIn.value),reference_id:refIn.value.trim(),units:'mm'});
   }else if(kind==='FERRET_SCAN'||kind==='FERRET_PATCH'||kind==='QUEST_VIEW'){
    const aSelect=document.createElement('select');aSelect.setAttribute('aria-label','Doplňující sken');
    for(const asset of (assets||[]).filter(item=>item.source_kind==='SCAN'))aSelect.add(new Option(asset.original_name||asset.asset_id,asset.asset_id));
    inputContainer.append(aSelect);
    getAnswer=()=>({asset_id:aSelect.value});
   }

   form.append(inputContainer);
   const status=document.createElement('p');status.className='muted';status.setAttribute('role','status');form.append(status);
   const submitBtn=document.createElement('button');submitBtn.type='submit';submitBtn.textContent='Odeslat odpověď a pokračovat';
   form.append(submitBtn);

   form.addEventListener('submit',event=>{
    event.preventDefault();
    submitBtn.disabled=true;status.textContent='Zpracovávám odpověď…';
    run(async()=>{
     try{
      const ans=await (typeof getAnswer==='function'?getAnswer():{action:'CONFIRM'});
      const curRev=state.project?.revision;
      await api(`/questions/${encodeURIComponent(question.id)}/resolve`,'POST',{
       answer:JSON.stringify(ans),
       expected_revision:curRev!==undefined?Number(curRev):null
      });
      status.textContent='Odpověď odeslána. Workflow pokračuje.';
      window.scan2cadViewer?.clearNbvOverlay?.();
      const selector=$('wizard-project-select');if(selector.value===projectId)selector.dispatchEvent(new Event('change'));
     }catch(err){
      status.textContent=`Chyba: ${err.message||err}`;submitBtn.disabled=false;
     }
    });
   });

   if(question.options?.can_skip){
    const skipBtn=document.createElement('button');skipBtn.type='button';skipBtn.textContent='Přeskočit a pokračovat';
    skipBtn.addEventListener('click',()=>{
     skipBtn.disabled=true;status.textContent='Přeskakuji dotaz…';
     run(async()=>{
      try{
       const curRev=state.project?.revision;
       await api(`/questions/${encodeURIComponent(question.id)}/resolve`,'POST',{
        answer:JSON.stringify({action:'SKIP'}),
        expected_revision:curRev!==undefined?Number(curRev):null
       });
       status.textContent='Dotaz přeskočen.';
       window.scan2cadViewer?.clearNbvOverlay?.();
       const selector=$('wizard-project-select');if(selector.value===projectId)selector.dispatchEvent(new Event('change'));
      }catch(err){
       status.textContent='Chyba při přeskočení dotazu.';skipBtn.disabled=false;
      }
     });
    });
    form.append(skipBtn);
   }
   host.append(form);
   continue;
  }
  const form=document.createElement('form');form.className='wizard-card';
  const prompt=document.createElement('p');prompt.className='warning';prompt.textContent=question.prompt;form.append(prompt);
  const intent=document.createElement('select');intent.setAttribute('aria-label','Jak odpovědět na otázku k povrchu');
  for(const [value,label] of [['KNOWN_DIMENSION','Znám rozměr'],['INTENTIONAL_OPEN_BOUNDARY','Ponechat část otevřenou'],['ADD_SCAN','Dodat další zarovnaný sken']])intent.add(new Option(label,value));
  form.append(intent);
  const dimension=document.createElement('div');
  const feature=document.createElement('select');feature.setAttribute('aria-label','Známý rozměr');
  feature.add(new Option('Tloušťka','THICKNESS'));feature.add(new Option('Průměr otvoru','HOLE_DIAMETER'));
  const value=document.createElement('input');value.type='number';value.min='0';value.step='any';value.required=true;value.setAttribute('aria-label','Rozměr v mm');
  const dimensionLabel=document.createElement('label');dimensionLabel.textContent='Rozměr v mm ';dimensionLabel.append(value);
  dimension.append(feature,dimensionLabel);form.append(dimension);
  const boundary=document.createElement('textarea');boundary.required=true;boundary.maxLength=500;boundary.placeholder='Popište, která hranice nebo plocha má zůstat otevřená.';boundary.setAttribute('aria-label','Popis otevřené hranice');form.append(boundary);
  const assetSelect=document.createElement('select');assetSelect.setAttribute('aria-label','Kalibrovaný sken');
  assetSelect.add(new Option('Vyberte sken…',''));
  for(const asset of assets.filter(item=>item.calibrated&&item.source_kind==='SCAN'))assetSelect.add(new Option(asset.original_name,asset.asset_id));
  form.append(assetSelect);
  const status=document.createElement('p');status.className='muted';status.setAttribute('role','status');form.append(status);
  const submit=document.createElement('button');submit.type='submit';submit.textContent='Uložit odpověď a pokračovat';form.append(submit);
  function updateFields(){
   dimension.hidden=intent.value!=='KNOWN_DIMENSION';boundary.hidden=intent.value!=='INTENTIONAL_OPEN_BOUNDARY';
   assetSelect.hidden=intent.value!=='ADD_SCAN';
   value.required=intent.value==='KNOWN_DIMENSION';boundary.required=intent.value==='INTENTIONAL_OPEN_BOUNDARY';
   assetSelect.required=intent.value==='ADD_SCAN';
  }
  intent.addEventListener('change',updateFields);updateFields();
  form.addEventListener('submit',event=>{
   event.preventDefault();
   const answer=intent.value==='KNOWN_DIMENSION'
    ?{intent:intent.value,feature:feature.value,value_mm:Number(value.value)}
    :intent.value==='ADD_SCAN'?{intent:intent.value,asset_id:assetSelect.value}
    :{intent:intent.value,details:boundary.value.trim()};
   submit.disabled=true;status.textContent='Ověřuji odpověď…';
   run(async()=>{
    try{
     await api(`/questions/${encodeURIComponent(question.id)}/resolve`,'POST',{answer:JSON.stringify(answer)});
     status.textContent='Odpověď uložena. Workflow je připravené pokračovat se stejným skenem nebo potvrzeným zarovnáním.';
     const selector=$('wizard-project-select');if(selector.value===projectId)selector.dispatchEvent(new Event('change'));
    }catch(error){
     const code=error.data?.detail?.code;
     const messages={INVALID_SURFACE_ANSWER:'Zadejte platnou odpověď.',SOURCE_CHANGED:'Zdrojový sken se změnil. Otázka zůstává otevřená.',
      WORKFLOW_NOT_WAITING:'Workflow už na tuto odpověď nečeká.',WORKFLOW_BINDING_INVALID:'Otázka není bezpečně svázaná se zdrojovým skenem.',
      REGISTRATION_REQUIRED:'Vyberte kalibrované potvrzené zarovnání obsahující dosavadní skeny.',REGISTRATION_INVALID:'Registraci skenů nelze ověřit.'};
     status.textContent=messages[code]||'Odpověď se nepodařilo uložit. Otázka zůstává otevřená.';submit.disabled=false;
    }
   });
  });
  host.append(form);
 }
}
const savedProjects=$('wizard-saved-projects');
if(savedProjects)savedProjects.addEventListener('toggle',()=>{
 if(!savedProjects.open){savedProjectGeneration++;return}
 $('wizard-saved-status').textContent='Načítám projekty…';
 run(async()=>{
  const generation=++savedProjectGeneration,projects=await api('/projects');
  if(generation!==savedProjectGeneration)return;
  state.projects=projects;
  const menu=$('wizard-project-select'),selected=state.project?.id||'';menu.replaceChildren(new Option('Vyberte projekt…',''));
  const advanced=$('project-list'),previous=advanced.value;
  advanced.replaceChildren(new Option('Vyberte uložený projekt…',''));
  for(const project of projects){menu.add(new Option(projectChoiceName(project),project.id));advanced.add(new Option(projectChoiceLabel(project),project.id));}
  if(projects.some(project=>project.id===selected))menu.value=selected;
  if(projects.some(project=>project.id===previous))advanced.value=previous;
  $('wizard-saved-status').textContent=projects.length?'':'Zatím nemáte žádný uložený projekt.';
 });
});
if($('wizard-project-select'))$('wizard-project-select').onchange=()=>run(async()=>{
 window.scan2cadViewer?.clearNbvOverlay?.();
 const generation=++savedProjectGeneration,id=$('wizard-project-select').value;
 $('wizard-saved-models').hidden=true;$('wizard-saved-scans').hidden=true;$('wizard-saved-cleaning').hidden=true;$('wizard-saved-multiscan').hidden=true;$('wizard-saved-questions').hidden=true;
 $('wizard-open-model').disabled=true;$('wizard-open-scan').disabled=true;$('wizard-open-cleaning').disabled=true;$('wizard-open-multiscan').disabled=true;
 if(!id){$('wizard-saved-status').textContent='';return}
 $('wizard-saved-status').textContent='Načítám projekt…';
 const project=await api('/projects/'+id);
 if(generation!==savedProjectGeneration)return;
 invalidateCleaningReview();clearCleaningExclusions();clearCleaningHistory();
  projectSelectionGeneration++;state.project=project;syncWorkspaceVisibility();state.multiscan=null;state.reconstructionJobId=null;state.reconstructionPrompt=null;clearAsset();updateRevision(project.revision);$('project-list').value=id;
 const assets=await refreshAssets();if(generation!==savedProjectGeneration||state.project?.id!==id)return;
 const candidates=await refreshCandidates();if(generation!==savedProjectGeneration||state.project?.id!==id)return;
 await refreshReferencePhotos();if(generation!==savedProjectGeneration||state.project?.id!==id)return;
 const workflows=await api(`/projects/${id}/workflows`);if(generation!==savedProjectGeneration||state.project?.id!==id)return;
  const savedReconstruction=workflows.filter(item=>item.type==='SMART_GPU_RECONSTRUCTION'&&['RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED','PAUSED','INTERRUPTED'].includes(item.status)).sort((a,b)=>Date.parse(b.updated_at)-Date.parse(a.updated_at))[0];
  if(savedReconstruction){
   state.reconstructionJobId=savedReconstruction.id;
   state.reconstructionPrompt='Rekonstrukce skončila. Zkontrolujte návrh a dostupné důkazy.';
   const job=await api(`/projects/${id}/smart-gpu/reconstruction-jobs/${savedReconstruction.id}`);
   if(generation!==savedProjectGeneration||state.project?.id!==id)return;
   setWizardStep(3);renderReconstructionProgress(job);
   if(['RUNNING','PAUSE_REQUESTED','CANCEL_REQUESTED'].includes(job.status)){
    pollReconstructionJob(savedReconstruction.id,id).then(result=>{
     if(result&&state.project?.id===id)showCandidateResult(result,state.reconstructionPrompt);
    }).catch(error=>{if(state.project?.id===id)report(window.Scan2CADErrorCopy?.friendlyErrorMessage(error)||'Rekonstrukce skončila chybou.');});
   }
  }
 const questions=await api(`/projects/${id}/questions`);if(generation!==savedProjectGeneration||state.project?.id!==id)return;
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
 renderSavedSurfaceQuestions(questions,assets,id);
 const pendingQuestionCount=questions.filter(question=>question.status==='PENDING').length;
 $('wizard-saved-status').textContent=pendingQuestionCount?'V projektu čeká odpověď na otázku k povrchu.':multiscanReviews.length?'V projektu čeká kontrola zarovnání více skenů.':cleanings.options.length>1?'Vyberte model, sken nebo rozpracovanou úpravu.':candidates.length?'Vyberte model ke kontrole.':assets.length?'Projekt zatím nemá model. Pokračujte se skenem.':'Projekt zatím neobsahuje sken.';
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
    const storedValidation=doc.validation||{};
    const verifiedValidation=await api(`/projects/${projectId}/cad/candidates/${id}/validate`,'GET',null,false,30_000);
    doc.validation=window.Scan2CADErrorCopy?.mergeCandidateValidation(storedValidation,verifiedValidation)
     ||{...storedValidation,...verifiedValidation};
   doc.result_assessment=doc.validation?.result_assessment??null;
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
 $('cad-autotune').hidden=doc.cad_ir?.family!=='PLATE_FOUR_HOLES';
 window.scan2cadViewer?.cancelCadFeatureSelection?.();
 $('cad-feature-select').disabled=true;$('cad-feature-select-status').textContent='Načtěte BREP náhled pro výběr plochy.';
 $('cad-feature-tree').replaceChildren();$('cad-feature-tree').hidden=true;
 window.scan2cadViewer?.setUnknownRegions(window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(doc)||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(doc)||[]);
 window.scan2cadViewer?.setGeometryEvidence(doc.validation?.geometry_evidence||doc.lineage?.geometry_evidence||null);
  const assessment=Object.prototype.hasOwnProperty.call(doc,'result_assessment')
   ?doc.result_assessment:doc.lineage?.result_assessment;
 const open=isOpenSurfaceCandidate(doc);
 const geometryLabel={VALID_BREP:'Uzavřené BREP těleso',OPEN_SURFACE:'Otevřený povrch',INSUFFICIENT_DATA:'Nedostatek dat',AMBIGUOUS:'Nejednoznačný výsledek',FAILED:'Neplatná geometrie',REVIEW_REQUIRED:'Čeká na kontrolu'}[assessment?.geometry_status]||'Neověřeno';
 const validationLabel={VALID:'Validní',INVALID:'Neplatná',INSUFFICIENT_DATA:'Nedostatek dat',REVIEW_REQUIRED:'Čeká na kontrolu'}[assessment?.validation_status]||'Neověřeno';
 const confirmable=assessment?.geometry_status==='VALID_BREP'&&assessment.validation_status==='VALID'&&assessment.transport_status==='STEP_ROUNDTRIP_VALID';
 const approvalLabel=assessment?.user_confirmed?'potvrzen uživatelem':confirmable?'čeká na vaše potvrzení':'nelze schválit jako BREP';
 const assessmentCopy=assessment?`Geometrie: ${geometryLabel}. Validace: ${validationLabel}. STEP přenos: ${assessment.transport_status==='STEP_ROUNDTRIP_VALID'?'ověřen':'neověřen'}. Kandidát: ${approvalLabel}. `:'';
 if($('candidate-confirm'))$('candidate-confirm').hidden=!(confirmable&&assessment.user_confirmed!==true&&
  Object.prototype.hasOwnProperty.call(doc,'result_assessment'));
 const cannotConfirmReason=window.Scan2CADErrorCopy?.candidateCannotConfirmReason?window.Scan2CADErrorCopy.candidateCannotConfirmReason(doc):'';
 const cannotConfirmEl=$('candidate-cannot-confirm-reason');
 if(cannotConfirmEl){
  if(!confirmable&&cannotConfirmReason){
   cannotConfirmEl.textContent=cannotConfirmReason;
   cannotConfirmEl.hidden=false;
   cannotConfirmEl.className='candidate-cannot-confirm';
  } else {
   cannotConfirmEl.hidden=true;
   cannotConfirmEl.textContent='';
  }
 }
 if($('editor-open-surface-help'))$('editor-open-surface-help').hidden=!open;
 const deviation=doc.validation?.simplification_deviation?.max_mm;
 const planarFitDeviation=doc.validation?.planar_patch_aggregation?.max_projection_mm;
 const qualityReview=doc.validation?.simplification_quality_review?.status==='REVIEW_REQUIRED';
 $('lineage').textContent=assessmentCopy+(open?'Model je otevřený povrch; chybějící místa zůstávají neznámá. Nejde o uzavřené těleso.':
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
  const curVal=Number(doc.cad_ir.parameters[key].value)||10;
  const slider=document.createElement('input');slider.id='slider-'+key;slider.type='range';
  slider.min=String(Math.max(0.1,curVal*0.2).toFixed(2));
  slider.max=String((curVal*2.5).toFixed(2));
  slider.step=String(Math.max(0.01,curVal*0.01).toFixed(3));
  slider.value=String(curVal);
  slider.className='rebuild-range-slider';
  slider.addEventListener('input',()=>{
   input.value=slider.value;
   const liveParams={};
   for(const k of parameterKeys(doc.cad_ir.family)){
    const el=$('edit-'+k);if(el)liveParams[k]=Number(el.value);
   }
   window.scan2cadViewer?.setGhostWireframe?.({
    type:doc.cad_ir.family==='COAXIAL_THROUGH_BORE_SLEEVE'?'sleeve':'cylinder',
    params:liveParams
   });
  });
  input.addEventListener('input',()=>{
   slider.value=input.value;
   const liveParams={};
   for(const k of parameterKeys(doc.cad_ir.family)){
    const el=$('edit-'+k);if(el)liveParams[k]=Number(el.value);
   }
   window.scan2cadViewer?.setGhostWireframe?.({
    type:doc.cad_ir.family==='COAXIAL_THROUGH_BORE_SLEEVE'?'sleeve':'cylinder',
    params:liveParams
   });
  });
  label.append(input,slider);$('rebuild-params').append(label);
 }
 $('unlock-edited').checked=false;$('rebuild-confirm').checked=false;controls();
 updateProExportHub(doc);
}
function renderCadFeatureTree(preview,candidateId){
 const tree=$('cad-feature-tree'),candidate=state.candidate;
 tree.replaceChildren();
 if(!candidate||candidate.candidate_id!==candidateId||!Array.isArray(preview.display_face_bindings)){
  tree.hidden=true;return false;
 }
 const features=new Map((candidate.cad_ir?.features||[]).map(feature=>[feature.id,feature]));
 const bindings=new Map();
 for(const binding of preview.display_face_bindings){
  if(binding?.feature_id&&binding.parameter_key&&candidate.cad_ir.parameters?.[binding.parameter_key]&&features.has(binding.feature_id))
   bindings.set(binding.feature_id,binding);
 }
 for(const [featureId,binding] of bindings){
  const feature=features.get(featureId),item=document.createElement('li'),button=document.createElement('button');
  button.type='button';button.dataset.featureId=featureId;button.setAttribute('aria-pressed','false');
  button.textContent=`${feature.operation} · ${featureId} · ${labels[binding.parameter_key]||binding.parameter_key}`;
  button.onclick=()=>{
   window.scan2cadViewer?.selectCadFeature?.(featureId);
   tree.querySelectorAll('button[data-feature-id]').forEach(node=>node.setAttribute('aria-pressed',String(node===button)));
   $('cad-feature-select-status').textContent=`Zvýrazněn feature ${featureId} v CAD; blízké body skenu se zvýrazní jen při shodném rámci a mm rozlišení.`;
   $('edit-'+binding.parameter_key)?.focus();
  };
  item.append(button);tree.append(item);
 }
 tree.hidden=bindings.size===0;return bindings.size>0;
}
let activeDeviationArtifact=null,deviationLoadedHash=null,deviationLoadRequest=0;
function showDownloads(artifacts,target='downloads'){
 const deviation=artifacts?.['deviation_heatmap.ply'],projectId=$('project-list')?.value||'';
 activeDeviationArtifact=deviation?.id&&deviation?.sha256?{url:`/api/v1/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(deviation.id)}`,sha256:deviation.sha256}:null;
 deviationLoadedHash=null;deviationLoadRequest++;
 window.scan2cadViewer?.setDeviationAvailable?.(Boolean(activeDeviationArtifact));
 $(target).replaceChildren();
 for(const [name,artifact] of Object.entries(artifacts)){
  const a=document.createElement('a');a.href='#';a.textContent=name;
  a.onclick=async event=>{event.preventDefault();try{
    await downloadFileFromUrl(artifact.url,name,artifact.sha256,true);
  }catch(e){report(window.Scan2CADErrorCopy?.friendlyErrorMessage(e)||'Stažení se nepodařilo bezpečně ověřit. Zkuste to znovu.')}};
  $(target).append(a);
 }
}
window.addEventListener('scan2cad-heatmap-change',async event=>{
 const tolRow=$('heatmap-tolerance-row');
 if(tolRow)tolRow.hidden=(event.detail?.mode!=='deviation');
 if(event.detail?.mode!=='deviation'){deviationLoadRequest++;return;}
 if(!activeDeviationArtifact||deviationLoadedHash===activeDeviationArtifact.sha256)return;
 const request=++deviationLoadRequest,artifact=activeDeviationArtifact;
 try{
  const response=await fetch(artifact.url,{credentials:'same-origin'});
  if(!response.ok)throw Error(`HTTP ${response.status}`);
  const reader=response.body.getReader(),chunks=[];let size=0;
  while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>100_000_000){await reader.cancel();throw Error('PLY artefact je větší než povolených 100 MB.')}chunks.push(value);}
  const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
  await window.Scan2CADDownloadIntegrity.verifyArtifactDigest(bytes.buffer,artifact.sha256,window.crypto?.subtle);
  const parsed=window.Scan2CADDeviationHeatmap.parseDeviationPly(bytes);
  if(request!==deviationLoadRequest||artifact!==activeDeviationArtifact)return;
  deviationLoadedHash=artifact.sha256;window.scan2cadViewer?.setDeviationHeatmap(parsed);
 }catch(error){
  if(request!==deviationLoadRequest)return;
  const select=$('viewer-heatmap-mode');if(select)select.value='scan';
  if(tolRow)tolRow.hidden=true;
  report(`Mapu CAD–sken se nepodařilo bezpečně načíst: ${error.message||'chyba artefaktu'}`);
 }
});
if($('heatmap-tolerance-slider'))$('heatmap-tolerance-slider').addEventListener('input',e=>{
 const val=Number(e.target.value);
 const label=$('heatmap-tolerance-val');
 if(label)label.textContent=`±${val.toFixed(3)} mm`;
 window.scan2cadViewer?.setDeviationTolerance?.(val);
});
if($('viewer-heatmap-mode'))$('viewer-heatmap-mode').addEventListener('change',e=>{
 const tolRow=$('heatmap-tolerance-row');
 if(tolRow)tolRow.hidden=(e.target.value!=='deviation');
});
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
 if(assetId===$('asset-list')?.value)resetCleaningRegionsForAsset();
 const doc=await api(`/projects/${state.project.id}/assets/${assetId}/preview?max_points=3000${options.cleaning?'&scan_frame=true':''}`);
 if(options.generation!==undefined&&options.generation!==cleanGeneration)return null;
 window.scan2cadViewer.setPreview(doc);
 if(assetId===$('asset-list')?.value)renderCleaningRegionStrokes();
 return doc;
}
async function createProject(name){
 if(!name)throw Error('Vyplňte název projektu.');
 clearCleaningHistory();
  projectSelectionGeneration++;state.project=await api('/projects','POST',{name});syncWorkspaceVisibility();clearAsset();updateRevision(0);
 await refreshProjects();$('project-list').value=state.project.id;report('Projekt založen a uložen do SQLite.');
}
$('create').onclick=()=>run(()=>createProject($('name').value.trim()));
$('projects-overview-create')?.addEventListener('submit',event=>{
 event.preventDefault();
 run(async()=>{
  await createProject($('projects-overview-name').value.trim());
  document.querySelector('#studio-primary-nav a[href="#editor-panel"]')?.click();
 });
});
$('projects-overview-refresh')?.addEventListener('click',()=>run(async()=>{
 const projects=await refreshProjects();
 $('projects-overview-status').textContent=projects.length?`${projects.length} uložených projektů.`:'Zatím nemáte žádný projekt. Vytvořte projekt a nahrajte první sken.';
}));
$('refresh-projects').onclick=()=>run(async()=>{const list=await refreshProjects();report('Nalezených projektů: '+list.length)});
$('project-list').onchange=()=>run(async()=>{
 savedProjectGeneration++;
 invalidateCleaningReview();clearCleaningExclusions();clearCleaningHistory();
 const id=$('project-list').value;if(!id)return;
  projectSelectionGeneration++;state.project=await api('/projects/'+id);syncWorkspaceVisibility();clearAsset();updateRevision(state.project.revision);await refreshAssets();await refreshReferencePhotos();setWizardStep(1);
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
 await refreshReferencePhotos();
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
 controls();await refreshReferencePhotos();report('Více referencí potvrzeno. Měřítko='+result.scale_mm_per_source_unit+' mm/jednotku. Nejistota jen podle zadaných sigma.');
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
 if(family==='GENERAL_ARBITRARY'){
   await startReconstructionJob({
   expected_revision:revision(),asset_id:state.asset.asset_id,user_confirmed:true,
   enable_design_intent:false,
   },'První návrh z povrchu skenu je připraven. Zkontrolujte náhled, neznámé plochy a stav geometrie.');
  return;
 }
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
 const params={};for(const k of (usesStoredProposalIr(state.proposal.family)?[]:parameterKeys(state.proposal.family))){params[k]=Number($('value-'+k).value);
   if(!Number.isFinite(params[k])||params[k]<=0)throw Error('Neplatná hodnota: '+k)}
 const endpoint=usesStoredProposalIr(state.proposal.family)?'cad/build/parametric-family':(state.proposal.family==='COAXIAL_THROUGH_BORE_SLEEVE'?'cad/build/sleeve':(state.proposal.family==='ANGLE_BRACKET_L'?'cad/build/bracket':(state.proposal.family==='GENERAL_ARBITRARY'?'cad/build/general':'cad/build')));
 const doc=await api(`/projects/${state.project.id}/${endpoint}`,'POST',{
   expected_revision:revision(),asset_id:state.asset.asset_id,proposal_id:state.proposal.proposal_id,
   user_confirmed:true,...(usesStoredProposalIr(state.proposal.family)?{family:state.proposal.family}:params)});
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
$('cad-autotune').onclick=()=>run(async()=>{
 const projectId=state.project?.id,candidateId=$('candidate-list')?.value;
 if(!projectId||!candidateId||state.candidate?.candidate_id!==candidateId)throw Error('Načtěte výslovně vybraného kandidáta.');
 if(state.candidate.cad_ir?.family!=='PLATE_FOUR_HOLES')throw Error('Auto-Tune je dostupný pouze pro desku se čtyřmi otvory.');
 const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration,expectedRevision=revision();
 const stillCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration&&$('candidate-list')?.value===candidateId;
 const result=await api(`/projects/${projectId}/cad/autotune`,'POST',{candidate_id:candidateId,expected_revision:expectedRevision});
 if(!stillCurrent())return;
 if(result.status==='NO_CHANGES'){report('Auto-Tune nenašel zlepšení v povoleném rozsahu; kandidát zůstal beze změny.');return;}
 if(result.status!=='PROPOSAL'||result.candidate_id!==candidateId)throw Error('Auto-Tune nevrátil návrh pro vybraného kandidáta.');
 updateRevision(result.proposal_revision);
 const preview=await api(`/projects/${projectId}/candidate-changes/${result.proposal_id}?expected_revision=${encodeURIComponent(revision())}`);
 if(!stillCurrent())return;
 const score=result.autotune||{};
 showCopilotChangePreview(preview,`Auto-Tune: odhad RMS ${Number(score.initial_rms_mm).toFixed(3)} → ${Number(score.proposed_rms_mm).toFixed(3)} mm; ${score.sample_count} bodů. Není to metrologická certifikace.`);
 report('Návrh Auto-Tune čeká na kontrolu a výslovné potvrzení.');
});
$('candidate-list').onchange=()=>{
 candidateSelectionGeneration++;
 window.scan2cadViewer?.clearNbvOverlay?.();
 $('cad-autotune').hidden=true;
 state.candidate=null;$('rebuild-params').replaceChildren();
 if(pendingCopilotChange?.stale&&pendingCopilotChange.rebaseReady){
  pendingCopilotChange.rebaseCandidateId=$('candidate-list').value;
  $('copilot-change-rebase').disabled=!pendingCopilotChange.rebaseCandidateId;
 }
 window.scan2cadViewer?.cancelCadFeatureSelection?.();$('cad-feature-select').disabled=true;
 $('cad-feature-tree').replaceChildren();$('cad-feature-tree').hidden=true;
 $('cad-feature-select-status').textContent='Načtěte model a jeho BREP náhled pro výběr plochy.';controls();
};
$('cad-feature-select').onclick=()=>{
 const started=window.scan2cadViewer?.startCadFeatureSelection?.(binding=>{
  const input=$('edit-'+binding.parameter_key);
  if(!input||!state.candidate?.cad_ir?.parameters?.[binding.parameter_key])return false;
  $('cad-feature-tree').querySelectorAll('button[data-feature-id]').forEach(node=>node.setAttribute('aria-pressed',String(node.dataset.featureId===binding.feature_id)));
  $('cad-feature-select-status').textContent=`Vybrána ${binding.source_kind==='SCAN_POINT'?'oblast skenu odpovídající feature':'plocha'} ${binding.label}; upravuje parametr ${labels[binding.parameter_key]||binding.parameter_key}. Zadejte hodnotu a potvrďte obvyklý přestavbový postup.`;
  input.focus();return false;
 });
 $('cad-feature-select-status').textContent=started?'Klikněte na parametrickou plochu CAD nebo odpovídající bod registrovaného skenu.':'Tento náhled nemá bezpečnou vazbu plochy na upravitelný parametr.';
};
$('continue-candidate').onclick=()=>run(async()=>{
 const id=$('candidate-list').value;if(!id)throw Error('Vyberte model k další úpravě.');
 await useCandidateForCleaning(id);
});
$('load-candidate').onclick=()=>run(async()=>{
 const id=$('candidate-list').value;if(!id)throw Error('Vyberte rodičovský model.');
 const model=await api(`/projects/${state.project.id}/cad/candidates/${id}`);
 model.validation=await api(`/projects/${state.project.id}/cad/candidates/${id}/validate`,'GET',null,false,30_000);
 model.result_assessment=model.validation?.result_assessment??null;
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
 const updated=await api(`/projects/${state.project.id}/cad/candidates/${result.candidate_id}`);
 updated.validation=await api(`/projects/${state.project.id}/cad/candidates/${result.candidate_id}/validate`,'GET',null,false,30_000);
 updated.result_assessment=updated.validation?.result_assessment??null;
 renderCandidate(updated);
 report('Nový CAD model '+result.candidate_id+' vytvořen; původní '+parent+' zachován.');
});
if($('candidate-confirm'))$('candidate-confirm').onclick=()=>run(async()=>{
 const candidate=state.candidate,assessment=candidate?.result_assessment;
 if(!candidate?.candidate_id||!assessment||assessment.geometry_status!=='VALID_BREP'||assessment.validation_status!=='VALID'||assessment.transport_status!=='STEP_ROUNDTRIP_VALID')
  throw Error('Potvrdit lze jen kandidáta s ověřeným BREP a platnou STEP kontrolou.');
 const response=await api(`/projects/${state.project.id}/cad/candidates/${candidate.candidate_id}/confirm`,'POST',{
  expected_revision:revision(),candidate_sha256:assessment.candidate_sha256});
 updateRevision(response.revision);
 candidate.validation={...(candidate.validation||{}),...response};
 candidate.result_assessment=response.result_assessment;
 renderCandidate(candidate);
 report('Uživatel potvrdil přesný hash ověřeného BREP kandidáta.');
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
 const editable=new Set(parameterKeys(state.candidate?.cad_ir?.family||''));
 const hasEditableBinding=cid===state.candidate?.candidate_id&&Array.isArray(data.display_face_bindings)&&data.display_face_bindings.some(binding=>binding&&editable.has(binding.parameter_key)&&state.candidate.cad_ir.parameters?.[binding.parameter_key]);
 $('cad-feature-select').disabled=!hasEditableBinding;
 $('cad-feature-select-status').textContent=hasEditableBinding?'Lze vybrat plochu s jednoznačnou vazbou na parametr.':'Tento model nemá načtenou jednoznačnou vazbu plochy na upravitelný parametr.';
 renderCadFeatureTree(data,cid);
 report('3D CAD náhled modelu '+cid+' načten.');
});
if($('cad-dxf-export'))$('cad-dxf-export').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vyberte nejprve projekt.');
 const cid=state.candidate?.candidate_id||$('candidate-list').value;
 if(!cid)throw Error('Vyberte nejprve CAD model.');
 const res=await fetch(`/api/v1/projects/${state.project.id}/cad/candidates/${cid}/dxf`,{credentials:'same-origin'});
 if(!res.ok)throw Error('Chyba při exportu DXF: '+res.status);
 const blob=await res.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download=`project-${state.project.id}-model.dxf`;a.click();URL.revokeObjectURL(url);
 report('2D DXF výkres úspěšně exportován.');
});
if($('metrology-cert-view'))$('metrology-cert-view').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vyberte nejprve projekt.');
 const w=window.open(`/api/v1/projects/${encodeURIComponent(state.project.id)}/metrology/certificate`,'_blank');
 if(!w)throw Error('Pro otevření protokolu povolte nové okno.');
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
 const res=await api(`/projects/${state.project.id}/constraints`,'POST',{type,target,operator,value,description,expected_revision:revision()});
 updateRevision(res.revision);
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
 $('terminal-status').className='status terminal-status is-connecting';
 termWs=new WebSocket(url);
 termWs.onopen=()=>{
  $('terminal-status').textContent='Připojeno';
  $('terminal-status').className='status terminal-status is-connected';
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
  $('terminal-status').className='status terminal-status';
  $('terminal-connect-btn').textContent='Připojit terminál';
  termWs=null;
 };
 termWs.onerror=()=>{
  $('terminal-status').textContent='Chyba připojení';
  $('terminal-status').className='status terminal-status is-error';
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
   if(i===n) node.setAttribute('aria-current','step'); else node.removeAttribute('aria-current');
  }
  if (view) {
   view.hidden = i !== n;
  }
 }
 const badges = {
  1: 'Krok 1 / 4: Import',
  2: 'Krok 2 / 4: Příprava',
  3: 'Krok 3 / 4: Rekonstrukce',
  4: 'Krok 4 / 4: Kontrola a export'
 };
 if ($('wizard-badge')) $('wizard-badge').textContent = badges[n] || `Krok ${n} / 4`;
}
window.jumpToWizardStep = (n) => {
 if (n === 1) setWizardStep(1);
 else if (n === 2 && state.asset) setWizardStep(2);
 else if (n === 4 && state.candidate) setWizardStep(4);
};
for (const step of [1, 2]) {
 const node = $(`step-node-${step}`);
 if (node) node.addEventListener('click', () => window.jumpToWizardStep(step));
}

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
 const generation=++savedProjectGeneration;
 let projectGeneration=projectSelectionGeneration;
 let projectId=state.project?.id||null;
 let expectedRevision=projectId?state.project.revision:0;
 const stillSelected=()=>generation===savedProjectGeneration&&
  projectSelectionGeneration===projectGeneration&&
  (projectId?state.project?.id===projectId:!state.project?.id);
 document.querySelectorAll('.scale-preset-btn').forEach(btn => {
  btn.classList.remove('is-selected');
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
   $('wizard-upload-progress').hidden = false;
   $('wizard-upload-filename').textContent = `Nahrávám: ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
   $('wizard-upload-bar').removeAttribute('value');
   $('wizard-upload-percent').textContent = 'Přenos…';
  }

  // Auto-create project if none exists
  if (!state.project) {
   const projName = 'Projekt ' + file.name.replace(/\.[^/.]+$/, '');
   const created=await api('/projects', 'POST', { name: projName });
   if(!stillSelected())return;
    state.project=created;syncWorkspaceVisibility();projectId=created.id;expectedRevision=created.revision||0;
   projectSelectionGeneration++;
   projectGeneration=projectSelectionGeneration;
   updateRevision(expectedRevision);
   $('project').textContent = `${created.name} · revize ${expectedRevision}`;
  }

  const data = await file.arrayBuffer();
  if(!stillSelected())return;
  const assetDoc = await api(
   `/projects/${projectId}/upload?expected_revision=${expectedRevision}&filename=${encodeURIComponent(file.name)}`,
   'POST',
   data,
   true,
  );
  if(!stillSelected())return;
  updateRevision(assetDoc.revision);
  selectAsset(assetDoc);
  if($('wizard-reference-photos')){await refreshReferencePhotos();if(!stillSelected())return;}
  const metadataScaleDetected = !!(assetDoc.calibrated && assetDoc.unit_metadata);

  if ($('wizard-upload-bar')) {
   $('wizard-upload-bar').value = 100;
   $('wizard-upload-percent').textContent = '100%';
  }

  // Load 3D preview
  report(`Načítám 3D náhled mračna bodů...`);
  let extentsStr = '—';
  try {
   const pv = await api(`/projects/${projectId}/assets/${assetDoc.asset_id}/preview?max_points=3500`);
   if(!stillSelected())return;
   window.scan2cadViewer?.setPreview(pv);
   if (pv.bounds && pv.bounds.extents) {
   extentsStr = pv.bounds.extents.map(x => Number(x).toFixed(1)).join(' × ') + (pv.units === 'mm' ? ' mm' : ' (jednotky zdroje)');
   }
  } catch (e) {
   console.warn('Preview error:', e);
  }
  if(!stillSelected())return;

  if ($('wizard-stat-name')) $('wizard-stat-name').textContent = `Sken: ${file.name}`;
  if ($('wizard-stat-details')) {
   const unitEvidence = metadataScaleDetected ? ` · Jednotky ${assetDoc.unit_metadata.unit} jsou uvedeny v hlavičce souboru` : '';
   const intake=assetDoc.intake_metadata||{};
   const triangles=intake.triangle_count_status==='AVAILABLE'?`${intake.triangle_count.toLocaleString()} trojúhelníků`:'počet trojúhelníků nezjištěn';
   const size=Number.isFinite(intake.file_size_bytes)?`${intake.file_size_bytes.toLocaleString()} B`:'velikost nezjištěna';
   const units=intake.units||'UNKNOWN';
   const trustWarning=Array.isArray(intake.warnings)&&intake.warnings.length?' · metadata souboru jsou orientační':'';
   $('wizard-stat-details').textContent = `Typ ${intake.file_type||file.name.split('.').pop().toUpperCase()} · Bodů: ${(assetDoc.point_count || 0).toLocaleString()} · ${triangles} · ${size} · jednotky ${units}${trustWarning} · Orientační rozměry: ${extentsStr}${unitEvidence}`;
  }

  setTimeout(() => {
   if(!stillSelected()||state.asset?.asset_id!==assetDoc.asset_id)return;
   if ($('wizard-upload-progress')) $('wizard-upload-progress').hidden = true;
   setWizardStep(2);
   if (metadataScaleDetected) {
    report(`Jednotky ${assetDoc.unit_metadata.unit} jsou uvedeny v souboru. Připravuji CAD kandidáta…`);
    updateWizardRunAvailability();
    $('wizard-run-btn')?.click();
   }
  }, 400);
 },stillSelected);
}

function renderMultiscanAdjustmentControls(proposal) {
 const host=$('wizard-multiscan-adjust-controls');
 host.replaceChildren();
 const sources=Array.isArray(proposal.sources)?proposal.sources:[];
 const unresolved=new Set(Array.isArray(proposal.unresolved_asset_ids)?proposal.unresolved_asset_ids:[]);
 const unit=proposal.preview?.units==='mm'?'mm':'jednotek skenu';
 for(const source of sources.slice(1)){
  const fieldset=document.createElement('fieldset');fieldset.className='multiscan-adjust-fieldset';fieldset.dataset.assetId=source.asset_id||'';
  const legend=document.createElement('legend');legend.textContent=source.original_name||'Další sken';fieldset.append(legend);
  if(unresolved.has(source.asset_id)){
   const acceptLabel=document.createElement('label');acceptLabel.className='multiscan-accept-label';
   const accept=document.createElement('input');accept.type='checkbox';accept.dataset.acceptCurrent='true';
   acceptLabel.append(accept,document.createTextNode('Ponechat navrženou polohu tohoto skenu'));
   fieldset.append(acceptLabel);
  }
  const reset=document.createElement('button');reset.type='button';reset.textContent='Obnovit navrženou polohu';
  reset.dataset.resetMultiscanAsset=source.asset_id||'';fieldset.append(reset);
  const grid=document.createElement('div');grid.className='multiscan-adjust-grid';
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
 if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
 const workflowId=proposal.workflow_id||proposal.id;
 if(!workflowId)throw Error('Chybí identifikace návrhu zarovnání.');
 const previous=state.multiscan;
 const baselinePreview=proposal.initial_preview||previous?.baselinePreview||proposal.preview;
 window.scan2cadViewer?.setPreview(proposal.preview);
 state.multiscan={workflowId,revision:proposal.revision,sources:proposal.sources||[],proposal,baselinePreview,showingBaseline:false};
 const sources=Array.isArray(proposal.sources)?proposal.sources:[];
 const names=new Map(sources.map(item=>[item.asset_id,item.original_name]));
 const pairs=Array.isArray(proposal.pairwise)?proposal.pairwise:[];
 const pairText=pairs.map(item=>{
  const overlap=Number.isFinite(item.overlap_fraction)?`${Math.round(item.overlap_fraction*100)} % překryv`:'překryv nezměřen';
  const rms=Number.isFinite(item.rms_mm_estimate)?`${item.rms_mm_estimate.toFixed(2)} mm odchylka (odhad)`:
   Number.isFinite(item.rms_source_units_estimate)?`${item.rms_source_units_estimate.toFixed(3)} jednotek skenu odchylka (odhad)`:'odchylka neurčena';
  const state=item.status==='ALIGNED'?'návrh automatického zarovnání':'nejisté zarovnání';
  const limits=item.limits||{};
  const method=item.method==='PCA_INITIALIZED_MUTUAL_NEAREST_NEIGHBOR_ICP'?'PCA + vzájemné nejbližší body + ICP':'metoda nezjištěna';
  const limitText=Number.isFinite(limits.minimum_overlap_fraction)&&Number.isFinite(limits.maximum_rms_fraction_of_pair_diagonal)
   ?`mez: překryv ≥ ${Math.round(limits.minimum_overlap_fraction*100)} %, RMS ≤ ${(limits.maximum_rms_fraction_of_pair_diagonal*100).toFixed(1)} % úhlopříčky dvojice`:'mez registrace neuvedena';
  return `${names.get(item.reference_asset_id)||'Sken'} ↔ ${names.get(item.moving_asset_id)||'Sken'}: ${state}, ${overlap}, ${rms}; ${method}; ${limitText}`;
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
 const compare=$('wizard-multiscan-preview-toggle');
 compare.hidden=!baselinePreview||proposal.alignment_state!=='USER_ADJUSTED';
 compare.textContent='Porovnat s polohou před úpravou';
 $('wizard-multiscan-confirm').disabled=needsUserInput;
 $('wizard-multiscan-review').hidden=false;
 if($('wizard-upload-bar'))$('wizard-upload-bar').value=100;
 if($('wizard-upload-percent'))$('wizard-upload-percent').textContent='100%';
 report(needsUserInput?'Zarovnání je nejisté. Dolaďte polohy nebo přidejte překrývající se sken; sloučení zatím není povoleno.':
  'Zkontrolujte náhled. Potvrzení vytvoří nový zdroj; při ověřeném měřítku a povrchové síti připraví i první návrh CAD. Původní skeny zůstávají uložené.');
}

function uploadScanFiles(files) {
 if (files.length > 1) return uploadMultipleScans(files);
 if (files.length === 1) return uploadScanFile(files[0]);
}

async function refreshPendingMultiscanReview(current,projectId){
 const [saved,preview,initial]=await Promise.all([
  api(`/projects/${projectId}/multiscan/${current.workflowId}`),
  api(`/projects/${projectId}/multiscan/${current.workflowId}/preview`),
  api(`/projects/${projectId}/multiscan/${current.workflowId}/preview?mode=initial`),
 ]);
 if(saved.status!=='REVIEW_REQUIRED'||preview.status!=='REVIEW_REQUIRED'||
    !preview.preview||!initial.preview||!Number.isInteger(preview.revision))
  throw Error('Aktuální náhled zarovnání se nepodařilo obnovit.');
 renderMultiscanReview({...saved,...preview,initial_preview:initial.preview,workflow_id:current.workflowId});
}

async function resetMultiscanSource(assetId){
 const current=state.multiscan,projectId=state.project?.id;
 if(!current||!projectId)throw Error('Návrh zarovnání už není dostupný.');
 if(revision()!==current.revision)throw Error('Projekt se změnil. Načtěte čekající návrh znovu před obnovením polohy.');
 const result=await api(`/projects/${projectId}/multiscan/${current.workflowId}/adjust`,'POST',{
  expected_revision:current.revision,asset_id:assetId,reset_to_proposal:true,
 });
 if(result.status==='REFUSED'||!Number.isInteger(result.revision))throw Error(result.error||'Server polohu neobnovil.');
 updateRevision(result.revision);
 renderMultiscanReview({...current.proposal,...result,sources:current.sources,
  pairwise:current.proposal.pairwise,workflow_id:current.workflowId});
}

document.addEventListener('click',event=>{
 const reset=event.target.closest('[data-reset-multiscan-asset]');
 if(reset)run(()=>resetMultiscanSource(reset.dataset.resetMultiscanAsset));
});

if($('wizard-multiscan-preview-toggle'))$('wizard-multiscan-preview-toggle').onclick=()=>{
 const current=state.multiscan;if(!current)return;
 current.showingBaseline=!current.showingBaseline;
 window.scan2cadViewer?.setPreview(current.showingBaseline?current.baselinePreview:current.proposal.preview);
 $('wizard-multiscan-preview-toggle').textContent=current.showingBaseline
  ?'Zobrazit polohu po úpravě':'Porovnat s polohou před úpravou';
};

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
   report('Část úprav se uložila a náhled byl obnoven. Zkontrolujte jej a zbývající změny zadejte znovu.');
   return;
  }
  throw error;
 }finally{button.disabled=requiresReload;}
});

const confirmedMultiscanScale = window.Scan2CADMultiscanReview.confirmedCommonScanScale;

async function showCandidateResult(recDoc, reportMessage) {
 const operation={projectId:state.project?.id,projectGeneration:projectSelectionGeneration,
  candidateGeneration:candidateSelectionGeneration,candidateId:recDoc.candidate_id||null};
 const stillSelected=()=>state.project?.id===operation.projectId&&
  projectSelectionGeneration===operation.projectGeneration&&
  candidateSelectionGeneration===operation.candidateGeneration;
 if(!operation.projectId||!stillSelected())return;
 updateRevision(recDoc.revision);
 state.candidate=recDoc;
 if(recDoc.candidate_id)renderCandidate(recDoc);
 if(recDoc.artifacts)showDownloads(recDoc.artifacts);
 renderWizardDownloads(recDoc);
 await refreshCandidates();
 if(!stillSelected())return;
 if ($('chk-ransac')) $('chk-ransac').className = recDoc.primitives||recDoc.primitives_detected_count!=null?'done':'';
 if ($('chk-sdf')) $('chk-sdf').className = recDoc.candidate_id?'done':'';
 if ($('chk-vision')) $('chk-vision').className = $('wizard-design-intent')?.checked?'done':'';
 if ($('chk-brep')) $('chk-brep').className = recDoc.validation?'done':'';
 if ($('chk-metrology')) $('chk-metrology').className = recDoc.metrology?'done':'';
 if (recDoc.candidate_id) {
  try {
   const cadPv = await api(`/projects/${operation.projectId}/cad/candidates/${encodeURIComponent(operation.candidateId)}/preview`);
   if(!stillSelected())return;
   window.scan2cadViewer?.setCadPreview(cadPv);
  } catch (error) { console.warn('CAD preview error:', error); }
 }
 window.scan2cadViewer?.setUnknownRegions(window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(recDoc)||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(recDoc)||[]);
 window.scan2cadViewer?.setGeometryEvidence(recDoc.validation?.geometry_evidence||null);
 const m = recDoc.metrology || {};
 const rms=Number(m.rms_deviation_mm);
 const primitiveCount=recDoc.primitives_detected_count??recDoc.primitives?.length;
 if ($('m-stat-grade')) {
  const trustedMetrology=m.calibrated === true && m.certified === true;
  $('m-stat-grade').textContent = window.Scan2CADErrorCopy?.metrologyStatusLabel(m) || 'Neověřeno';
  $('m-stat-grade').classList.toggle('is-trusted',trustedMetrology);
  $('m-stat-grade').classList.toggle('is-estimated',!trustedMetrology&&Number.isFinite(rms));
  $('m-stat-grade').classList.toggle('is-unknown',!trustedMetrology&&!Number.isFinite(rms));
 }
 if ($('m-stat-rms')) $('m-stat-rms').textContent = Number.isFinite(rms) ? `${rms.toFixed(3)} mm` : 'Nezměřeno';
 if ($('m-stat-volume')) $('m-stat-volume').textContent = recDoc.validation?.volume_mm3 != null ? `${Math.round(recDoc.validation.volume_mm3).toLocaleString()} mm³` : '—';
 if ($('m-stat-prims')) $('m-stat-prims').textContent = primitiveCount==null?'Nezjištěno':`${primitiveCount} prvků`;
 if(isOpenSurfaceCandidate(recDoc)){
  if($('cad-dxf-export'))$('cad-dxf-export').disabled=true;
  if($('metrology-cert-view'))$('metrology-cert-view').disabled=true;
 }
 setWizardResultCopy(recDoc);
 renderWizardDownloads(recDoc);
 await refreshCandidates();
 if(!stillSelected())return;
 if(recDoc.candidate_id)$('candidate-list').value=recDoc.candidate_id;
 setWizardStep(4);
 report(reportMessage);
}

async function uploadMultipleScans(files) {
 savedProjectGeneration++;
 const projectGeneration=projectSelectionGeneration;
 let projectId=state.project?.id||null;
 let uploadRevision=revision();
 const confirmedShareScale=$('wizard-multiscan-scale-confirm')?.checked===true;
 const stillSelected=()=>projectSelectionGeneration===projectGeneration&&
  (!projectId||state.project?.id===projectId);
 const review=$('wizard-multiscan-review');
 if(review)review.hidden=true;
 run(async()=>{
  if(!files.length)return;
  let serverVersion;
  try{serverVersion=await api('/version')}catch(error){
   if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
   report(error?.status===404?'Běžící server nepodporuje zarovnání více skenů. Skeny nebyly nahrány; spusťte aktuální verzi Scan2CAD.'
    :'Nelze ověřit verzi serveru. Skeny nebyly nahrány; spusťte Scan2CAD znovu a zkuste to ještě jednou.');
   return;
  }
  if(serverVersion.capabilities?.multiscan_registration!==true){
   if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
   report('Běžící Scan2CAD neumí zarovnat více skenů. Skeny nebyly nahrány; spusťte aktuální verzi aplikace.');
   return;
  }
  if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=false;
  if(!state.project){
   const name='Projekt '+files[0].name.replace(/\.[^/.]+$/,'');
   const created=await api('/projects','POST',{name});
   if(projectSelectionGeneration!==projectGeneration)return;
   projectId=created.id;uploadRevision=created.revision||0;
    state.project=created;syncWorkspaceVisibility();updateRevision(uploadRevision);
   $('project').textContent=`${created.name} · revize ${uploadRevision}`;
  }
  projectId=projectId||state.project.id;
  const existingAssets=await api(`/projects/${projectId}/assets`);
  if(!stillSelected())return;
  const existingWorkflows=await api(`/projects/${projectId}/workflows`);
  const ids=window.Scan2CADMultiscanReview.originalScanAssetIds(existingAssets,existingWorkflows);
  const previousScanIds=[...ids];
  const firstBatch=ids.length===0;
  if(ids.length+files.length>8)throw Error(`Projekt může obsahovat nejvýše 8 skenů. Už obsahuje ${ids.length}.`);
  const uploadedAssets=[];
  const describeIntake=doc=>{
   const meta=doc?.intake_metadata||{};
   const triangles=meta.triangle_count_status==='AVAILABLE'?`${meta.triangle_count} trojúhelníků`:'počet trojúhelníků nezjištěn';
   const size=Number.isFinite(meta.file_size_bytes)?`${meta.file_size_bytes} B`:'velikost neznámá';
   const points=Number.isFinite(meta.point_count)?`${meta.point_count} bodů`:'počet bodů neznámý';
   const units=meta.units||'UNKNOWN';
   const warning=Array.isArray(meta.warnings)&&meta.warnings.some(item=>String(item).includes('UNITS_NOT_DECLARED'))?' · jednotky neurčeny':'';
   return `${meta.file_type||'SCAN'} · ${size} · ${points} · ${triangles} · jednotky ${units}${warning}`;
  };
  for(let i=0;i<files.length;i++){
   const file=files[i];
   if(stillSelected()&&$('wizard-upload-filename'))$('wizard-upload-filename').textContent=`Nahrávám sken ${i+1} z ${files.length}: ${file.name}`;
   if(stillSelected()&&$('wizard-upload-percent'))$('wizard-upload-percent').textContent=`Sken ${i} z ${files.length} dokončen`;
   if(stillSelected()&&$('wizard-upload-bar'))$('wizard-upload-bar').removeAttribute('value');
   const doc=await api(`/projects/${projectId}/upload?expected_revision=${uploadRevision}&filename=${encodeURIComponent(file.name)}`,
                      'POST',await file.arrayBuffer(),true);
   uploadRevision=doc.revision;
   if(stillSelected()&&$('wizard-upload-bar'))$('wizard-upload-bar').value=Math.round((i+1)/files.length*100);
   if(stillSelected()&&$('wizard-upload-percent'))$('wizard-upload-percent').textContent=`Sken ${i+1} z ${files.length} dokončen`;
   if(stillSelected())updateRevision(doc.revision);
   ids.push(doc.asset_id);uploadedAssets.push(doc);
   if(stillSelected()&&!$('asset-list').querySelector(`option[value="${doc.asset_id}"]`))$('asset-list').add(new Option(doc.original_name,doc.asset_id));
  }
  const allAssets=[...existingAssets,...uploadedAssets];
  let sharedScaleMessage='';
  const shareScale=$('wizard-multiscan-scale-confirm');
  if(firstBatch){
   if(stillSelected()&&shareScale)shareScale.checked=false;
   sharedScaleMessage='Pro první skeny není uložené měřítko, proto každý sken potvrďte samostatně.';
  }else if(confirmedShareScale){
   const sourceAssetId=previousScanIds.find(id=>allAssets.some(asset=>
    asset.asset_id===id&&asset.source_kind==='SCAN'&&asset.calibrated===true));
   const commonScale=sourceAssetId
    ?confirmedMultiscanScale(allAssets,previousScanIds,sourceAssetId):null;
   const targetAssetIds=uploadedAssets.filter(asset=>asset.calibrated!==true).map(asset=>asset.asset_id);
   if(commonScale&&targetAssetIds.length){
    const result=await api(`/projects/${projectId}/calibrate/shared`,'POST',{
     expected_revision:uploadRevision,source_asset_id:commonScale.source_asset_id,
     target_asset_ids:targetAssetIds,user_confirmed:true,
     confirmation_method:'USER_CONFIRMED_SAME_SCALE_AS',
    });
    if(!Number.isInteger(result.revision)||result.method!=='USER_CONFIRMED_SAME_SCALE_AS')
     throw Error('Společné měřítko se nepodařilo bezpečně potvrdit. Nové skeny zůstaly uložené bez převzaté kalibrace.');
    uploadRevision=result.revision;
    if(stillSelected())updateRevision(result.revision);
    for(const asset of allAssets.filter(item=>targetAssetIds.includes(item.asset_id))){
     asset.calibrated=true;asset.scale_mm_per_source_unit=result.scale_mm_per_source_unit;
     asset.scale_reference_id=result.reference_id;
    }
    sharedScaleMessage=`Měřítko nových skenů převzato z potvrzeného skenu ${sourceAssetId}.`;
   }else if(!commonScale){
    sharedScaleMessage='Společné měřítko nelze bezpečně ověřit; nové skeny potvrďte každý zvlášť.';
   }else{
    sharedScaleMessage='Nové skeny už mají měřítko zapsané v souboru; další potvrzení nebylo potřeba.';
   }
   if(stillSelected())shareScale.checked=false;
  }
  if(!stillSelected())return;
  state.pendingMultiscanAssetIds=[...ids];
  state.pendingMultiscanCalibratedIds=new Set(ids.filter(id=>allAssets.some(asset=>asset.asset_id===id&&asset.calibrated)));
  const firstNeedsCalibration=ids.find(id=>!state.pendingMultiscanCalibratedIds.has(id));
  const selectedAsset=allAssets.find(asset=>asset.asset_id===(firstNeedsCalibration||ids[0]));
  if(selectedAsset){selectAsset(selectedAsset);$('asset-list').value=selectedAsset.asset_id;}
  if(firstBatch){
   const preview=await api(`/projects/${projectId}/assets/${uploadedAssets[0].asset_id}/preview?max_points=5000`);
   if(!stillSelected())return;
   window.scan2cadViewer?.setPreview(preview);
   $('wizard-run-btn')?.querySelector('span')&&($('wizard-run-btn').querySelector('span').textContent='Zarovnat skeny');
   setWizardStep(2);updateWizardRunAvailability();
   if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
   const intake=uploadedAssets.map((doc,index)=>`${index+1}. ${describeIntake(doc)}`).join('\n');
   report(`Nahrány ${files.length} skeny.\n${intake}\n${sharedScaleMessage} Zvolte jejich jednotky; potom porovnáme překryv a nejisté oblasti.`);
   return;
  }
  setWizardStep(2);updateWizardRunAvailability();
  if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
  report(`Přidáno ${files.length} skeny. ${sharedScaleMessage||'Každý nový sken kalibrujte samostatně.'} Dosavadní kalibrace zůstaly uložené.`);
 },stillSelected);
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
   await startReconstructionJob({
   expected_revision:revision(),asset_id:asset.asset_id,user_confirmed:true,
   enable_design_intent:$('wizard-design-intent')?.checked||false,
   },'První návrh z více skenů je připraven. Zkontrolujte náhled, neznámé plochy a stav geometrie.');
 }else if(readiness==='SCALE_REQUIRED'){
  report('Zarovnání je potvrzené. Před návrhem CAD ještě potvrďte měřítko; původní skeny zůstaly zachované.');
 }else if(readiness==='SURFACE_MESH_REQUIRED'){
  report('Zarovnání je potvrzené. Pro automatický návrh nahrajte všechny pohledy jako povrchovou síť STL, OBJ nebo PLY.');
 }else{
  throw Error('Server nepotvrdil neměnný sloučený sken. Načtěte projekt a zkontrolujte stav.');
 }
});
if($('wizard-multiscan-cancel'))$('wizard-multiscan-cancel').onclick=()=>run(async()=>{
 const current=state.multiscan;if(!current||!state.project)throw Error('Návrh zarovnání už není dostupný.');
 if(revision()!==current.revision)throw Error('Projekt se od kontroly změnil. Načtěte návrh znovu před zrušením.');
 const result=await api(`/projects/${state.project.id}/multiscan/${current.workflowId}/confirm`,'POST',
                       {expected_revision:current.revision,confirmed:false});
 if(result.status!=='CANCELLED')throw Error('Server nepotvrdil zrušení návrhu zarovnání.');
 updateRevision(result.revision);
 $('wizard-multiscan-review').hidden=true;state.multiscan=null;window.scan2cadViewer?.clear();
 report('Návrh zarovnání zrušen. Původní skeny zůstaly v projektu.');
});
if($('wizard-multiscan-close'))$('wizard-multiscan-close').onclick=()=>{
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
  b.classList.remove('is-selected');
   b.setAttribute('aria-pressed', 'false');
  });
  btn.classList.add('is-selected');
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
  btn.classList.remove('is-selected');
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
  state.smartReconstructionAvailable=server.capabilities?.smart_reconstruction===true;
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
  if(server.capabilities?.multiscan_registration===true){
   notice.hidden=true;
   if(!state.project)report('Aplikace připravena. Vyberte sken nebo projekt.');
   updateWizardRunAvailability();
   return;
  }
  notice.textContent='Tento server neumí spojit více skenů. Jeden sken můžete nahrát běžně; při výběru více souborů se nahrávání zastaví.';
  report('Server nepodporuje zarovnání více skenů. Jeden sken lze nahrát běžně.');
 }catch(_error){
  state.cadReconstructionAvailable=null;
  state.smartReconstructionAvailable=null;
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
 Object.keys(reconstructionStageLabels).forEach(stage=>$(`reconstruction-step-${stage}`)?.classList.remove('active','done'));
 if($('wizard-reconstruction-progress'))$('wizard-reconstruction-progress').value=0;
 if($('wizard-reconstruction-skeleton'))$('wizard-reconstruction-skeleton').hidden=true;
 ['pause','resume','cancel'].forEach(action=>{
  const button=$(`wizard-reconstruction-${action}`);if(button){button.hidden=true;button.disabled=false;}
 });
 if($('wizard-reconstruction-status'))$('wizard-reconstruction-status').textContent='Připravuji požadavek na server.';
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
   if(!state.asset.calibrated&&!calibrated.has(state.asset.asset_id)){
    const selectedPreset=document.querySelector('.scale-preset-btn[aria-pressed="true"]');
    const result=await api(`/projects/${state.project.id}/calibrate`,'POST',{
     expected_revision:revision(),asset_id:state.asset.asset_id,
     scale_mm_per_source_unit:scale,reference_id:reference,user_confirmed:true,
     source_coordinate_unit:({mm:'mm',cm:'cm',m:'m',in:'inch'}[selectedPreset?.dataset.unit]||'unknown'),
    });
    if(!Number.isInteger(result.revision))throw Error('Měřítko se nepodařilo uložit. Původní skeny zůstaly zachované.');
    updateRevision(result.revision);calibrated.add(state.asset.asset_id);state.asset.calibrated=true;
   }
   const remaining=state.pendingMultiscanAssetIds.filter(assetId=>!calibrated.has(assetId));
   if(remaining.length){
    const assets=await api(`/projects/${state.project.id}/assets`);
    const next=assets.find(asset=>asset.asset_id===remaining[0]);
    if(next){$('asset-list').value=next.asset_id;selectAsset(next);}
    report(`${state.pendingMultiscanAssetIds.length-remaining.length} z ${state.pendingMultiscanAssetIds.length} skenů má kalibraci. Vyberte každý zbývající sken a nastavte jeho vlastní jednotky nebo měřítko.`);
    return;
   }
   report(`Všech ${state.pendingMultiscanAssetIds.length} skenů má samostatnou kalibraci. Počítám jejich překryv…`);
   const proposal=await api(`/projects/${state.project.id}/multiscan/propose`,'POST',{
    expected_revision:revision(),asset_ids:[...state.pendingMultiscanAssetIds],
   });
   if(Number.isInteger(proposal.revision))updateRevision(proposal.revision);
   if(proposal.status!=='REVIEW_REQUIRED'){
    const reasons={CALIBRATION_MISSING:'Každý sken musí mít vlastní potvrzenou kalibraci.',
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
  resetWizardProgress();
  if($('chk-pc'))$('chk-pc').classList.add('active');
  if($('wizard-reconstruction-status'))$('wizard-reconstruction-status').textContent='Kontroluji sken a měřítko.';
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
   const recDoc = await startReconstructionJob({
   expected_revision: revision(),
   asset_id: state.asset.asset_id,
   user_confirmed: true,
   enable_design_intent: $('wizard-design-intent')?.checked||false,
   },'Rekonstrukce skončila. Před použitím ověřte stav geometrie a dostupné metrologické výsledky.');
   if(!recDoc)return;
  if($('chk-ransac'))$('chk-ransac').classList.remove('active');
  if($('chk-ransac'))$('chk-ransac').classList.add('done');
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
 if($('wizard-open-surface-help'))$('wizard-open-surface-help').hidden=copy.state!=='open_surface';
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
 const scriptArt = arts['model.mesh.py'] || arts['model.py'];

 const items = [
  {
   icon: '📐',
   title: isOpenSurfaceCandidate(recDoc) ? 'Otevřený povrch (STEP)' : 'CAD model (STEP)',
   desc: isOpenSurfaceCandidate(recDoc) ? 'Povrch není uzavřené těleso; chybějící místa zůstávají neznámá.' : 'Hlavní soubor pro otevření a další úpravy v CAD aplikaci.',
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
   url: `/api/v1/projects/${pid}/cad/candidates/${cid}/dxf`,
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
   title: arts['model.mesh.py'] ? 'Načtení sítě Python (.py)' : 'CadQuery Skript (.py)',
   desc: arts['model.mesh.py'] ? 'Načte tessellovanou síť; neobsahuje parametrickou historii.' : isOpenSurfaceCandidate(recDoc) ? 'Ukázka načtení STEP v CadQuery; nejde o parametrický model.' : 'Python soubor uložený u tohoto kandidáta.',
   url: scriptArt ? `/api/v1/projects/${pid}/artifacts/${scriptArt.id}` : '',
   sha256: scriptArt?.sha256,
   integrityRequired: Boolean(scriptArt),
   filename: arts['model.mesh.py'] ? 'model.mesh.py' : 'model.py',
  },
 ];

 for (const it of items) {
  if (!it.url) continue;
  if (isOpenSurfaceCandidate(recDoc)&&it.title==='2D DXF Výkres (.dxf)') continue;
  const card = document.createElement('button');
  card.type = 'button';
  card.className = 'dl-card';
  card.setAttribute('aria-label', it.title);
  if (it.primary) {
   card.classList.add('is-primary');
  }
  const icon = document.createElement('div');
  icon.className = 'dl-icon';
  icon.textContent = it.icon;
  const content = document.createElement('div');
  const title = document.createElement('div');
  title.className = 'dl-title';
  title.textContent = it.title;
  const description = document.createElement('div');
  description.className = 'dl-desc';
  description.textContent = it.desc;
  content.append(title, description);
  card.append(icon, content);
  card.onclick = () => downloadFileFromUrl(it.url, it.filename, it.sha256, it.integrityRequired);
  grid.appendChild(card);
 }
 updateProExportHub(recDoc);
}

function updateProExportHub(recDoc){
 const hub=$('pro-export-hub');
 if(!hub||!recDoc)return;
 const generation=++exportHubGeneration;
 hub.hidden=false;
 const pid=state.project?.id;
 const arts=recDoc.artifacts||{};
 let ext='—',volStr='—';
 const bounds=recDoc.validation?.bounds||recDoc.cad_ir?.bounds;
 if(bounds&&Array.isArray(bounds.min)&&Array.isArray(bounds.max)){
  const dx=Math.abs(bounds.max[0]-bounds.min[0]);
  const dy=Math.abs(bounds.max[1]-bounds.min[1]);
  const dz=Math.abs(bounds.max[2]-bounds.min[2]);
  ext=`${dx.toFixed(1)} × ${dy.toFixed(1)} × ${dz.toFixed(1)} mm`;
 }
 const measuredVolumeMm3=Number(recDoc.validation?.volume_mm3);
 if(recDoc.validation?.status==='VALID'&&Number.isFinite(measuredVolumeMm3)&&measuredVolumeMm3>0){
  volStr=`${(measuredVolumeMm3/1000).toFixed(2)} cm³`;
 }
 if($('metric-extents'))$('metric-extents').textContent=ext;
 if($('metric-volume'))$('metric-volume').textContent=volStr;
 if($('metric-mass'))$('metric-mass').textContent='Materiál nezvolen';
 const dfmBadge=$('metric-dfm-badge');
 const overhangEl=$('metric-overhangs');
 if(isOpenSurfaceCandidate(recDoc)){
  if(dfmBadge){dfmBadge.textContent='POVRCH: OTEVŘENÝ';dfmBadge.className='metric-badge metric-badge-warn';}
  if(overhangEl)overhangEl.textContent='Vyžaduje kontrolu';
 }else{
  if(dfmBadge){dfmBadge.textContent='DFM: NEVYHODNOCENO';dfmBadge.className='metric-badge metric-badge-warn';}
  if(overhangEl)overhangEl.textContent='Nevyhodnoceno';
 }
 if($('hub-export-step')){
  const stepArt=arts['model.step'];
  $('hub-export-step').disabled=!stepArt;
  $('hub-export-step').onclick=()=>{
   if(stepArt&&pid)downloadFileFromUrl(`/api/v1/projects/${pid}/artifacts/${stepArt.id}`,'model.step',stepArt.sha256,true);
  };
 }
 if($('hub-export-stl')){
  const stlArt=arts['model.stl'];
  $('hub-export-stl').disabled=!stlArt;
  $('hub-export-stl').onclick=()=>{
   if(stlArt&&pid)downloadFileFromUrl(`/api/v1/projects/${pid}/artifacts/${stlArt.id}`,'model.stl',stlArt.sha256,true);
  };
 }
 if($('hub-export-dxf')){
  $('hub-export-dxf').disabled=isOpenSurfaceCandidate(recDoc);
  $('hub-export-dxf').onclick=()=>{
   if(pid&&recDoc.candidate_id)downloadFileFromUrl(`/api/v1/projects/${pid}/cad/candidates/${recDoc.candidate_id}/dxf`,'model.dxf');
  };
 }
 if($('hub-export-script')){
  const pyArt=arts['model.mesh.py']||arts['model.py'];
  const scriptFilename=arts['model.mesh.py']?'model.mesh.py':'model.py';
   const meshLoader=Boolean(arts['model.mesh.py']);
   const compileButton=$('hub-compile-script');
   if(compileButton){
    compileButton.disabled=!pyArt||meshLoader;
    compileButton.title=meshLoader
     ?'Tento artefakt pouze načítá síť; nelze jej znovu spustit jako CAD konstrukci.'
     :'Spustit podporovaný CAD skript a vytvořit kandidáta.';
   }
   const editor=$('hub-code-editor');
   if(editor)editor.placeholder=meshLoader
    ?'# Tento artefakt načítá trojúhelníkovou síť; nejde o parametrický CAD model.'
    :'# Python artefakt kandidáta se načte zde.';
  $('hub-export-script').disabled=!pyArt;
  $('hub-export-script').onclick=()=>{
   if(pyArt&&pid)downloadFileFromUrl(`/api/v1/projects/${pid}/artifacts/${pyArt.id}`,scriptFilename,pyArt.sha256,true);
  };
 }
 if($('hub-copy-script')){
  const pyArt=arts['model.mesh.py']||arts['model.py'];
  $('hub-copy-script').disabled=!pyArt;
  if(!pyArt&&$('hub-code-editor')){
   $('hub-code-editor').value='';$('hub-code-editor').dataset.candidateId=recDoc.candidate_id||'';
  }
  if($('hub-code-editor')&&pyArt&&pid){
   $('hub-code-editor').value='';$('hub-code-editor').dataset.candidateId=recDoc.candidate_id||'';
   fetch(`/api/v1/projects/${pid}/artifacts/${pyArt.id}`,{credentials:'same-origin'})
    .then(r=>r.ok?r.text():'')
    .then(text=>{if(text&&generation===exportHubGeneration&&state.project?.id===pid&&state.candidate?.candidate_id===recDoc.candidate_id&&$('hub-code-editor'))$('hub-code-editor').value=text})
    .catch(()=>{});
  }
  $('hub-copy-script').onclick=async()=>{
   if(!pyArt||!pid)return;
   try{
    const res=await fetch(`/api/v1/projects/${pid}/artifacts/${pyArt.id}`,{credentials:'same-origin'});
    if(!res.ok)throw Error(`HTTP ${res.status}`);
    const text=await res.text();
    await navigator.clipboard.writeText(text);
    const btn=$('hub-copy-script');
    const orig=btn.textContent;
    btn.textContent='✓ Zkopírováno!';
    setTimeout(()=>{btn.textContent=orig},2000);
    report('Python artefakt kandidáta byl zkopírován do schránky.');
   }catch(err){report(`Kopírování selhalo: ${err.message}`)}
  };
 }
}

if ($('hub-compile-script')) {
 $('hub-compile-script').onclick = () => {
  const editor = $('hub-code-editor');
  const status = $('hub-code-status');
  if (!editor || !editor.value.trim() || !state.project?.id) {
   if (status) status.textContent = 'Kód je prázdný nebo není vybrán projekt.';
   return;
  }
  if (status) status.textContent = '⚙️ Probíhá spuštění CAD skriptu v OpenCASCADE...';
  const projectId=state.project.id,expectedRevision=state.project.revision,scriptCode=editor.value;
  const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
  let candidateId=state.candidate?.candidate_id||null;
  const stillSelected=()=>state.project?.id===projectId&&
   projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration&&
   (state.candidate?.candidate_id||null)===candidateId;
  run(async () => {
   try {
    const res = await api(`/projects/${projectId}/cad/compile-script`, 'POST', {
     script_code: scriptCode,
     expected_revision: expectedRevision,
     user_confirmed: true,
    });
    if(!stillSelected())return;
    updateRevision(res.revision);
    state.candidate = {
     ...state.candidate,
     candidate_id: res.candidate_id,
     artifacts: res.artifacts,
     validation: res.validation,
    };
    candidateId=res.candidate_id;
    try {
     const cadPv = await api(`/projects/${projectId}/cad/candidates/${res.candidate_id}/preview`);
     if(stillSelected())window.scan2cadViewer?.setCadPreview(cadPv);
    } catch (e) {
     console.warn('CAD preview reload error:', e);
    }
    if(!stillSelected())return;
    renderWizardDownloads({
     candidate_id: res.candidate_id,
     artifacts: res.artifacts,
    });
    updateProExportHub({candidate_id:res.candidate_id,artifacts:res.artifacts,validation:res.validation});
    const lm = res.validation?.live_metrology;
    const devBadge = $('hub-code-deviation-badge');
    if (devBadge && lm && typeof lm.rms_deviation_mm === 'number') {
     const rms = lm.rms_deviation_mm;
     const pct = lm.inlier_percent ?? 0;
     const isPrecise = rms <= 0.05;
     const isMedium = rms <= 0.20;
     devBadge.textContent = `${isPrecise ? '🟢' : (isMedium ? '🟡' : '🔴')} RMS: ${rms.toFixed(3)} mm | Shoda: ${pct}%`;
     devBadge.className = `hub-code-deviation-badge ${isPrecise ? 'badge-precise' : (isMedium ? 'badge-medium' : 'badge-coarse')}`;
     devBadge.hidden = false;
    }
    if (status) status.textContent = `✓ Model úspěšně zkompilován a aktualizován v 3D prohlížeči (Objem: ${Math.round(res.validation?.volume_mm3 || 0)} mm³).`;
    report('⚡ CAD model byl úspěšně přeložen z kódu a aktualizován.');
   } catch (err) {
    if(!stillSelected())return;
    if (status) status.textContent = `Chyba kompilace: ${err.message}`;
    report(`Chyba kompilace kódu: ${err.message}`);
   }
  });
 };
}

if ($('hub-gdt-report')) {
 $('hub-gdt-report').onclick = () => {
  if (!state.project?.id) {
   report('Nejprve vyberte nebo vytvořte projekt.');
   return;
  }
  window.open(`/api/v1/projects/${encodeURIComponent(state.project.id)}/metrology/gdt-report`, '_blank');
 };
}

if ($('hub-ask-ai-optimize')) {
 $('hub-ask-ai-optimize').onclick = () => {
  const editor = $('hub-code-editor');
  const copilotPanel = $('wizard-copilot-panel');
  const input = $('copilot-input');
  if (!editor || !editor.value.trim()) {
   report('Nejprve vygenerujte nebo vložte kód do editoru.');
   return;
  }
  if (copilotPanel) copilotPanel.open = true;
  if (input) {
   input.value = `Zkontroluj tento Python artefakt a upozorni na jeho skutečné předpoklady a omezení: \n${editor.value.slice(0, 500)}`;
   input.focus();
  }
  report('Požadavek na konzultaci kódu byl předán AI Copilotu.');
 };
}

if ($('hub-copy-editor-script')) {
 $('hub-copy-editor-script').onclick = async () => {
  const editor = $('hub-code-editor');
  if (!editor || !editor.value) return;
  try {
   await navigator.clipboard.writeText(editor.value);
   const btn = $('hub-copy-editor-script');
   const orig = btn.textContent;
   btn.textContent = '✓ Zkopírováno!';
   setTimeout(() => { btn.textContent = orig; }, 2000);
   report('Python artefakt byl zkopírován do schránky.');
  } catch (e) {
   report(`Kopírování selhalo: ${e.message}`);
  }
 };
}

if ($('hub-symmetry-detect')) {
 $('hub-symmetry-detect').onclick = () => {
  const editor = $('hub-code-editor');
  const status = $('hub-code-status');
  if (!state.project?.id) {
   report('Nejprve vyberte nebo vytvořte projekt.');
   return;
  }
  if (status) status.textContent = '🔄 Detekuji osovou/zrcadlovou symetrii a rotační pole děr...';
  run(async () => {
   try {
    const res = await api(`/projects/${state.project.id}/cad/symmetry-detect`, 'POST', {
     tolerance_mm: 0.5,
    });
    if (res.cadquery_script && editor) {
     editor.value = res.cadquery_script;
     if ($('hub-code-details')) $('hub-code-details').open = true;
    }
    const pat = res.pattern;
    const sym = res.symmetry;
    let msg = '';
    if (pat?.is_pattern) {
     msg = `✓ Nalezeno kruhové pole ${pat.count} děr (PCD ${pat.pitch_circle_diameter_mm} mm). Zrekonstruováno ${pat.missing_instances_count} zakrytých prvků.`;
    } else if (sym?.is_symmetric) {
     msg = `✓ Nalezena zrcadlová rovina ${sym.plane_name} (spolehlivost ${Math.round(sym.confidence * 100)} %).`;
    } else {
     msg = 'Obecná geometrie bez výrazné symetrie.';
    }
    if (status) status.textContent = msg + ' Kód aktualizován. Klikněte na „Přeložit do 3D“.';
    report(msg);
   } catch (err) {
    if (status) status.textContent = `Chyba detekce symetrie: ${err.message}`;
    report(`Chyba symetrie: ${err.message}`);
   }
  });
 };
}

if ($('hub-section-slice')) {
 $('hub-section-slice').onclick = () => {
  const details = $('hub-section-details');
  const svgWrap = $('section-svg-wrap');
  const perim = $('section-perimeter');
  const entities = $('section-entities');
  const code = $('section-sketch-code');
  if (!state.project?.id) {
   report('Nejprve vyberte projekt s vygenerovaným CAD modelem.');
   return;
  }
  run(async () => {
   try {
    const res = await api(`/projects/${state.project.id}/cad/section-slice`, 'POST', {
     normal: [0.0, 0.0, 1.0],
     offset_d: 0.0,
    });
    if (details) {
     details.hidden = false;
     details.open = true;
     details.scrollIntoView({ behavior: 'smooth' });
    }
    if (svgWrap && res.svg_data) {
     const doc = new DOMParser().parseFromString(res.svg_data, 'image/svg+xml');
     const svgNode = doc.documentElement;
     if (svgNode) svgWrap.replaceChildren(svgNode);
    }
    if (perim) perim.textContent = `${res.total_perimeter_mm} mm`;
    if (entities) entities.textContent = `${res.line_count} čar, ${res.arc_count} oblouků`;
    if (code && res.cadquery_sketch) code.value = res.cadquery_sketch;
    report(`✓ 2D řez vyextrahován a vektorizován (${res.line_count} čar, ${res.arc_count} oblouků).`);
   } catch (err) {
    report(`Chyba 2D řezu: ${err.message}`);
   }
  });
 };
}

if ($('audio-sonification-toggle')) {
 const audioBtn = $('audio-sonification-toggle');
 audioBtn.disabled=true;
 audioBtn.title='Zvukové měření bude dostupné po napojení na platnou mapu odchylek kandidáta.';
 audioBtn.textContent='Zvukové měření nedostupné';
}

const viewportCanvas = $('scan-viewport');
if (viewportCanvas) {
 viewportCanvas.addEventListener('pointermove', (e) => {
  window.Scan2CADAuditoryInspection?.updateDeviation(null, 0.05);
 });
 viewportCanvas.addEventListener('pointerleave', () => {
  if (window.Scan2CADAuditoryInspection?.isActive()) {
   window.Scan2CADAuditoryInspection.updateDeviation(null, 0.05);
  }
 });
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
let pendingCopilotChange = null;

function copilotDisplayValue(value) {
 return typeof value === 'string' ? value : JSON.stringify(value);
}

function showCopilotChangePreview(preview, intent) {
 const review = $('copilot-change-review');
 const diffList = $('copilot-change-diff');
 if (!review || !diffList) return;
 $('copilot-change-title').textContent = 'Návrh změny parametrů';
 $('copilot-change-summary').textContent = intent || 'Zkontrolujte změněné parametry před vytvořením kandidáta.';
 diffList.replaceChildren();
 Object.entries(preview.diff || {}).forEach(([name, change]) => {
  const item = document.createElement('li');
  item.textContent = `${name}: ${copilotDisplayValue(change.before)} → ${copilotDisplayValue(change.after)}`;
  diffList.appendChild(item);
 });
 const warnings = Array.isArray(preview.warnings) ? preview.warnings : [];
 $('copilot-change-warning').textContent = warnings.length
  ? `Upozornění: ${warnings.join(', ')}. Nový kandidát vznikne až po potvrzení.`
  : 'Nový kandidát vznikne až po potvrzení.';
 if ($('copilot-change-confirm')) $('copilot-change-confirm').disabled = false;
 if ($('copilot-change-reject')) $('copilot-change-reject').disabled = false;
 if ($('copilot-change-refresh')) $('copilot-change-refresh').hidden = true;
 if ($('copilot-change-rebase')) {
  $('copilot-change-rebase').hidden = true;
  $('copilot-change-rebase').disabled = true;
 }
 pendingCopilotChange = {
  projectId: state.project.id,
  proposalId: preview.proposal_id,
  proposalSha256: preview.proposal_sha256,
  proposalRevision: preview.proposal_revision,
  candidateId: preview.candidate_id,
  intent,
 };
 review.hidden = false;
}

async function confirmCopilotChange() {
 const pending = pendingCopilotChange;
 if (!pending || pending.projectId !== state.project?.id) {
  report('Návrh už není dostupný pro otevřený projekt.');
  return;
 }
 run(async () => {
  try {
   const result = await api(`/projects/${pending.projectId}/candidate-changes/${pending.proposalId}/confirm`, 'POST', {
    candidate_id: pending.candidateId,
    expected_revision: revision(),
    proposal_sha256: pending.proposalSha256,
    confirmed: true,
   });
   updateRevision(result.revision);
   state.candidate = {
    ...state.candidate,
    candidate_id: result.candidate_id,
    artifacts: result.artifacts,
    validation: result.validation,
   };
   try {
    const cadPv = await api(`/projects/${pending.projectId}/cad/candidates/${result.candidate_id}/preview`);
    window.scan2cadViewer?.setCadPreview(cadPv);
   } catch (error) {
    console.warn('CAD preview reload error:', error);
   }
   renderWizardDownloads({candidate_id: result.candidate_id, artifacts: result.artifacts});
   if (result.validation?.volume_mm3 && $('m-stat-volume')) {
    $('m-stat-volume').textContent = `${Math.round(result.validation.volume_mm3).toLocaleString()} mm³`;
   }
   pendingCopilotChange = null;
   $('copilot-change-review').hidden = true;
   const candidates = await refreshCandidates();
   if (candidates.some(candidate => candidate.candidate_id === result.candidate_id)) {
    $('candidate-list').value = result.candidate_id;
   }
   report('Nový CAD kandidát byl vytvořen. Původní kandidát zůstává zachován.');
  } catch (error) {
   const code = error.data?.detail?.code || error.data?.detail || '';
   if (['CANDIDATE_CHANGE_PROPOSAL_STALE', 'CANDIDATE_CHANGE_PARENT_STALE', 'PROJECT_REVISION_CONFLICT']
    .some(staleCode => String(code).includes(staleCode))) {
    pending.stale = true;
    pending.rebaseReady = false;
    $('copilot-change-warning').textContent = 'Návrh je zastaralý. Načtěte aktuální stav a vyberte model pro nový návrh.';
    $('copilot-change-confirm').disabled = true;
    $('copilot-change-reject').disabled = true;
    $('copilot-change-refresh').hidden = false;
   }
   report(`Potvrzení návrhu selhalo: ${error.message}`);
  }
 });
}

async function rejectCopilotChange() {
 const pending = pendingCopilotChange;
 if (!pending || pending.projectId !== state.project?.id) {
  report('Návrh už není dostupný pro otevřený projekt.');
  return;
 }
 run(async () => {
  try {
   const result = await api(`/projects/${pending.projectId}/candidate-changes/${pending.proposalId}/reject`, 'POST', {
    expected_revision: revision(),
    proposal_sha256: pending.proposalSha256,
   });
   updateRevision(result.revision);
   pendingCopilotChange = null;
   $('copilot-change-review').hidden = true;
   report('Návrh změny byl odmítnut.');
  } catch (error) {
   report(`Odmítnutí návrhu selhalo: ${error.message}`);
  }
 });
}

async function refreshCopilotChangeForRebase() {
 const pending = pendingCopilotChange;
 if (!pending?.stale || pending.projectId !== state.project?.id) return;
 run(async () => {
  const project = await api(`/projects/${pending.projectId}`);
  if (pendingCopilotChange !== pending || state.project?.id !== pending.projectId) return;
   state.project = project;syncWorkspaceVisibility();
  updateRevision(project.revision);
  state.candidate = null;
  await refreshCandidates();
  $('candidate-list').value = '';
  pending.rebaseReady = true;
  pending.rebaseCandidateId = null;
  $('copilot-change-rebase').disabled = true;
  $('copilot-change-rebase').hidden = false;
  report('Aktuální stav načten. Vyberte model v historii a připravte nový návrh.');
 });
}

function rebaseCopilotChange() {
 const pending = pendingCopilotChange;
 const candidateId = $('candidate-list')?.value;
 if (!pending?.stale || !pending.rebaseReady || !candidateId || pending.rebaseCandidateId !== candidateId) return;
 $('copilot-input').value = pending.intent;
 sendCopilotMessage();
}

async function sendCopilotMessage() {
 const inp = $('copilot-input');
 if (!inp) return;
 const msg = inp.value.trim();
 if (!msg) return;
 if (!state.project) {
  report('Vyberte nebo vytvořte nejprve projekt.');
  return;
 }

 const projectId = state.project.id;
 const projectGeneration = projectSelectionGeneration;
 const candidateGeneration = candidateSelectionGeneration;
 const candidateId = state.candidate?.candidate_id || $('candidate-list')?.value || null;
 const expectedRevision = revision();
 const isCurrent = () => state.project?.id === projectId &&
  projectSelectionGeneration === projectGeneration &&
  candidateSelectionGeneration === candidateGeneration;

 const history = $('copilot-chat-history');
 let thinkingDiv;
 if (history) {
  const userDiv = document.createElement('div');
  userDiv.className = 'copilot-message copilot-message-user';
  appendCopilotMessage(userDiv, '👤 Vy:', msg);
  history.appendChild(userDiv);

  thinkingDiv = document.createElement('div');
  thinkingDiv.id = 'copilot-thinking';
  thinkingDiv.className = 'copilot-message copilot-message-thinking';
  appendCopilotMessage(thinkingDiv, '🤖 AI Inženýr:', 'Přemýšlím a analyzuji CAD geometrii na RTX 5070 Ti...');
  history.appendChild(thinkingDiv);
  history.scrollTop = history.scrollHeight;
 }

 inp.value = '';

 run(async () => {
  try {
   const res = await api(`/projects/${projectId}/ai/copilot-tune`, 'POST', {
    message: msg,
    candidate_id: candidateId,
    expected_revision: expectedRevision,
   });

   thinkingDiv?.remove();
   if (!isCurrent()) return;

   if (history) {
    const aiDiv = document.createElement('div');
    aiDiv.className = 'copilot-message copilot-message-assistant';
    appendCopilotMessage(aiDiv, '🤖 AI Inženýr:', res.reply);
    const replyText = typeof res.reply === 'string' ? res.reply : '';
    const codeMatch = replyText.match(/```(?:python)?\s*([\s\S]*?)```/) || (replyText.includes('cadquery') || replyText.includes('import cq'));
    if (codeMatch) {
     const extractedCode = typeof codeMatch === 'object' && codeMatch[1] ? codeMatch[1].trim() : replyText.trim();
     if (extractedCode.includes('cq') || extractedCode.includes('cadquery')) {
      const actBar = document.createElement('div');
      actBar.className = 'copilot-code-actions';
      const applyBtn = document.createElement('button');
      applyBtn.type = 'button';
      applyBtn.className = 'btn-apply-to-editor';
      applyBtn.textContent = '📥 Přenést do Code Editoru';
      applyBtn.onclick = () => {
       if (!isCurrent()) return;
       const editor = $('hub-code-editor');
       const details = $('hub-code-details');
       if (editor) {
        editor.value = extractedCode;
        if (details) details.open = true;
        editor.scrollIntoView({ behavior: 'smooth', block: 'center' });
        const status = $('hub-code-status');
        if (status) status.textContent = '✓ Kód byl vložen z AI Copilota. Klikněte na „⚡ Přeložit do 3D (Hot-Reload)“.';
        report('CadQuery kód z AI byl přenesen do editoru.');
       }
      };
      actBar.appendChild(applyBtn);
      aiDiv.appendChild(actBar);
     }
    }
    history.appendChild(aiDiv);
    history.scrollTop = history.scrollHeight;
   }

   if (res.action === 'PROPOSAL') {
    updateRevision(res.proposal_revision ?? res.revision);
    const preview = await api(`/projects/${projectId}/candidate-changes/${res.proposal_id}?expected_revision=${encodeURIComponent(revision())}`);
    if (!isCurrent()) return;
    showCopilotChangePreview(preview, msg);
    report('Návrh změny je připraven ke kontrole. Kandidát vznikne až po potvrzení.');
   } else if (res.action === 'MODEL_UPDATED') {
    updateRevision(res.revision);
    state.candidate = {
     ...state.candidate,
     candidate_id: res.candidate_id,
     artifacts: res.artifacts,
     validation: res.validation,
    };

    // Reload 3D CAD Preview
    try {
     const cadPv = await api(`/projects/${projectId}/cad/candidates/${res.candidate_id}/preview`);
     if (!isCurrent()) return;
     window.scan2cadViewer?.setCadPreview(cadPv);
    } catch (e) {
     console.warn('CAD preview reload error:', e);
    }
    if (!isCurrent()) return;

    // Update downloads grid
    renderWizardDownloads({
     candidate_id: res.candidate_id,
     artifacts: res.artifacts,
    });

    // Update metrology stats card if volume exists
    if (res.validation?.volume_mm3 && $('m-stat-volume')) {
     $('m-stat-volume').textContent = `${Math.round(res.validation.volume_mm3).toLocaleString()} mm³`;
    }

    const candidates = await refreshCandidates();
    if (!isCurrent()) return;
    if (candidates.some(candidate => candidate.candidate_id === res.candidate_id)) {
     $('candidate-list').value = res.candidate_id;
    }
    report('⚡ CAD model byl AI asistentem úspěšně přeladěn na novou revizi.');
   } else {
    report('💡 AI konzultace dokončena.');
   }
  } catch (err) {
   thinkingDiv?.remove();
   if (!isCurrent()) return;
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
if ($('copilot-change-confirm')) $('copilot-change-confirm').onclick = confirmCopilotChange;
if ($('copilot-change-reject')) $('copilot-change-reject').onclick = rejectCopilotChange;
if ($('copilot-change-refresh')) $('copilot-change-refresh').onclick = refreshCopilotChangeForRebase;
if ($('copilot-change-rebase')) $('copilot-change-rebase').onclick = rebaseCopilotChange;
if ($('copilot-input')) $('copilot-input').onkeydown = (e) => {
 if (e.key === 'Enter') sendCopilotMessage();
};

const cleanState={axisOrigin:null,axisDirection:null,crossNormals:null,basePlanePoint:null,basePlaneNormal:null,exclusions:[]};
function resetSymmetryMap(){
 $('clean-symmetry-map-confirm').checked=false;
 window.scan2cadViewer?.clearSymmetryHeatmap?.();
}
function configureSymmetryMapControls(kind){
 const available=['MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS'].includes(kind);
 $('clean-symmetry-map-controls').hidden=!available;
 if(!available)resetSymmetryMap();
}
function confirmSymmetryMap(){
 const control=$('clean-symmetry-map-confirm');
 if(!control.checked){resetSymmetryMap();return;}
 const workflow=state.cleanWorkflow,viewer=window.scan2cadViewer;
 try{
  if(!workflow||!viewer||viewer.scanUnits!=='mm'||!Number.isFinite(viewer.scanSamplingResolution))
   throw Error('Potvrďte měřítko v mm a načtěte sken se známým rozlišením.');
  const options={mode:workflow.kind,exclusions:selectedCleaningExclusions()};
  if(workflow.kind==='MIRROR_PLANE')options.plane={point:cleanState.basePlanePoint,normal:cleanState.basePlaneNormal};
  else if(workflow.kind==='MIRROR_CROSS'){
   const axis=viewer.symmetryAxis;
   if(!axis?.directions)throw Error('Kříž souměrnosti není připraven.');
   options.cross={origin:axis.origin,normals:axis.directions};
  }else if(workflow.kind==='ROTATIONAL_AXIS'){
   const axis=viewer.symmetryAxis;
   if(!axis)throw Error('Osa souměrnosti není připravena.');
   options.axis={origin:axis.origin,direction:axis.direction};
  }
  viewer.setSymmetryHeatmap(options);
 }catch(error){
  control.checked=false;resetSymmetryMap();
  $('clean-review').textContent=error.message||'Mapu symetrie nelze vytvořit.';
 }
}
$('clean-symmetry-map-confirm')?.addEventListener('change',confirmSymmetryMap);
const cleanRegionState={remove:[],keep:[]};
const cleanRegionHistory=window.Scan2CADCleaningHistory.createAssetStateStore(50);
let cleanRegionAssetId='';
let cleanGeneration=0;
function resetCleaningRegionsForAsset(){
 const assetId=$('asset-list')?.value||'';
 if(assetId===cleanRegionAssetId)return;
 if(cleanRegionAssetId)cleanRegionHistory.save(cleanRegionAssetId,cleanRegionState);
 cleanGeneration++;window.scan2cadViewer?.cancelAreaSelection();window.scan2cadViewer?.cancelPointSelection();
 cleanRegionAssetId=assetId;
 const saved=cleanRegionHistory.load(assetId);
 cleanRegionState.remove=saved.remove;cleanRegionState.keep=saved.keep;
 renderCleaningRegionStrokes();
}
function rememberCleaningRegionStep(){
 cleanRegionHistory.push(cleanRegionState,$('asset-list')?.value||'');
}
function undoCleaningRegionStep(){
 resetCleaningRegionsForAsset();
 const previous=cleanRegionHistory.undo($('asset-list')?.value||'');
 if(!previous){renderCleaningRegionStrokes();return;}
 cleanRegionState.remove=previous.remove;cleanRegionState.keep=previous.keep;
 invalidateManualRegionReview();renderCleaningRegionStrokes();
}
if($('asset-list'))$('asset-list').addEventListener('change',resetCleaningRegionsForAsset);
function renderCleaningRegionStrokes(){
 const list=$('clean-region-strokes');if(!list)return;list.replaceChildren();
 const outlierMode=$('cleaning-kind')?.value==='outlier';
 const visibleRoles=outlierMode?['keep']:['remove','keep'];
 for(const role of visibleRoles)cleanRegionState[role].forEach((stroke,index)=>{
  const item=document.createElement('li'),button=document.createElement('button');
  item.append(`${role==='remove'?'Odebrat':'Zachovat'} · ${fmtCleanVector(stroke.center)} · r ${stroke.radius}`);
  button.type='button';button.textContent='Odebrat označení';button.setAttribute('aria-label',`Odebrat označení ${index+1}`);
  button.onclick=()=>{resetCleaningRegionsForAsset();rememberCleaningRegionStep();cleanRegionState[role].splice(index,1);invalidateManualRegionReview();renderCleaningRegionStrokes();};
  item.append(' ',button);list.appendChild(item);
 });
 const count=outlierMode?cleanRegionState.keep.length:cleanRegionState.remove.length+cleanRegionState.keep.length;
 const undo=$('clean-region-undo');
 if(undo)undo.disabled=!cleanRegionHistory.canUndo($('asset-list')?.value||'');
 $('clean-region-status').textContent=outlierMode
  ?(count?`Chráněných oblastí: ${count}. Body uvnitř se při návrhu neoznačí k odebrání.`:'Zatím není chráněn žádný tenký detail.')
  :(count?`Označeno ploch: ${cleanRegionState.remove.length} k odebrání, ${cleanRegionState.keep.length} k zachování. Nejisté plochy zůstanou nezměněné.`:'Zatím nic neoznačeno.');
 if(!outlierMode && cleanRegionState.remove.length > 0){
  window.scan2cadViewer?.setProposalPreview(cleanRegionState.remove.map(x=>x.center));
 }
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
 cleanGeneration++;window.scan2cadViewer?.cancelAreaSelection();window.scan2cadViewer?.cancelPointSelection();
 cleanRegionHistory.clear();cleanRegionAssetId='';
 cleanRegionState.remove=[];cleanRegionState.keep=[];
 $('clean-history')?.replaceChildren(new Option('Vyberte návrh…',''));
 renderCleaningRegionStrokes();
}
function invalidateCleaningReview({keepPicker=false}={}){
 configureSymmetryMapControls(null);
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
 $('cleaning-region-fields').hidden=kind!=='region'&&kind!=='outlier';
 $('cleaning-outlier-fields').hidden=kind!=='outlier';
 const outlierMode=kind==='outlier',removeRole=$('clean-region-role')?.querySelector('option[value="remove"]');
 if(removeRole)removeRole.hidden=outlierMode;
 if(outlierMode&&$('clean-region-role'))$('clean-region-role').value='keep';
 if(kind==='region'||outlierMode)applyCleaningCoordinateSpace(state.asset?.calibrated?'MM':'SOURCE_UNITS');
 const regionHelp=$('clean-region-mode-help');
 if(regionHelp)regionHelp.textContent=outlierMode
  ?'Označte tenké detaily štětcem Zachovat. V tomto režimu se oblasti neodebírají; chráněné body zůstanou ve skenu.'
  :'Klikáním do náhledu označte plochy k odebrání. Chraňte části dílu, které musí zůstat. Hranice i zakryté plochy zůstanou nejisté, dokud návrh nezkontrolujete.';
 if(kind==='region'||outlierMode)renderCleaningRegionStrokes();
 $('cleaning-symmetry-fields').hidden=kind!=='symmetry';
 if(kind==='symmetry')cleaningSymmetryChanged();else window.scan2cadViewer?.clearAxisGizmo();
}
function cleaningSymmetryChanged(){
 const mode=$('clean-symmetry-mode')?.value,mirror=mode==='MIRROR_PLANE',mirrorCross=mode==='MIRROR_CROSS';
 $('clean-axis-controls').hidden=mirror;$('clean-plane-controls').hidden=!mirror;$('clean-axis-gizmo').disabled=mirror||mirrorCross;
 $('clean-axis-gizmo-label').hidden=mirror||mirrorCross;
 $('clean-axis-heading').textContent=mirrorCross?'Upravit polohu a natočení kříže':'Upravit polohu a natočení osy';
 const cross=mirrorCross||$('clean-axis-gizmo')?.value==='cross';
 $('clean-axis-cross-view').hidden=mirror||!cross;
 $('clean-axis-line-view').hidden=mirror||cross;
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
 $('clean-axis-cross-view').hidden=false;$('clean-axis-line-view').hidden=true;
 $('clean-axis-heading').textContent='Upravit polohu a natočení kříže';
 updateAxisGizmoPreview();return true;
}
function renderCleaningReview(result){
 if($('clean-consensus-review'))$('clean-consensus-review').hidden=true;
 window.scan2cadViewer?.showFixtureComparison('before');
 $('clean-comparison').hidden=true;
 $('clean-confirm-faces').checked=false;
 state.cleanWorkflow=result;updateRevision(result.revision??revision());
 resetSymmetryMap();configureSymmetryMapControls(result.kind);
 cleanState.axisDirty=false;
 const unit=applyCleaningCoordinateSpace(result.coordinate_space||(state.asset?.calibrated?'MM':'SOURCE_UNITS'));
 if(!((result.kind==='ROTATIONAL_AXIS'&&result.axis)||(result.kind==='MIRROR_CROSS'&&result.cross)))window.scan2cadViewer?.clearAxisGizmo();
 $('clean-confirm').checked=false;$('clean-download').replaceChildren();
 $('clean-face-label').textContent='Chci vytvořit kandidáta podle zobrazeného návrhu ploch a chráněných oblastí.';
 $('clean-accept').textContent='Vytvořit nový CAD kandidát a ověřit STEP';
 if(result.kind==='STATISTICAL_OUTLIER_REMOVAL'){
  const removed=(result.removed_preview||[]).map(item=>item.point).filter(point=>Array.isArray(point)&&point.length===3&&point.every(Number.isFinite));
  window.scan2cadViewer?.setProposalPreview(removed,'Oranžově: statisticky odlehlé body označené jen k revizi.');
  if(result.status==='REVIEW_REQUIRED'&&Array.isArray(result.display_points)&&result.display_points.length){
   window.scan2cadViewer?.setFixtureComparison({display_points:result.display_points,new_boundary_preview:[]});
   window.scan2cadViewer?.showFixtureComparison('after');$('clean-comparison').hidden=false;
   $('clean-face-label').textContent='Po: vzorkovaný náhled po odebrání oranžových bodů. Zdrojový sken zůstává zachován.';
   $('clean-review').textContent=`Před: původní sken. Po: náhled bez ${result.removed_count} statisticky odlehlých bodů; oranžově: ${removed.length} bodů k odebrání. Zachováno štětcem: ${result.protected_point_count||0} bodů. Ověřte tenké detaily. Zatím jde pouze o náhled; kandidát ani nový sken nevznikl.`;
   const hasWorkflow=!!result.workflow_id&&!!result.proposal_sha256;
   $('clean-face-label').textContent='Potvrzuji, že oranžové body jsou šum, nikoli tenký detail dílu.';
   $('clean-accept').textContent='Uložit nový očištěný sken';
   $('clean-confirm-wrap').hidden=!hasWorkflow;$('clean-accept').disabled=true;
  }else{
   $('clean-comparison').hidden=true;
   $('clean-review').textContent=result.reason==='NO_OUTLIERS_DETECTED'?'Nebyly nalezeny odlehlé body. Původní sken zůstává zachován.':'Návrh označil příliš mnoho bodů. Zpřísněte parametry; zdroj nebyl změněn.';
   $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
  }
  $('clean-adjust').hidden=true;
  return;
 }
 $('clean-face-label').textContent='Chci vytvořit kandidáta podle zobrazeného návrhu ploch a chráněných oblastí.';
 $('clean-accept').textContent='Vytvořit nový CAD kandidát a ověřit STEP';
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
 resetSymmetryMap();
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
 resetSymmetryMap();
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
  MANUAL_FIXTURE_REGION:'Ruční výběr oblastí',STATISTICAL_OUTLIER_REMOVAL:'Odlehlé body',
  MIRROR_PLANE:'Zrcadlení',MIRROR_CROSS:'Kříž souměrnosti',ROTATIONAL_AXIS:'Rotační souměrnost'};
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
 if(payload.candidate_id||!['MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION','FIXTURE_REMOVAL','STATISTICAL_OUTLIER_REMOVAL','MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS'].includes(kind))
  throw Error('Tento návrh již nelze otevřít k úpravě.');
 const assetId=kind==='FIXTURE_REMOVAL'?payload.part_asset_id:payload.asset_id;
 const assets=await refreshAssets();if(generation!==cleanGeneration||state.project?.id!==projectId)return;
 const asset=assets.find(a=>a.asset_id===assetId);if(!asset)throw Error('Zdrojový sken návrhu není dostupný.');
 if(kind==='MANUAL_FIXTURE_REGION'&&!isOriginalRawCleaningAsset(asset))throw Error('Označené oblasti lze upravit jen na původním surovém skenu. Vyberte asset typu SCAN.');
 $('asset-list').value=assetId;selectAsset(asset);resetCleaningRegionsForAsset();const loadGeneration=cleanGeneration;
 $('wizard-stat-name').textContent='Sken: '+asset.original_name;
 $('wizard-stat-details').textContent=asset.source_kind==='DERIVED_CAD'?'Odvozený model v mm; nejde o nový sken. Neznámá místa zůstávají neznámá.':asset.calibrated?'Měřítko je uložené v projektu.':'Měřítko zatím není potvrzené.';setWizardStep(2);
 $('cleaning-kind').value=kind==='MANUAL_FIXTURE_CUT'?'manual':kind==='MANUAL_FIXTURE_REGION'?'region':kind==='FIXTURE_REMOVAL'?'fixture':kind==='STATISTICAL_OUTLIER_REMOVAL'?'outlier':'symmetry';
 if(kind==='FIXTURE_REMOVAL'){$('clean-part').value=assetId;$('clean-fixture').value=payload.fixture_asset_id||'';}
 if(['MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS'].includes(kind))$('clean-symmetry-mode').value=kind;
 if(kind==='ROTATIONAL_AXIS'&&['line','cross'].includes(payload.gizmo))$('clean-axis-gizmo').value=payload.gizmo;
 cleaningModeChanged();
 if(kind==='MANUAL_FIXTURE_CUT'){
  ['px','py','pz'].forEach((key,i)=>$('clean-cut-'+key).value=cleaningInputValue(payload.plane_point?.[i],3));
  ['nx','ny','nz'].forEach((key,i)=>$('clean-cut-'+key).value=cleaningInputValue(payload.plane_normal?.[i],4));
  $('clean-cut-side').value=String(payload.removed_side);$('clean-cut-margin').value=cleaningInputValue(payload.margin??0,3);
  updateManualCutGizmo();
 }
 if(kind==='MANUAL_FIXTURE_REGION'){
  cleanRegionState.remove=Array.isArray(payload.remove_strokes)?payload.remove_strokes.map(x=>({center:[...x.center],radius:x.radius})):[];
  cleanRegionState.keep=Array.isArray(payload.keep_strokes)?payload.keep_strokes.map(x=>({center:[...x.center],radius:x.radius})):[];
  renderCleaningRegionStrokes();
 }
 if(kind==='STATISTICAL_OUTLIER_REMOVAL'){
  $('clean-outlier-neighbors').value=String(payload.nb_neighbors??20);
  $('clean-outlier-ratio').value=String(payload.std_ratio??2);
  cleaningModeChanged();
  if(!await loadAssetPreview(assetId,{cleaning:true,generation:loadGeneration}))throw Error('3D náhled zdrojového skenu není dostupný.');
  const result={...payload,...stored,kind,status:stored.status,revision:stored.revision};
  renderCleaningReview(result);
  return;
 }
 cleanState.exclusions=Array.isArray(payload.excluded_regions)?payload.excluded_regions.map(x=>({center:[...x.center],radius:x.radius})):[];
 renderCleaningExclusions();$('clean-review').textContent='Návrh znovu kontrolujeme podle aktuálního skenu.';
 const resumed=await api(`/projects/${projectId}/scan-cleaning/${workflowId}/resume`,'POST',{expected_revision:revision()});
 if(state.project?.id!==projectId)return;
 const result=mergeCleaningResumeResult(resumed,payload);
 if(result.revision!==undefined)updateRevision(result.revision);
 if(loadGeneration!==cleanGeneration)return;
 result.kind=kind;
 if(!await loadAssetPreview(assetId,{cleaning:true,generation:loadGeneration})){
  if(loadGeneration!==cleanGeneration||state.project?.id!==projectId)return;
  $('clean-confirm-wrap').hidden=true;$('clean-confirm').checked=false;
  $('clean-confirm-faces').checked=false;$('clean-accept').disabled=true;
  $('clean-review').textContent+=' 3D náhled se nepodařilo načíst; návrh proto nelze potvrdit.';
  return;
 }
 if(loadGeneration!==cleanGeneration)return;
 renderCleaningReview(result);
 if(kind==='MANUAL_FIXTURE_CUT')updateManualCutGizmo();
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
 if(state.asset?.asset_id!==assetId||!isOriginalRawCleaningAsset(state.asset))throw Error('Označování oblastí je povoleno jen na původním surovém skenu. Vyberte asset typu SCAN.');
 if(state.asset?.asset_id!==assetId||(!state.asset?.calibrated&&$('cleaning-kind').value!=='outlier'))throw Error('Nejdřív potvrďte měřítko vybraného skenu.');
 if(!Number.isFinite(radius)||radius<=0)throw Error('Zadejte kladný poloměr štětce.');
 resetCleaningRegionsForAsset();
 const generation=cleanGeneration;if(!await loadAssetPreview(assetId,{cleaning:true,generation}))return;
 const started=window.scan2cadViewer?.startMultiPointSelection(point=>{
  if(state.project?.id!==projectId)return false;
  const role=$('clean-region-role').value==='keep'?'keep':'remove',strokes=cleanRegionState[role];
  if(strokes.length>=32){$('clean-region-status').textContent='Lze označit nejvýše 32 míst každého typu.';return true;}
  rememberCleaningRegionStep();
  strokes.push({center:point,radius});
  invalidateManualRegionReview({keepPicker:true});renderCleaningRegionStrokes();
  return true;
 });
 if(!started)throw Error('Náhled skenu není dostupný.');
 $('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'});
 report('Klikáním označte místa na povrchu. Režim změňte pro ochranu části dílu; tlačítkem Ukončit označování skončíte.');
});
async function startCleaningAreaSelection(mode){
 const assetId=$('asset-list').value,projectId=state.project?.id;
 const radius=Number($('clean-region-radius').value);
 if(!projectId||!assetId)throw Error('Vyberte projekt a sken dílu.');
 if(state.asset?.asset_id!==assetId||!isOriginalRawCleaningAsset(state.asset))throw Error('Označování oblastí je povoleno jen na původním surovém skenu. Vyberte asset typu SCAN.');
 if(state.asset?.asset_id!==assetId||(!state.asset?.calibrated&&$('cleaning-kind').value!=='outlier'))throw Error('Nejdřív potvrďte měřítko vybraného skenu.');
 if(!Number.isFinite(radius)||radius<=0)throw Error('Zadejte kladný poloměr štětce.');
 resetCleaningRegionsForAsset();
 const generation=cleanGeneration;if(!await loadAssetPreview(assetId,{cleaning:true,generation}))return;
 const role=$('clean-region-role').value==='keep'?'keep':'remove',strokes=cleanRegionState[role];
 const remaining=32-strokes.length;
 if(remaining<=0){$('clean-region-status').textContent='Lze označit nejvýše 32 míst každého typu.';return;}
 const started=window.scan2cadViewer?.startAreaSelection(mode,points=>{
  if(state.project?.id!==projectId||$('asset-list').value!==assetId)return;
  if(!points.length){$('clean-region-status').textContent='Uvnitř výběru nebyly viditelné body skenu.';return;}
  const currentRole=$('clean-region-role').value==='keep'?'keep':'remove';
  const current=cleanRegionState[currentRole],available=32-current.length;
  if(available<=0){$('clean-region-status').textContent='Lze označit nejvýše 32 míst každého typu.';return;}
  rememberCleaningRegionStep();
  current.push(...points.slice(0,available).map(center=>({center,radius})));
  invalidateManualRegionReview();renderCleaningRegionStrokes();
  report(`Výběr označil ${Math.min(points.length,available)} viditelných míst. Zkontrolujte oranžový náhled a případně vraťte poslední krok.`);
 },remaining);
 if(!started)throw Error('Náhled skenu není dostupný nebo je vrstva skenu skrytá.');
 $('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'});
 report(mode==='rectangle'?'Tažením nakreslete obdélník přes viditelné body skenu.':'Tažením obkreslete viditelné body skenu.');
}
if($('clean-region-rectangle'))$('clean-region-rectangle').onclick=()=>run(()=>startCleaningAreaSelection('rectangle'));
if($('clean-region-lasso'))$('clean-region-lasso').onclick=()=>run(()=>startCleaningAreaSelection('lasso'));
if($('clean-region-stop'))$('clean-region-stop').onclick=()=>{window.scan2cadViewer?.cancelPointSelection();window.scan2cadViewer?.cancelAreaSelection();report('Označování ukončeno.');};
if($('clean-region-undo'))$('clean-region-undo').onclick=undoCleaningRegionStep;
if($('clean-region-clear'))$('clean-region-clear').onclick=()=>{
 resetCleaningRegionsForAsset();
 if(cleanRegionState.remove.length||cleanRegionState.keep.length)rememberCleaningRegionStep();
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
 if(!state.project)throw Error('Nejdřív vyberte projekt.');
 if($('cleaning-kind').value==='region')resetCleaningRegionsForAsset();
 invalidateCleaningReview();
 const generation=cleanGeneration,expected_revision=revision(),projectId=state.project.id;let result;
 if($('cleaning-kind').value==='outlier'){
  resetCleaningRegionsForAsset();
  const asset_id=$('asset-list').value,nb_neighbors=Number($('clean-outlier-neighbors').value),std_ratio=Number($('clean-outlier-ratio').value);
  if(!asset_id)throw Error('Vyberte nejprve sken dílu.');
  if(!Number.isInteger(nb_neighbors)||nb_neighbors<2||!Number.isFinite(std_ratio)||std_ratio<0)throw Error('Zkontrolujte parametry odlehlých bodů.');
  result=await api(`/projects/${projectId}/scan-cleaning/outliers/preview`,'POST',{
   asset_id,expected_revision,nb_neighbors,std_ratio,protected_regions:cleanRegionState.keep,
  });
  result.kind='STATISTICAL_OUTLIER_REMOVAL';
 }else if($('cleaning-kind').value==='manual'){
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
  if(state.asset?.asset_id!==asset_id||!isOriginalRawCleaningAsset(state.asset))throw Error('Označené oblasti lze upravit jen na původním surovém skenu. Vyberte asset typu SCAN.');
  if(!remove_strokes.length)throw Error('Označte alespoň jedno místo k odebrání.');
  result=await api(`/projects/${projectId}/scan-cleaning/manual-region/propose`,'POST',
   {asset_id,expected_revision,remove_strokes,keep_strokes,
    coordinate_frame_id:'SCAN_CALIBRATED',source_sha256:state.asset.sha256});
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
 if(result.kind==='MANUAL_FIXTURE_CUT')updateManualCutGizmo();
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
if($('clean-confirm'))$('clean-confirm').onchange=()=>{
 const kind=state.cleanWorkflow?.kind,meshKinds=['FIXTURE_REMOVAL','MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS','MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION'];
 const requiresMesh=meshKinds.includes(kind),outlier=kind==='STATISTICAL_OUTLIER_REMOVAL';
 $('clean-accept').disabled=!$('clean-confirm').checked||!state.cleanWorkflow||state.cleanWorkflow.status!=='REVIEW_REQUIRED'||cleanState.axisDirty||!(requiresMesh||outlier)||(requiresMesh&&!$('clean-confirm-faces').checked)||(requiresMesh&&!state.cleanWorkflow.mesh_review?.mask_sha256);
};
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
 if(!asset)throw Error('Odvozený model nebyl nalezen.');$('asset-list').value=asset.asset_id;selectAsset(asset);resetCleaningRegionsForAsset();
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
 if(!current.proposal_sha256||current.proposal_revision!==revision())throw Error('Návrh je zastaralý. Znovu jej zobrazte a potvrďte.');
 const body={expected_revision:revision(),confirmed:true,proposal_sha256:current.proposal_sha256};
 if(['FIXTURE_REMOVAL','MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS','MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION'].includes(current.kind)){
  if(!$('clean-confirm-faces').checked||!current.mesh_review?.mask_sha256)throw Error('Nejdřív potvrďte zobrazený návrh ploch.');
  body.mesh_mask_sha256=current.mesh_review.mask_sha256;
 }
 const result=await api(`/projects/${state.project.id}/scan-cleaning/${current.workflow_id}/confirm`,'POST',body);
 if(result.revision!==undefined)updateRevision(result.revision);
 if(current.kind==='STATISTICAL_OUTLIER_REMOVAL'){
  if(result.status!=='DERIVED_SOURCE_CREATED'){
   $('clean-review').textContent=`Očištěný sken nevznikl (${result.reason||result.status}). Původní sken zůstává zachován.`;
   $('clean-confirm').checked=false;$('clean-accept').disabled=true;report($('clean-review').textContent);return;
  }
  const refreshedAssets=await refreshAssets();
  const cleanedAsset=refreshedAssets.find(asset=>asset.asset_id===result.derived_asset_id);
  state.cleanWorkflow={...current,status:'CONFIRMED'};
  $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;$('clean-download').replaceChildren();
  $('clean-review').textContent=`Uložen nový očištěný sken „${cleanedAsset?.original_name||result.derived_asset_id}“. Odebráno ${result.removed_count} bodů. Původní sken zůstává uložen a nezměněn; vyberte nový asset v seznamu skenů.`;
  report($('clean-review').textContent);return;
 }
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
 if(valid&&step?.id){const a=document.createElement('a');a.href=`/api/v1/projects/${state.project.id}/artifacts/${step.id}`;a.textContent=isOpenSurfaceCandidate(result)?'Stáhnout STEP: otevřený povrch':'Stáhnout ověřený STEP';a.className='dl-card';$('clean-download').appendChild(a);await refreshCandidates();
  if(result.candidate_id){const button=document.createElement('button');button.type='button';button.textContent='Pokračovat v úpravě tohoto modelu';button.onclick=()=>run(()=>useCandidateForCleaning(result.candidate_id));$('clean-download').appendChild(button)}
 }
 $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
 report(valid?'Vytvořen nový CAD kandidát. Původní sken i předchozí model zůstaly zachovány.':'Návrh zastaven: výsledek není bezpečně ověřen.');
});
cleaningModeChanged();renderCleaningExclusions();

export { renderCleaningReview, state };
