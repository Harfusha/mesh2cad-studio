'use strict';
import { appendCopilotMessage } from './safe-render.js';
import { mergeCleaningResumeResult } from './cleaning-resume.js';
import { setupDiagnosticsDrawer, setupEditorWorkspace, setupStudioNavigation, setWorkspaceStage } from './app/layout.mjs';
import { deriveWorkflow, canVisitStage, nextAction, ACTIVE_JOB_STATES } from './app/workflow.mjs';
import { setupToolFinder } from './app/tool-finder.mjs';
import { readProjectSnapshot, filterProjects } from './app/project-library.mjs';
import { listPendingMultiscanReviews, resolveConfirmedMultiscanAsset, originalScanAssetIds,
 confirmedCommonScanScale, confirmedMultiscanCandidateReadiness } from './app/multiscan-review.mjs';
import { t, localizedError, getLocale, getIntlLocale, onLocaleChange, bindText, appendText, bindAttribute, bindMarkup, translatedOption, setupLocalization } from './app/i18n.mjs';
import { questionPrompt, questionReason, photoPoseTitle, photoProjectionTitle, photoReviewHints, cleaningGuidance } from './app/backend-copy.mjs';
const $=id=>document.getElementById(id);
setupLocalization(document,window);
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
const state={project:null,projects:[],asset:null,proposal:null,candidate:null,designProposal:null,frame:null,cleanWorkflow:null,cadReconstructionAvailable:null,smartReconstructionAvailable:null,smartGpuReconstructionAvailable:null,pendingMultiscanAssetIds:null,pendingMultiscanCalibratedIds:null,reconstructionJobId:null,reconstructionPrompt:null,reconstructionJob:null,workflowBusy:false};
let currentWizardStep = 1;
let reconstructionPollGeneration = 0;
const reconstructionCommands = new Set();
let feedbackMessage = null;
let feedbackKind = 'info';
let feedbackShown = false;
function syncWorkspaceVisibility(){
 const editor=$('editor-panel');
 if(editor){editor.dataset.hasProject=String(Boolean(state.project));editor.hidden=!state.project||editor.dataset.active!=='true'}
 if($('workspace-title'))bindText($('workspace-title'),()=>state.project?.name||t('shell.workspace'));
}
syncWorkspaceVisibility();
let projectSelectionGeneration=0;
let candidateSelectionGeneration=0;
let candidatePreviewGeneration=0;
let assetPreviewGeneration=0;
window.state = state;
const photoAnnotationState={photoId:null,projectId:null,annotations:[],points:[],correspondences:[],image:null,cameraPoseProposal:null,confirmedPoseWorkflowId:null};
let designGeneration=0;
let savedProjectGeneration=0;
let savedItemsRefreshGeneration=0;
let savedQuestionsSignature='';
let exportHubGeneration=0;
let projectsRefreshGeneration=0;
let projectsRefreshPending=false;
let projectOpenGeneration=0;
let pendingProjectId='';
let projectCreatePending=false;
let compilerBuildPending=false;
let scriptBuildPending=false;
let savedResumeSnapshot=null;
let savedItemsStatus=null;
let projectFeedbackGeneration=0;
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
const labels={get length(){return t("app.module.length.mm")},get width(){return t("app.module.width.mm")},get thickness(){return t("app.module.thickness.mm")},get hole_diameter(){return t("app.module.hole.diameter.mm")},get pitch_x(){return t("app.module.x.spacing.mm")},get pitch_y(){return t("app.module.y.spacing.mm")},get outer_radius(){return t("app.module.outer.radius.mm")},get bore_radius(){return t("app.module.through.hole.radius.mm")},get height(){return t("app.module.sleeve.height.mm")},get arm_length_x(){return t("app.module.x.arm.length.mm")},get arm_length_z(){return t("app.module.z.arm.length.mm")},get bbox_x(){return t("app.module.x.dimension.mm")},get bbox_y(){return t("app.module.y.dimension.mm")},get bbox_z(){return t("app.module.z.dimension.mm")},get point_count(){return t("app.module.scan.point.count")},get overall_length_mm(){return t("app.module.overall.length.mm")},get profile_height_mm(){return t("app.module.profile.height.mm")},get extrusion_depth_mm(){return t("app.module.extrusion.depth.mm")},get control_points_count(){return t("app.module.control.point.count")},get total_length_mm(){return t("app.module.total.shaft.length.mm")},get stage_count(){return t("app.module.number.of.steps")},get max_diameter_mm(){return t("app.module.max.diameter.mm")},get min_diameter_mm(){return t("app.module.min.diameter.mm")}};
function candidateHasEditableParameters(doc){
 if(window.Scan2CADErrorCopy?.isCompilerCandidate(doc))return false;
 if(!doc?.cad_ir)return false;
 const family=doc.cad_ir.family||'PLATE_FOUR_HOLES';
 if(!['PLATE_FOUR_HOLES','COAXIAL_THROUGH_BORE_SLEEVE','ANGLE_BRACKET_L','GENERAL_ARBITRARY','ORGANIC_SPLINE_PROFILE','STEPPED_ROTARY_SHAFT'].includes(family))return false;
 return parameterKeys(family).every(key=>Number.isFinite(Number(doc.cad_ir?.parameters?.[key]?.value)));
}
function renderWorkflowFeedback(){
 if(!feedbackMessage)return;
 const message=feedbackMessage();
 if($('log'))bindText($('log'),()=>message+'\n'+new Date().toLocaleTimeString(getLocale()));
 const feedback=$('workflow-feedback');
 if(feedback){
  bindText(feedback,()=>message);
  feedback.hidden=!feedbackShown||!message||(feedbackKind==='info'&&message===$('workflow-stage-help')?.textContent);
  feedback.dataset.kind=feedbackKind;feedback.setAttribute('role',feedbackKind==='error'?'alert':'status');
 }
}
function report(message,kind='info'){
 feedbackMessage=typeof message==='function'?message:()=>String(message??'');feedbackKind=kind;
 feedbackShown=true;
 renderWorkflowFeedback();
}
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
 $('load-exports').disabled=!state.project||!$('candidate-list').value;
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
 if($('compiler-build'))$('compiler-build').disabled=!state.project||compilerBuildPending;
 if($('hub-compile-script'))$('hub-compile-script').disabled=scriptBuildPending||!state.project||!state.candidate?.artifacts?.['model.py']||!!state.candidate?.artifacts?.['model.mesh.py'];
 if($('hub-code-editor'))$('hub-code-editor').readOnly=scriptBuildPending;
 updateWizardRunAvailability();renderProjectResume();
}
function clearDraft(){designGeneration++;exportHubGeneration++;state.proposal=null;state.candidate=null;state.designProposal=null;state.cleanWorkflow=null;
 if($('wizard-model-identity'))$('wizard-model-identity').hidden=true;
 bindText($('da-report'),()=>t("app.clearDraft.no.proposal.loaded.yet"));$('da-mounts').value='';
 $('da-build-confirm').checked=false;$('da-unknown-ack').checked=false;
 bindText($('da-validation'),()=>t("app.clearDraft.confirm.the.proposal.before.creating.cad"));$('da-downloads').replaceChildren();
 $('candidate-list').replaceChildren(translatedOption(()=>t("app.clearDraft.choose.a.saved.model"),''));
 $('rebuild-params').replaceChildren();bindText($('lineage'),()=>t("app.clearDraft.history.has.not.been.loaded"));
 $('unlock-edited').checked=false;$('rebuild-confirm').checked=false;bindText($('proposal'),()=>t("app.clearDraft.no.proposal.loaded"));$('params').replaceChildren();
 if($('clean-review'))bindText($('clean-review'),()=>t("app.clearDraft.choose.a.project.and.scans.first"));
 if($('clean-backend-details'))$('clean-backend-details').hidden=true;
 if($('clean-comparison'))$('clean-comparison').hidden=true;
 if($('clean-confirm-faces'))$('clean-confirm-faces').checked=false;
 if($('clean-mask-controls')){$('clean-mask-controls').hidden=true;$('clean-mask-controls').replaceChildren()}
 if($('clean-confirm-wrap'))$('clean-confirm-wrap').hidden=true;
 if($('clean-confirm'))$('clean-confirm').checked=false;
 if($('clean-download'))$('clean-download').replaceChildren();
 cleanState.axisOrigin=null;cleanState.axisDirection=null;cleanState.crossNormals=null;cleanState.basePlanePoint=null;cleanState.basePlaneNormal=null;cleanState.exclusions=[];
 bindText($('validation'),()=>t("app.clearDraft.validation.has.not.run.yet"));$('downloads').replaceChildren();
 if($('pro-export-hub'))$('pro-export-hub').hidden=true;
 if($('hub-code-editor'))$('hub-code-editor').value='';
 if($('hub-review-script-result')){$('hub-review-script-result').hidden=true;$('hub-review-script-result').onclick=null;}
 if($('hub-code-status'))bindText($('hub-code-status'),()=>'');
 if($('hub-code-deviation-badge')){bindText($('hub-code-deviation-badge'),()=>'');$('hub-code-deviation-badge').className='hub-code-deviation-badge';$('hub-code-deviation-badge').hidden=true;}
 for(const id of ['hub-export-step','hub-export-stl','hub-export-dxf','hub-export-script','hub-copy-script'])if($(id))$(id).disabled=true;
 for(const id of ['metric-extents','metric-volume'])if($(id))bindText($(id),()=>'—');
 controls()}
function clearAsset(){resetCandidatePreview();window.scan2cadViewer?.clear();state.frame=null;state.asset=null;state.reconstructionJob=null;state.reconstructionJobId=null;state.reconstructionPrompt=null;state.workflowBusy=false;bindText($('asset'),()=>t("app.clearAsset.no.scan.selected.yet"));
 $('asset-list').replaceChildren(translatedOption(()=>t("app.clearAsset.choose.a.saved.scan"),''));clearDraft()}
function cleaningInputValue(value,digits=3){if(value===null||value===undefined||value==='')return '';const number=Number(value);return Number.isFinite(number)?number.toFixed(digits):''}
function revision(){if(!state.project)throw localizedError(()=>(t("app.revision.create.or.open.a.project")));return state.project.revision}
function updateRevision(value){state.project.revision=value;
 bindText($('project'),()=>state.project.name+t("copy.revision")+value);
 const projects=$('project-list'),selected=projects?.selectedOptions?.[0];
 if(selected&&projects.value===state.project.id)bindText(selected,()=>projectChoiceLabel(state.project))}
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
const reconstructionStageLabels={get scan_loaded(){return t("app.module.checking.scan.and.scale")},get cpu_general_reconstruction(){return t("copy.reconstructing.the.surface.on.cpu")},get point_cloud_analyzed(){return t("app.module.analyzing.the.surface")},get primitives_segmented(){return t("app.module.finding.observed.shapes")},get design_intent_inferred(){return t("app.module.proposing.geometric.relationships")},get mesh_prepared(){return t("app.module.preparing.the.surface.mesh")},get solid_exported(){return t("app.module.building.the.cad.source")},get metrology_complete(){return t("ui.reconstruction-step-metrology_complete.checking.deviations")}};
const reconstructionJobTitles=new Map([
 ['QUEUED','workflow.queuedTitle'],
 ['FAILED_TERMINAL','workflow.failedTitle'],
 ['CANCELLED','workflow.cancelledTitle'],
 ['PAUSED','workflow.pausedTitle'],
 ['INTERRUPTED','workflow.interruptedTitle'],
]);
function renderReconstructionProgress(job){
 state.reconstructionJob=job;
 const status=$('wizard-reconstruction-status'),progress=$('wizard-reconstruction-progress');
 const skeleton=$('wizard-reconstruction-skeleton');
 const stage=job.progress?.stage||job.current_step;
 const currentLabel=()=>(reconstructionStageLabels[stage]||t("app.renderReconstructionProgress.preparing.the.job"));
 if(progress){progress.max=Number(job.progress?.total_stages)||7;progress.value=Number(job.progress?.completed_stages)||0;}
 let index=0;
 for(const key of Object.keys(reconstructionStageLabels)){
  const item=$(`reconstruction-step-${key}`);if(!item)continue;
  item.className=(Number(job.progress?.completed_stages||0)>index)?'done':(key===stage&&job.status==='RUNNING'?'active':'');
  index++;
 }
 if(status){
  const last=()=>(reconstructionStageLabels[job.last_saved_stage]||t("app.renderReconstructionProgress.no.stage"));
  if(job.status==='QUEUED')bindText(status,()=>t('workflow.processingHelp'));
  else if(job.status==='RUNNING')bindText(status,()=>t("app.renderReconstructionProgress.saved",{p1:currentLabel(),p2:last()}));
  else if(job.status==='PAUSE_REQUESTED')bindText(status,()=>t("app.renderReconstructionProgress.finishing.then.the.job.will.pause",{p1:currentLabel()}));
  else if(job.status==='CANCEL_REQUESTED')bindText(status,()=>t("app.renderReconstructionProgress.finishing.then.the.job.will.stop",{p1:currentLabel()}));
  else if(job.status==='PAUSED'||job.status==='INTERRUPTED')bindText(status,()=>t("app.renderReconstructionProgress.the.job.is.interrupted.last.saved.stage",{p1:last()}));
  else if(job.status==='FAILED_TERMINAL')bindText(status,()=>t("app.renderReconstructionProgress.the.job.could.not.finish",{p1:job.error?.code||t("copy.error.e960d4")}));
  else if(job.status==='CANCELLED')bindText(status,()=>t("app.renderReconstructionProgress.the.job.was.cancelled"));
  else if(job.status==='COMPLETED')bindText(status,()=>t("app.renderReconstructionProgress.reconstruction.complete.loading.the.candidate.for.review"));
 }
 $('wizard-reconstruction-pause').hidden=job.status!=='RUNNING';
 $('wizard-reconstruction-cancel').hidden=!['QUEUED','RUNNING','PAUSE_REQUESTED','PAUSED','INTERRUPTED'].includes(job.status);
 $('wizard-reconstruction-resume').hidden=!['PAUSED','INTERRUPTED'].includes(job.status);
 const commandPending=reconstructionCommands.has(job.id||state.reconstructionJobId);
 $('wizard-reconstruction-pause').disabled=commandPending||job.status!=='RUNNING';
 $('wizard-reconstruction-cancel').disabled=commandPending||['PAUSE_REQUESTED','CANCEL_REQUESTED'].includes(job.status);
 $('wizard-reconstruction-resume').disabled=commandPending||!['PAUSED','INTERRUPTED'].includes(job.status);
 if(skeleton)skeleton.hidden=!ACTIVE_JOB_STATES.includes(job.status);
 const pauseHelp=$('wizard-reconstruction-pause-help');
 if(pauseHelp)pauseHelp.hidden=!['RUNNING','PAUSE_REQUESTED'].includes(job.status);
 renderWorkflowState();
}
async function pollReconstructionJob(jobId,projectId,isCurrent=()=>state.project?.id===projectId){
 const pollGeneration=++reconstructionPollGeneration;
 while(isCurrent()&&pollGeneration===reconstructionPollGeneration){
  const job=await api(`/projects/${projectId}/smart-gpu/reconstruction-jobs/${jobId}`,'GET',null,false,30000);
  if(!isCurrent()||pollGeneration!==reconstructionPollGeneration)return null;
  renderReconstructionProgress(job);
  if(job.status==='COMPLETED')return job.result;
  if(['PAUSED','INTERRUPTED','CANCELLED'].includes(job.status))return null;
  if(!ACTIVE_JOB_STATES.includes(job.status)){
   const error=Error(job.error?.code||t("app.pollReconstructionJob.reconstruction.ended",{p1:job.status}));error.data={detail:job.error||{code:job.status}};throw error;
  }
  await new Promise(resolve=>setTimeout(resolve,500));
 }
 return null;
}
async function startReconstructionJob(body,message){
 const projectId=state.project.id;
 const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
 const sameProject=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration;
 const isCurrent=()=>sameProject()&&candidateSelectionGeneration===candidateGeneration;
 if(state.workflowBusy||ACTIVE_JOB_STATES.includes(state.reconstructionJob?.status)||['PAUSED','INTERRUPTED'].includes(state.reconstructionJob?.status))
  throw localizedError(()=>(t('workflow.busy')));
 state.workflowBusy=true;
 setWizardStep(3);
 try{
  if(state.smartReconstructionAvailable===null){
   const server=await api('/version');
   if(!sameProject())return null;
   state.smartReconstructionAvailable=server.capabilities?.smart_reconstruction===true;
   state.cadReconstructionAvailable=server.capabilities?.cad_reconstruction===true;
  }
  if(state.smartReconstructionAvailable!==true&&state.cadReconstructionAvailable!==true){
   throw localizedError(()=>(t('workflow.noCapability')));
  }
  const job=await api(`/projects/${projectId}/smart-gpu/reconstruction-jobs?queue_if_busy=true`,'POST',body);
  if(!sameProject())return null;
  state.reconstructionJobId=job.id;state.reconstructionPrompt=message;
  renderReconstructionProgress(job);
  const result=await pollReconstructionJob(job.id,projectId,sameProject);
  if(result&&isCurrent())await showCandidateResult(result,message);
  return result;
 }finally{
  if(sameProject()){state.workflowBusy=false;renderWorkflowState();}
 }
}
for(const action of ['pause','resume','cancel']){
 const button=$(`wizard-reconstruction-${action}`);if(!button)continue;
 button.onclick=()=>{
  const id=state.reconstructionJobId,projectId=state.project?.id;
  if(reconstructionCommands.has(id))return;
  const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
  const sameProject=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration;
  const isCurrent=()=>sameProject()&&candidateSelectionGeneration===candidateGeneration;
  return run(async()=>{
   if(!id||!projectId)throw localizedError(()=>(t("app.module.the.reconstruction.job.is.no.longer.available")));
   reconstructionCommands.add(id);
   if(state.reconstructionJob)renderReconstructionProgress(state.reconstructionJob);
   try{
    await api(`/workflows/${id}/${action}`,'POST');
    if(!sameProject())return;
    const job=await api(`/projects/${projectId}/smart-gpu/reconstruction-jobs/${id}`);
    if(!sameProject())return;
    renderReconstructionProgress(job);
   }finally{
    reconstructionCommands.delete(id);
    if(sameProject()&&state.reconstructionJob)renderReconstructionProgress(state.reconstructionJob);
   }
   if(!sameProject())return;
   if(action==='pause'){report(()=>t("app.module.pause.requested.the.current.stage.will.finish.safely"));return;}
   if(action==='cancel'){report(()=>t("app.module.cancellation.requested.the.current.stage.will.finish.safely"));return;}
   report(()=>t("app.module.processing.restarted.from.the.source.data.previous.checkpoints"));
   const result=await pollReconstructionJob(id,projectId,sameProject);
   if(result&&isCurrent())await showCandidateResult(result,state.reconstructionPrompt||(()=>t("app.module.reconstruction.finished.review.the.proposal.and.available.evidence")));
  },sameProject);
 };
}
async function run(action,shouldReport=()=>true){try{await action()}catch(e){
 if(!shouldReport())return;
 if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
 report(()=>window.Scan2CADErrorCopy?.friendlyErrorMessage(e)||t('workflow.failure'),'error')
}}
function projectChoiceName(project){
 const current=state.projects.find(item=>item.id===project.id)||project;
 const same=state.projects.filter(item=>item.name===current.name);
 let distinct='';
 if(same.length>1){
  const createdAt=Date.parse(current.created_at);
  const timestamp=()=>(Number.isFinite(createdAt)?new Intl.DateTimeFormat(getIntlLocale(),{dateStyle:'short',timeStyle:'medium'}).format(createdAt):t("app.projectChoiceName.unknown.date"));
  const ordinal=same.findIndex(item=>item.id===current.id)+1;
  distinct=t("app.projectChoiceName.created.project",{p1:timestamp(),p2:ordinal});
 }
 return `${current.name}${distinct}`
}
function projectChoiceLabel(project){return `${projectChoiceName(project)} · rev ${project.revision}`}
function projectErrorMessage(error){return window.Scan2CADErrorCopy?.friendlyErrorMessage(error)||t('workflow.failure')}
function setProjectFeedback(message=null,kind='info',retry=null){
 const generation=++projectFeedbackGeneration;
 const feedback=$('projects-overview-feedback'),button=$('projects-overview-retry');
 if(feedback){
  bindText(feedback,message||(() => ''));feedback.hidden=!message;
  feedback.dataset.kind=kind;feedback.setAttribute('role',kind==='error'?'alert':'status');
 }
 if(button){button.hidden=!retry;button.onclick=retry?()=>void retry():null;}
 return generation;
}
function setCreateFeedback(message=null,kind='info'){
 const feedback=$('projects-create-feedback');if(!feedback)return;
 bindText(feedback,message||(()=>''));feedback.hidden=!message;
 feedback.dataset.kind=kind;feedback.setAttribute('role',kind==='error'?'alert':'status');
}
function syncProjectActions(){
 const form=$('projects-overview-create');form?.setAttribute('aria-busy',String(projectCreatePending));
 for(const id of ['projects-overview-name','projects-overview-submit','create'])if($(id))$(id).disabled=projectCreatePending;
 for(const id of ['project-list','wizard-project-select'])if($(id))$(id).disabled=projectCreatePending;
 if($('projects-overview-submit'))bindText($('projects-overview-submit'),()=>t(projectCreatePending?'home.creating':'home.create'));
 for(const id of ['projects-overview-refresh','refresh-projects'])if($(id))$(id).disabled=projectsRefreshPending;
 $('projects-overview-list')?.setAttribute('aria-busy',String(projectsRefreshPending||Boolean(pendingProjectId)));
 for(const button of document.querySelectorAll('[data-open-project]')){
  const id=button.dataset.openProject,opening=id===pendingProjectId;
  button.disabled=projectCreatePending||opening;
  button.closest('article')?.setAttribute('aria-busy',String(opening));
  bindText(button,()=>opening?t('home.opening',{name:projectChoiceName(state.projects.find(item=>item.id===id)||{id,name:button.dataset.projectName})})
   :t(id===state.project?.id?'home.returnToWorkspace':'app.renderProjectsOverview.open.project'));
  bindAttribute(button,'aria-label',()=>opening?t('home.opening',{name:button.dataset.projectName})
   :id===state.project?.id?t('home.returnToWorkspace')+' · '+button.dataset.projectName
   :t('app.renderProjectsOverview.open.project.2797e6',{p1:button.dataset.projectName}));
 }
}
function renderProjectsOverview(projects){
 const list=$('projects-overview-list'),status=$('projects-overview-status');if(!list||!status)return;
 const query=$('projects-overview-search')?.value.trim()||'';
 const matching=filterProjects(projects,query).sort((a,b)=>(Date.parse(b.created_at)||0)-(Date.parse(a.created_at)||0));
 const focusedProject=document.activeElement?.dataset.openProject;
 list.replaceChildren();
 bindText(status,()=>projectsRefreshPending?t('home.refreshing'):query
  ?t(matching.length?'home.matches':'home.noMatches',{count:matching.length,total:projects.length,query})
  :projects.length?t('app.renderProjectsOverview.saved.projects',{p1:projects.length}):t('app.renderProjectsOverview.no.projects.yet.create.a.project.and.add'));
 if($('projects-overview-clear'))$('projects-overview-clear').hidden=!query;
 for(const project of matching){
  const card=document.createElement('article');card.className='projects-overview-card';card.dataset.projectId=project.id;
  const identity=document.createElement('div');identity.className='project-card-identity';
  const title=document.createElement('h3');bindText(title,()=>projectChoiceName(project));identity.append(title);
  if(project.id===state.project?.id){const badge=document.createElement('span');badge.className='project-current-badge';bindText(badge,()=>t('home.currentProject'));identity.append(badge);}
  const created=Date.parse(project.created_at);
  if(Number.isFinite(created)){
   const detail=document.createElement('p'),date=document.createElement('time');date.dateTime=project.created_at;
   bindText(date,()=>t('home.created',{date:new Intl.DateTimeFormat(getIntlLocale(),{dateStyle:'medium'}).format(created)}));
   detail.append(date);identity.append(detail);
  }
  const open=document.createElement('button');open.type='button';open.dataset.openProject=project.id;open.dataset.projectName=project.name;
  bindAttribute(open,'aria-label',()=>t('app.renderProjectsOverview.open.project.2797e6',{p1:projectChoiceName(project)}));
  open.className='quiet-button';
  open.onclick=()=>void openProject(project.id,{enterWorkspace:true});
  card.append(identity,open);list.append(card);
 }
 syncProjectActions();
 if(focusedProject){const button=[...list.querySelectorAll('[data-open-project]')].find(item=>item.dataset.openProject===focusedProject);button?.focus({preventScroll:true});}
}
function renderProjectChoices(list){
 state.projects=list;
 const menu=$('project-list'),saved=$('wizard-project-select');
 const selected=menu.value,savedSelected=saved.value;
 menu.replaceChildren(translatedOption(()=>t('app.refreshProjects.choose.a.saved.project'),''));
 saved.replaceChildren(translatedOption(()=>t('ui.option.choose.a.project'),''));
 for(const project of list){
  menu.add(translatedOption(()=>projectChoiceLabel(project),project.id));
  saved.add(translatedOption(()=>projectChoiceName(project),project.id));
 }
 if(list.some(project=>project.id===selected))menu.value=selected;
 if(list.some(project=>project.id===savedSelected))saved.value=savedSelected;
 renderProjectsOverview(list);
}
async function refreshProjects(){
 const generation=++projectsRefreshGeneration;projectsRefreshPending=true;
 renderProjectsOverview(state.projects);
 try{
  const list=await api('/projects','GET',null,false,20_000);
  if(generation!==projectsRefreshGeneration)return state.projects;
  renderProjectChoices(list);return list;
 }finally{
  if(generation===projectsRefreshGeneration){projectsRefreshPending=false;renderProjectsOverview(state.projects);}
 }
}
async function refreshProjectLibrary({created=false}={}){
 const expected=projectsRefreshGeneration+1;
 const feedbackGeneration=setProjectFeedback(()=>t('home.refreshing'));
 try{
  await refreshProjects();
  if(expected===projectsRefreshGeneration&&feedbackGeneration===projectFeedbackGeneration)setProjectFeedback();
 }catch(error){
  if(expected!==projectsRefreshGeneration||feedbackGeneration!==projectFeedbackGeneration)return;
  setProjectFeedback(()=>t(created?'home.savedRefreshFailed':'home.refreshFailed')+' '+projectErrorMessage(error),'error',()=>refreshProjectLibrary({created}));
 }
}
if($('projects-overview'))void refreshProjectLibrary();
window.addEventListener('scan2cad:projects-view',()=>void refreshProjectLibrary());
$('projects-overview-search')?.addEventListener('input',()=>renderProjectsOverview(state.projects));
$('projects-overview-clear')?.addEventListener('click',()=>{
 $('projects-overview-search').value='';renderProjectsOverview(state.projects);$('projects-overview-search').focus();
});
async function refreshAssets(){const projectId=state.project.id,selectionGeneration=projectSelectionGeneration;const list=await api(`/projects/${projectId}/assets`);if(state.project?.id!==projectId||projectSelectionGeneration!==selectionGeneration)return [];renderAssets(list);return list}
function renderAssets(list){
 const menu=$('asset-list'),selected=menu.value;
 menu.replaceChildren(translatedOption(()=>t("app.clearAsset.choose.a.saved.scan"),''));
 for(const a of list)menu.add(translatedOption(()=>a.original_name,a.asset_id));
 if(list.some(asset=>asset.asset_id===selected))menu.value=selected;
 fillCleaningAssetSelectors(list);
}
async function refreshReferencePhotos(){
 if(!state.project||!$('wizard-reference-photos'))return [];
 const projectId=state.project.id,projectGeneration=projectSelectionGeneration;
 const result=await api(`/projects/${projectId}/reference-photos`);
 if(state.project?.id!==projectId||projectSelectionGeneration!==projectGeneration)return [];
 return renderReferencePhotos(result,projectId);
}
function renderReferencePhotos(result,projectId){
 const gallery=$('wizard-reference-photos');gallery.replaceChildren();
 const compare=$('reference-compare'),choices=$('reference-compare-choices'),preview=$('reference-compare-image');
 const photos=result.photos||[];
 const previous=compare.dataset.projectId===projectId?compare.dataset.photoId:'';
 compare.dataset.projectId=projectId;choices.replaceChildren();
 compare.hidden=!photos.length;
 if(!photos.length){compare.open=false;compare.dataset.photoId='';preview.removeAttribute('src');bindAttribute(preview,"alt",()=>'')}
 function selectPhoto(photo){
  compare.dataset.photoId=photo.photo_id;preview.src=photo.url;bindAttribute(preview,"alt",()=>t("app.selectPhoto.reference.photo",{p1:photo.original_name}));
  for(const button of choices.children)button.setAttribute('aria-pressed',String(button.dataset.photoId===photo.photo_id));
  loadPhotoAnnotationEditor(projectId,photo).catch(error=>setPhotoAnnotationStatus(error.message||t("app.selectPhoto.photo.annotations.could.not.be.loaded")));
 }
 for(const [index,photo] of photos.entries()){
  const button=document.createElement('button');button.type='button';button.dataset.photoId=photo.photo_id;
  bindText(button,()=>t("copy.photo",{p1:index+1}));bindAttribute(button,"title",()=>photo.original_name);
  bindAttribute(button,'aria-label',()=>t("copy.show.photo",{p1:index+1,p2:photo.original_name}));
  button.onclick=()=>selectPhoto(photo);choices.append(button);
 }
 if(photos.length)selectPhoto(photos.find(photo=>photo.photo_id===previous)||photos[0]);
 for(const photo of result.photos||[]){
  const figure=document.createElement('figure');figure.className='reference-photo-thumbnail';
  const image=document.createElement('img');image.src=photo.url;bindAttribute(image,"alt",()=>t("app.selectPhoto.reference.photo",{p1:photo.original_name}));
  image.loading='lazy';image.className='reference-photo-thumbnail-image';
  const caption=document.createElement('figcaption');bindText(caption,()=>photo.original_name);caption.className='reference-photo-thumbnail-caption';
  figure.append(image,caption);gallery.append(figure);
 }
 if(!result.photos?.length){const note=document.createElement('span');note.className='muted';bindText(note,()=>t("app.refreshReferencePhotos.no.photos.yet"));gallery.append(note)}
 return result.photos||[];
}
let photoScanPointPicked=false;
function setPhotoAnnotationStatus(message){const status=$('photo-annotation-status');if(status)bindText(status,()=>message)}
function photoAnnotationTypeLabel(type){return ({get target_part(){return t("app.photoAnnotationTypeLabel.part.to.keep")},get fixture(){return t("app.photoAnnotationTypeLabel.fixture.or.stand")},get intentional_feature(){return t("app.photoAnnotationTypeLabel.intentional.detail")},get unknown(){return t("app.photoAnnotationTypeLabel.uncertain.area")}})[type]||t("copy.region")}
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
 const title=document.createElement('strong');bindText(title,()=>photoPoseTitle(result));panel.append(title);
 if(Number.isFinite(result.confidence)){const confidence=document.createElement('p');bindText(confidence,()=>t("app.renderPhotoCameraPoseResult.estimated.proposal.confidence",{p1:Math.round(result.confidence*100)}));panel.append(confidence)}
 if(Number.isFinite(result.reprojection_error_px?.rms)){const residual=document.createElement('p');bindText(residual,()=>t("app.renderPhotoCameraPoseResult.mean.distance.between.marked.points.and.the.estimate",{p1:result.reprojection_error_px.rms.toFixed(1)}));panel.append(residual)}
 for(const [index] of photoReviewHints(result).entries()){const item=document.createElement('p');bindText(item,()=>photoReviewHints(result)[index]);panel.append(item)}
 const limitation=document.createElement('p');bindText(limitation,()=>t("app.renderPhotoCameraPoseResult.this.is.an.estimate.from.manually.selected.points"));panel.append(limitation);
 panel.append(backendDetails(result));
}
function backendDetails(result,details=document.createElement('details')){
 details.className='wizard-details-panel';details.replaceChildren();
 const summary=document.createElement('summary');bindText(summary,()=>t('workflow.serverDetails'));
 const content=document.createElement('pre');
 const keys=['status','reason','code','message','question','next_step','next_question','review_reasons','review_reason_codes','uncertainty'];
 const evidence=Object.fromEntries(keys.filter(key=>result?.[key]!=null).map(key=>[key,result[key]]));
 content.textContent=JSON.stringify(evidence,null,2);details.append(summary,content);
 details.hidden=Object.keys(evidence).length===0;
 return details;
}
function renderPhotoRegionProjectionResult(result){
 const panel=$('photo-region-projection-result');if(!panel)return;panel.replaceChildren();panel.hidden=false;
 const title=document.createElement('strong');
 bindText(title,()=>photoProjectionTitle(result));
 panel.append(title);
 panel.append(backendDetails(result));
 const regions=Array.isArray(result.regions)?result.regions:[];
 for(const [index,region] of regions.entries()){
  const row=document.createElement('p');row.className=`photo-projection-region photo-projection-${region.region_type||'unknown'}`;
  const visible=Number.isFinite(region.visible_face_count)?region.visible_face_count:(region.visible_face_indices||[]).length;
  const occluded=Number.isFinite(region.occluded_face_count)?region.occluded_face_count:(region.occluded_face_indices||[]).length;
  const uncertain=Number.isFinite(region.ambiguous_face_count)?region.ambiguous_face_count:(region.ambiguous_face_indices||[]).length;
  bindText(row,()=>t("app.renderPhotoRegionProjectionResult.visible.faces.occluded.uncertain",{p1:photoAnnotationTypeLabel(region.region_type),p2:index+1,p3:visible,p4:occluded,p5:uncertain}));
  if(region.visible_indices_truncated)appendText(row,()=>t("app.renderPhotoRegionProjectionResult.the.visible.face.list.is.truncated"));
  if(Number.isFinite(region.partial_roi_or_image_face_uncertain)
   &&region.partial_roi_or_image_face_uncertain>0){
   appendText(row,()=>t("app.renderPhotoRegionProjectionResult.partly.captured.faces.uncertain",{p1:region.partial_roi_or_image_face_uncertain}));
  }
  if(region.roi_is_convex===false)appendText(row,()=>t("app.renderPhotoRegionProjectionResult.the.region.is.not.convex.its.intersections.are"));
  if(Number.isFinite(region.degenerate_projected_face_uncertain)
   &&region.degenerate_projected_face_uncertain>0){
   appendText(row,()=>t("app.renderPhotoRegionProjectionResult.no.confirmed.surface.in.the.image.uncertain",{p1:region.degenerate_projected_face_uncertain}));
  }
  panel.append(row);
 }
 const unknown=Number.isFinite(result.unknown_regions)?result.unknown_regions:0;
 const unprojectable=Number.isFinite(result.unprojectable_face_count)?result.unprojectable_face_count:0;
 const summary=document.createElement('p');
 bindText(summary,()=>t("app.renderPhotoRegionProjectionResult.unknown.photo.regions.faces.outside.the.image.or",{p1:unknown,p2:unprojectable}));
 panel.append(summary);
 const limitation=document.createElement('p');
 bindText(limitation,()=>result.geometry_changed===false
  ?t("app.renderPhotoRegionProjectionResult.review.projection.only.unknown.regions.remain.unknown.the")
  :t("app.renderPhotoRegionProjectionResult.the.review.projection.does.not.modify.the.scan"));
 panel.append(limitation);
}
async function projectPhotoRegions(){
 const {projectId,photoId,cameraPoseProposal,confirmedPoseWorkflowId}=photoAnnotationState;
 const assetId=$('photo-correspondence-asset').value,registrationWorkflowId=$('photo-camera-pose-registration')?.value||null,button=$('photo-region-project');
 if(!projectId||!photoId||!assetId||!confirmedPoseWorkflowId||cameraPoseProposal?.status!=='READY_FOR_REVIEW'||button.disabled)return;
 button.disabled=true;setPhotoAnnotationStatus(t("app.projectPhotoRegions.projecting.marked.regions.for.review"));
 try{
  const project=await api(`/projects/${projectId}`);
  const result=await api(`/projects/${projectId}/reference-photos/${photoId}/region-projection`,'POST',
   {expected_revision:project.revision,...(registrationWorkflowId
    ?{registration_workflow_id:registrationWorkflowId}:{asset_id:assetId}),
    confirmed_pose_workflow_id:confirmedPoseWorkflowId});
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId||photoAnnotationState.cameraPoseProposal!==cameraPoseProposal||$('photo-correspondence-asset').value!==assetId||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  renderPhotoRegionProjectionResult(result);
  setPhotoAnnotationStatus(result.status==='READY_FOR_REVIEW'?t("app.projectPhotoRegions.projection.is.ready.for.review.geometry.is.unchanged"):t("app.projectPhotoRegions.projection.needs.further.review"));
 }catch(error){
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId||photoAnnotationState.cameraPoseProposal!==cameraPoseProposal||$('photo-correspondence-asset').value!==assetId||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  renderPhotoRegionProjectionResult({status:'FAILED',question:error.message||t("app.projectPhotoRegions.the.marked.regions.could.not.be.projected")});
  setPhotoAnnotationStatus(t("app.projectPhotoRegions.the.marked.regions.could.not.be.projected"));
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
   setPhotoAnnotationStatus(t("app.restoreConfirmedPhotoPose.a.confirmed.camera.estimate.is.saved.for.this"));
  }
 }catch(error){
  if(photoAnnotationState.projectId===projectId&&photoAnnotationState.photoId===photoId)
   setPhotoAnnotationStatus(t("app.restoreConfirmedPhotoPose.the.previous.confirmation.could.not.be.verified.create"));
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
 button.disabled=true;setPhotoAnnotationStatus(t("app.confirmPhotoCameraPose.confirming.the.exact.camera.proposal.shown"));
 try{
  const project=await api(`/projects/${projectId}`);
  if(project.revision!==cameraPoseProposal.project_revision)throw localizedError(()=>(t("app.confirmPhotoCameraPose.the.project.changed.estimate.the.camera.position.again")));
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
  setPhotoAnnotationStatus(t("app.confirmPhotoCameraPose.camera.position.confirmed.for.the.current.revision.you"));
 }catch(error){
  if(photoAnnotationState.projectId===projectId&&photoAnnotationState.photoId===photoId)
   setPhotoAnnotationStatus(error.message||t("app.confirmPhotoCameraPose.camera.position.could.not.be.confirmed"));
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
 const count=$('photo-correspondence-count');if(count)bindText(count,()=>t("app.drawPhotoAnnotationCanvas.of.6.points",{p1:correspondences.length,p2:correspondences.length>=6?t("app.drawPhotoAnnotationCanvas.ready"):''}));
}
function renderPhotoAnnotationList(){
 const list=$('photo-annotation-list');if(!list)return;list.replaceChildren();
 if(!photoAnnotationState.annotations.length){bindText(list,()=>t("app.renderPhotoAnnotationList.no.marked.regions.yet"));return}
 for(const item of photoAnnotationState.annotations){const row=document.createElement('div');const tieCount=item.scan_correspondences?.length||0;bindText(row,()=>`${photoAnnotationTypeLabel(item.region_type)}${item.note?`: ${item.note}`:''} · ${tieCount?t("app.renderPhotoAnnotationList.manual.2d.3d.correspondences",{p1:tieCount}):t("copy.photo.only")}`);list.append(row)}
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
    if(!assetId){setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.choose.a.calibrated.scan.first"));return}
    if(values.some(value=>!value)||scanPoint.some(value=>!Number.isFinite(value))){setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.enter.valid.x.y.and.z.coordinates.in"));return}
    if(photoAnnotationState.correspondences.length>=64){setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.you.can.save.up.to.64.matching.points"));return}
    if(photoAnnotationState.correspondences.some(item=>item.scan_point_mm.every((value,index)=>value===scanPoint[index]))){setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.each.scan.point.must.be.unique"));return}
    const usedPickedScanPoint=photoScanPointPicked;
    photoAnnotationState.correspondences.push({image_point:imagePoint,scan_point_mm:scanPoint});drawPhotoAnnotationCanvas();
    if(usedPickedScanPoint){
     for(const axis of ['x','y','z'])$(`photo-correspondence-${axis}`).value='';
     photoScanPointPicked=false;
     bindText($('photo-correspondence-point-status'),()=>t("app.loadPhotoAnnotationEditor.point.matched.choose.another.location.in.the.3d"));
    }
    setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.point.added.this.correspondence.does.not.yet.determine",{p1:photoAnnotationState.correspondences.length}));return;
   }
   photoAnnotationState.points.push(imagePoint);drawPhotoAnnotationCanvas();
   setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.outline.points.add.at.least.3",{p1:photoAnnotationState.points.length}));
  });
  $('photo-annotation-input-mode').onchange=event=>{
   const enabled=event.target.value==='correspondence';window.scan2cadViewer?.cancelPointSelection();photoScanPointPicked=false;
   $('photo-correspondence-cancel-point').hidden=true;$('photo-correspondence-controls').hidden=!enabled;drawPhotoAnnotationCanvas();
   bindAttribute(canvas,'aria-label',()=>enabled?t("app.loadPhotoAnnotationEditor.photo.select.a.point.in.the.3d.preview"):t("app.loadPhotoAnnotationEditor.photo.click.to.add.points.around.the.region"));
   if(!enabled)return;
   const menu=$('photo-correspondence-asset');
   setPhotoAnnotationStatus(menu.options.length>1?t("app.loadPhotoAnnotationEditor.select.a.point.in.the.3d.preview.then"):t("app.loadPhotoAnnotationEditor.confirm.the.calibration.of.at.least.one.scan"));
  };
  for(const axis of ['x','y','z']){
   const field=$(`photo-correspondence-${axis}`);
   if(field&&!field.dataset.pointEditBound){field.dataset.pointEditBound='true';field.addEventListener('input',()=>{photoScanPointPicked=false})}
  }
  $('photo-correspondence-pick-point').onclick=()=>{
   const assetId=$('photo-correspondence-asset').value,pointStatus=$('photo-correspondence-point-status');
   if(!assetId){bindText(pointStatus,()=>t("app.loadPhotoAnnotationEditor.choose.a.calibrated.scan.first"));return}
   if(state.asset?.asset_id!==assetId){bindText(pointStatus,()=>t("app.loadPhotoAnnotationEditor.select.the.same.scan.in.the.project.list"));return}
   for(const axis of ['x','y','z'])$(`photo-correspondence-${axis}`).value='';
   photoScanPointPicked=false;
   const started=window.scan2cadViewer?.startPointSelection(point=>{
    if(!Array.isArray(point)||point.length!==3||point.some(value=>!Number.isFinite(value))){
     bindText(pointStatus,()=>t("app.loadPhotoAnnotationEditor.the.point.could.not.be.read.try.another"));return true;
    }
    if(state.asset?.asset_id!==assetId||$('photo-correspondence-asset').value!==assetId){
     bindText(pointStatus,()=>t("app.loadPhotoAnnotationEditor.selection.cancelled.the.selected.scan.changed"));return true;
    }
    point.forEach((value,index)=>$(`photo-correspondence-${['x','y','z'][index]}`).value=String(value));
    photoScanPointPicked=true;$('photo-correspondence-cancel-point').hidden=true;
    bindText(pointStatus,()=>t("app.loadPhotoAnnotationEditor.point.selected.now.click.the.same.location.in"));
    setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.scan.point.selected.click.its.matching.location.in"));
    return true;
   });
   if(!started){bindText(pointStatus,()=>t("app.loadPhotoAnnotationEditor.load.the.selected.scan.into.the.3d.preview"));return}
   $('photo-correspondence-cancel-point').hidden=false;
   bindText(pointStatus,()=>t("app.loadPhotoAnnotationEditor.click.a.point.in.the.3d.preview.the"));
  };
  $('photo-correspondence-cancel-point').onclick=()=>{
   window.scan2cadViewer?.cancelPointSelection();photoScanPointPicked=false;
   $('photo-correspondence-cancel-point').hidden=true;
   bindText($('photo-correspondence-point-status'),()=>t("app.loadPhotoAnnotationEditor.point.selection.cancelled"));
  };
  $('photo-annotation-undo').onclick=()=>{const correspondence=$('photo-annotation-input-mode').value==='correspondence';(correspondence?photoAnnotationState.correspondences:photoAnnotationState.points).pop();drawPhotoAnnotationCanvas();setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.last.point.removed"))};
  $('photo-annotation-clear').onclick=()=>{const correspondence=$('photo-annotation-input-mode').value==='correspondence';if(correspondence)photoAnnotationState.correspondences=[];else photoAnnotationState.points=[];drawPhotoAnnotationCanvas();setPhotoAnnotationStatus(correspondence?t("app.loadPhotoAnnotationEditor.matching.points.cleared"):t("app.loadPhotoAnnotationEditor.outline.cleared"))};
  $('photo-annotation-save').onclick=savePhotoAnnotation;
  $('photo-camera-pose-estimate').onclick=estimatePhotoCameraPose;
  $('photo-camera-pose-confirm').onclick=confirmPhotoCameraPose;
  $('photo-region-project').onclick=projectPhotoRegions;
 }
 const result=await api(`/projects/${projectId}/reference-photos/${photo.photo_id}/annotations`);
 if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId)return;
 photoAnnotationState.annotations=result.annotations||[];renderPhotoAnnotationList();
 const assetMenu=$('photo-correspondence-asset');assetMenu.replaceChildren(translatedOption(()=>t("app.loadPhotoAnnotationEditor.choose.a.calibrated.scan"),''));
 const assets=await api(`/projects/${projectId}/assets`);
 if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId)return;
 for(const asset of assets.filter(item=>item.calibrated===true))assetMenu.add(translatedOption(()=>asset.original_name,asset.asset_id));
 const savedAssetIds=[...new Set(photoAnnotationState.annotations.filter(item=>item.scan_correspondences?.length).map(item=>item.geometry_link?.asset_id).filter(Boolean))];
 if(savedAssetIds.length===1)assetMenu.value=savedAssetIds[0];
 assetMenu.onchange=()=>{window.scan2cadViewer?.cancelPointSelection();photoScanPointPicked=false;$('photo-correspondence-cancel-point').hidden=true;bindText($('photo-correspondence-point-status'),()=>t("app.loadPhotoAnnotationEditor.load.the.selected.scan.into.the.3d.preview.2ccd6c"));photoAnnotationState.cameraPoseProposal=null;photoAnnotationState.confirmedPoseWorkflowId=null;$('photo-camera-pose-result').hidden=true;updatePhotoPoseControls();restoreConfirmedPhotoPose()};updatePhotoPoseControls();
 const registrationMenu=$('photo-camera-pose-registration');registrationMenu.replaceChildren(translatedOption(()=>t("app.loadPhotoAnnotationEditor.choose.a.confirmed.alignment"),''));
 const registrations=await api(`/projects/${projectId}/multiscan`);
 if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId)return;
 const assetNames=new Map(assets.map(item=>[item.asset_id,item.original_name]));
 registrationMenu._registrations=registrations.registrations||[];
 for(const registration of registrationMenu._registrations){
  const label=registration.source_asset_ids.map(id=>assetNames.get(id)||id).join(' + ');
  registrationMenu.add(translatedOption(()=>`${label} — ${registration.workflow_id}`,registration.workflow_id));
 }
 registrationMenu.onchange=()=>{photoAnnotationState.cameraPoseProposal=null;photoAnnotationState.confirmedPoseWorkflowId=null;$('photo-camera-pose-result').hidden=true;$('photo-region-projection-result').hidden=true;$('photo-region-project').hidden=true;updatePhotoPoseControls();restoreConfirmedPhotoPose()};updatePhotoPoseControls();
 await restoreConfirmedPhotoPose();
 if(assetMenu.options.length===1)bindText($('photo-correspondence-controls').querySelector('p'),()=>t("app.loadPhotoAnnotationEditor.confirm.the.calibration.of.at.least.one.scan.43dca0"));
 const image=new Image();await new Promise(resolve=>{
  image.onload=()=>{
   if(photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId){resolve();return}const scale=Math.min(1,1200/image.naturalWidth,900/image.naturalHeight);
   canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
   photoAnnotationState.image=image;drawPhotoAnnotationCanvas();
   setPhotoAnnotationStatus(photoAnnotationState.confirmedPoseWorkflowId
    ?t("app.loadPhotoAnnotationEditor.the.confirmed.camera.position.was.restored.for.the")
    :t("app.loadPhotoAnnotationEditor.click.to.outline.a.region.the.annotation.affects"));
   resolve();
  };
  image.onerror=()=>{if(photoAnnotationState.photoId===photo.photo_id&&photoAnnotationState.projectId===projectId)setPhotoAnnotationStatus(t("app.loadPhotoAnnotationEditor.the.photo.could.not.be.loaded"));resolve()};image.src=photo.url;
 });
}
async function estimatePhotoCameraPose(){
 const {projectId,photoId}=photoAnnotationState,assetId=$('photo-correspondence-asset').value,
  registrationWorkflowId=$('photo-camera-pose-registration')?.value||null,button=$('photo-camera-pose-estimate');
 if(!projectId||!photoId||!assetId||button.disabled)return;
 button.disabled=true;setPhotoAnnotationStatus(t("app.estimatePhotoCameraPose.estimating.camera.position.from.saved.points"));
 try{
  const project=await api(`/projects/${projectId}`);
  const result=await api(`/projects/${projectId}/reference-photos/${photoId}/camera-pose`,'POST',
   {expected_revision:project.revision,...(registrationWorkflowId
    ?{registration_workflow_id:registrationWorkflowId}:{asset_id:assetId})});
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId
   ||$('photo-correspondence-asset').value!==assetId
   ||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  photoAnnotationState.cameraPoseProposal=result;photoAnnotationState.confirmedPoseWorkflowId=null;renderPhotoCameraPoseResult(result);
  setPhotoAnnotationStatus(result.status==='READY_FOR_REVIEW'?t("app.estimatePhotoCameraPose.the.estimate.is.ready.for.review"):t("app.estimatePhotoCameraPose.the.estimate.needs.further.review"));
 }catch(error){
  if(photoAnnotationState.projectId!==projectId||photoAnnotationState.photoId!==photoId
   ||$('photo-correspondence-asset').value!==assetId
   ||($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId)return;
  renderPhotoCameraPoseResult({status:'FAILED',question:error.message||t("app.renderPhotoCameraPoseResult.the.camera.position.could.not.be.estimated")});
  setPhotoAnnotationStatus(t("app.renderPhotoCameraPoseResult.the.camera.position.could.not.be.estimated"));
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
  if(correspondences.length&&(!assetId||!Array.from($('photo-correspondence-asset').options).some(option=>option.value===assetId)))throw localizedError(()=>(t("app.savePhotoAnnotation.choose.a.calibrated.scan.from.the.same.project")));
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
   ?t("app.savePhotoAnnotation.annotation.saved.you.can.estimate.camera.position.from")
   :t("app.savePhotoAnnotation.annotation.saved.in.the.photo.only.geometry.is"));
 }catch(error){setPhotoAnnotationStatus(error.message||t("app.savePhotoAnnotation.the.annotation.could.not.be.saved"));button.disabled=points.length<3}
}
async function uploadReferencePhotos(files){
 if(!state.project)throw localizedError(()=>(t("copy.upload.a.scan.first")));
 const projectId=state.project.id,projectGeneration=projectSelectionGeneration;
 let expectedRevision=revision();
 for(const file of files){
  const result=await api(`/projects/${projectId}/reference-photos?expected_revision=${expectedRevision}&filename=${encodeURIComponent(file.name)}`,'POST',await file.arrayBuffer(),true);
  expectedRevision=result.revision;
  if(state.project?.id===projectId&&projectSelectionGeneration===projectGeneration)updateRevision(result.revision);
 }
 if(state.project?.id!==projectId||projectSelectionGeneration!==projectGeneration)return;
 await refreshReferencePhotos();
 report(()=>t("app.uploadReferencePhotos.photos.added.these.are.visual.references.not.scale",{p1:files.length}));
}
function selectAsset(a){candidateSelectionGeneration++;resetCandidatePreview();window.scan2cadViewer?.clear();state.frame=null;state.asset=a;
 if(!Array.isArray(state.pendingMultiscanAssetIds)||!state.pendingMultiscanAssetIds.includes(a.asset_id)){state.pendingMultiscanAssetIds=null;state.pendingMultiscanCalibratedIds=null;}clearDraft();
 document.querySelectorAll('.scale-preset-btn').forEach(btn=>{btn.classList.remove('is-selected');btn.setAttribute('aria-pressed','false')});
 for(const id of ['wizard-scale-input','wizard-scale-reference','wizard-custom-scale-input','wizard-custom-scale-reference'])if($(id))$(id).value='';
 if($('wizard-custom-scale-panel'))$('wizard-custom-scale-panel').hidden=true;
 resetScaleCalculator();
 bindText($('frame-report'),()=>t("app.selectAsset.model.alignment.is.not.confirmed"));$('frame-confirm').checked=false;
 bindText($('calibration-report'),()=>a.source_kind==='DERIVED_CAD'?t("app.selectAsset.derived.model.units.mm.this.is.not.a"):a.calibrated?t("app.selectAsset.scale.is.saved.in.the.project"):t("app.selectAsset.scale.is.not.confirmed"));
 bindText($('asset'),()=>a.original_name);controls();updateWizardRunAvailability()}
function renderDraft(doc){state.proposal=doc;
 bindText($('proposal'),()=>JSON.stringify(doc,null,2));$('params').replaceChildren();
 bindText($('cad-confirm-label'),()=>doc.family==='COAXIAL_THROUGH_BORE_SLEEVE'?
  t("app.renderDraft.i.confirm.the.coaxial.sleeve.through.hole.axis"):
  (doc.family==='ANGLE_BRACKET_L'?
  t("app.renderDraft.i.confirm.the.l.bracket.arm.holes.and"):
  (doc.family==='GENERAL_ARBITRARY'?
  t("app.renderDraft.i.confirm.the.general.solid.proposal.and.its"):
  (doc.family==='ORGANIC_SPLINE_PROFILE'?
  t("app.renderDraft.i.confirm.the.organic.spline.profile.and.adjusted"):
  (doc.family==='STEPPED_ROTARY_SHAFT'?
  t("app.renderDraft.i.confirm.the.proposed.stepped.rotary.shaft"):
  (doc.family==='CIRCULAR_FLANGE_BOLT_CIRCLE'?
  t("app.renderDraft.i.confirm.the.proposed.flange.and.hole.pattern"):
  (doc.family==='SWEPT_PIPE_ELBOW'?
  t("app.renderDraft.i.confirm.the.proposed.elbow.including.its.bend"):
  t("app.renderDraft.i.confirm.the.plate.with.four.through.holes"))))))));
 if(usesStoredProposalIr(doc.family)){
  const note=document.createElement('p');note.className='muted';
  bindText(note,()=>t("app.renderDraft.cad.will.be.built.from.the.exact.saved"));
  const summary=document.createElement('pre');bindText(summary,()=>JSON.stringify(doc.parameters,null,2));
  $('params').append(note,summary);
 }
 for(const k of (usesStoredProposalIr(doc.family)?[]:parameterKeys(doc.family))){const label=document.createElement('label');bindText(label,()=>labels[k]||k);
  const input=document.createElement('input');input.id='value-'+k;input.type='number';input.step='any';input.min='0.000001';
  input.value=String(doc.parameters[k]);label.append(input);$('params').append(label)}
 $('cad-confirm').checked=false;controls();
}
async function refreshCandidates(){
 if(!state.project)return [];
 const projectId=state.project.id,projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
 const list=await api(`/projects/${projectId}/cad/candidates`);
 if(state.project?.id!==projectId||projectSelectionGeneration!==projectGeneration||candidateSelectionGeneration!==candidateGeneration)return [];
 renderCandidates(list);return list;
}
function renderCandidates(list){
 const menu=$('candidate-list'),keep=menu.value;
 menu.replaceChildren(translatedOption(()=>t("app.clearDraft.choose.a.saved.model"),''));
 for(const [index,candidate] of list.entries()){
  const comparison=candidate.geometry_comparison;
  const previousIndex=comparison?.same_as_candidate_id
   ?list.findIndex(item=>item.candidate_id===comparison.same_as_candidate_id)+1:0;
  const label=()=>(comparison?.status==='IDENTICAL_FILE'&&previousIndex>0
   ?t("app.refreshCandidates.proposal.same.surface.as.proposal",{p1:index+1,p2:previousIndex})
   :t("app.refreshCandidates.proposal",{p1:index+1}));
  menu.add(translatedOption(()=>label(),candidate.candidate_id));
 }
 if(list.some(c=>c.candidate_id===state.candidate?.candidate_id))menu.value=state.candidate.candidate_id;
 else if(list.some(c=>c.candidate_id===keep))menu.value=keep;
 updateModelIdentity();
 controls();
}
function updateModelIdentity(doc=state.candidate){
 const identity=$('wizard-model-identity');
 if(!identity)return;
 if(!doc?.candidate_id){identity.hidden=true;return;}
 const index=[...$('candidate-list').options].findIndex(option=>option.value===doc.candidate_id);
 const sourceName=doc.source_asset_name||
  (state.asset&&state.asset.asset_id===doc.lineage?.source_asset_id?state.asset.original_name:null);
 bindText(identity,()=>`${sourceName||t('viewer.model')} · v${index>=0?index+1:1}`);
 identity.hidden=false;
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
   const prompt=document.createElement('p');prompt.className='warning';bindText(prompt,()=>questionPrompt(question));form.append(prompt);
   if(question.options?.why){
    const why=document.createElement('p');why.className='muted';bindText(why,()=>t("app.renderSavedSurfaceQuestions.reason",{p1:questionReason(question)}));form.append(why);
   }
   if(question.options?.expected_gain||question.options?.expected_reduction){
    const gainVal=question.options.expected_gain||question.options.expected_reduction;
    const gainP=document.createElement('p');gainP.className='muted';
    bindText(gainP,()=>t("app.renderSavedSurfaceQuestions.expected.information.gain",{p1:Number(gainVal).toFixed(2)}));
    form.append(gainP);
   }
   if(question.options?.capture_pose_hint){
    if(window.Scan2CADNbvOverlay?.formatNbvGuidance){
     const nbvInfo=document.createElement('p');nbvInfo.className='muted';
     bindText(nbvInfo,()=>window.Scan2CADNbvOverlay.formatNbvGuidance(question.options.capture_pose_hint));
     form.append(nbvInfo);
    }
    window.scan2cadViewer?.setNbvOverlay?.(question.options.capture_pose_hint);
   }
   const inputContainer=document.createElement('div');inputContainer.className='wizard-typed-input';
   let getAnswer=null;

   if(kind==='PHOTO'||kind==='PHOTO_PAIR'){
    const fileIn=document.createElement('input');fileIn.type='file';fileIn.accept='image/*';fileIn.required=true;
    fileIn.multiple=kind==='PHOTO_PAIR';
    bindAttribute(fileIn,'aria-label',()=>kind==='PHOTO_PAIR'?t("app.renderSavedSurfaceQuestions.upload.two.reference.photos"):t("app.renderSavedSurfaceQuestions.upload.a.reference.photo"));
    const lbl=document.createElement('label');bindText(lbl,()=>kind==='PHOTO_PAIR'?t("app.renderSavedSurfaceQuestions.select.two.photos"):t("copy.choose.a.photo"));lbl.append(fileIn);
    inputContainer.append(lbl);
    getAnswer=async()=>{
     if(!fileIn.files?.length)throw localizedError(()=>(t("copy.choose.a.photo.file")));
     if(kind==='PHOTO_PAIR'&&fileIn.files.length!==2)throw localizedError(()=>(t("app.renderSavedSurfaceQuestions.select.exactly.two.photos")));
     let curRev=state.project?.revision;
     const ids=[];
     for(const file of fileIn.files){
      const resp=await fetch(`/api/v1/projects/${encodeURIComponent(projectId)}/photos?expected_revision=${encodeURIComponent(curRev||0)}&name=${encodeURIComponent(file.name)}`,{
       method:'POST',headers:{'Content-Type':file.type||'image/jpeg'},body:file
      });
      if(!resp.ok)throw localizedError(()=>(t("app.renderSavedSurfaceQuestions.photo.upload.failed")));
      const photoDoc=await resp.json();ids.push(photoDoc.id||photoDoc.photo_id);curRev=photoDoc.revision;
      if(state.project?.id===projectId)updateRevision(curRev);
     }
     return kind==='PHOTO_PAIR'?{photo_ids:ids}:{photo_id:ids[0]};
    };
   }else if(kind==='DIMENSION'){
    const dimIn=document.createElement('input');dimIn.type='number';dimIn.step='any';dimIn.min='0.001';dimIn.required=true;
    bindAttribute(dimIn,"placeholder",()=>t("app.renderSavedSurfaceQuestions.dimension.in.mm"));bindAttribute(dimIn,'aria-label',()=>t("app.renderSavedSurfaceQuestions.critical.dimension.in.mm"));
    const targetIn=document.createElement('input');targetIn.type='text';targetIn.value='extent_mm';
    bindAttribute(targetIn,"placeholder",()=>t("app.renderSavedSurfaceQuestions.dimension.target"));bindAttribute(targetIn,'aria-label',()=>t("app.renderSavedSurfaceQuestions.dimension.name"));
    const lbl=document.createElement('label');bindText(lbl,()=>t("app.renderSavedSurfaceQuestions.dimension.in.mm.8a16bb"));lbl.append(dimIn,targetIn);
    inputContainer.append(lbl);
    getAnswer=()=>({mm:Number(dimIn.value),target:targetIn.value.trim()||'extent_mm'});
   }else if(kind==='MARKER'||kind==='KNOWN_SCALE'||kind==='CALIBRATION'){
    const scaleIn=document.createElement('input');scaleIn.type='number';scaleIn.step='any';scaleIn.min='0.0001';scaleIn.required=true;
    scaleIn.value='1.0';bindAttribute(scaleIn,"placeholder",()=>t("app.renderSavedSurfaceQuestions.scale.mm.unit"));bindAttribute(scaleIn,'aria-label',()=>t("app.renderSavedSurfaceQuestions.scale"));
    const refIn=document.createElement('input');refIn.type='text';refIn.required=true;refIn.value='cmm_bar_01';
    bindAttribute(refIn,"placeholder",()=>t('copy.reference.gauge.id'));bindAttribute(refIn,'aria-label',()=>t("copy.reference.id"));
    const lbl=document.createElement('label');bindText(lbl,()=>t("app.renderSavedSurfaceQuestions.scale.033752"));lbl.append(scaleIn,refIn);
    inputContainer.append(lbl);
    getAnswer=()=>({scale:Number(scaleIn.value),reference_id:refIn.value.trim(),units:'mm'});
   }else if(kind==='FERRET_SCAN'||kind==='FERRET_PATCH'||kind==='QUEST_VIEW'){
    const aSelect=document.createElement('select');bindAttribute(aSelect,'aria-label',()=>t("app.renderSavedSurfaceQuestions.additional.scan"));
    for(const asset of (assets||[]).filter(item=>item.source_kind==='SCAN'))aSelect.add(translatedOption(()=>asset.original_name||asset.asset_id,asset.asset_id));
    inputContainer.append(aSelect);
    getAnswer=()=>({asset_id:aSelect.value});
   }

   form.append(inputContainer);
   const status=document.createElement('p');status.className='muted';status.setAttribute('role','status');form.append(status);
   const submitBtn=document.createElement('button');submitBtn.type='submit';bindText(submitBtn,()=>t("app.renderSavedSurfaceQuestions.submit.answer.and.continue"));
   form.append(submitBtn);

   form.addEventListener('submit',event=>{
    event.preventDefault();
    submitBtn.disabled=true;bindText(status,()=>t("app.renderSavedSurfaceQuestions.processing.your.answer"));
    run(async()=>{
     try{
      const ans=await (typeof getAnswer==='function'?getAnswer():{action:'CONFIRM'});
      const curRev=state.project?.revision;
      await api(`/questions/${encodeURIComponent(question.id)}/resolve`,'POST',{
       answer:JSON.stringify(ans),
       expected_revision:curRev!==undefined?Number(curRev):null
      });
      bindText(status,()=>t("app.renderSavedSurfaceQuestions.answer.submitted.processing.continues"));
      window.scan2cadViewer?.clearNbvOverlay?.();
      const selector=$('wizard-project-select');if(selector.value===projectId)void openProject(projectId,{reload:true});
     }catch(err){
      bindText(status,()=>t("copy.error",{p1:err.message||err}));submitBtn.disabled=false;
     }
    });
   });

   if(question.options?.can_skip){
    const skipBtn=document.createElement('button');skipBtn.type='button';bindText(skipBtn,()=>t("app.renderSavedSurfaceQuestions.skip.and.continue"));
    skipBtn.addEventListener('click',()=>{
     skipBtn.disabled=true;bindText(status,()=>t("app.renderSavedSurfaceQuestions.skipping.the.question"));
     run(async()=>{
      try{
       const curRev=state.project?.revision;
       await api(`/questions/${encodeURIComponent(question.id)}/resolve`,'POST',{
        answer:JSON.stringify({action:'SKIP'}),
        expected_revision:curRev!==undefined?Number(curRev):null
       });
       bindText(status,()=>t("app.renderSavedSurfaceQuestions.question.skipped"));
       window.scan2cadViewer?.clearNbvOverlay?.();
       const selector=$('wizard-project-select');if(selector.value===projectId)void openProject(projectId,{reload:true});
      }catch(err){
       bindText(status,()=>t("app.renderSavedSurfaceQuestions.the.question.could.not.be.skipped"));skipBtn.disabled=false;
      }
     });
    });
    form.append(skipBtn);
   }
   host.append(form);
   continue;
  }
  const form=document.createElement('form');form.className='wizard-card';
  const prompt=document.createElement('p');prompt.className='warning';bindText(prompt,()=>questionPrompt(question));form.append(prompt);
  const intent=document.createElement('select');bindAttribute(intent,'aria-label',()=>t("app.renderSavedSurfaceQuestions.how.to.answer.a.surface.question"));
  for(const [value,key] of [['KNOWN_DIMENSION','app.renderSavedSurfaceQuestions.i.know.a.dimension'],['INTENTIONAL_OPEN_BOUNDARY','app.renderSavedSurfaceQuestions.leave.this.area.open'],['ADD_SCAN','app.renderSavedSurfaceQuestions.add.another.aligned.scan']])intent.add(translatedOption(()=>t(key),value));
  form.append(intent);
  const dimension=document.createElement('div');
  const feature=document.createElement('select');bindAttribute(feature,'aria-label',()=>t("app.renderSavedSurfaceQuestions.known.dimension"));
  feature.add(translatedOption(()=>t("app.renderSavedSurfaceQuestions.thickness"),'THICKNESS'));feature.add(translatedOption(()=>t("app.renderSavedSurfaceQuestions.hole.diameter"),'HOLE_DIAMETER'));
  const value=document.createElement('input');value.type='number';value.min='0';value.step='any';value.required=true;bindAttribute(value,'aria-label',()=>t("app.renderSavedSurfaceQuestions.dimension.in.mm"));
  const dimensionLabel=document.createElement('label');bindText(dimensionLabel,()=>t("app.renderSavedSurfaceQuestions.dimension.in.mm.1bcce2"));dimensionLabel.append(value);
  dimension.append(feature,dimensionLabel);form.append(dimension);
  const boundary=document.createElement('textarea');boundary.required=true;boundary.maxLength=500;bindAttribute(boundary,"placeholder",()=>t("app.renderSavedSurfaceQuestions.describe.the.boundary.or.surface.that.should.remain"));bindAttribute(boundary,'aria-label',()=>t("app.renderSavedSurfaceQuestions.open.boundary.description"));form.append(boundary);
  const assetSelect=document.createElement('select');bindAttribute(assetSelect,'aria-label',()=>t("app.renderSavedSurfaceQuestions.calibrated.scan"));
  assetSelect.add(translatedOption(()=>t("ui.option.choose.a.scan"),''));
  for(const asset of assets.filter(item=>item.calibrated&&item.source_kind==='SCAN'))assetSelect.add(translatedOption(()=>asset.original_name,asset.asset_id));
  form.append(assetSelect);
  const status=document.createElement('p');status.className='muted';status.setAttribute('role','status');form.append(status);
  const submit=document.createElement('button');submit.type='submit';bindText(submit,()=>t("app.renderSavedSurfaceQuestions.save.answer.and.continue"));form.append(submit);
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
   submit.disabled=true;bindText(status,()=>t("app.renderSavedSurfaceQuestions.checking.your.answer"));
   run(async()=>{
    try{
     await api(`/questions/${encodeURIComponent(question.id)}/resolve`,'POST',{answer:JSON.stringify(answer)});
     bindText(status,()=>t("app.renderSavedSurfaceQuestions.answer.saved.processing.can.continue.with.the.same"));
     const selector=$('wizard-project-select');if(selector.value===projectId)void openProject(projectId,{reload:true});
    }catch(error){
     const code=error.data?.detail?.code;
     const messages={get INVALID_SURFACE_ANSWER(){return t("app.renderSavedSurfaceQuestions.enter.a.valid.answer")},get SOURCE_CHANGED(){return t("app.renderSavedSurfaceQuestions.the.source.scan.changed.the.question.remains.open")},
      get WORKFLOW_NOT_WAITING(){return t("app.renderSavedSurfaceQuestions.this.workflow.is.no.longer.waiting.for.the")},get WORKFLOW_BINDING_INVALID(){return t("app.renderSavedSurfaceQuestions.the.question.could.not.be.safely.linked.to")},
      get REGISTRATION_REQUIRED(){return t("app.renderSavedSurfaceQuestions.select.a.calibrated.confirmed.alignment.containing.the.existing")},get REGISTRATION_INVALID(){return t("app.renderSavedSurfaceQuestions.scan.registration.could.not.be.verified")}};
     bindText(status,()=>messages[code]||t("app.renderSavedSurfaceQuestions.the.answer.could.not.be.saved.the.question"));submit.disabled=false;
    }
   });
  });
  host.append(form);
 }
}
function renderProjectResume(snapshot=savedResumeSnapshot){
 const panel=$('wizard-resume'),actions=$('wizard-resume-actions');if(!panel||!actions)return;
 savedResumeSnapshot=snapshot;
 const current=!!snapshot&&!!state.project&&snapshot.projectId===state.project.id;
 panel.hidden=!current||!!state.asset||!!state.candidate||!!state.reconstructionJob;
 if(!current){actions.replaceChildren();return;}
 const groups=[
  ['home.resumeQuestions',snapshot.questions.filter(item=>item.status==='PENDING').length,'wizard-saved-questions'],
  ['home.resumeAlignments',listPendingMultiscanReviews(snapshot.workflows).length,'wizard-multiscan-select'],
  ['home.resumeEdits',cleaningHistoryOptions(snapshot.workflows).length,'wizard-cleaning-select'],
  ['home.resumeModels',snapshot.candidates.length,'wizard-model-select'],
  ['home.resumeScans',snapshot.assets.length,'wizard-scan-select'],
 ].filter(([,count])=>count>0);
 panel.hidden=panel.hidden||!groups.length;
 const signature=JSON.stringify([snapshot.projectId,groups]);
 if(actions.dataset.signature===signature)return;
 actions.dataset.signature=signature;actions.replaceChildren();
 for(const [key,count,target] of groups){
  const button=document.createElement('button');button.type='button';button.className='quiet-button';button.dataset.resumeTarget=target;
  bindText(button,()=>t(key,{count}));
  button.onclick=()=>{
   if($('editor-workspace')?.dataset.sourcesCollapsed==='true')$('workspace-sources-toggle')?.click();
   if($('wizard-saved-projects'))$('wizard-saved-projects').open=true;
   const destination=$(target),focus=destination?.matches('select')?destination:destination?.querySelector('input,select,button,textarea');
   destination?.scrollIntoView({block:'nearest'});focus?.focus({preventScroll:true});
  };
  actions.append(button);
 }
}
function renderSavedItems(assets,candidates,workflows,questions,projectId){
 const preserve=(menu,previous,fallback='')=>{
  const values=[...menu.options].map(option=>option.value);
  menu.value=previous&&values.includes(previous)?previous:values.includes(fallback)?fallback:'';
 };
 const models=$('wizard-model-select'),previousModel=models.value;
 models.replaceChildren(translatedOption(()=>t("ui.option.choose.a.model"),''));
 for(const [index,candidate] of candidates.entries())models.add(translatedOption(()=>t("app.refreshCandidates.proposal",{p1:index+1}),candidate.candidate_id));
 preserve(models,previousModel,state.candidate?.candidate_id);
 const scans=$('wizard-scan-select'),previousScan=scans.value;
 scans.replaceChildren(translatedOption(()=>t("ui.option.choose.a.scan"),''));
 for(const asset of assets)scans.add(translatedOption(()=>asset.original_name,asset.asset_id));
 preserve(scans,previousScan,state.asset?.asset_id);
 const cleanings=$('wizard-cleaning-select'),previousCleaning=cleanings.value;
 cleanings.replaceChildren(translatedOption(()=>t("app.module.choose.an.edit"),''));
 for(const item of cleaningHistoryOptions(workflows))cleanings.add(translatedOption(()=>item.label,item.id));
 preserve(cleanings,previousCleaning);
 const multiscanReviews=listPendingMultiscanReviews(workflows);
 const multiscanMenu=$('wizard-multiscan-select'),previousMultiscan=multiscanMenu.value;
 multiscanMenu.replaceChildren(translatedOption(()=>t("app.module.choose.an.alignment"),''));
 for(const item of multiscanReviews){
  const sources=()=>(item.sourceNames.length?item.sourceNames.join(' + '):t("app.module.multiple.scans"));
  const updated=()=>Number.isFinite(Date.parse(item.updatedAt))?` · ${new Date(item.updatedAt).toLocaleString(getIntlLocale())}`:'';
  multiscanMenu.add(translatedOption(()=>`${sources()}${updated()}`,item.id));
 }
 preserve(multiscanMenu,previousMultiscan);
 $('wizard-saved-models').hidden=!candidates.length;$('wizard-saved-scans').hidden=!assets.length;
 $('wizard-saved-cleaning').hidden=cleanings.options.length===1;$('wizard-saved-multiscan').hidden=!multiscanReviews.length;
 $('wizard-open-model').disabled=!models.value;$('wizard-open-scan').disabled=!scans.value;
 $('wizard-open-cleaning').disabled=!cleanings.value;$('wizard-open-multiscan').disabled=!multiscanMenu.value;
 // Reopening the sidebar must not replace an unchanged answer form or its draft.
 const signature=JSON.stringify([projectId,questions,assets.map(asset=>[asset.asset_id,asset.calibrated])]);
 if(signature!==savedQuestionsSignature){renderSavedSurfaceQuestions(questions,assets,projectId);savedQuestionsSignature=signature;}
 else $('wizard-saved-questions').hidden=!$('wizard-saved-questions-list').childElementCount;
 const pendingQuestionCount=questions.filter(question=>question.status==='PENDING').length;
 savedItemsStatus=()=>pendingQuestionCount?t("app.module.this.project.is.waiting.for.an.answer.about"):multiscanReviews.length?t("app.module.this.project.has.a.scan.alignment.waiting.for"):cleanings.options.length>1?t("app.module.choose.a.model.scan.or.unfinished.edit"):candidates.length?t("copy.choose.a.model.to.review"):assets.length?t("app.module.this.project.has.no.model.yet.continue.with"):t("app.module.this.project.has.no.scan.yet");
 bindText($('wizard-saved-status'),savedItemsStatus);
 renderProjectResume({assets,candidates,workflows,questions,projectId});
}
async function refreshCurrentSavedItems(){
 const project=state.project,projectId=project?.id;if(!projectId)return;
 const generation=++savedItemsRefreshGeneration,projectGeneration=projectSelectionGeneration;
 const selectionGeneration=savedProjectGeneration,expectedRevision=revision();
 const [assets,candidates,workflows,questions]=await Promise.all([
  api(`/projects/${projectId}/assets`),api(`/projects/${projectId}/cad/candidates`),
  api(`/projects/${projectId}/workflows`),api(`/projects/${projectId}/questions`),
 ]);
 if(generation!==savedItemsRefreshGeneration||state.project?.id!==projectId||
  projectGeneration!==projectSelectionGeneration||selectionGeneration!==savedProjectGeneration||revision()!==expectedRevision)return;
 const menu=$('wizard-project-select');
 if(![...menu.options].some(option=>option.value===projectId))menu.add(translatedOption(()=>projectChoiceName(project),projectId));
 menu.value=projectId;
 renderSavedItems(assets,candidates,workflows,questions,projectId);
}
const savedProjects=$('wizard-saved-projects');
if(savedProjects)savedProjects.addEventListener('toggle',()=>{
 if(savedProjects.open){if(state.project)run(refreshCurrentSavedItems);else void refreshProjectLibrary();}
});
$('workspace-sources-toggle')?.addEventListener('click',()=>{
 if($('editor-workspace')?.dataset.sourcesCollapsed==='false')run(refreshCurrentSavedItems);
});
function enterProjectWorkspace(){
 document.querySelector('#studio-primary-nav a[href="#editor-panel"]')?.click();
 if(currentWizardStep===1&&!$('wizard-resume')?.hidden)$('wizard-resume-title')?.focus({preventScroll:true});
}
function applyProjectSnapshot(snapshot){
 const {project,assets,candidates,photos,workflows,questions,reconstruction,job}=snapshot;
 invalidateCleaningReview();clearCleaningExclusions();clearCleaningHistory();
 projectSelectionGeneration++;candidateSelectionGeneration++;savedProjectGeneration++;savedItemsRefreshGeneration++;
 savedResumeSnapshot=null;savedItemsStatus=null;state.project=project;state.multiscan=null;
 $('compiler-downloads')?.replaceChildren();if($('compiler-validation'))bindText($('compiler-validation'),()=>'');
 state.pendingMultiscanAssetIds=null;state.pendingMultiscanCalibratedIds=null;
 syncWorkspaceVisibility();clearAsset();updateRevision(project.revision);
 $('project-list').value=project.id;$('wizard-project-select').value=project.id;
 renderAssets(assets);renderCandidates(candidates);renderReferencePhotos(photos,project.id);
 setWizardStep(1);
 feedbackMessage=()=>'';renderWorkflowFeedback();
 if(reconstruction&&job){
  const jobAssetId=reconstruction.payload?.asset_id||reconstruction.asset_id;
  const jobAsset=assets.find(asset=>asset.asset_id===jobAssetId);
  if(jobAsset){selectAsset(jobAsset);$('asset-list').value=jobAsset.asset_id;renderCandidates(candidates);}
  state.reconstructionJobId=reconstruction.id;
  state.reconstructionPrompt=()=>t('app.module.reconstruction.finished.review.the.proposal.and.available.evidence');
  renderReconstructionProgress(job);setWizardStep(3);
 }
 renderSavedItems(assets,candidates,workflows,questions,project.id);
 renderProjectsOverview(state.projects);
 if(reconstruction&&job&&ACTIVE_JOB_STATES.includes(job.status)){
  const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
  const sameProject=()=>state.project?.id===project.id&&projectSelectionGeneration===projectGeneration;
  pollReconstructionJob(reconstruction.id,project.id,sameProject).then(result=>{
   if(result&&sameProject()&&candidateSelectionGeneration===candidateGeneration)void showCandidateResult(result,state.reconstructionPrompt);
  }).catch(error=>{if(sameProject())report(()=>projectErrorMessage(error),'error');});
 }
}
async function openProject(id,{enterWorkspace=false,reload=false}={}){
 if(!id)return false;
 const generation=++projectOpenGeneration;
 if(!reload&&state.project?.id===id){
  pendingProjectId='';$('project-list').value=id;$('wizard-project-select').value=id;
  bindText($('wizard-saved-status'),savedItemsStatus||(()=>''));
  setProjectFeedback();syncProjectActions();
  if(enterWorkspace)enterProjectWorkspace();
  return true;
 }
 pendingProjectId=id;syncProjectActions();
 const project=state.projects.find(item=>item.id===id),name=project?.name||id;
 setProjectFeedback(()=>t('home.opening',{name}));
 bindText($('wizard-saved-status'),()=>t('home.opening',{name}));
 try{
  const snapshot=await readProjectSnapshot(path=>api(path,'GET',null,false,20_000),id);
  if(generation!==projectOpenGeneration)return false;
  applyProjectSnapshot(snapshot);setProjectFeedback();
  if(enterWorkspace)enterProjectWorkspace();
  return true;
 }catch(error){
  if(generation!==projectOpenGeneration)return false;
  const message=()=>t('home.openFailed',{name})+' '+projectErrorMessage(error);
  setProjectFeedback(message,'error',()=>openProject(id,{enterWorkspace,reload}));
  bindText($('wizard-saved-status'),message);
  $('project-list').value=state.project?.id||'';$('wizard-project-select').value=state.project?.id||'';
  if(document.body.dataset.studioView!=='projects')report(message,'error');
  return false;
 }finally{
  if(generation===projectOpenGeneration){pendingProjectId='';syncProjectActions();}
 }
}
if($('wizard-project-select'))$('wizard-project-select').onchange=()=>openProject($('wizard-project-select').value);
if($('wizard-model-select'))$('wizard-model-select').onchange=()=>{
 savedProjectGeneration++;candidateSelectionGeneration++;resetCandidatePreview();$('wizard-open-model').disabled=!$('wizard-model-select').value;
};
if($('wizard-scan-select'))$('wizard-scan-select').onchange=()=>{
 savedProjectGeneration++;resetCandidatePreview();$('wizard-open-scan').disabled=!$('wizard-scan-select').value;
};
if($('wizard-multiscan-select'))$('wizard-multiscan-select').onchange=()=>{
 savedProjectGeneration++;resetCandidatePreview();$('wizard-open-multiscan').disabled=!$('wizard-multiscan-select').value;
};
if($('wizard-cleaning-select'))$('wizard-cleaning-select').onchange=()=>{
 savedProjectGeneration++;resetCandidatePreview();$('wizard-open-cleaning').disabled=!$('wizard-cleaning-select').value;
};
if($('wizard-open-cleaning'))$('wizard-open-cleaning').onclick=()=>run(async()=>{
 const id=$('wizard-cleaning-select').value;if(!state.project||!id)throw localizedError(()=>(t("app.module.choose.an.unfinished.edit")));
 const projectId=state.project.id,generation=++savedProjectGeneration;
 $('advanced-tools-section').open=true;$('scan-cleaning-panel').open=true;
 await openCleaningWorkflow(id);
 if(generation===savedProjectGeneration&&state.project?.id===projectId)$('scan-cleaning-panel').scrollIntoView({block:'start'});
});
if($('wizard-open-scan'))$('wizard-open-scan').onclick=()=>openSavedScan($('wizard-scan-select').value);
if($('wizard-open-multiscan'))$('wizard-open-multiscan').onclick=()=>run(async()=>{
 const workflowId=$('wizard-multiscan-select').value,projectId=state.project?.id;
 if(!projectId||!workflowId)throw localizedError(()=>(t("app.module.choose.an.unfinished.scan.alignment")));
 const generation=++savedProjectGeneration,button=$('wizard-open-multiscan');button.disabled=true;
 try{
  const status=await api(`/projects/${projectId}/multiscan/${workflowId}`);
  if(generation!==savedProjectGeneration||state.project?.id!==projectId)return;
  if(status.status!=='REVIEW_REQUIRED')throw localizedError(()=>(t("app.module.this.proposal.is.no.longer.awaiting.review.reload")));
  const savedPreview=await api(`/projects/${projectId}/multiscan/${workflowId}/preview`);
  if(generation!==savedProjectGeneration||state.project?.id!==projectId)return;
  if(savedPreview.status!=='REVIEW_REQUIRED'||savedPreview.revision!==status.revision)
   throw localizedError(()=>(t("app.module.the.project.changed.while.restoring.the.proposal.reload")));
  updateRevision(status.revision);
  renderMultiscanReview({...status,...savedPreview,workflow_id:workflowId});
  setWizardStep(1);
  bindText($('wizard-saved-status'),()=>t("app.module.the.restored.alignment.proposal.is.waiting.for.your"));
 }catch(error){button.disabled=false;throw error;}
});
if($('wizard-open-model'))$('wizard-open-model').onclick=()=>run(async()=>{
 const projectId=state.project?.id,id=$('wizard-model-select').value,generation=++savedProjectGeneration;
 candidateSelectionGeneration++;
 if(!projectId||!id)throw localizedError(()=>(t("app.module.choose.a.saved.model")));
 $('wizard-open-model').disabled=true;bindText($('wizard-saved-status'),()=>t("app.module.loading.saved.model"));
 try{
  const doc=await readCandidateForReview(projectId,id);
  if(generation!==savedProjectGeneration||state.project?.id!==projectId||$('wizard-model-select').value!==id)return;
  const storedCheck=window.Scan2CADErrorCopy?.savedCandidateValidation(doc);
  if(!storedCheck){
    bindText($('wizard-saved-status'),()=>t("app.module.the.model.could.not.be.loaded.or.verified"));return;
  }
  const checked=storedCheck;
  if(!['VALID','OPEN_SURFACE'].includes(checked.status)){
   bindText($('wizard-saved-status'),()=>t("app.module.the.model.could.not.be.verified.try.another"));return;
  }
  renderReviewedCandidate(doc,checked);
  bindText($('wizard-saved-status'),()=>checked.status==='OPEN_SURFACE'
   ?t("app.module.open.surface.loaded.for.review.it.is.not")
   :t("app.module.candidate.loaded.for.review"));
  void loadCandidatePreviews(doc,projectId,id,()=>generation===savedProjectGeneration&&state.project?.id===projectId&&$('wizard-model-select').value===id);
 }catch(error){
  if(generation===savedProjectGeneration&&state.project?.id===projectId)bindText($('wizard-saved-status'),()=>error.name==='TimeoutError'
   ?t("app.module.the.server.did.not.respond.in.time.try")
   :t("app.module.the.model.could.not.be.loaded.or.verified"));
  throw error;
 }finally{
  if(generation===savedProjectGeneration)$('wizard-open-model').disabled=!$('wizard-model-select').value;
 }
});
async function readCandidateForReview(projectId,id){
 const doc=await api(`/projects/${projectId}/cad/candidates/${id}`,'GET',null,false,15_000);
 const storedValidation=doc.validation||{};
 const verifiedValidation=await api(`/projects/${projectId}/cad/candidates/${id}/validate`,'GET',null,false,30_000);
 doc.validation=window.Scan2CADErrorCopy?.mergeCandidateValidation(storedValidation,verifiedValidation)
  ||{...storedValidation,...verifiedValidation};
 doc.result_assessment=doc.validation?.result_assessment??null;
 return doc;
}
function renderReviewedCandidate(doc,checked){
 doc.validation={...doc.validation,...checked,volume_mm3:checked.status==='OPEN_SURFACE'?null:doc.validation?.volume_mm3};
 const metrology=doc.lineage?.metrology||{},rms=typeof metrology.rms_deviation_mm==='number'?metrology.rms_deviation_mm:NaN;
 const grade=$('m-stat-grade'),trusted=metrology.calibrated===true&&metrology.certified===true;
 if(grade){
  bindText(grade,()=>window.Scan2CADErrorCopy?.metrologyStatusLabel(metrology)||t('app.module.not.verified'));
  grade.classList.toggle('is-trusted',trusted);grade.classList.toggle('is-estimated',!trusted&&Number.isFinite(rms));
  grade.classList.toggle('is-unknown',!trusted&&!Number.isFinite(rms));
 }
 if($('m-stat-rms'))bindText($('m-stat-rms'),()=>Number.isFinite(rms)?`${rms.toFixed(3)} mm`:t('app.module.not.measured'));
 if($('m-stat-volume'))bindText($('m-stat-volume'),()=>doc.validation.volume_mm3!=null?`${Math.round(doc.validation.volume_mm3).toLocaleString()} mm³`:'—');
 if($('m-stat-prims'))bindText($('m-stat-prims'),()=>Number.isFinite(doc.lineage?.primitives_detected_count)?t('app.module.features',{p1:doc.lineage.primitives_detected_count}):t('app.module.unknown'));
 if($('hub-code-deviation-badge')){bindText($('hub-code-deviation-badge'),()=>'');$('hub-code-deviation-badge').className='hub-code-deviation-badge';$('hub-code-deviation-badge').hidden=true;}
 $('candidate-list').value=doc.candidate_id;renderCandidate(doc);setWizardResultCopy(doc);renderWizardDownloads(doc);setWizardStep(4);
}
function setCandidatePreviewFeedback(key=null,retry=null){
 const feedback=$('viewer-preview-feedback'),button=$('viewer-preview-retry');
 if(feedback){
  bindText(feedback,()=>key?t(key):'');feedback.hidden=!key;
  feedback.dataset.kind=retry?'error':'info';feedback.setAttribute('role',retry?'alert':'status');
 }
 if(button){button.hidden=!retry;button.onclick=retry?()=>void retry():null;}
}
function resetCandidatePreview(){
 candidatePreviewGeneration++;setCandidatePreviewFeedback();
 if($('hub-review-script-result')){$('hub-review-script-result').hidden=true;$('hub-review-script-result').onclick=null;}
 if($('hub-code-status'))bindText($('hub-code-status'),()=>'');
}
function beginCandidatePreview(clearSource=false){
 const generation=++candidatePreviewGeneration;
 if(clearSource)window.scan2cadViewer?.clear();else window.scan2cadViewer?.clearCadPreview?.();
 setCandidatePreviewFeedback('viewer.loadingModel');return generation;
}
function restoreCandidatePreviewEvidence(doc){
 window.scan2cadViewer?.setUnknownRegions(window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(doc)||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(doc)||[]);
 window.scan2cadViewer?.setGeometryEvidence(doc.validation?.geometry_evidence||doc.lineage?.geometry_evidence||null);
}
async function loadModelPreview(projectId,candidateId,stillSelected=()=>true){
 const projectGeneration=projectSelectionGeneration,selectionGeneration=candidateSelectionGeneration;
 const generation=beginCandidatePreview();
 const isCurrent=()=>generation===candidatePreviewGeneration&&state.project?.id===projectId&&
  projectGeneration===projectSelectionGeneration&&selectionGeneration===candidateSelectionGeneration&&stillSelected();
 try{
  const preview=await api(`/projects/${projectId}/cad/candidates/${encodeURIComponent(candidateId)}/preview`,'GET',null,false,20_000);
  if(!isCurrent())return null;
  window.scan2cadViewer?.setCadPreview(preview);
  if(state.candidate?.candidate_id===candidateId)restoreCandidatePreviewEvidence(state.candidate);
  setCandidatePreviewFeedback();return preview;
 }catch(error){
  if(isCurrent()){
   window.scan2cadViewer?.clearCadPreview?.();
   setCandidatePreviewFeedback('viewer.previewFailed',()=>{
    if(isCurrent())return loadModelPreview(projectId,candidateId,stillSelected);
   });
  }
  return null;
 }
}
async function loadCandidatePreviews(doc,projectId,id,isCurrent){
 const generation=beginCandidatePreview(true);
 const current=()=>generation===candidatePreviewGeneration&&isCurrent();
 const sourceAssetId=window.Scan2CADErrorCopy?.candidateSourceAssetId(doc,state.project?.assets);
 const results=await Promise.allSettled([
  sourceAssetId?api(`/projects/${projectId}/assets/${sourceAssetId}/preview?max_points=3000`,'GET',null,false,20_000):Promise.resolve(null),
  api(`/projects/${projectId}/cad/candidates/${id}/preview`,'GET',null,false,20_000),
 ]);
 if(!current())return;
 let scanMissing=!!sourceAssetId&&results[0].status!=='fulfilled';
 let cadMissing=results[1].status!=='fulfilled';
 try{if(results[0].status==='fulfilled'&&results[0].value)window.scan2cadViewer?.setPreview(results[0].value);}catch{scanMissing=true;}
 try{if(results[1].status==='fulfilled')window.scan2cadViewer?.setCadPreview(results[1].value);}catch{cadMissing=true;window.scan2cadViewer?.clearCadPreview?.();}
 restoreCandidatePreviewEvidence(doc);
 if(scanMissing||cadMissing){
  setCandidatePreviewFeedback(cadMissing?'viewer.previewFailed':'viewer.scanPreviewFailed',()=>{
   if(current())return loadCandidatePreviews(doc,projectId,id,isCurrent);
  });
  bindText($('wizard-saved-status'),()=>t('app.loadSavedCandidatePreviews.model.loaded.for.review',{p1:scanMissing?t('app.loadSavedCandidatePreviews.the.original.scan.could.not.be.loaded'):'',p2:cadMissing?t('app.loadSavedCandidatePreviews.the.model.s.3d.preview.could.not.be'):''}));
 }else setCandidatePreviewFeedback();
}
function renderCandidate(doc){
 const compiled=window.Scan2CADErrorCopy?.isCompilerCandidate(doc)===true;
 state.candidate=doc;
 updateModelIdentity(doc);
 if($('hub-review-script-result')){$('hub-review-script-result').hidden=true;$('hub-review-script-result').onclick=null;}
 $('cad-autotune').hidden=compiled||doc.cad_ir?.family!=='PLATE_FOUR_HOLES';
 window.scan2cadViewer?.cancelCadFeatureSelection?.();
 $('cad-feature-select').disabled=true;bindText($('cad-feature-select-status'),()=>t("app.renderCandidate.load.the.cad.surface.preview.to.select.a"));
 $('cad-feature-tree').replaceChildren();$('cad-feature-tree').hidden=true;
 window.scan2cadViewer?.setUnknownRegions(window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(doc)||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(doc)||[]);
 window.scan2cadViewer?.setGeometryEvidence(doc.validation?.geometry_evidence||doc.lineage?.geometry_evidence||null);
  const assessment=Object.prototype.hasOwnProperty.call(doc,'result_assessment')
   ?doc.result_assessment:doc.lineage?.result_assessment;
 const open=isOpenSurfaceCandidate(doc);
 const geometryLabel=()=>({get VALID_BREP(){return t("app.renderCandidate.closed.brep.solid")},get OPEN_SURFACE(){return t("app.renderCandidate.open.surface")},INSUFFICIENT_DATA:t("copy.not.enough.data"),get AMBIGUOUS(){return t("app.renderCandidate.ambiguous.result")},get FAILED(){return t("app.renderCandidate.invalid.geometry")},get REVIEW_REQUIRED(){return t("app.renderCandidate.awaiting.review")}}[assessment?.geometry_status]||t("app.module.not.verified"));
 const validationLabel=()=>({get VALID(){return t("app.renderCandidate.valid")},get INVALID(){return t("app.renderCandidate.invalid")},INSUFFICIENT_DATA:t("copy.not.enough.data"),get REVIEW_REQUIRED(){return t("app.renderCandidate.awaiting.review")}}[assessment?.validation_status]||t("app.module.not.verified"));
 const confirmable=assessment?.geometry_status==='VALID_BREP'&&assessment.validation_status==='VALID'&&assessment.transport_status==='STEP_ROUNDTRIP_VALID';
 const approvalLabel=()=>(assessment?.user_confirmed?t("app.renderCandidate.confirmed.by.you"):confirmable?t("app.renderCandidate.waiting.for.your.confirmation"):t("app.renderCandidate.cannot.be.approved.as.a.brep.solid"));
 const assessmentCopy=()=>(assessment?t("app.renderCandidate.geometry.validation.step.transfer.candidate",{p1:geometryLabel(),p2:validationLabel(),p3:assessment.transport_status==='STEP_ROUNDTRIP_VALID'?t("app.renderCandidate.verified"):t("app.renderCandidate.not.verified"),p4:approvalLabel()}):'');
 if($('candidate-confirm'))$('candidate-confirm').hidden=!(confirmable&&assessment.user_confirmed!==true&&
  Object.prototype.hasOwnProperty.call(doc,'result_assessment'));
 const cannotConfirmReason=()=>(window.Scan2CADErrorCopy?.candidateCannotConfirmReason?window.Scan2CADErrorCopy.candidateCannotConfirmReason(doc):'');
 const cannotConfirmEl=$('candidate-cannot-confirm-reason');
 if(cannotConfirmEl){
  const reasonContainer=$(open?'wizard-open-surface-help':'candidate-approval');
  if(reasonContainer&&cannotConfirmEl.parentElement!==reasonContainer)reasonContainer.append(cannotConfirmEl);
  if(!confirmable&&cannotConfirmReason()){
   bindText(cannotConfirmEl,()=>cannotConfirmReason());
   cannotConfirmEl.hidden=false;
   cannotConfirmEl.className='candidate-cannot-confirm';
  } else {
   cannotConfirmEl.hidden=true;
   bindText(cannotConfirmEl,()=>'');
  }
 }
 const deviation=doc.validation?.simplification_deviation?.max_mm;
 const planarFitDeviation=doc.validation?.planar_patch_aggregation?.max_projection_mm;
 const qualityReview=doc.validation?.simplification_quality_review?.status==='REVIEW_REQUIRED';
 bindText($('lineage'),()=>assessmentCopy()+t("app.renderCandidate.the.model.is.saved.as.a.candidate.for")+
  (compiled?t('compiler.originHelp'):doc.lineage?.parent_candidate_id?t("app.renderCandidate.created.by.editing.an.earlier.model"):t("app.renderCandidate.the.original.scan.is.preserved"))+
  (Number.isFinite(deviation)?t("app.renderCandidate.estimated.maximum.simplification.deviation.from.samples.mm.this",{p1:deviation.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4})}):'')+
  (Number.isFinite(planarFitDeviation)&&planarFitDeviation>0?t("app.renderCandidate.estimated.surface.fitting.deviation.mm.this.is.not",{p1:planarFitDeviation.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4})}):'')+
  (qualityReview?t("app.renderCandidate.estimated.deviation.exceeded.the.simplification.limit.check.the"):'')+
  (!compiled&&!candidateHasEditableParameters(doc)?t("app.renderCandidate.this.mesh.cannot.be.edited.through.dimensions.continue"):''));
 $('rebuild-params').replaceChildren();
 for(const key of candidateHasEditableParameters(doc)?parameterKeys(doc.cad_ir.family):[]){
  const label=document.createElement('label');bindText(label,()=>labels[key]+t("app.renderCandidate.locked"));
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
  bindText(button,()=>`${feature.operation} · ${featureId} · ${labels[binding.parameter_key]||binding.parameter_key}`);
  button.onclick=()=>{
   window.scan2cadViewer?.selectCadFeature?.(featureId);
   tree.querySelectorAll('button[data-feature-id]').forEach(node=>node.setAttribute('aria-pressed',String(node===button)));
   bindText($('cad-feature-select-status'),()=>t("app.renderCadFeatureTree.feature.highlighted.in.cad.nearby.scan.points.are",{p1:featureId}));
   $('edit-'+binding.parameter_key)?.focus();
  };
  item.append(button);tree.append(item);
 }
 tree.hidden=bindings.size===0;return bindings.size>0;
}
let activeDeviationArtifact=null,deviationLoadedHash=null,deviationLoadRequest=0;
function showDownloads(artifacts,target='downloads'){
 const deviation=artifacts?.['deviation_heatmap.ply'],projectId=$('project-list')?.value||'';
 const deviationUrl=deviation?.url||(deviation?.id&&projectId?`/api/v1/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(deviation.id)}`:'');
 activeDeviationArtifact=deviationUrl&&deviation?.sha256?{url:deviationUrl,sha256:deviation.sha256}:null;
 deviationLoadedHash=null;deviationLoadRequest++;
 window.scan2cadViewer?.setDeviationAvailable?.(Boolean(activeDeviationArtifact));
 $(target).replaceChildren();
 for(const [name,artifact] of Object.entries(artifacts)){
  const a=document.createElement('a');a.href='#';bindText(a,()=>name);
  a.onclick=async event=>{event.preventDefault();try{
    await downloadFileFromUrl(artifact.url,name,artifact.sha256,true);
  }catch(e){report(()=>window.Scan2CADErrorCopy?.friendlyErrorMessage(e)||t("app.showDownloads.the.download.could.not.be.verified.safely.please"))}};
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
  while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>100_000_000){await reader.cancel();throw localizedError(()=>(t("app.module.the.ply.file.exceeds.the.100.mb.limit")))}chunks.push(value);}
  const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
  await window.Scan2CADDownloadIntegrity.verifyArtifactDigest(bytes.buffer,artifact.sha256,window.crypto?.subtle);
  const parsed=window.Scan2CADDeviationHeatmap.parseDeviationPly(bytes);
  if(request!==deviationLoadRequest||artifact!==activeDeviationArtifact)return;
  deviationLoadedHash=artifact.sha256;window.scan2cadViewer?.setDeviationHeatmap(parsed);
 }catch(error){
  if(request!==deviationLoadRequest)return;
  const select=$('viewer-heatmap-mode');if(select)select.value='scan';
  if(tolRow)tolRow.hidden=true;
  report(()=>t("app.module.the.cad.scan.map.could.not.be.loaded",{p1:error.message||t("copy.file.error")}));
 }
});
if($('heatmap-tolerance-slider'))$('heatmap-tolerance-slider').addEventListener('input',e=>{
 const val=Number(e.target.value);
 const label=$('heatmap-tolerance-val');
 if(label)bindText(label,()=>`±${val.toFixed(3)} mm`);
 window.scan2cadViewer?.setDeviationTolerance?.(val);
});
if($('viewer-heatmap-mode'))$('viewer-heatmap-mode').addEventListener('change',e=>{
 const tolRow=$('heatmap-tolerance-row');
 if(tolRow)tolRow.hidden=(e.target.value!=='deviation');
});
$('backup-export').onclick=()=>run(async()=>{
 if(!$('backup-confirm').checked)throw localizedError(()=>(t("app.module.explicitly.confirm.that.the.export.is.not.encrypted")));
 $('backup-export').disabled=true;
 try {
   const response=await fetch('/api/v1/workspace/backup',{method:'POST',
     credentials:'same-origin',headers:{'Content-Type':'application/json'},
     body:JSON.stringify({acknowledge_unencrypted:true})});
   if(!response.ok)throw Error(t("app.module.export.rejected.http")+response.status+' '+await response.text());
   const payload=await response.blob();
   const uri=URL.createObjectURL(payload);const link=document.createElement('a');
   link.href=uri;link.download='scan2cad-workspace.s2cbak';link.click();
   setTimeout(()=>URL.revokeObjectURL(uri),30000);
   $('backup-confirm').checked=false;report(()=>t("app.module.backup.downloaded.an.unencrypted.archive.of.all.projects"));
 }finally{$('backup-export').disabled=false;}
});
$('scan-view-load').onclick=()=>run(async()=>{
 if(!state.project||!state.asset)throw localizedError(()=>(t("copy.choose.a.scan.first")));
 if(!await loadAssetPreview(state.asset.asset_id))return;
 report(()=>t("app.module.scan.preview")+window.scan2cadViewer.displayedCount+t("app.module.points.dimensions.are.approximate"));
});
async function loadAssetPreview(assetId, options={}){
 if(!state.project||!assetId)throw localizedError(()=>(t("copy.choose.a.scan.first")));
 const projectId=state.project.id,projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
 const previewGeneration=++assetPreviewGeneration;
 if(!options.cleaning)invalidateCleaningReview();
 if(assetId===$('asset-list')?.value)resetCleaningRegionsForAsset();
 const doc=await api(`/projects/${projectId}/assets/${assetId}/preview?max_points=3000${options.cleaning?'&scan_frame=true':''}`);
 if(previewGeneration!==assetPreviewGeneration||state.project?.id!==projectId||
  projectSelectionGeneration!==projectGeneration||candidateSelectionGeneration!==candidateGeneration)return null;
 if(options.generation!==undefined&&options.generation!==cleanGeneration)return null;
 window.scan2cadViewer.setPreview(doc);
 if(assetId===$('asset-list')?.value)renderCleaningRegionStrokes();
 return doc;
}
async function createProject(name,{enterWorkspace=false}={}){
 if(projectCreatePending)return null;
 if(!name){
  const message=()=>t('app.createProject.enter.a.project.name');
  setCreateFeedback(message,'error');$('projects-overview-name')?.setAttribute('aria-invalid','true');
  if(document.body.dataset.studioView==='projects')$('projects-overview-name')?.focus();else report(message,'error');
  return null;
 }
 projectCreatePending=true;
 const generation=++projectOpenGeneration;
 pendingProjectId='';projectsRefreshGeneration++;projectsRefreshPending=false;
 setProjectFeedback();setCreateFeedback(()=>t('home.creating'));$('projects-overview-name')?.removeAttribute('aria-invalid');syncProjectActions();
 let createdProject=null;
 try{
  const project=await api('/projects','POST',{name},false,20_000);
  createdProject=project;
  // The project is saved once POST succeeds. A later list refresh must never turn
  // that success into a creation error or invite a second POST.
  projectsRefreshGeneration++;projectsRefreshPending=false;
  renderProjectChoices([...state.projects.filter(item=>item.id!==project.id),project]);
  if(generation===projectOpenGeneration){
   applyProjectSnapshot({project,assets:[],candidates:[],photos:{photos:[]},workflows:[],questions:[],reconstruction:null,job:null});
   report(()=>t('workflow.importHelp'));
   if(enterWorkspace)enterProjectWorkspace();
  }
  if($('projects-overview-name')?.value.trim()===name)$('projects-overview-name').value='';
  setCreateFeedback();
  void refreshProjectLibrary({created:true});
  return project;
 }catch(error){
  const message=()=>t(createdProject?'home.savedOpenFailed':'home.createFailed')+' '+projectErrorMessage(error);
  setCreateFeedback(message,'error');
  if(createdProject){
   if($('projects-overview-name')?.value.trim()===name)$('projects-overview-name').value='';
   setProjectFeedback(message,'error',()=>openProject(createdProject.id,{enterWorkspace:true,reload:true}));
  }
  if(document.body.dataset.studioView!=='projects')report(message,'error');
  return null;
 }finally{projectCreatePending=false;syncProjectActions();}
}
$('create').onclick=()=>createProject($('name').value.trim());
$('projects-overview-create')?.addEventListener('submit',event=>{
 event.preventDefault();void createProject($('projects-overview-name').value.trim(),{enterWorkspace:true});
});
$('projects-overview-name')?.addEventListener('input',()=>{
 if(projectCreatePending)return;
 $('projects-overview-name').removeAttribute('aria-invalid');setCreateFeedback();
});
$('projects-overview-refresh')?.addEventListener('click',()=>void refreshProjectLibrary());
$('refresh-projects').onclick=()=>refreshProjectLibrary();
$('project-list').onchange=()=>openProject($('project-list').value);
$('upload').onclick=()=>run(async()=>{
 const file=$('file').files[0];if(!file)throw localizedError(()=>(t('copy.choose.a.scan')));
 const output=await api(`/projects/${state.project.id}/upload?expected_revision=${revision()}&filename=${encodeURIComponent(file.name)}`,
  'POST',await file.arrayBuffer(),true);
 updateRevision(output.revision);await refreshAssets();$('asset-list').value=output.asset_id;
 selectAsset({asset_id:output.asset_id,sha256:output.sha256,original_name:file.name,calibrated:false});
 report(()=>t("app.module.original.scan.saved.without.modification.sample.count")+output.point_count);
});
async function openSavedScan(id){
 const projectId=state.project?.id,projectGeneration=projectSelectionGeneration,generation=++savedProjectGeneration;
 candidateSelectionGeneration++;resetCandidatePreview();
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&generation===savedProjectGeneration;
 return run(async()=>{
  if(!projectId||!id)throw localizedError(()=>t('app.module.choose.a.saved.scan'));
  // The advanced selector may have been cleared by Add another scan. Read the
  // selected saved ID directly, then commit it only after its source is available.
  const list=await api(`/projects/${projectId}/assets`,'GET',null,false,20_000);
  if(!isCurrent())return;
  const asset=list.find(item=>item.asset_id===id);
  if(!asset)throw localizedError(()=>t('copy.the.scan.was.not.found'));
  invalidateCleaningReview();clearCleaningExclusions();renderAssets(list);$('asset-list').value=id;selectAsset(asset);
  bindText($('wizard-stat-name'),()=>t('copy.scan')+asset.original_name);
  bindText($('wizard-stat-details'),()=>asset.source_kind==='DERIVED_CAD'?t('app.module.derived.model.in.mm.this.is.not.a'):asset.calibrated?t('app.selectAsset.scale.is.saved.in.the.project'):t('app.module.scale.is.not.confirmed.yet'));
  setWizardStep(2);
  const [photos,preview]=await Promise.all([refreshReferencePhotos(),loadAssetPreview(id)]);
  if(preview&&isCurrent())report(()=>t('app.module.scan.and.reference.data.loaded.reference.photos')+photos.length+'.');
 },isCurrent);
}
$('asset-list').onchange=()=>openSavedScan($('asset-list').value);
$('calibrate').onclick=()=>run(async()=>{
 if(!state.asset)throw localizedError(()=>(t("copy.choose.a.scan")));
 if(!$('cal-confirm').checked)throw localizedError(()=>(t("app.module.scale.requires.explicit.confirmation")));
 const scale=Number($('scale').value);if(!Number.isFinite(scale)||scale<=0)throw localizedError(()=>(t("app.module.invalid.scale")));
 const doc=await api(`/projects/${state.project.id}/calibrate`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,scale_mm_per_source_unit:scale,
  reference_id:$('reference').value.trim(),user_confirmed:true});
 updateRevision(doc.revision);invalidateSymmetryForCalibration(state.asset.asset_id);state.asset.calibrated=true;$('cal-confirm').checked=false;controls();
 await refreshReferencePhotos();
 report(()=>t("app.module.scale.confirmed.the.original.scan.is.unchanged"));
});
$('calibrate-multi').onclick=()=>run(async()=>{
 if(!state.asset||!$('cal-multi-confirm').checked)throw localizedError(()=>(t("app.module.confirm.the.measurements.and.uncertainty.of.each.reference")));
 const lines=$('calibration-references').value.trim().split(/\r?\n/).filter(x=>x.trim());
 if(lines.length<3||lines.length>12)throw localizedError(()=>(t("app.module.between.3.and.12.measured.references.are.required")));
 const references=lines.map((line,i)=>{
  const parts=line.split(',').map(x=>x.trim());
  if(parts.length!==4||!parts[0])throw localizedError(()=>(t("app.module.row")+(i+1)+t("app.module.expected.id.d.scan.d.mm.sigma.mm")));
  const [scan_distance,physical_distance_mm,sigma_mm]=parts.slice(1).map(Number);
  if([scan_distance,physical_distance_mm,sigma_mm].some(v=>!Number.isFinite(v)||v<=0))
    throw localizedError(()=>(t("app.module.invalid.distance.or.sigma.on.row")+(i+1)));
  return {reference_id:parts[0],scan_distance,physical_distance_mm,sigma_mm};
 });
 const result=await api(`/projects/${state.project.id}/calibrate/references`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,
  reference_id:$('reference').value.trim(),references,user_confirmed:true});
 updateRevision(result.revision);invalidateSymmetryForCalibration(state.asset.asset_id);state.asset.calibrated=true;
 $('cal-multi-confirm').checked=false;bindText($('calibration-report'),()=>JSON.stringify(result,null,2));
 controls();await refreshReferencePhotos();report(()=>t("app.module.multiple.references.confirmed.scale")+result.scale_mm_per_source_unit+t("app.module.mm.unit.uncertainty.is.based.only.on.the"));
});
$('load-calibration').onclick=()=>run(async()=>{
 const result=await api(`/projects/${state.project.id}/calibration/${state.asset.asset_id}`);
 bindText($('calibration-report'),()=>JSON.stringify(result,null,2));
 report(()=>t("app.module.saved.calibration.evidence.loaded"));
});
function renderFrame(doc){
 state.frame=doc.status==='USER_CONFIRMED'?doc:null;
 bindText($('frame-report'),()=>JSON.stringify(doc,null,2));
 $('frame-confirm').checked=false;controls();
}
$('frame-load').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw localizedError(()=>(t("app.module.confirm.scale.first")));
 renderFrame(await api(`/projects/${state.project.id}/frame/${state.asset.asset_id}`));
 report(()=>state.frame?t("app.module.model.alignment.loaded.and.confirmed"):t("app.selectAsset.model.alignment.is.not.confirmed"));
});
$('frame-register').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw localizedError(()=>(t("app.module.confirm.scale.first")));
 if(state.frame)throw localizedError(()=>(t("app.module.registration.is.immutable.reimport.the.original.scan.to")));
 if(!$('frame-confirm').checked)throw localizedError(()=>(t("app.module.orientation.requires.explicit.confirmation")));
 const values=['rx','ry','rz','tx','ty','tz'].map(a=>Number($('frame-'+a).value));
 if(values.some(v=>!Number.isFinite(v)))throw localizedError(()=>(t("app.module.invalid.rotation.or.translation")));
 const reference=$('frame-reference').value.trim();
 if(reference.length<3)throw localizedError(()=>(t("app.module.enter.the.coordinate.frame.reference.id")));
 const result=await api(`/projects/${state.project.id}/frame/register`,'POST',{
   expected_revision:revision(),asset_id:state.asset.asset_id,
   rotation_deg:values.slice(0,3),translation_mm:values.slice(3),
   reference_id:reference,user_confirmed:true});
 updateRevision(result.revision);clearDraft();window.scan2cadViewer?.clear();renderFrame(result);
 report(()=>t("app.module.model.alignment.saved"));
});
$('analysis-family').onchange=()=>{clearDraft();};
$('analyze').onclick=()=>run(async()=>{
 if(!state.asset)throw localizedError(()=>(t("copy.choose.a.scan")));
 const family=$('analysis-family').value;
 if(family==='COAXIAL_THROUGH_BORE_SLEEVE'&&!state.frame)throw localizedError(()=>(t("app.module.for.a.sleeve.load.and.confirm.part.local")));
 if(family==='GENERAL_ARBITRARY'){
   await startReconstructionJob({
   expected_revision:revision(),asset_id:state.asset.asset_id,user_confirmed:true,
   enable_design_intent:false,
   },()=>t("app.module.the.first.proposal.from.the.scan.surface.is"));
  return;
 }
 const doc=await api(`/projects/${state.project.id}/analyze`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,family});
 updateRevision(doc.revision);renderDraft(doc);
 report(()=>t("app.module.proposal.ready.for.review.no.cad.model.has"));
});
$('load-proposal').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/proposals?asset_id=${state.asset.asset_id}`);
 if(!list.length)throw localizedError(()=>(t("app.module.no.proposal.is.saved.for.this.scan")));
 renderDraft(list[0]);report(()=>t("app.module.saved.proposal.loaded.and.integrity.checked.for.further"));
});
$('build').onclick=()=>run(async()=>{
 if(!state.proposal||!$('cad-confirm').checked)throw localizedError(()=>(t("app.module.confirm.the.topology.and.dimensions")));
 const params={};for(const k of (usesStoredProposalIr(state.proposal.family)?[]:parameterKeys(state.proposal.family))){params[k]=Number($('value-'+k).value);
   if(!Number.isFinite(params[k])||params[k]<=0)throw localizedError(()=>(t("app.module.invalid.value")+k))}
 const endpoint=usesStoredProposalIr(state.proposal.family)?'cad/build/parametric-family':(state.proposal.family==='COAXIAL_THROUGH_BORE_SLEEVE'?'cad/build/sleeve':(state.proposal.family==='ANGLE_BRACKET_L'?'cad/build/bracket':(state.proposal.family==='GENERAL_ARBITRARY'?'cad/build/general':'cad/build')));
 const doc=await api(`/projects/${state.project.id}/${endpoint}`,'POST',{
   expected_revision:revision(),asset_id:state.asset.asset_id,proposal_id:state.proposal.proposal_id,
   user_confirmed:true,...(usesStoredProposalIr(state.proposal.family)?{family:state.proposal.family}:params)});
 updateRevision(doc.revision);$('cad-confirm').checked=false;
 bindText($('validation'),()=>JSON.stringify(doc.validation,null,2));
 showDownloads(doc.artifacts);await refreshCandidates();
 report(()=>t("app.module.step.export.and.reimport.completed.surface.observation.evidence"));
});
$('load-exports').onclick=()=>run(async()=>{
  const projectId=state.project?.id,candidateId=$('candidate-list').value;
  const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
  const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&
   candidateSelectionGeneration===candidateGeneration&&$('candidate-list').value===candidateId;
  if(!projectId||!candidateId)throw localizedError(()=>(t("app.module.choose.a.model.to.edit")));
  const candidate=await readCandidateForReview(projectId,candidateId);
  if(!isCurrent())return;
  await refreshCandidates();
  if(!isCurrent())return;
  renderReviewedCandidate(candidate,candidate.validation);
  void loadCandidatePreviews(candidate,projectId,candidateId,isCurrent);
 report(()=>t("app.module.saved.exports.restored.from.project.files"));
});
$('refresh-candidates').onclick=()=>run(async()=>{
 const list=await refreshCandidates();report(()=>t("app.module.loaded")+list.length+t("app.module.immutable.cad.candidates"));
});
$('cad-autotune').onclick=()=>run(async()=>{
 const projectId=state.project?.id,candidateId=$('candidate-list')?.value;
 if(!projectId||!candidateId||state.candidate?.candidate_id!==candidateId)throw localizedError(()=>(t("app.module.load.the.candidate.you.selected")));
 if(state.candidate.cad_ir?.family!=='PLATE_FOUR_HOLES')throw localizedError(()=>(t("app.module.auto.tune.is.available.only.for.a.plate")));
 const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration,expectedRevision=revision();
 const stillCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration&&$('candidate-list')?.value===candidateId;
 const result=await api(`/projects/${projectId}/cad/autotune`,'POST',{candidate_id:candidateId,expected_revision:expectedRevision});
 if(!stillCurrent())return;
 if(result.status==='NO_CHANGES'){report(()=>t("app.module.auto.tune.found.no.improvement.within.the.permitted"));return;}
 if(result.status!=='PROPOSAL'||result.candidate_id!==candidateId)throw localizedError(()=>(t("app.module.auto.tune.did.not.return.a.proposal.for")));
 updateRevision(result.proposal_revision);
 const preview=await api(`/projects/${projectId}/candidate-changes/${result.proposal_id}?expected_revision=${encodeURIComponent(revision())}`);
 if(!stillCurrent())return;
 const score=result.autotune||{};
 showCopilotChangePreview(preview,t("app.module.auto.tune.estimated.rms.mm.points.this.is",{p1:Number(score.initial_rms_mm).toFixed(3),p2:Number(score.proposed_rms_mm).toFixed(3),p3:score.sample_count}));
 report(()=>t("app.module.the.auto.tune.proposal.is.waiting.for.review"));
});
$('candidate-list').onchange=()=>{
 candidateSelectionGeneration++;
 window.scan2cadViewer?.clearNbvOverlay?.();
 $('cad-autotune').hidden=true;
 state.candidate=null;updateModelIdentity();$('rebuild-params').replaceChildren();
 if(pendingCopilotChange?.stale&&pendingCopilotChange.rebaseReady){
  pendingCopilotChange.rebaseCandidateId=$('candidate-list').value;
  $('copilot-change-rebase').disabled=!pendingCopilotChange.rebaseCandidateId;
 }
 window.scan2cadViewer?.cancelCadFeatureSelection?.();$('cad-feature-select').disabled=true;
 $('cad-feature-tree').replaceChildren();$('cad-feature-tree').hidden=true;
 bindText($('cad-feature-select-status'),()=>t("app.module.load.the.model.and.its.cad.surface.preview"));controls();
};
$('cad-feature-select').onclick=()=>{
 const started=window.scan2cadViewer?.startCadFeatureSelection?.(binding=>{
  const input=$('edit-'+binding.parameter_key);
  if(!input||!state.candidate?.cad_ir?.parameters?.[binding.parameter_key])return false;
  $('cad-feature-tree').querySelectorAll('button[data-feature-id]').forEach(node=>node.setAttribute('aria-pressed',String(node.dataset.featureId===binding.feature_id)));
  bindText($('cad-feature-select-status'),()=>t("app.module.selected.edits.parameter.enter.a.value.and.confirm",{p1:binding.source_kind==='SCAN_POINT'?t("app.module.scan.region.corresponding.to.the.feature"):t("copy.surface"),p2:binding.label,p3:labels[binding.parameter_key]||binding.parameter_key}));
  input.focus();return false;
 });
 bindText($('cad-feature-select-status'),()=>started?t("app.module.click.a.parametric.cad.face.or.a.matching"):t("app.module.this.preview.has.no.verified.link.between.the"));
};
$('continue-candidate').onclick=()=>run(async()=>{
 const id=$('candidate-list').value;if(!id)throw localizedError(()=>(t("app.module.choose.a.model.to.edit")));
 await useCandidateForCleaning(id);
});
$('load-candidate').onclick=()=>{
 const projectId=state.project?.id,id=$('candidate-list').value;
 const projectGeneration=projectSelectionGeneration,candidateGeneration=++candidateSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration&&$('candidate-list').value===id;
 return run(async()=>{
  if(!projectId||!id)throw localizedError(()=>(t("app.module.choose.a.parent.model")));
  const model=await api(`/projects/${projectId}/cad/candidates/${id}`,'GET',null,false,15_000);
  if(!isCurrent())return;
  const verified=await api(`/projects/${projectId}/cad/candidates/${id}/validate`,'GET',null,false,30_000);
  if(!isCurrent())return;
  model.validation=window.Scan2CADErrorCopy.mergeCandidateValidation(model.validation,verified);
  model.result_assessment=verified.result_assessment??null;
  renderCandidate(model);setWizardResultCopy(model);renderWizardDownloads(model);setWizardStep(4);
  report(()=>t("app.module.model.loaded.it.remains.unchanged.until.you.confirm"));
  void loadCandidatePreviews(model,projectId,id,isCurrent);
 },isCurrent);
};
$('rebuild').onclick=()=>run(async()=>{
 if(!state.candidate||!$('rebuild-confirm').checked||!$('unlock-edited').checked)
   throw localizedError(()=>(t("app.module.explicitly.unlock.the.edited.parameters.and.confirm.the")));
 const changes={};for(const key of parameterKeys(state.candidate.cad_ir.family)){
  const value=Number($('edit-'+key).value),previous=Number(state.candidate.cad_ir.parameters[key].value);
  if(!Number.isFinite(value)||value<=0)throw localizedError(()=>(t("app.module.invalid.dimension")+key));
  if(Math.abs(value-previous)>1e-8)changes[key]=value;
 }
 if(!Object.keys(changes).length)throw localizedError(()=>(t("app.module.no.parameters.have.changed")));
 const projectId=state.project.id,parent=state.candidate.candidate_id;
 const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
 const sameProject=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration;
 const sameSelection=()=>sameProject()&&candidateSelectionGeneration===candidateGeneration;
 const result=await api(`/projects/${projectId}/cad/candidates/${parent}/rebuild`,'POST',{
   expected_revision:revision(),changes,unlock_parameters:Object.keys(changes),user_confirmed:true});
 if(!sameProject())return;
 if(result.revision>revision())updateRevision(result.revision);
 if(!sameSelection()||state.candidate?.candidate_id!==parent){await refreshCandidates();return;}
 $('rebuild-confirm').checked=false;$('unlock-edited').checked=false;
 bindText($('validation'),()=>JSON.stringify(result.validation,null,2));
 showDownloads(result.artifacts);await refreshCandidates();
 if(!sameSelection()||state.candidate?.candidate_id!==parent)return;
 const updated=await readCandidateForReview(projectId,result.candidate_id);
 if(!sameSelection()||state.candidate?.candidate_id!==parent)return;
 renderReviewedCandidate(updated,updated.validation);
 void loadCandidatePreviews(updated,projectId,result.candidate_id,
  ()=>sameSelection()&&state.candidate?.candidate_id===result.candidate_id);
 report(()=>t("app.module.new.cad.model")+result.candidate_id+t("app.module.created.original")+parent+t("app.module.preserved"));
});
if($('candidate-confirm'))$('candidate-confirm').onclick=()=>run(async()=>{
 const candidate=state.candidate,assessment=candidate?.result_assessment;
 if(!candidate?.candidate_id||!assessment||assessment.geometry_status!=='VALID_BREP'||assessment.validation_status!=='VALID'||assessment.transport_status!=='STEP_ROUNDTRIP_VALID')
  throw localizedError(()=>(t("app.module.only.a.candidate.with.verified.brep.geometry.and")));
 const response=await api(`/projects/${state.project.id}/cad/candidates/${candidate.candidate_id}/confirm`,'POST',{
  expected_revision:revision(),candidate_sha256:assessment.candidate_sha256});
 updateRevision(response.revision);
 candidate.validation={...(candidate.validation||{}),...response};
 candidate.result_assessment=response.result_assessment;
 renderCandidate(candidate);
 report(()=>t("app.module.you.confirmed.the.exact.verified.cad.candidate"));
});
function invalidateDesign(){
 designGeneration++;state.designProposal=null;
 bindText($('da-report'),()=>t("app.invalidateDesign.settings.changed.preview.the.proposal.again"));
 $('da-mounts').value='';$('da-build-confirm').checked=false;$('da-unknown-ack').checked=false;
 bindText($('da-validation'),()=>t("app.invalidateDesign.changed.settings.require.a.new.proposal"));$('da-downloads').replaceChildren();controls();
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
 const dimensions=()=>(size.every(Number.isFinite)?t("app.renderDesignProposal.proposed.outer.dimension.mm",{p1:size.map(v=>Number(v.toFixed(2))).join(' × ')}):'');
 const path=doc.assembly_sweep?.path_start_offset_z_mm;
 const travel=()=>(Number.isFinite(path)?t("app.renderDesignProposal.checked.assembly.path.length.mm",{p1:Number(path.toFixed(2))}):'');
 bindText($('da-report'),()=>(collision?t("app.renderDesignProposal.the.proposed.assembly.path.may.collide.with.the"):t("app.renderDesignProposal.the.proposal.is.ready.for.review"))+
  t("app.renderDesignProposal.incomplete.scan.coverage.prevents.checking.the.entire.clearance")+dimensions()+travel()+
  t("app.renderDesignProposal.this.check.assumes.straight.insertion.from.above.and"));
 $('da-mounts').value=doc.suggested_mounting_points.map(p=>p.x_mm+','+p.y_mm).join('\n');
 $('da-unknown-ack').checked=false;$('da-build-confirm').checked=false;
 controls();
}
$('da-propose').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw localizedError(()=>(t("app.module.a.calibrated.scan.is.required")));
 if(!$('da-frame-confirm').checked)throw localizedError(()=>(t("app.module.confirm.the.part.local.orientation.first")));
 let forbidden;try{forbidden=JSON.parse($('da-forbidden').value)}catch{throw localizedError(()=>(t("app.module.excluded.regions.are.not.valid.json")));}
 if(!Array.isArray(forbidden))throw localizedError(()=>(t("app.module.excluded.regions.must.be.a.json.array")));
 const p={expected_revision:revision(),asset_id:state.asset.asset_id,reference_frame_confirmed:true,
  clearance_mm:Number($('da-clearance').value),wall_mm:Number($('da-wall').value),
  guard_height_mm:Number($('da-height').value),hole_diameter_mm:Number($('da-hole').value),
  assembly_travel_mm:Number($('da-travel').value),assembly_direction:'APPROACH_NEG_Z',forbidden_volumes:forbidden};
 if([p.clearance_mm,p.wall_mm,p.guard_height_mm,p.hole_diameter_mm,p.assembly_travel_mm].some(x=>!Number.isFinite(x)||x<=0))
  throw localizedError(()=>(t("app.module.dimensions.must.be.valid.positive.numbers")));
 invalidateDesign();const generation=designGeneration,projectId=state.project.id,assetId=state.asset.asset_id;
 const doc=await api(`/projects/${projectId}/design-around/propose`,'POST',p);
 if(state.project?.id!==projectId)return;
 updateRevision(doc.revision);
 if(generation!==designGeneration||state.asset?.asset_id!==assetId){report(()=>t("app.module.settings.changed.during.processing.preview.the.proposal.again"));return}
 renderDesignProposal(doc);$('da-frame-confirm').checked=false;
 report(()=>doc.collision_result==='POSSIBLE_COLLISION'?t("app.module.the.proposal.warns.of.a.possible.collision.no"):t("app.module.the.proposal.is.ready.for.review.no.frame"));
});
$('da-load-proposal').onclick=()=>run(async()=>{
 invalidateDesign();
 const projectId=state.project.id,assetId=state.asset.asset_id,generation=designGeneration;
 const list=await api(`/projects/${projectId}/design-around/proposals?asset_id=${assetId}`);
 if(state.project?.id!==projectId||state.asset?.asset_id!==assetId||generation!==designGeneration)return;
 if(!list.length)throw localizedError(()=>(t("app.module.no.frame.proposal.is.saved.for.this.scan")));
 renderDesignProposal(list[0]);report(()=>t("app.module.saved.protective.frame.proposal.loaded"));
});
$('da-build').onclick=()=>run(async()=>{
 if(!state.designProposal||!$('da-build-confirm').checked||!$('da-unknown-ack').checked)
  throw localizedError(()=>(t("app.module.confirm.both.the.mounting.points.and.unknown.regions")));
 if(state.designProposal.collision_result==='POSSIBLE_COLLISION')throw localizedError(()=>(t("app.module.an.assembly.path.collision.prevents.cad.creation")));
 const lines=$('da-mounts').value.trim().split(/\r?\n/).filter(x=>x.trim());
 if(lines.length!==4)throw localizedError(()=>(t("app.module.four.explicitly.confirmed.mounting.points.are.required")));
 const points=lines.map((line,i)=>{
  const xy=line.split(',').map(Number);
  if(xy.length!==2||xy.some(x=>!Number.isFinite(x)))throw localizedError(()=>(t("app.module.invalid.mounting.point.on.row")+(i+1)));
  return {x_mm:xy[0],y_mm:xy[1]};
 });
 const generation=designGeneration,projectId=state.project.id,assetId=state.asset.asset_id;
 const result=await api(`/projects/${projectId}/design-around/build`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,
  design_proposal_id:state.designProposal.design_proposal_id,
  mounting_points:points,user_confirmed:true,acknowledge_incomplete_scan:true});
 if(state.project?.id!==projectId)return;
 updateRevision(result.revision);
 if(generation!==designGeneration||state.asset?.asset_id!==assetId){report(()=>t("app.module.the.frame.was.created.from.the.previous.settings"));return}
 $('da-build-confirm').checked=false;$('da-unknown-ack').checked=false;
 bindText($('da-validation'),()=>result.validation?.step_reimport&&result.validation?.solid_count===1
  ?t("app.module.the.step.file.was.reimported.and.contains.one")
  :t("app.module.the.result.could.not.be.fully.verified.check"));
 showDownloads(result.artifacts,'da-downloads');
 report(()=>t("app.module.frame.created.actual.clearance.and.assembly.must.be"));
});
$('da-load-exports').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/design-around/candidates`);
 if(!list.length)throw localizedError(()=>(t("app.module.no.cad.frame.is.saved")));
 showDownloads(list[list.length-1].artifacts,'da-downloads');
 report(()=>t("app.module.loaded")+list.length+t("app.module.immutable.design.around.exports"));
});
$('cad-view-load').onclick=()=>{
 const cid=state.candidate?.candidate_id||$('candidate-list').value;
 const projectId=state.project?.id,projectGeneration=projectSelectionGeneration,candidateGeneration=++candidateSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration;
 return run(async()=>{
 if(!cid)throw localizedError(()=>(t("copy.choose.a.cad.model.first")));
 const data=await loadModelPreview(projectId,cid,isCurrent);
 if(!data||!isCurrent())return;
 const editable=new Set(parameterKeys(state.candidate?.cad_ir?.family||''));
 const hasEditableBinding=cid===state.candidate?.candidate_id&&Array.isArray(data.display_face_bindings)&&data.display_face_bindings.some(binding=>binding&&editable.has(binding.parameter_key)&&state.candidate.cad_ir.parameters?.[binding.parameter_key]);
 $('cad-feature-select').disabled=!hasEditableBinding;
 bindText($('cad-feature-select-status'),()=>hasEditableBinding?t("app.module.you.can.select.a.face.with.a.unique"):t("app.module.this.model.has.no.loaded.unique.link.between"));
 renderCadFeatureTree(data,cid);
 report(()=>t("app.module.3d.cad.preview.for.model")+cid+t("app.module.loaded.bc0ff3"));
 },isCurrent);
};
if($('cad-dxf-export'))$('cad-dxf-export').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("copy.choose.a.project.first")));
 const cid=state.candidate?.candidate_id||$('candidate-list').value;
 if(!cid)throw localizedError(()=>(t("copy.choose.a.cad.model.first")));
 const res=await fetch(`/api/v1/projects/${state.project.id}/cad/candidates/${cid}/dxf`,{credentials:'same-origin'});
 if(!res.ok)throw localizedError(()=>(t("app.module.dxf.export.failed")+res.status));
 const blob=await res.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download=`project-${state.project.id}-model.dxf`;a.click();URL.revokeObjectURL(url);
 report(()=>t("app.module.2d.dxf.drawing.exported"));
});
if($('metrology-cert-view'))$('metrology-cert-view').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("copy.choose.a.project.first")));
 const w=window.open(`/api/v1/projects/${encodeURIComponent(state.project.id)}/metrology/certificate`,'_blank');
 if(!w)throw localizedError(()=>(t("app.module.allow.a.new.window.to.open.the.report")));
 report(()=>t("app.module.the.iso.2768.inspection.report.opened.in.a"));
});
$('ai-check-status').onclick=async()=>{
 const button=$('ai-check-status'),status=$('ai-status-badge'),inventory=$('ai-model-inventory');
 if(button.disabled)return;
 button.disabled=true;
 inventory.hidden=true;
 bindText(status,()=>t('settings.aiChecking'));
 try{
  const [aiData,mcpData]=await Promise.all([api('/ai/models'),api('/mcp/status')]);
  $('ai-model-list').replaceChildren(...aiData.models.map(model=>{
   const item=document.createElement('li');
   item.textContent=`${model.model_id} (${model.runtime})`;
   return item;
  }));
  inventory.hidden=aiData.models.length===0;
  const ollamaText=()=>aiData.ollama_probe?.online?t("app.module.ollama.v.active",{p1:aiData.ollama_probe.version}):t("copy.ollama.unavailable");
  const vramText=aiData.vram_budget?` · GPU: ${aiData.vram_budget.device_name} (${aiData.vram_budget.usable_budget_mb} MiB VRAM)`:'';
  bindText(status,()=>t("app.module.model.mcp.tools",{p1:aiData.active_model,p2:ollamaText(),p3:vramText,p4:t("app.module.agent.connection.unverified"),p5:mcpData.tools_count}));
  bindText($('ai-report'),()=>t("app.module.the.application.offers.mcp.tools.agent.connectivity.cannot",{p1:mcpData.tools_count}));
 }catch(error){
  bindText(status,()=>t('settings.aiCheckFailed'));
  bindText($('ai-report'),()=>projectErrorMessage(error));
 }finally{
  button.disabled=false;
 }
};
$('ai-interpret-btn').onclick=()=>run(async()=>{
 const text=$('ai-intent-text').value.trim();
 if(!text)throw localizedError(()=>(t("app.module.describe.your.design.intent")));
 const res=await api('/ai/interpret','POST',{text});
 bindText($('ai-report'),()=>JSON.stringify(res,null,2));
 if(res.family){
  $('analysis-family').value=res.family;
  if(res.parameters){
   renderDraft({family:res.family,parameters:res.parameters,proposal_id:'ai-intent-draft',confidence:res.confidence,intent:res.intent});
  }
 }
 report(()=>t("app.module.intent.recognized.confidence",{p1:res.family,p2:(res.confidence*100).toFixed(0)}));
});
$('ai-hypotheses-btn').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("app.revision.create.or.open.a.project")));
 const assetId=state.asset?.asset_id||null;
 const list=await api(`/projects/${state.project.id}/ai/hypotheses`,'POST',{asset_id:assetId});
 if(list.length){
  bindText($('ai-report'),()=>JSON.stringify(list,null,2));
  report(()=>t("app.module.generated.construction.hypotheses",{p1:list.length}));
 }else{
  bindText($('ai-report'),()=>t("app.module.there.is.not.enough.evidence.to.propose.a"));
  report(()=>t("app.module.a.construction.hypothesis.cannot.be.determined.safely.from"));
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
  bindText($('ai-report'),()=>t("app.module.enter.dimensions.or.create.a.proposal.from.a"));
  report(()=>t("app.module.actual.dimensions.are.required.to.check.parameters"));
  return;
 }
 const rep=await api('/ai/repair','POST',{family,parameters:currentParams});
 bindText($('ai-report'),()=>JSON.stringify(rep,null,2));
 if(rep.status==='NEEDS_USER_INPUT'){
  const needed=[...(rep.missing_parameters||[]),...(rep.invalid_parameters||[])];
  report(()=>needed.length?t("app.module.add.or.correct.these.dimensions",{p1:needed.join(', ')}):t("app.module.a.safe.correction.cannot.be.determined.from.the"));
  return;
 }
 if(rep.status==='UNSUPPORTED_FAMILY'){
  report(()=>t("app.module.parameter.checking.does.not.support.this.solid.type"));
  return;
 }
 if(rep.repaired_parameters){
  for(const [k,v] of Object.entries(rep.repaired_parameters)){
   const inp=$('value-'+k);
   if(inp)inp.value=v;
  }
 }
 report(()=>rep.status==='PROPOSAL'?t("app.module.correction.proposed.check.the.dimensions.before.building"):t("app.module.no.parameter.correction.is.needed"));
});
if($('const-add'))$('const-add').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("app.revision.create.or.open.a.project")));
 const type=$('const-type').value;
 const target=$('const-target').value.trim();
 const operator=$('const-op').value;
 let value=$('const-val').value.trim();
 if(!isNaN(Number(value))&&value!=='')value=Number(value);
 const description=$('const-desc').value.trim();
 const res=await api(`/projects/${state.project.id}/constraints`,'POST',{type,target,operator,value,description,expected_revision:revision()});
 updateRevision(res.revision);
 bindText($('const-report'),()=>JSON.stringify(res,null,2));
 report(()=>t("app.module.constraint.added",{p1:res.id}));
});
if($('const-list'))$('const-list').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("app.revision.create.or.open.a.project")));
 const list=await api(`/projects/${state.project.id}/constraints`);
 bindText($('const-report'),()=>JSON.stringify(list,null,2));
 report(()=>t("app.module.loaded.project.constraints",{p1:list.length}));
});
if($('const-solve'))$('const-solve').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("app.revision.create.or.open.a.project")));
 const sol=await api(`/projects/${state.project.id}/constraints/solve`,'POST');
 bindText($('const-report'),()=>JSON.stringify(sol,null,2));
 report(()=>t("app.module.constraints.solved.status",{p1:sol.status}));
});
if($('compiler-build'))$('compiler-build').onclick=()=>{
 if(compilerBuildPending)return;
 const projectId=state.project?.id,projectGeneration=projectSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration;
 return run(async()=>{
  if(!projectId)throw localizedError(()=>t('app.revision.create.or.open.a.project'));
  if(!$('compiler-confirm').checked)throw localizedError(()=>t('app.module.explicitly.confirm.building.the.cad.model'));
  const cad_ir=JSON.parse($('compiler-ir-json').value.trim());
  compilerBuildPending=true;controls();bindText($('compiler-validation'),()=>t('compiler.building'));
  try{
   const res=await api(`/projects/${projectId}/cad/compile`,'POST',{expected_revision:revision(),cad_ir,user_confirmed:true});
   if(!isCurrent())return;
   updateRevision(res.revision);$('compiler-confirm').checked=false;
   bindText($('compiler-validation'),()=>JSON.stringify(res.validation,null,2));
   const links=$('compiler-downloads');links.replaceChildren();
   const review=document.createElement('button');review.type='button';review.id='compiler-review-model';
   bindText(review,()=>t('compiler.review'));
   review.onclick=()=>run(async()=>{
    if(!isCurrent())return;
    review.disabled=true;
    try{
     await refreshCurrentSavedItems();
     if(!isCurrent())return;
     const selector=$('wizard-model-select');selector.value=res.candidate_id;
     if(!selector.value)throw localizedError(()=>t('app.module.the.model.could.not.be.loaded.or.verified'));
     selector.onchange();await $('wizard-open-model').onclick();
    }finally{review.disabled=false;}
   },isCurrent);
   links.append(review);
   for(const [name,meta] of Object.entries(res.artifacts||{})){
    const link=document.createElement('a');link.href=meta.url;link.download=name;
    bindText(link,()=>name+' ('+meta.sha256.slice(0,8)+')');links.append(link);
   }
   report(()=>t('app.module.cad.model.compiled.and.verified',{p1:res.candidate_id}));
  }finally{compilerBuildPending=false;controls();}
 },isCurrent);
};

let termWs=null;
let termDisconnectRequested=false;
function termConnect(){
 const proto=location.protocol==='https:'?'wss:':'ws:';
 const url=`${proto}//${location.host}/api/v1/terminal/ws`;
 let failed=false;
 termDisconnectRequested=false;
 bindText($('terminal-status'),()=>t("app.termConnect.connecting"));
 $('terminal-status').className='status terminal-status is-connecting';
 bindText($('terminal-connect-btn'),()=>t("app.termConnect.disconnect.terminal"));
 termWs=new WebSocket(url);
 termWs.onopen=()=>{
  bindText($('terminal-status'),()=>t("app.termConnect.connected"));
  $('terminal-status').className='status terminal-status is-connected';
  $('terminal-input').disabled=$('terminal-send-btn').disabled=false;
  $('terminal-screen').removeAttribute('data-i18n');
  $('terminal-screen').textContent='';
 };
 termWs.onmessage=(e)=>{
  const screen=$('terminal-screen');
  screen.textContent+=e.data;
  screen.scrollTop=screen.scrollHeight;
 };
 termWs.onclose=event=>{
  if(!termDisconnectRequested&&(failed||event.code===1011)){
   bindText($('terminal-status'),()=>t("app.termConnect.connection.error"));
   $('terminal-status').className='status terminal-status is-error';
  }else{
   bindText($('terminal-status'),()=>t("ui.terminal-status.disconnected"));
   $('terminal-status').className='status terminal-status';
  }
  $('terminal-input').disabled=$('terminal-send-btn').disabled=true;
  bindText($('terminal-connect-btn'),()=>t("app.termConnect.connect.terminal"));
  termWs=null;
 };
 termWs.onerror=()=>{failed=true;};
}

function termSend(){
 if(!termWs||termWs.readyState!==WebSocket.OPEN){
  report(()=>t("app.termSend.terminal.is.not.connected"));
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
 if(!termWs){termConnect();return;}
 termDisconnectRequested=true;
 termWs.close();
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
function workflowReadiness() {
 const scale=Number($('wizard-scale-input')?.value);
 const reference=$('wizard-scale-reference')?.value.trim()||'';
 const unitSelected=!!document.querySelector('.scale-preset-btn[aria-pressed="true"]');
 const customSelected=!!$('wizard-custom-scale-panel')&&!$('wizard-custom-scale-panel').hidden&&!!reference;
 return deriveWorkflow(state,{
  scaleSelected:Number.isFinite(scale)&&scale>0&&!!reference&&(unitSelected||customSelected),
  estimatedScale:!state.asset?.calibrated&&referenceIsEstimated(reference),
 });
}
function renderWorkflowState() {
 const workflow=workflowReadiness();
 for(let i=1;i<=4;i++){
  const node=$('step-node-'+i);
  if(!node)continue;
  node.classList.toggle('active',i===currentWizardStep);
  node.classList.toggle('completed',workflow.completed[i-1]);
  node.setAttribute('aria-disabled',String(!canVisitStage(workflow,i)));
  const reason=workflow.stageReasons[i-1];
  bindAttribute(node,"title",()=>reason?t(reason):t('workflow.stage'+i));
  if(i===currentWizardStep)node.setAttribute('aria-current','step');else node.removeAttribute('aria-current');
 }
 const stageTitle=currentWizardStep===3
  ? reconstructionJobTitles.get(workflow.jobStatus)||(workflow.processing?'workflow.buildingTitle':'workflow.heading3')
  : 'workflow.heading'+currentWizardStep;
 if($('workflow-stage-title'))bindText($('workflow-stage-title'),()=>t(stageTitle));
 const helpKey=['workflow.importHelp','workflow.prepareHelp','workflow.buildHelp','workflow.reviewHelp'][currentWizardStep-1];
 if($('workflow-stage-help'))bindText($('workflow-stage-help'),()=>t(helpKey));
 const next=nextAction(workflow,currentWizardStep);
 if($('workflow-next-description'))bindText($('workflow-next-description'),()=>t(next.reason||helpKey));
 const nextButton=$('workflow-next-action');
 if(nextButton){
  bindText(nextButton,()=>t(next.key));nextButton.dataset.action=next.action;nextButton.disabled=next.disabled===true;
  // Each stage has one primary operation; this control adds navigation or recovery only.
  nextButton.hidden=(currentWizardStep===1&&!workflow.hasScan)||currentWizardStep===2||currentWizardStep===4||
   (currentWizardStep===3&&next.action!=='capability');
  if($('workflow-next'))$('workflow-next').hidden=nextButton.hidden;
 }
 const prepare=$('wizard-prepare-btn');
 if(prepare){prepare.disabled=!workflow.canPrepare;bindText(prepare,()=>t(workflow.multiple?'workflow.prepareMultiple':workflow.calibrated?'workflow.continueBuild':'workflow.confirmScale'));}
 const build=$('wizard-run-btn');
 if(build){
  build.disabled=!workflow.canBuild;
  const label=build.querySelector('span')||build;bindText(label,()=>t(workflow.failed?'workflow.retry':'workflow.build'));
 }
 if($('wizard-build-intro'))$('wizard-build-intro').hidden=workflow.processing||workflow.paused||workflow.failed||
  (currentWizardStep===3&&next.action==='capability');
 if($('wizard-build-progress'))$('wizard-build-progress').hidden=!state.reconstructionJob&&!state.workflowBusy;
 if($('wizard-reconstruction-retry')){$('wizard-reconstruction-retry').hidden=!workflow.failed;$('wizard-reconstruction-retry').disabled=!workflow.canBuild;}
 if($('viewer-empty-state'))$('viewer-empty-state').hidden=workflow.hasScan||workflow.hasCandidate;
}
function setWizardStep(n) {
 if(!Number.isInteger(n)||n<1||n>4)return;
 const previous=$('wizard-step-'+currentWizardStep);
 const moveFocus=n!==currentWizardStep&&document.body.dataset.studioView==='workspace'&&previous?.contains(document.activeElement);
 currentWizardStep=n;
 for(let i=1;i<=4;i++){const view=$('wizard-step-'+i);if(view)view.hidden=i!==n;}
 setWorkspaceStage(document,n);
 renderWorkflowState();
 renderWorkflowFeedback();
 if(moveFocus)$('workflow-stage-title')?.focus({preventScroll:true});
}
window.jumpToWizardStep = n => {
 const flow=workflowReadiness();
 if(!canVisitStage(flow,n)){
  const reason=flow.stageReasons[n-1]||'workflow.needScan';report(()=>t(reason));return;
 }
 if(n!==currentWizardStep)feedbackShown=false;
 setWizardStep(n);
};
for(const step of [1,2,3,4]){
 const node=$('step-node-'+step);if(!node)continue;
 node.addEventListener('click',()=>window.jumpToWizardStep(step));
 node.addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
  event.preventDefault();
  const target=event.key==='Home'?1:event.key==='End'?4:Math.max(1,Math.min(4,step+(event.key==='ArrowRight'?1:-1)));
  $('step-node-'+target)?.focus();
 });
}
$('workflow-next-action')?.addEventListener('click',()=>{
 const next=nextAction(workflowReadiness(),currentWizardStep);
 if(next.disabled)return;
 if(next.action==='project'){document.querySelector('#studio-primary-nav a[href="#projects-overview"]')?.click();$('projects-overview-name')?.focus();}
 else if(next.action==='import')$('wizard-file-input')?.click();
 else if(next.action==='prepare')window.jumpToWizardStep(2);
 else if(next.action==='confirmScale')$('wizard-prepare-btn')?.click();
 else if(next.action==='build')$('wizard-run-btn')?.click();
 else if(next.action==='resume')$('wizard-reconstruction-resume')?.click();
 else if(next.action==='capability')void checkMultiscanCapability();
});
$('wizard-reconstruction-retry')?.addEventListener('click',()=>$('wizard-run-btn')?.click());
onLocaleChange(()=>{renderWorkflowState();renderWorkflowFeedback();if(state.reconstructionJob)renderReconstructionProgress(state.reconstructionJob);});
setWizardStep(1);
setupToolFinder(document,window,{
 getContext:()=>({
  workflow:workflowReadiness(),stage:currentWizardStep,
  derived:state.asset?.source_kind==='DERIVED_CAD',
  hasPhotos:!!$('reference-compare')&&!$('reference-compare').hidden,
  canMeasurePreview:$('caliper-toggle')?.disabled===false,
 }),
 navigateStage:stage=>window.jumpToWizardStep(stage),
});
for(const [button,input] of [['wizard-add-photos-btn','wizard-reference-photo-input'],['wizard-add-scans-btn','wizard-add-scans-input']]){
 $(button)?.addEventListener('click',()=>$(input)?.click());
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
  report(()=>t("app.downloadFileFromUrl.file.downloaded",{p1:filename}));
 } catch (err) {
  report(()=>window.Scan2CADErrorCopy?.friendlyErrorMessage(err)||t("app.downloadFileFromUrl.the.download.could.not.finish.please.try.again"));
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
 resetScaleCalculator();
 run(async () => {
  report(()=>t("app.uploadScanFile.starting.upload.of",{p1:file.name}));
  if ($('wizard-upload-progress')) {
   $('wizard-upload-progress').hidden = false;
   bindText($('wizard-upload-filename'),()=>t("app.uploadScanFile.uploading.kb",{p1:file.name,p2:(file.size / 1024).toFixed(1)}));
   $('wizard-upload-bar').removeAttribute('value');
   bindText($('wizard-upload-percent'),()=>t("app.uploadScanFile.transferring"));
  }

  // Auto-create project if none exists
  if (!state.project) {
   const projName = t("copy.project") + file.name.replace(/\.[^/.]+$/, '');
   const created=await api('/projects', 'POST', { name: projName });
   if(!stillSelected())return;
    state.project=created;syncWorkspaceVisibility();document.querySelector('#studio-primary-nav a[href="#editor-panel"]')?.click();projectId=created.id;expectedRevision=created.revision||0;
   projectSelectionGeneration++;
   projectGeneration=projectSelectionGeneration;
   updateRevision(expectedRevision);
   bindText($('project'),()=>t("copy.revision.c782b8",{p1:created.name,p2:expectedRevision}));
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
   bindText($('wizard-upload-percent'),()=>'100%');
  }

  // Load 3D preview
  report(()=>t("app.uploadScanFile.loading.the.3d.point.cloud.preview"));
  let previewBounds = null, previewUnits = null;
  const extentsStr=()=>previewBounds
   ?previewBounds.map(x=>Number(x).toLocaleString(getIntlLocale(),{minimumFractionDigits:1,maximumFractionDigits:1})).join(' × ')+(previewUnits==='mm'?' mm':t('copy.source.units'))
   :'—';
  try {
   const pv = await api(`/projects/${projectId}/assets/${assetDoc.asset_id}/preview?max_points=3500`);
   if(!stillSelected())return;
   window.scan2cadViewer?.setPreview(pv);
   if (pv.bounds && pv.bounds.extents) {
    previewBounds=pv.bounds.extents;previewUnits=pv.units;
   }
  } catch (e) {
   console.warn('Preview error:', e);
  }
  if(!stillSelected())return;

  if ($('wizard-stat-name')) bindText($('wizard-stat-name'),()=>t("copy.scan.e99d13",{p1:file.name}));
  if ($('wizard-stat-details')) {
   const unitEvidence = ()=>(metadataScaleDetected ? t("app.uploadScanFile.units.declared.in.the.file.header",{p1:assetDoc.unit_metadata.unit}) : '');
   const intake=assetDoc.intake_metadata||{};
   const triangles=()=>(intake.triangle_count_status==='AVAILABLE'?t("app.uploadScanFile.triangles",{p1:intake.triangle_count.toLocaleString()}):t("app.uploadScanFile.triangle.count.unknown"));
   const size=()=>(Number.isFinite(intake.file_size_bytes)?`${intake.file_size_bytes.toLocaleString()} B`:t("app.uploadScanFile.size.unknown"));
   const units=intake.units||'UNKNOWN';
   const trustWarning=()=>(Array.isArray(intake.warnings)&&intake.warnings.length?t("app.uploadScanFile.file.metadata.is.approximate"):'');
   bindText($('wizard-stat-details'),()=>t("copy.approximate.size",{p1:extentsStr(),p2:unitEvidence()}));
  }

  setTimeout(() => {
   if(!stillSelected()||state.asset?.asset_id!==assetDoc.asset_id)return;
   if ($('wizard-upload-progress')) $('wizard-upload-progress').hidden = true;
   setWizardStep(2);
   if (metadataScaleDetected) {
    report(()=>t('workflow.scaleSaved'));
    updateWizardRunAvailability();
    setWizardStep(3);
   }else report(()=>t(previewBounds?'workflow.scanReady':'workflow.previewUnavailable'));
  }, 400);
 },stillSelected);
}

function renderMultiscanAdjustmentControls(proposal) {
 const host=$('wizard-multiscan-adjust-controls');
 host.replaceChildren();
 const sources=Array.isArray(proposal.sources)?proposal.sources:[];
 const unresolved=new Set(Array.isArray(proposal.unresolved_asset_ids)?proposal.unresolved_asset_ids:[]);
 const unit=()=>(proposal.preview?.units==='mm'?'mm':t("copy.scan.units"));
 for(const source of sources.slice(1)){
  const fieldset=document.createElement('fieldset');fieldset.className='multiscan-adjust-fieldset';fieldset.dataset.assetId=source.asset_id||'';
  const legend=document.createElement('legend');bindText(legend,()=>source.original_name||t("app.renderMultiscanAdjustmentControls.another.scan"));fieldset.append(legend);
  if(unresolved.has(source.asset_id)){
   const acceptLabel=document.createElement('label');acceptLabel.className='multiscan-accept-label';
   const accept=document.createElement('input');accept.type='checkbox';accept.dataset.acceptCurrent='true';
   const acceptText=document.createElement('span');bindText(acceptText,()=>t("app.renderMultiscanAdjustmentControls.keep.the.proposed.position.of.this.scan"));acceptLabel.append(accept,acceptText);
   fieldset.append(acceptLabel);
  }
  const reset=document.createElement('button');reset.type='button';bindText(reset,()=>t("app.renderMultiscanAdjustmentControls.restore.proposed.position"));
  reset.dataset.resetMultiscanAsset=source.asset_id||'';fieldset.append(reset);
  const grid=document.createElement('div');grid.className='multiscan-adjust-grid';
  for(const [kind,axes,labels,step] of [
   ['translation',['x','y','z'],['copy.x.translation','copy.y.translation','copy.z.translation'],'0.1'],
   ['rotation',['x','y','z'],['app.renderMultiscanAdjustmentControls.x.rotation','app.renderMultiscanAdjustmentControls.y.rotation','app.renderMultiscanAdjustmentControls.z.rotation'],'0.1'],
  ])for(let i=0;i<axes.length;i++){
   const label=document.createElement('label');bindText(label,()=>`${t(labels[i])} (${kind==='translation'?unit():'°'})`);
   const input=document.createElement('input');input.type='number';input.step=step;input.value='0';
   input.dataset.kind=kind;input.dataset.axis=axes[i];label.append(input);grid.append(label);
  }
  fieldset.append(grid);host.append(fieldset);
 }
}

function renderMultiscanReview(proposal) {
 if(proposal.status!=='REVIEW_REQUIRED')throw localizedError(()=>(t("app.renderMultiscanReview.the.alignment.proposal.is.no.longer.ready.for")));
 if(!proposal.preview||proposal.preview.status!=='PREVIEW_ONLY'||!Number.isInteger(proposal.revision))
  throw localizedError(()=>(t("app.renderMultiscanReview.the.review.preview.could.not.be.restored.safely")));
 setWizardStep(1);
 if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
 const workflowId=proposal.workflow_id||proposal.id;
 if(!workflowId)throw localizedError(()=>(t("app.renderMultiscanReview.the.alignment.proposal.identifier.is.missing")));
 const previous=state.multiscan;
 const baselinePreview=proposal.initial_preview||previous?.baselinePreview||proposal.preview;
 window.scan2cadViewer?.setPreview(proposal.preview);
 state.multiscan={workflowId,revision:proposal.revision,sources:proposal.sources||[],proposal,baselinePreview,showingBaseline:false};
 const sources=Array.isArray(proposal.sources)?proposal.sources:[];
 const names=new Map(sources.map(item=>[item.asset_id,item.original_name]));
 const pairs=Array.isArray(proposal.pairwise)?proposal.pairwise:[];
 const pairText=()=>(pairs.map(item=>{
  const overlap=()=>(Number.isFinite(item.overlap_fraction)?t("app.renderMultiscanReview.overlap",{p1:Math.round(item.overlap_fraction*100)}):t("app.renderMultiscanReview.overlap.not.measured"));
  const rms=()=>(Number.isFinite(item.rms_mm_estimate)?t("copy.mm.deviation.estimated",{p1:item.rms_mm_estimate.toFixed(2)}):
   Number.isFinite(item.rms_source_units_estimate)?t("copy.scan.units.deviation.estimated",{p1:item.rms_source_units_estimate.toFixed(3)}):t("app.renderMultiscanReview.deviation.unknown"));
  const state=()=>(item.status==='ALIGNED'?t("app.renderMultiscanReview.automatic.alignment.proposal"):t("app.renderMultiscanReview.uncertain.alignment"));
  const limits=item.limits||{};
  const method=()=>(item.method==='PCA_INITIALIZED_MUTUAL_NEAREST_NEIGHBOR_ICP'?t("app.renderMultiscanReview.pca.mutual.nearest.points.icp"):t("app.renderMultiscanReview.method.unknown"));
  const limitText=()=>(Number.isFinite(limits.minimum_overlap_fraction)&&Number.isFinite(limits.maximum_rms_fraction_of_pair_diagonal)
   ?t("app.renderMultiscanReview.threshold.overlap.rms.of.the.pair.diagonal",{p1:Math.round(limits.minimum_overlap_fraction*100),p2:(limits.maximum_rms_fraction_of_pair_diagonal*100).toFixed(1)}):t("copy.registration.threshold.unavailable"));
  return `${names.get(item.reference_asset_id)||t("copy.scan.95c574")} ↔ ${names.get(item.moving_asset_id)||t("copy.scan.95c574")}: ${state()}, ${overlap()}, ${rms()}; ${method()}; ${limitText()}`;
 }).join(' · '));
 const certainty=()=>(Number.isFinite(proposal.confidence_estimate)?t("app.renderMultiscanReview.estimated.alignment.confidence",{p1:Math.round(proposal.confidence_estimate*100)}):'');
 const sourceText=sources.map(item=>item.original_name).filter(Boolean).join(', ');
 bindText($('wizard-multiscan-summary'),()=>t("app.renderMultiscanReview.scans.this.is.a.point.preview.not.a",{p1:sources.length,p2:sourceText?`: ${sourceText}`:'',p3:certainty()}));
 bindText($('wizard-multiscan-pairs'),()=>pairText()||t("app.renderMultiscanReview.no.reliable.overlap.was.found.between.neighboring.views"));
 const surface=proposal.surface_mesh||{};
 const faceCount=Number.isFinite(surface.source_face_count)?surface.source_face_count:0;
 const surfaceNote=()=>(surface.status==='READY'
  ?t("app.renderMultiscanReview.all.scans.contain.a.surface.mesh.triangles.the",{p1:surface.source_scan_count,p2:faceCount.toLocaleString(getIntlLocale())})
  :surface.status==='MIXED_INPUTS'
   ?t("app.renderMultiscanReview.some.scans.contain.only.points.you.can.review")
   :t("app.renderMultiscanReview.the.scans.contain.points.without.a.triangle.mesh"));
 bindText($('wizard-multiscan-unknown'),()=>`${t("app.renderMultiscanReview.occluded.or.unscanned.surfaces.remain.unknown")} ${surfaceNote()}`);
 const needsUserInput=proposal.needs_user_input===true||proposal.alignment_state==='NEEDS_USER_INPUT';
 const question=$('wizard-multiscan-question');
 bindText(question,()=>needsUserInput?t('workflow.alignUncertain'):'');
 question.hidden=!needsUserInput;
 let details=$('multiscan-backend-details');
 if(!details){details=document.createElement('details');details.id='multiscan-backend-details';$('wizard-multiscan-review').append(details);}
 backendDetails(proposal,details);
 const adjust=$('wizard-multiscan-adjust');adjust.hidden=sources.length<2;adjust.open=needsUserInput;
 if($('wizard-multiscan-adjust-help'))bindText($('wizard-multiscan-adjust-help'),()=>t("app.renderMultiscanReview.translation.uses.rotation.uses.degrees.edits.affect.only",{p1:proposal.preview.units==='mm'?'mm':t("app.renderMultiscanReview.scan.units")}));
 renderMultiscanAdjustmentControls(proposal);
 const compare=$('wizard-multiscan-preview-toggle');
 compare.hidden=!baselinePreview||proposal.alignment_state!=='USER_ADJUSTED';
 bindText(compare,()=>t("app.renderMultiscanReview.compare.with.the.previous.position"));
 $('wizard-multiscan-confirm').disabled=needsUserInput;
 $('wizard-multiscan-review').hidden=false;
 if($('wizard-upload-bar'))$('wizard-upload-bar').value=100;
 if($('wizard-upload-percent'))bindText($('wizard-upload-percent'),()=>'100%');
 report(()=>needsUserInput?t("app.renderMultiscanReview.alignment.is.uncertain.adjust.positions.or.add.an"):
  t("app.renderMultiscanReview.review.the.preview.confirmation.creates.a.new.source"));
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
  throw localizedError(()=>(t("app.refreshPendingMultiscanReview.the.current.alignment.preview.could.not.be.restored")));
 renderMultiscanReview({...saved,...preview,initial_preview:initial.preview,workflow_id:current.workflowId});
}

async function resetMultiscanSource(assetId){
 const current=state.multiscan,projectId=state.project?.id;
 if(!current||!projectId)throw localizedError(()=>(t("app.resetMultiscanSource.the.alignment.proposal.is.no.longer.available")));
 if(revision()!==current.revision)throw localizedError(()=>(t("app.resetMultiscanSource.the.project.changed.reload.the.pending.proposal.before")));
 const result=await api(`/projects/${projectId}/multiscan/${current.workflowId}/adjust`,'POST',{
  expected_revision:current.revision,asset_id:assetId,reset_to_proposal:true,
 });
 if(result.status==='REFUSED'||!Number.isInteger(result.revision))throw localizedError(()=>(result.error||t("copy.the.server.did.not.restore.the.position")));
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
 bindText($('wizard-multiscan-preview-toggle'),()=>current.showingBaseline
  ?t("app.module.show.the.adjusted.position"):t("app.renderMultiscanReview.compare.with.the.previous.position"));
};

if($('wizard-multiscan-adjust-apply'))$('wizard-multiscan-adjust-apply').onclick=()=>run(async()=>{
 const current=state.multiscan,projectId=state.project?.id;
 if(!current||!projectId)throw localizedError(()=>(t("app.resetMultiscanSource.the.alignment.proposal.is.no.longer.available")));
 if(revision()!==current.revision)throw localizedError(()=>(t("app.module.the.project.changed.reload.the.pending.proposal.before")));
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
    throw localizedError(()=>(lastResult.error||t("app.module.the.server.did.not.confirm.the.alignment.change")));
   updateRevision(lastResult.revision);current.revision=lastResult.revision;
  }
  if(!lastResult)throw localizedError(()=>(t("app.module.adjust.at.least.one.scan.position.or.explicitly")));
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
    throw localizedError(()=>(t("app.module.some.edits.were.saved.but.the.preview.could")));
   }
   report(()=>t("app.module.some.edits.were.saved.and.the.preview.was"));
   return;
  }
  throw error;
 }finally{button.disabled=requiresReload;}
});


async function showCandidateResult(recDoc, reportMessage) {
 const operation={projectId:state.project?.id,projectGeneration:projectSelectionGeneration,
  candidateGeneration:candidateSelectionGeneration,candidateId:recDoc.candidate_id||null};
 const stillSelected=()=>state.project?.id===operation.projectId&&
  projectSelectionGeneration===operation.projectGeneration&&
  candidateSelectionGeneration===operation.candidateGeneration;
 if(!operation.projectId||!stillSelected())return;
 updateRevision(recDoc.revision);
 state.candidate=recDoc;
 if(recDoc.candidate_id){window.scan2cadViewer?.clearCadPreview?.();renderCandidate(recDoc);}
 renderWizardDownloads(recDoc);
 await refreshCandidates();
 if(!stillSelected())return;
 if ($('chk-ransac')) $('chk-ransac').className = recDoc.primitives||recDoc.primitives_detected_count!=null?'done':'';
 if ($('chk-sdf')) $('chk-sdf').className = recDoc.candidate_id?'done':'';
 if ($('chk-vision')) $('chk-vision').className = $('wizard-design-intent')?.checked?'done':'';
 if ($('chk-brep')) $('chk-brep').className = recDoc.validation?'done':'';
 if ($('chk-metrology')) $('chk-metrology').className = recDoc.metrology?'done':'';
 if (recDoc.candidate_id) await loadModelPreview(operation.projectId,operation.candidateId,stillSelected);
 if(!stillSelected())return;
 if(recDoc.artifacts)showDownloads(recDoc.artifacts);
 window.scan2cadViewer?.setUnknownRegions(window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(recDoc)||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(recDoc)||[]);
 window.scan2cadViewer?.setGeometryEvidence(recDoc.validation?.geometry_evidence||null);
 const m = recDoc.metrology || {};
 const rms=Number(m.rms_deviation_mm);
 const primitiveCount=recDoc.primitives_detected_count??recDoc.primitives?.length;
 if ($('m-stat-grade')) {
  const trustedMetrology=m.calibrated === true && m.certified === true;
  bindText($('m-stat-grade'),()=>window.Scan2CADErrorCopy?.metrologyStatusLabel(m) || t("app.module.not.verified"));
  $('m-stat-grade').classList.toggle('is-trusted',trustedMetrology);
  $('m-stat-grade').classList.toggle('is-estimated',!trustedMetrology&&Number.isFinite(rms));
  $('m-stat-grade').classList.toggle('is-unknown',!trustedMetrology&&!Number.isFinite(rms));
 }
 if ($('m-stat-rms')) bindText($('m-stat-rms'),()=>Number.isFinite(rms) ? `${rms.toFixed(3)} mm` : t("app.module.not.measured"));
 if ($('m-stat-volume')) bindText($('m-stat-volume'),()=>recDoc.validation?.volume_mm3 != null ? `${Math.round(recDoc.validation.volume_mm3).toLocaleString()} mm³` : '—');
 if ($('m-stat-prims')) bindText($('m-stat-prims'),()=>primitiveCount==null?t("app.module.unknown"):t("app.module.features",{p1:primitiveCount}));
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
   report(()=>error?.status===404?t("app.uploadMultipleScans.the.running.server.does.not.support.multiple.scan")
    :t("app.uploadMultipleScans.the.server.version.could.not.be.verified.no"));
   return;
  }
  if(serverVersion.capabilities?.multiscan_registration!==true){
   if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
   report(()=>t("app.uploadMultipleScans.this.scan2cad.server.cannot.align.multiple.scans.no"));
   return;
  }
  if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=false;
  if(!state.project){
   const name=t("copy.project")+files[0].name.replace(/\.[^/.]+$/,'');
   const created=await api('/projects','POST',{name});
   if(projectSelectionGeneration!==projectGeneration)return;
   projectId=created.id;uploadRevision=created.revision||0;
    state.project=created;syncWorkspaceVisibility();updateRevision(uploadRevision);
   bindText($('project'),()=>t("copy.revision.c782b8",{p1:created.name,p2:uploadRevision}));
  }
  projectId=projectId||state.project.id;
  const existingAssets=await api(`/projects/${projectId}/assets`);
  if(!stillSelected())return;
  const existingWorkflows=await api(`/projects/${projectId}/workflows`);
  const ids=originalScanAssetIds(existingAssets,existingWorkflows);
  const previousScanIds=[...ids];
  const firstBatch=ids.length===0;
  if(ids.length+files.length>8)throw localizedError(()=>(t("app.uploadMultipleScans.a.project.can.contain.up.to.8.scans",{p1:ids.length})));
  const uploadedAssets=[];
  const describeIntake=doc=>{
   const meta=doc?.intake_metadata||{};
   const triangles=()=>(meta.triangle_count_status==='AVAILABLE'?t("app.uploadScanFile.triangles",{p1:meta.triangle_count}):t("app.uploadScanFile.triangle.count.unknown"));
   const size=()=>(Number.isFinite(meta.file_size_bytes)?`${meta.file_size_bytes} B`:t("app.describeIntake.size.unknown"));
   const points=()=>(Number.isFinite(meta.point_count)?t("app.describeIntake.points",{p1:meta.point_count}):t("app.describeIntake.point.count.unknown"));
   const units=meta.units||'UNKNOWN';
   const warning=()=>(Array.isArray(meta.warnings)&&meta.warnings.some(item=>String(item).includes('UNITS_NOT_DECLARED'))?t("app.describeIntake.units.unknown"):'');
   return t("copy.units",{p1:meta.file_type||'SCAN',p2:size(),p3:points(),p4:triangles(),p5:units,p6:warning()});
  };
  for(let i=0;i<files.length;i++){
   const file=files[i];
   if(stillSelected()&&$('wizard-upload-filename'))bindText($('wizard-upload-filename'),()=>t("app.uploadMultipleScans.uploading.scan.of",{p1:i+1,p2:files.length,p3:file.name}));
   if(stillSelected()&&$('wizard-upload-percent'))bindText($('wizard-upload-percent'),()=>t("app.uploadMultipleScans.scan.of.complete",{p1:i,p2:files.length}));
   if(stillSelected()&&$('wizard-upload-bar'))$('wizard-upload-bar').removeAttribute('value');
   const doc=await api(`/projects/${projectId}/upload?expected_revision=${uploadRevision}&filename=${encodeURIComponent(file.name)}`,
                      'POST',await file.arrayBuffer(),true);
   uploadRevision=doc.revision;
   if(stillSelected()&&$('wizard-upload-bar'))$('wizard-upload-bar').value=Math.round((i+1)/files.length*100);
   if(stillSelected()&&$('wizard-upload-percent'))bindText($('wizard-upload-percent'),()=>t("app.uploadMultipleScans.scan.of.complete",{p1:i+1,p2:files.length}));
   if(stillSelected())updateRevision(doc.revision);
   ids.push(doc.asset_id);uploadedAssets.push(doc);
   if(stillSelected()&&!$('asset-list').querySelector(`option[value="${doc.asset_id}"]`))$('asset-list').add(translatedOption(()=>doc.original_name,doc.asset_id));
  }
  const allAssets=[...existingAssets,...uploadedAssets];
  let sharedScaleMessage=()=>('');
  const shareScale=$('wizard-multiscan-scale-confirm');
  if(firstBatch){
   if(stillSelected()&&shareScale)shareScale.checked=false;
   sharedScaleMessage = ()=>(t("app.uploadMultipleScans.the.first.scans.have.no.saved.scale.confirm"));
  }else if(confirmedShareScale){
   const sourceAssetId=previousScanIds.find(id=>allAssets.some(asset=>
    asset.asset_id===id&&asset.source_kind==='SCAN'&&asset.calibrated===true));
   const commonScale=sourceAssetId
    ?confirmedCommonScanScale(allAssets,previousScanIds,sourceAssetId):null;
   const targetAssetIds=uploadedAssets.filter(asset=>asset.calibrated!==true).map(asset=>asset.asset_id);
   if(commonScale&&targetAssetIds.length){
    const result=await api(`/projects/${projectId}/calibrate/shared`,'POST',{
     expected_revision:uploadRevision,source_asset_id:commonScale.source_asset_id,
     target_asset_ids:targetAssetIds,user_confirmed:true,
     confirmation_method:'USER_CONFIRMED_SAME_SCALE_AS',
    });
    if(!Number.isInteger(result.revision)||result.method!=='USER_CONFIRMED_SAME_SCALE_AS')
     throw localizedError(()=>(t("app.uploadMultipleScans.a.shared.scale.could.not.be.confirmed.safely")));
    uploadRevision=result.revision;
    if(stillSelected())updateRevision(result.revision);
    for(const asset of allAssets.filter(item=>targetAssetIds.includes(item.asset_id))){
     asset.calibrated=true;asset.scale_mm_per_source_unit=result.scale_mm_per_source_unit;
     asset.scale_reference_id=result.reference_id;
    }
    sharedScaleMessage = ()=>(t("app.uploadMultipleScans.new.scans.inherited.the.scale.from.confirmed.scan",{p1:sourceAssetId}));
   }else if(!commonScale){
    sharedScaleMessage = ()=>(t("app.uploadMultipleScans.a.shared.scale.could.not.be.verified.safely"));
   }else{
    sharedScaleMessage = ()=>(t("app.uploadMultipleScans.the.new.scans.declare.their.scale.in.the"));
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
   setWizardStep(2);updateWizardRunAvailability();
   if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
   const intake=uploadedAssets.map((doc,index)=>`${index+1}. ${describeIntake(doc)}`).join('\n');
   report(()=>t("app.uploadMultipleScans.uploaded.scans.choose.their.units.then.review.overlap",{p1:files.length,p2:intake,p3:sharedScaleMessage()}));
   return;
  }
  setWizardStep(2);updateWizardRunAvailability();
  if($('wizard-upload-progress'))$('wizard-upload-progress').hidden=true;
  report(()=>t("app.uploadMultipleScans.added.scans.existing.calibrations.remain.saved",{p1:files.length,p2:sharedScaleMessage()||t("app.uploadMultipleScans.calibrate.each.new.scan.separately")}));
 },stillSelected);
}

if($('wizard-multiscan-confirm'))$('wizard-multiscan-confirm').onclick=()=>{
 const current=state.multiscan;
 const projectId=state.project?.id;
 const selectionGeneration=projectSelectionGeneration;
 const stillSelected=()=>state.project?.id===projectId&&projectSelectionGeneration===selectionGeneration&&state.multiscan===current;
 run(async()=>{
  if(!current||!projectId)throw localizedError(()=>(t("app.resetMultiscanSource.the.alignment.proposal.is.no.longer.available")));
  if(revision()!==current.revision)throw localizedError(()=>(t("app.module.the.project.changed.after.review.reload.the.proposal")));
  const result=await api(`/projects/${projectId}/multiscan/${current.workflowId}/confirm`,'POST',
                        {expected_revision:current.revision,confirmed:true});
  if(!stillSelected())return;
  const readiness=confirmedMultiscanCandidateReadiness(result);
  if(readiness==='NOT_CONFIRMED'){
   throw localizedError(()=>(t("app.module.the.server.did.not.confirm.an.immutable.merged")));
  }
  updateRevision(result.revision);
  const assets=await api(`/projects/${projectId}/assets`);
  if(!stillSelected())return;
  const asset=resolveConfirmedMultiscanAsset(result,assets);
  const preview=await api(`/projects/${projectId}/assets/${asset.asset_id}/preview?max_points=5000`);
  if(!stillSelected())return;

  renderAssets(assets.some(item=>item.asset_id===asset.asset_id)?assets:[...assets,asset]);
  $('asset-list').value=asset.asset_id;
  selectAsset(asset);
  window.scan2cadViewer?.setPreview(preview);
  $('wizard-multiscan-review').hidden=true;state.multiscan=null;setWizardStep(2);
  if(readiness==='READY'){
   setWizardStep(3);report(()=>t('workflow.alignmentSaved'));
  }else if(readiness==='SCALE_REQUIRED'){
   report(()=>t("app.module.alignment.confirmed.confirm.scale.before.creating.cad.original"));
  }else{
   report(()=>t("app.module.alignment.confirmed.for.an.automatic.proposal.upload.all"));
  }
 },stillSelected);
};
if($('wizard-multiscan-cancel'))$('wizard-multiscan-cancel').onclick=()=>{
 const current=state.multiscan;
 const projectId=state.project?.id;
 const selectionGeneration=projectSelectionGeneration;
 const stillSelected=()=>state.project?.id===projectId&&projectSelectionGeneration===selectionGeneration&&state.multiscan===current;
 run(async()=>{
  if(!current||!projectId)throw localizedError(()=>(t("app.resetMultiscanSource.the.alignment.proposal.is.no.longer.available")));
  if(revision()!==current.revision)throw localizedError(()=>(t("app.module.the.project.changed.after.review.reload.the.proposal.d069b5")));
  const result=await api(`/projects/${projectId}/multiscan/${current.workflowId}/confirm`,'POST',
                        {expected_revision:current.revision,confirmed:false});
  if(!stillSelected())return;
  if(result.status!=='CANCELLED')throw localizedError(()=>(t("app.module.the.server.did.not.confirm.cancellation.of.the")));
  updateRevision(result.revision);
  $('wizard-multiscan-review').hidden=true;state.multiscan=null;window.scan2cadViewer?.clear();
  report(()=>t("app.module.alignment.proposal.cancelled.original.scans.remain.in.the"));
 },stillSelected);
};
if($('wizard-multiscan-close'))$('wizard-multiscan-close').onclick=()=>{
 $('wizard-multiscan-review').hidden=true;state.multiscan=null;window.scan2cadViewer?.clear();
 report(()=>t("app.module.the.alignment.proposal.remains.saved.original.scans.are"));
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
  if ($('wizard-scale-reference')) $('wizard-scale-reference').value = `User confirmed source units: ${btn.dataset.unit}`;
  if ($('wizard-custom-scale-panel')) $('wizard-custom-scale-panel').hidden = true;
  if ($('wizard-custom-scale-input')) $('wizard-custom-scale-input').value = '';
  if ($('wizard-custom-scale-reference')) $('wizard-custom-scale-reference').value = '';
  resetScaleCalculator();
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
  resetScaleCalculator();
 } else {
  if ($('wizard-custom-scale-input')) $('wizard-custom-scale-input').value = '';
  if ($('wizard-custom-scale-reference')) $('wizard-custom-scale-reference').value = '';
  if ($('wizard-scale-input')) $('wizard-scale-input').value = '';
  if ($('wizard-scale-reference')) $('wizard-scale-reference').value = '';
  $('wizard-scale-calculator-details')?.querySelector('summary')?.focus();
 }
 updateWizardRunAvailability();
};

function updateCustomScale(){
 if (!$('wizard-custom-scale-panel') || $('wizard-custom-scale-panel').hidden) return;
 if ($('wizard-scale-input')) $('wizard-scale-input').value = $('wizard-custom-scale-input')?.value || '';
 if ($('wizard-scale-reference')) $('wizard-scale-reference').value = $('wizard-custom-scale-reference')?.value.trim() || '';
 updateWizardRunAvailability();
}
$('wizard-custom-scale-input')?.addEventListener('input',()=>{
 $('wizard-scale-calculator-status').hidden=true;
 updateCustomScale();
});
if ($('wizard-custom-scale-reference')) $('wizard-custom-scale-reference').addEventListener('input', updateCustomScale);

function resetScaleCalculator(){
 $('wizard-scale-calculator')?.reset();
 if($('wizard-scale-calculator-details'))$('wizard-scale-calculator-details').open=false;
 if($('wizard-scale-calculator-status'))$('wizard-scale-calculator-status').hidden=true;
}

$('wizard-scale-calculator-details')?.addEventListener('toggle',event=>{
 if(event.currentTarget.open)$('wizard-scale-calculator')?.scrollIntoView({block:'nearest'});
});

$('wizard-scale-calculator')?.addEventListener('input',()=>{
 const status=$('wizard-scale-calculator-status');
 if(!status.hidden&&status.dataset.kind==='success'){
  $('wizard-custom-scale-input').value='';
  updateCustomScale();
 }
 status.hidden=true;
});

$('wizard-scale-calculator')?.addEventListener('submit',event=>{
 event.preventDefault();
 const scanLength=$('wizard-scale-scan-length').valueAsNumber;
 const partLength=$('wizard-scale-part-length').valueAsNumber;
 const scale=partLength/scanLength,status=$('wizard-scale-calculator-status');
 const valid=scanLength>0&&partLength>0&&Number.isFinite(scale)&&scale>=0.000001&&scale<=1_000_000;
 status.hidden=false;
 status.dataset.kind=valid?'success':'error';
 bindText(status,()=>t(valid?'prepare.calculatedScale':'prepare.invalidLengths'));
 if(!valid)return;
 $('wizard-custom-scale-input').value=String(scale);
 updateCustomScale();
});

function referenceIsEstimated(reference){
 const normalized=String(reference||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 return /approx|estimate|odhad|pribliz|\bcca\b/.test(normalized);
}
function updateWizardRunAvailability(){
 if($('wizard-scale-entry'))$('wizard-scale-entry').hidden=!!state.asset?.calibrated;
 $('wizard-custom-scale-toggle')?.setAttribute('aria-expanded',String($('wizard-custom-scale-panel')?.hidden===false));
 const reference=$('wizard-scale-reference')?.value.trim()||'';
 if($('wizard-scale-estimate-warning'))$('wizard-scale-estimate-warning').hidden=state.asset?.calibrated||!referenceIsEstimated(reference);
 renderWorkflowState();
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
    bindText(cadNotice,()=>t("app.checkMultiscanCapability.model.creation.is.unavailable.you.can.save.and"));
    cadNotice.hidden=false;
   }else{
    bindText(cadNotice,()=>t("app.checkMultiscanCapability.model.creation.availability.could.not.be.verified.you"));
    cadNotice.hidden=false;
   }
  }
  if(server.capabilities?.multiscan_registration===true){
   notice.hidden=true;
   if(!state.project)report(()=>t("app.checkMultiscanCapability.ready.choose.a.scan.or.project"));
   updateWizardRunAvailability();
   return;
  }
  bindText(notice,()=>t("app.checkMultiscanCapability.this.server.cannot.merge.multiple.scans.you.can"));
  report(()=>t("app.checkMultiscanCapability.the.server.does.not.support.multiple.scan.alignment"));
 }catch(_error){
  state.cadReconstructionAvailable=null;
  state.smartReconstructionAvailable=null;
  state.smartGpuReconstructionAvailable=null;
  if(cadNotice){bindText(cadNotice,()=>t("app.checkMultiscanCapability.model.creation.availability.could.not.be.verified.you"));cadNotice.hidden=false;}
  bindText(notice,()=>t("app.checkMultiscanCapability.multiple.scan.support.could.not.be.verified.check"));
  report(()=>t("app.checkMultiscanCapability.multiple.scan.support.could.not.be.verified"));
 }
 if(notice)notice.hidden=false;
 updateWizardRunAvailability();
}
checkMultiscanCapability();

function resetWizardProgress(){
 Object.keys(reconstructionStageLabels).forEach(stage=>$(`reconstruction-step-${stage}`)?.classList.remove('active','done'));
 if($('wizard-reconstruction-progress'))$('wizard-reconstruction-progress').value=0;
 if($('wizard-reconstruction-skeleton'))$('wizard-reconstruction-skeleton').hidden=true;
 if($('wizard-reconstruction-pause-help'))$('wizard-reconstruction-pause-help').hidden=true;
 ['pause','resume','cancel'].forEach(action=>{
  const button=$(`wizard-reconstruction-${action}`);if(button){button.hidden=true;button.disabled=false;}
 });
 if($('wizard-reconstruction-status'))bindText($('wizard-reconstruction-status'),()=>t("app.resetWizardProgress.preparing.the.server.request"));
}

if($('wizard-prepare-btn'))$('wizard-prepare-btn').onclick=()=>{
 const focusOrigin=document.activeElement,startStep=currentWizardStep;
 const projectId=state.project?.id,assetId=state.asset?.asset_id,generation=projectSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===generation&&state.asset?.asset_id===assetId;
 return run(async()=>{
  const flow=workflowReadiness();
  if(!flow.canPrepare)throw localizedError(()=>(t(flow.readinessReason||'workflow.needScale')));
  const pendingMultiscan=flow.multiple;
  const scale=state.asset.calibrated?null:Number($('wizard-scale-input')?.value);
  const reference=$('wizard-scale-reference')?.value.trim()||'';
  state.workflowBusy=true;renderWorkflowState();
  try{
  if(pendingMultiscan){
   const calibrated=state.pendingMultiscanCalibratedIds||new Set();
   state.pendingMultiscanCalibratedIds=calibrated;
   if(!state.asset.calibrated&&!calibrated.has(state.asset.asset_id)){
    const selectedPreset=document.querySelector('.scale-preset-btn[aria-pressed="true"]');
    const result=await api(`/projects/${projectId}/calibrate`,'POST',{
     expected_revision:revision(),asset_id:state.asset.asset_id,
     scale_mm_per_source_unit:scale,reference_id:reference,user_confirmed:true,
     source_coordinate_unit:({mm:'mm',cm:'cm',m:'m',in:'inch'}[selectedPreset?.dataset.unit]||'unknown'),
    });
    if(!isCurrent())return;
    if(!Number.isInteger(result.revision))throw localizedError(()=>(t("app.module.scale.could.not.be.saved.original.scans.are")));
    updateRevision(result.revision);calibrated.add(state.asset.asset_id);state.asset.calibrated=true;
   }
   const remaining=state.pendingMultiscanAssetIds.filter(assetId=>!calibrated.has(assetId));
   if(remaining.length){
    const assets=await api(`/projects/${projectId}/assets`);
    if(!isCurrent())return;
    const next=assets.find(asset=>asset.asset_id===remaining[0]);
    if(next){$('asset-list').value=next.asset_id;selectAsset(next);}
    report(()=>t("app.module.of.scans.are.calibrated.select.each.remaining.scan",{p1:state.pendingMultiscanAssetIds.length-remaining.length,p2:state.pendingMultiscanAssetIds.length}));
    return;
   }
   report(()=>t("app.module.all.scans.have.individual.calibration.calculating.overlap",{p1:state.pendingMultiscanAssetIds.length}));
   const proposal=await api(`/projects/${projectId}/multiscan/propose`,'POST',{
    expected_revision:revision(),asset_ids:[...state.pendingMultiscanAssetIds],
   });
   if(!isCurrent())return;
   if(Number.isInteger(proposal.revision))updateRevision(proposal.revision);
   if(proposal.status!=='REVIEW_REQUIRED'){
    const reasons={get CALIBRATION_MISSING(){return t("app.module.each.scan.needs.its.own.confirmed.calibration")},
     get SCALE_CONFLICT(){return t("app.module.scans.have.different.scales")},get AMBIGUOUS_ALIGNMENT(){return t("app.module.this.shape.cannot.be.aligned.automatically.with.sufficient")},
     get LOW_OVERLAP(){return t("app.module.the.scans.do.not.share.enough.geometry")},get INSUFFICIENT_GEOMETRY(){return t("app.module.a.scan.contains.too.little.geometry")}};
    throw localizedError(()=>(reasons[proposal.reason]||t('backend.multiscan.fallback')));
   }
   setWizardStep(1);
   renderMultiscanReview({...proposal,workflow_id:proposal.workflow_id||proposal.id});
   return;
  }

   if(!state.asset.calibrated){
    report(()=>t('workflow.scaleSaving'));
    const selectedPreset=document.querySelector('.scale-preset-btn[aria-pressed="true"]');
    const result=await api(`/projects/${projectId}/calibrate`,'POST',{
     expected_revision:revision(),asset_id:assetId,scale_mm_per_source_unit:scale,
     reference_id:reference,user_confirmed:true,
     source_coordinate_unit:({mm:'mm',cm:'cm',m:'m',in:'inch'}[selectedPreset?.dataset.unit]||'unknown'),
    });
    if(!isCurrent())return;
    if(!Number.isInteger(result.revision))throw localizedError(()=>(t('workflow.failure')));
    updateRevision(result.revision);invalidateSymmetryForCalibration(assetId);
    state.asset.calibrated=true;state.asset.scale_mm_per_source_unit=scale;
   }
   if(!isCurrent())return;
   setWizardStep(3);report(()=>t('workflow.scaleSaved'));
  }finally{
   if(state.project?.id===projectId&&projectSelectionGeneration===generation){
    state.workflowBusy=false;updateWizardRunAvailability();
    if(document.body.dataset.studioView==='workspace'&&
      [ $('wizard-prepare-btn'),$('workflow-next-action') ].includes(focusOrigin)&&
      (document.activeElement===document.body||document.activeElement===focusOrigin)){
     (currentWizardStep!==startStep?$('workflow-stage-title'):focusOrigin)?.focus({preventScroll:true});
    }
   }
  }
 },isCurrent);
};

if($('wizard-run-btn'))$('wizard-run-btn').onclick=()=>{
 const projectId=state.project?.id,assetId=state.asset?.asset_id,generation=projectSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===generation&&state.asset?.asset_id===assetId;
 return run(async()=>{
  const flow=workflowReadiness();
  if(!flow.canBuild)throw localizedError(()=>(t(flow.readinessReason||'workflow.needScale')));
  state.reconstructionJob=null;state.reconstructionJobId=null;
  setWizardStep(3);resetWizardProgress();
  report(()=>t('workflow.processing'));
  try{
   await startReconstructionJob({
    expected_revision:revision(),asset_id:assetId,user_confirmed:true,
    enable_design_intent:$('wizard-design-intent')?.checked||false,
   },()=>t('workflow.reviewHelp'));
  }catch(error){
   if(!isCurrent())return;
   state.reconstructionJob={status:'FAILED_TERMINAL',error:{code:error?.data?.detail?.code||'REQUEST_FAILED'}};
   renderReconstructionProgress(state.reconstructionJob);
   setWizardStep(3);
   throw error;
  }
 },isCurrent);
};

function setWizardResultCopy(recDoc){
 if(!$('wizard-success-desc'))return;
 const copy=()=>(window.Scan2CADErrorCopy?.candidateResultCopy(recDoc)||{
  state:'candidate',get title(){return t("app.setWizardResultCopy.model.ready.for.review")},
  get description(){return t("app.setWizardResultCopy.this.output.is.a.candidate.check.geometry.and")}});
 if($('wizard-success-title'))bindText($('wizard-success-title'),()=>copy().title);
 if($('wizard-success-icon'))bindText($('wizard-success-icon'),()=>copy().state==='open_surface'?'!':'✓');
 if($('wizard-success-banner'))$('wizard-success-banner').dataset.state=copy().state;
 if($('wizard-open-surface-help'))$('wizard-open-surface-help').hidden=copy().state!=='open_surface';
 const deviation=recDoc.validation?.simplification_deviation?.max_mm;
 bindText($('wizard-success-desc'),()=>copy().description+
  (Number.isFinite(deviation)?t("app.setWizardResultCopy.mesh.simplification.the.maximum.sampled.deviation.is.an",{p1:deviation.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4})}):''));
}

function renderWizardDownloads(recDoc) {
 const grid = $('wizard-downloads-grid');
 if (!grid) return;
 grid.replaceChildren();
 const otherFormats = document.createElement('details');
 otherFormats.className = 'export-formats';
 otherFormats.id = 'wizard-other-downloads';
 const formatLabel = document.createElement('summary');
 bindText(formatLabel,()=>t('review.otherFormats'));
 const formatList = document.createElement('div');
 formatList.className = 'export-format-list';
 otherFormats.append(formatLabel,formatList);
 const pid = state.project.id;
 const cid = recDoc.candidate_id;
 const arts = recDoc.artifacts || {};
 const scriptArt = arts['model.mesh.py'] || arts['model.py'];

 const items = [
  {
   icon: 'STEP',
   get title(){return isOpenSurfaceCandidate(recDoc) ? t("app.renderWizardDownloads.open.surface.step") : `${t('viewer.model')} (STEP)`},
   get desc(){return isOpenSurfaceCandidate(recDoc) ? t("app.renderWizardDownloads.the.surface.is.not.a.closed.solid.missing") : t("app.renderWizardDownloads.the.main.file.for.opening.and.editing.in")},
   url: arts['model.step'] ? `/api/v1/projects/${pid}/artifacts/${arts['model.step'].id}` : '',
   sha256: arts['model.step']?.sha256,
   integrityRequired: Boolean(arts['model.step']),
   filename: 'model.step',
   primary: true,
  },
  {
   icon: 'ZIP',
   get title(){return t("app.renderWizardDownloads.all.files.zip")},
   get desc(){return t("app.renderWizardDownloads.model.additional.exports.and.review.reports")},
   url: `/api/v1/projects/${pid}/cad/candidates/${cid}/bundle.zip`,
   filename: `cad-model-${cid}.zip`,
  },
  {
   icon: 'STL',
   get title(){return t("app.renderWizardDownloads.stl.mesh.stl")},
   get desc(){return t("app.renderWizardDownloads.triangulated.model.export.check.resolution.and.geometry.before")},
   url: arts['model.stl'] ? `/api/v1/projects/${pid}/artifacts/${arts['model.stl'].id}` : '',
   sha256: arts['model.stl']?.sha256,
   integrityRequired: Boolean(arts['model.stl']),
   filename: 'model.stl',
  },
  {
   icon: 'DXF',
   get title(){return t("app.renderWizardDownloads.2d.dxf.drawing.dxf")},
   get desc(){return t("app.renderWizardDownloads.2d.dxf.projection.check.scale.views.and.dimensions")},
   url: `/api/v1/projects/${pid}/cad/candidates/${cid}/dxf`,
   filename: 'model.dxf',
  },
  {
   icon: 'PLY',
   get title(){return t("copy.ply.deviation.map.ply")},
   get desc(){return t("app.renderWizardDownloads.engine.generated.difference.map.this.is.not.a")},
   url: arts['deviation_heatmap.ply'] ? `/api/v1/projects/${pid}/artifacts/${arts['deviation_heatmap.ply'].id}` : '',
   sha256: arts['deviation_heatmap.ply']?.sha256,
   integrityRequired: Boolean(arts['deviation_heatmap.ply']),
   filename: 'deviation_heatmap.ply',
  },
  {
   icon: 'PY',
   get title(){return arts['model.mesh.py'] ? t("app.renderWizardDownloads.python.mesh.loader.py") : t("copy.cadquery.script.py")},
   get desc(){return arts['model.mesh.py'] ? t("app.renderWizardDownloads.loads.the.tessellated.mesh.it.has.no.parametric") : isOpenSurfaceCandidate(recDoc) ? t("app.renderWizardDownloads.example.step.loader.for.cadquery.this.is.not") : t("app.renderWizardDownloads.python.file.saved.with.this.candidate")},
   url: scriptArt ? `/api/v1/projects/${pid}/artifacts/${scriptArt.id}` : '',
   sha256: scriptArt?.sha256,
   integrityRequired: Boolean(scriptArt),
   filename: arts['model.mesh.py'] ? 'model.mesh.py' : 'model.py',
  },
 ];

 for (const it of items) {
  if (!it.url) continue;
  if (isOpenSurfaceCandidate(recDoc)&&it.title===t("app.renderWizardDownloads.2d.dxf.drawing.dxf")) continue;
  const card = document.createElement('button');
  card.type = 'button';
  card.className = 'dl-card';
  bindAttribute(card,'aria-label',()=>it.title);
  if (it.primary) {
   card.classList.add('is-primary');
  }
  const icon = document.createElement('div');
  icon.className = 'dl-icon';
  icon.setAttribute('aria-hidden','true');
  bindText(icon,()=>it.icon);
  const content = document.createElement('div');
  const title = document.createElement('div');
  title.className = 'dl-title';
  bindText(title,()=>it.title);
  const description = document.createElement('div');
  description.className = 'dl-desc';
  bindText(description,()=>it.desc);
  content.append(title, description);
  card.append(icon, content);
  card.onclick = () => downloadFileFromUrl(it.url, it.filename, it.sha256, it.integrityRequired);
  (it.primary ? grid : formatList).appendChild(card);
 }
 if(formatList.childElementCount){
  otherFormats.open=!grid.querySelector('.is-primary');
  grid.appendChild(otherFormats);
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
 if($('metric-extents'))bindText($('metric-extents'),()=>ext);
 if($('metric-volume'))bindText($('metric-volume'),()=>volStr);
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
    compileButton.disabled=scriptBuildPending||!pyArt||meshLoader;
    bindAttribute(compileButton,"title",()=>meshLoader
     ?t("app.updateProExportHub.this.file.only.loads.a.mesh.it.cannot")
     :t("app.updateProExportHub.run.a.supported.cad.script.and.create.a"));
   }
   const editor=$('hub-code-editor');
   if(editor)bindAttribute(editor,"placeholder",()=>meshLoader
    ?t("app.updateProExportHub.this.file.loads.a.triangle.mesh.it.is")
    :t("app.updateProExportHub.the.candidate.s.python.file.will.load.here"));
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
    .then(text=>{if(text&&generation===exportHubGeneration&&state.project?.id===pid&&state.candidate?.candidate_id===recDoc.candidate_id&&$('hub-code-editor')&&!$('hub-code-editor').value)$('hub-code-editor').value=text})
    .catch(()=>{});
  }
  $('hub-copy-script').onclick=async()=>{
   if(!pyArt||!pid)return;
   try{
    const res=await fetch(`/api/v1/projects/${pid}/artifacts/${pyArt.id}`,{credentials:'same-origin'});
    if(!res.ok)throw Error(`HTTP ${res.status}`);
    const text=await res.text();
    await navigator.clipboard.writeText(text);
    const btn=$('hub-copy-script').querySelector('[data-i18n]')||$('hub-copy-script');
    bindText(btn,()=>t("app.updateProExportHub.copied"));
    setTimeout(()=>{bindText(btn,()=>t("ui.hub-copy-script.copy.python"))},2000);
    report(()=>t("app.updateProExportHub.the.candidate.s.python.file.was.copied.to"));
   }catch(err){report(()=>t("app.updateProExportHub.copy.failed",{p1:err.message}))}
  };
 }
}

if ($('hub-compile-script')) {
 $('hub-compile-script').onclick = () => {
  if(scriptBuildPending)return;
  const editor = $('hub-code-editor');
  const status = $('hub-code-status');
  if (!editor || !editor.value.trim() || !state.project?.id) {
   if (status) bindText(status,()=>t("app.module.the.code.is.empty.or.no.project.is"));
   return;
  }
  const review=$('hub-review-script-result');
  if(review){review.hidden=true;review.onclick=null;}
  scriptBuildPending=true;controls();$('hub-compile-script').setAttribute('aria-busy','true');
  if (status) bindText(status,()=>t("app.module.running.the.cad.script"));
  const projectId=state.project.id,expectedRevision=state.project.revision,scriptCode=editor.value;
  const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
  let candidateId=state.candidate?.candidate_id||null,savedId=null;
  const stillSelected=()=>state.project?.id===projectId&&
   projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration&&
   (state.candidate?.candidate_id||null)===candidateId;
  const reviewSavedResult=async()=>{
   const doc=await readCandidateForReview(projectId,savedId);
   if(!stillSelected())return;
   const checked=window.Scan2CADErrorCopy?.savedCandidateValidation(doc);
   if(!checked||!['VALID','OPEN_SURFACE'].includes(checked.status))throw localizedError(()=>t('app.module.the.model.could.not.be.verified.try.another'));
   candidateId=doc.candidate_id;
   renderReviewedCandidate(doc,checked);
   if(review)review.hidden=true;
   await loadCandidatePreviews(doc,projectId,doc.candidate_id,stillSelected);
   if(!stillSelected())return;
   if(status)bindText(status,()=>t('app.module.model.compiled.and.updated.in.the.3d.viewer',{p1:Math.round(doc.validation?.volume_mm3||0)}));
   report(()=>t('app.module.cad.model.compiled.from.code.and.updated'));
   // Saved-list availability must not turn a successful compilation into a retry of the POST.
   void refreshCurrentSavedItems().catch(()=>{});
  };
  const offerSavedReview=()=>{
   if(status)bindText(status,()=>t('compiler.savedReviewFailed'));
   report(()=>t('compiler.savedReviewFailed'),'error');
   if(review){
    review.hidden=false;review.disabled=false;
    review.onclick=()=>run(async()=>{
     if(!stillSelected()||scriptBuildPending)return;
     scriptBuildPending=true;review.disabled=true;review.setAttribute('aria-busy','true');controls();
     try{await reviewSavedResult();}
     catch{if(stillSelected())offerSavedReview();}
     finally{scriptBuildPending=false;review.disabled=false;review.setAttribute('aria-busy','false');controls();}
    },stillSelected);
   }
  };
  return run(async () => {
   try {
    const res = await api(`/projects/${projectId}/cad/compile-script`, 'POST', {
     script_code: scriptCode,
     expected_revision: expectedRevision,
     user_confirmed: true,
    });
    if(!stillSelected())return;
    updateRevision(res.revision);
    savedId=res.candidate_id;
    await reviewSavedResult();
   } catch (err) {
    if(!stillSelected())return;
    if(savedId){offerSavedReview();return;}
    if(status)bindText(status,()=>window.Scan2CADErrorCopy?.friendlyErrorMessage(err)||t('copy.compilation.failed',{p1:err.message}));
    throw err;
   }finally{
    scriptBuildPending=false;$('hub-compile-script').setAttribute('aria-busy','false');controls();
   }
  },stillSelected);
 };
}

if ($('hub-gdt-report')) {
 $('hub-gdt-report').onclick = () => {
  if (!state.project?.id) {
   report(()=>t("app.module.select.or.create.a.project.first"));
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
   report(()=>t("app.module.generate.or.paste.code.into.the.editor.first"));
   return;
  }
  if (copilotPanel) copilotPanel.open = true;
  if (input) {
   input.value = t("app.module.review.this.python.file.and.explain.its.actual",{p1:editor.value.slice(0, 500)});
   input.focus();
  }
  report(()=>t("app.module.code.review.request.sent.to.the.ai.assistant"));
 };
}

if ($('hub-copy-editor-script')) {
 $('hub-copy-editor-script').onclick = async () => {
  const editor = $('hub-code-editor');
  if (!editor || !editor.value) return;
  try {
   await navigator.clipboard.writeText(editor.value);
   const btn = $('hub-copy-editor-script').querySelector('[data-i18n]')||$('hub-copy-editor-script');
   bindText(btn,()=>t("app.updateProExportHub.copied"));
   setTimeout(() => { bindText(btn,()=>t("ui.hub-copy-editor-script.copy")); }, 2000);
   report(()=>t("app.module.python.file.copied.to.the.clipboard"));
  } catch (e) {
   report(()=>t("app.updateProExportHub.copy.failed",{p1:e.message}));
  }
 };
}

if ($('hub-symmetry-detect')) {
 $('hub-symmetry-detect').onclick = () => {
  const editor = $('hub-code-editor');
  const status = $('hub-code-status');
  if (!state.project?.id) {
   report(()=>t("app.module.select.or.create.a.project.first"));
   return;
  }
  if (status) bindText(status,()=>t("app.module.detecting.axial.mirror.symmetry.and.circular.hole.patterns"));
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
    let msg = ()=>('');
    if (pat?.is_pattern) {
     msg = ()=>(t("app.module.found.a.circular.pattern.of.holes.pcd.mm",{p1:pat.count,p2:pat.pitch_circle_diameter_mm,p3:pat.missing_instances_count}));
    } else if (sym?.is_symmetric) {
     msg = ()=>(t("app.module.found.mirror.plane.confidence",{p1:sym.plane_name,p2:Math.round(sym.confidence * 100)}));
    } else {
     msg = ()=>(t("app.module.general.geometry.with.no.pronounced.symmetry"));
    }
    if (status) bindText(status,()=>msg() + t("app.module.code.updated.click.build.in.3d"));
    report(()=>msg());
   } catch (err) {
    if (status) bindText(status,()=>t("copy.symmetry.detection.failed",{p1:err.message}));
    report(()=>t("copy.symmetry.error",{p1:err.message}));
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
   report(()=>t("app.module.select.a.project.with.a.generated.cad.model"));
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
    if (perim) bindText(perim,()=>`${res.total_perimeter_mm} mm`);
    if (entities) bindText(entities,()=>t("app.module.lines.arcs",{p1:res.line_count,p2:res.arc_count}));
    if (code && res.cadquery_sketch) code.value = res.cadquery_sketch;
    report(()=>t("app.module.2d.section.extracted.and.vectorized.lines.arcs",{p1:res.line_count,p2:res.arc_count}));
   } catch (err) {
    report(()=>t("app.module.2d.section.failed",{p1:err.message}));
   }
  });
 };
}

if ($('audio-sonification-toggle')) {
 const audioBtn = $('audio-sonification-toggle');
 audioBtn.disabled=true;
 bindAttribute(audioBtn,"title",()=>t("app.module.audio.inspection.will.be.available.when.a.valid"));
 bindText(audioBtn,()=>t("app.module.audio.inspection.unavailable"));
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
 $('wizard-new-scan-btn').onclick = () => run(async () => {
  if ($('wizard-file-input')) $('wizard-file-input').value = '';
  setWizardStep(1);
  const projectId=state.project?.id,selectionGeneration=projectSelectionGeneration,savedGeneration=savedProjectGeneration;
  if(!projectId)return;
  const assets=await api(`/projects/${projectId}/assets`);
  if(selectionGeneration!==projectSelectionGeneration||savedGeneration!==savedProjectGeneration||state.project?.id!==projectId)return;
  const scans=$('wizard-scan-select');scans.replaceChildren(new Option('Vyberte sken…',''));
  for(const asset of assets)scans.add(new Option(asset.original_name,asset.asset_id));
  $('wizard-saved-scans').hidden=!assets.length;
  $('wizard-open-scan').disabled=true;
 });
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

function appendLocalizedCopilotMessage(container, label, message) {
 appendCopilotMessage(container, '', typeof message==='function'?'':message);
 bindText(container.querySelector('strong'),label);
 if(typeof message==='function'){
  const body=document.createElement('span');bindText(body,message);container.append(body);
 }
}

function copilotDisplayValue(value) {
 return typeof value === 'string' ? value : JSON.stringify(value);
}

function showCopilotChangePreview(preview, intent) {
 const review = $('copilot-change-review');
 const diffList = $('copilot-change-diff');
 if (!review || !diffList) return;
 bindText($('copilot-change-title'),()=>t("app.showCopilotChangePreview.parameter.change.proposal"));
 bindText($('copilot-change-summary'),()=>intent || t("app.showCopilotChangePreview.review.the.changed.parameters.before.creating.a.candidate"));
 diffList.replaceChildren();
 Object.entries(preview.diff || {}).forEach(([name, change]) => {
  const item = document.createElement('li');
  bindText(item,()=>`${name}: ${copilotDisplayValue(change.before)} → ${copilotDisplayValue(change.after)}`);
  diffList.appendChild(item);
 });
 const warnings = Array.isArray(preview.warnings) ? preview.warnings : [];
 bindText($('copilot-change-warning'),()=>warnings.length
  ? t("app.showCopilotChangePreview.warning.a.new.candidate.is.created.only.after",{p1:warnings.join(', ')})
  : t("app.showCopilotChangePreview.a.new.candidate.is.created.only.after.confirmation"));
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
 const projectGeneration=projectSelectionGeneration,candidateGeneration=candidateSelectionGeneration;
 const isCurrent=()=>pendingCopilotChange===pending&&state.project?.id===pending?.projectId&&
  projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration;
 if (!pending || pending.projectId !== state.project?.id) {
  report(()=>t("app.confirmCopilotChange.the.proposal.is.no.longer.available.for.the"));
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
   if(!isCurrent())return;
   updateRevision(result.revision);
   const candidate=await readCandidateForReview(pending.projectId,result.candidate_id);
   if(!isCurrent())return;
   renderCandidate(candidate);setWizardResultCopy(candidate);renderWizardDownloads(candidate);setWizardStep(4);
   void loadCandidatePreviews(candidate,pending.projectId,result.candidate_id,isCurrent);
   pendingCopilotChange = null;
   $('copilot-change-review').hidden = true;
   const candidates = await refreshCandidates();
   if (candidates.some(candidate => candidate.candidate_id === result.candidate_id)) {
    $('candidate-list').value = result.candidate_id;
   }
   report(()=>t("app.confirmCopilotChange.new.cad.candidate.created.the.original.candidate.is"));
  } catch (error) {
   const code = error.data?.detail?.code || error.data?.detail || '';
   if (['CANDIDATE_CHANGE_PROPOSAL_STALE', 'CANDIDATE_CHANGE_PARENT_STALE', 'PROJECT_REVISION_CONFLICT']
    .some(staleCode => String(code).includes(staleCode))) {
    pending.stale = true;
    pending.rebaseReady = false;
    bindText($('copilot-change-warning'),()=>t("app.confirmCopilotChange.the.proposal.is.out.of.date.refresh.the"));
    $('copilot-change-confirm').disabled = true;
    $('copilot-change-reject').disabled = true;
    $('copilot-change-refresh').hidden = false;
   }
   report(()=>t("app.confirmCopilotChange.proposal.confirmation.failed",{p1:error.message}));
  }
 });
}

async function rejectCopilotChange() {
 const pending = pendingCopilotChange;
 if (!pending || pending.projectId !== state.project?.id) {
  report(()=>t("app.confirmCopilotChange.the.proposal.is.no.longer.available.for.the"));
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
   report(()=>t("app.rejectCopilotChange.change.proposal.rejected"));
  } catch (error) {
   report(()=>t("app.rejectCopilotChange.proposal.rejection.failed",{p1:error.message}));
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
  report(()=>t("app.refreshCopilotChangeForRebase.current.state.loaded.choose.a.model.from.history"));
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
  report(()=>t("app.sendCopilotMessage.select.or.create.a.project.first"));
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
  appendLocalizedCopilotMessage(userDiv, ()=>t("copy.you"), msg);
  history.appendChild(userDiv);

  thinkingDiv = document.createElement('div');
  thinkingDiv.id = 'copilot-thinking';
  thinkingDiv.className = 'copilot-message copilot-message-thinking';
  appendLocalizedCopilotMessage(thinkingDiv, ()=>t("app.sendCopilotMessage.ai.assistant"), ()=>t("app.sendCopilotMessage.analyzing.cad.geometry.with.the.configured.local.model"));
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
    appendLocalizedCopilotMessage(aiDiv, ()=>t("app.sendCopilotMessage.ai.assistant"), res.reply);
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
      bindText(applyBtn,()=>t("app.sendCopilotMessage.copy.to.code.editor"));
      applyBtn.onclick = () => {
       if (!isCurrent()) return;
       const editor = $('hub-code-editor');
       const details = $('hub-code-details');
       if (editor) {
        editor.value = extractedCode;
        if (details) details.open = true;
        editor.scrollIntoView({ behavior: 'smooth', block: 'center' });
        const status = $('hub-code-status');
        if (status) bindText(status,()=>t("app.sendCopilotMessage.code.inserted.from.the.ai.assistant.click.build"));
        report(()=>t("app.sendCopilotMessage.ai.generated.cadquery.code.copied.to.the.editor"));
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
    report(()=>t("app.sendCopilotMessage.change.proposal.ready.for.review.a.candidate.is"));
   } else if (res.action === 'MODEL_UPDATED') {
    updateRevision(res.revision);
    state.candidate = {
     ...state.candidate,
     candidate_id: res.candidate_id,
     artifacts: res.artifacts,
     validation: res.validation,
    };

    await loadModelPreview(projectId,res.candidate_id,isCurrent);
    if (!isCurrent()) return;

    // Update downloads grid
    renderWizardDownloads({
     candidate_id: res.candidate_id,
     artifacts: res.artifacts,
    });

    // Update metrology stats card if volume exists
    if (res.validation?.volume_mm3 && $('m-stat-volume')) {
     bindText($('m-stat-volume'),()=>`${Math.round(res.validation.volume_mm3).toLocaleString()} mm³`);
    }

    const candidates = await refreshCandidates();
    if (!isCurrent()) return;
    if (candidates.some(candidate => candidate.candidate_id === res.candidate_id)) {
     $('candidate-list').value = res.candidate_id;
    }
    report(()=>t("app.sendCopilotMessage.the.ai.assistant.updated.the.cad.model.to"));
   } else {
    report(()=>t("app.sendCopilotMessage.ai.consultation.complete"));
   }
  } catch (err) {
   thinkingDiv?.remove();
   if (!isCurrent()) return;
   report(()=>t("copy.ai.assistant.error",{p1:err.message}));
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
   throw localizedError(()=>(t("app.confirmSymmetryMap.confirm.scale.in.mm.and.load.a.scan")));
  const options={mode:workflow.kind,exclusions:selectedCleaningExclusions()};
  if(workflow.kind==='MIRROR_PLANE')options.plane={point:cleanState.basePlanePoint,normal:cleanState.basePlaneNormal};
  else if(workflow.kind==='MIRROR_CROSS'){
   const axis=viewer.symmetryAxis;
   if(!axis?.directions)throw localizedError(()=>(t("app.confirmSymmetryMap.the.symmetry.cross.is.not.ready")));
   options.cross={origin:axis.origin,normals:axis.directions};
  }else if(workflow.kind==='ROTATIONAL_AXIS'){
   const axis=viewer.symmetryAxis;
   if(!axis)throw localizedError(()=>(t("app.confirmSymmetryMap.the.symmetry.axis.is.not.ready")));
   options.axis={origin:axis.origin,direction:axis.direction};
  }
  viewer.setSymmetryHeatmap(options);
 }catch(error){
  control.checked=false;resetSymmetryMap();
  bindText($('clean-review'),()=>error.message||t("app.confirmSymmetryMap.the.symmetry.map.could.not.be.created"));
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
  item.append(`${role==='remove'?t("ui.option.remove"):t("ui.option.keep")} · ${fmtCleanVector(stroke.center)} · r ${stroke.radius}`);
  button.type='button';bindText(button,()=>t("app.renderCleaningRegionStrokes.remove.marking"));bindAttribute(button,'aria-label',()=>t("app.renderCleaningRegionStrokes.remove.marking.5c4e2d",{p1:index+1}));
  button.onclick=()=>{resetCleaningRegionsForAsset();rememberCleaningRegionStep();cleanRegionState[role].splice(index,1);invalidateManualRegionReview();renderCleaningRegionStrokes();};
  item.append(' ',button);list.appendChild(item);
 });
 const count=outlierMode?cleanRegionState.keep.length:cleanRegionState.remove.length+cleanRegionState.keep.length;
 const undo=$('clean-region-undo');
 if(undo)undo.disabled=!cleanRegionHistory.canUndo($('asset-list')?.value||'');
 bindText($('clean-region-status'),()=>outlierMode
  ?(count?t("app.renderCleaningRegionStrokes.protected.regions.points.inside.them.will.not.be",{p1:count}):t("app.renderCleaningRegionStrokes.no.thin.features.are.protected.yet"))
  :(count?t("app.renderCleaningRegionStrokes.marked.faces.for.removal.to.keep.uncertain.faces",{p1:cleanRegionState.remove.length,p2:cleanRegionState.keep.length}):t("app.renderCleaningRegionStrokes.nothing.marked.yet")));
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
 $('clean-comparison').hidden=true;bindText($('clean-review'),()=>t("app.invalidateManualRegionReview.selection.changed.preview.the.proposal.again.and.review"));
 window.scan2cadViewer?.clearProposalPreview();
}
function clearCleaningHistory(){
 cleanGeneration++;window.scan2cadViewer?.cancelAreaSelection();window.scan2cadViewer?.cancelPointSelection();
 cleanRegionHistory.clear();cleanRegionAssetId='';
 cleanRegionState.remove=[];cleanRegionState.keep=[];
 $('clean-history')?.replaceChildren(translatedOption(()=>t("app.clearCleaningHistory.choose.a.proposal"),''));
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
 bindText($('clean-review'),()=>t("app.invalidateCleaningReview.selection.changed.create.a.new.proposal.for.review"));
 window.scan2cadViewer?.clearProposalPreview();window.scan2cadViewer?.clearAxisGizmo();
}
function invalidateSymmetryForCalibration(assetId){
 const proposal=state.cleanWorkflow;
 if(!proposal||proposal.asset_id!==assetId||!['MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS','MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION'].includes(proposal.kind))return;
 invalidateCleaningReview();clearCleaningExclusions();
 bindText($('clean-review'),()=>t("app.invalidateSymmetryForCalibration.scale.changed.create.a.new.proposal.and.mark"));
}
function fillCleaningAssetSelectors(list){
 for(const id of ['clean-part','clean-fixture']){
  const menu=$(id);if(!menu)return;const selected=menu.value;
  menu.replaceChildren(translatedOption(()=>id==='clean-part'?t("app.fillCleaningAssetSelectors.choose.the.part.scan"):t("app.fillCleaningAssetSelectors.choose.a.separate.stand.scan"),''));
  for(const asset of list)menu.add(translatedOption(()=>asset.original_name,asset.asset_id));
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
 if(regionHelp)bindText(regionHelp,()=>outlierMode
  ?t("app.cleaningModeChanged.use.the.keep.brush.to.mark.thin.features")
  :t("app.cleaningModeChanged.click.the.preview.to.mark.faces.for.removal"));
 if(kind==='region'||outlierMode)renderCleaningRegionStrokes();
 $('cleaning-symmetry-fields').hidden=kind!=='symmetry';
 if(kind==='symmetry')cleaningSymmetryChanged();else window.scan2cadViewer?.clearAxisGizmo();
}
function cleaningSymmetryChanged(){
 const mode=$('clean-symmetry-mode')?.value,mirror=mode==='MIRROR_PLANE',mirrorCross=mode==='MIRROR_CROSS';
 $('clean-axis-controls').hidden=mirror;$('clean-plane-controls').hidden=!mirror;$('clean-axis-gizmo').disabled=mirror||mirrorCross;
 $('clean-axis-gizmo-label').hidden=mirror||mirrorCross;
 bindText($('clean-axis-heading'),()=>mirrorCross?t("app.cleaningSymmetryChanged.adjust.cross.position.and.rotation"):t("app.cleaningSymmetryChanged.adjust.axis.position.and.rotation"));
 const cross=mirrorCross||$('clean-axis-gizmo')?.value==='cross';
 $('clean-axis-cross-view').hidden=mirror||!cross;
 $('clean-axis-line-view').hidden=mirror||cross;
 if(mirror)window.scan2cadViewer?.clearAxisGizmo();else updateAxisGizmoPreview();
}
function fmtCleanVector(vector){return Array.isArray(vector)?vector.map(v=>Number(v).toLocaleString(getIntlLocale(),{maximumFractionDigits:3})).join(', '):t("app.fmtCleanVector.unknown")}
function applyCleaningCoordinateSpace(space){
 const unit=()=>(window.Scan2CADCleaningUnits.coordinateUnitLabel(space));
 document.querySelectorAll('[data-clean-unit]').forEach(node=>bindText(node,()=>unit()));
 if($('clean-coordinate-space'))bindText($('clean-coordinate-space'),()=>space==='MM'
  ?t("app.applyCleaningCoordinateSpace.scale.confirmed.proposal.coordinates.are.in.millimeters")
  :t("app.applyCleaningCoordinateSpace.scale.is.not.confirmed.coordinates.use.scan.units"));
 return unit();
}
function renderAxisProposal(result){
 const initial=result.initial_axis||result.gizmo_center||result.axis;
 if(!initial)return false;
 cleanState.axisOrigin=initial.origin;cleanState.axisDirection=initial.direction;cleanState.crossNormals=null;
 const coordinateSpace=result.coordinate_space||'SOURCE_UNITS';
 applyCleaningCoordinateSpace(coordinateSpace);
 const unit=()=>window.Scan2CADCleaningUnits.coordinateUnitLabel(coordinateSpace);
 bindText($('clean-axis-center'),()=>`${result.gizmo==='line'?t("copy.axis.point"):t("app.renderAxisProposal.cross.center")} (${unit()}): ${fmtCleanVector(initial.origin)}. `+
  t("app.renderAxisProposal.adjusted.proposal",{p1:fmtCleanVector(result.axis?.origin||initial.origin)}));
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
 ['app.renderFourPartReview.part.1','app.renderFourPartReview.part.2','app.renderFourPartReview.part.3','app.renderFourPartReview.part.4'].forEach((label,i)=>{
  const card=document.createElement('div');card.className='wizard-card';
  const score=similarities[i]==null?null:Math.round(similarities[i]*100);
  bindText(card,()=>`${t(label)}: ${score==null?t("copy.no.evidence"):score+t("copy.similarity")}${counts[i]==null?'':t("app.renderFourPartReview.points",{p1:counts[i]})}`);
  $('clean-sector-review').appendChild(card);
 });
}
function renderCrossProposal(result){
 const cross=result.cross;if(!cross)return false;
 cleanState.axisOrigin=cross.origin;cleanState.axisDirection=cross.axis;cleanState.crossNormals=cross.normals;
 const coordinateSpace=result.coordinate_space||'SOURCE_UNITS';
 applyCleaningCoordinateSpace(coordinateSpace);
 const unit=()=>window.Scan2CADCleaningUnits.coordinateUnitLabel(coordinateSpace);
 bindText($('clean-axis-center'),()=>t("app.renderCrossProposal.cross.center.perpendicular.directions.and",{p1:unit(),p2:fmtCleanVector(cross.origin),p3:fmtCleanVector(cross.normals[0]),p4:fmtCleanVector(cross.normals[1])}));
 ['tx','ty','tz','rx','ry','rz'].forEach(k=>$('clean-axis-'+k).value='0');
 renderFourPartReview(result.quadrant_counts||[],result.quadrant_similarity||[]);
 let consensus=$('clean-consensus-review');
 if(!consensus){consensus=document.createElement('p');consensus.id='clean-consensus-review';$('clean-sector-review').after(consensus);}
 const groups=result.consensus?.group_count??0, unknown=result.consensus?.unknown_source_count??0;
 const partial=result.consensus?.partial_group_count??0;
 bindText(consensus,()=>t("app.renderCrossProposal.found.matching.groups.of.four.points.points.do",{p1:groups,p2:unknown,p3:partial}));
 const mesh=result.mesh_review;
 if(['PREVIEW_ONLY','REVIEW_REQUIRED'].includes(mesh?.status))appendText(consensus,()=>t("app.renderCrossProposal.triangle.matching.suggests.possible.faces.this.is.an",{p1:mesh.added_face_count}));
 else if(mesh?.status==='UNAVAILABLE')appendText(consensus,()=>t("app.renderCrossProposal.faces.cannot.be.compared.reliably.from.this.scan"));
 consensus.hidden=false;
 const faceEstimates=['PREVIEW_ONLY','REVIEW_REQUIRED'].includes(mesh?.status)&&mesh.added_face_count>0;
 const estimates=faceEstimates?mesh.added_preview:(result.consensus?.partial_preview_points||[]);
 window.scan2cadViewer?.setProposalPreview(estimates,()=>faceEstimates
  ?t("app.renderCrossProposal.orange.estimated.centers.of.possible.faces.from.three",{p1:estimates.length})
  :t("app.renderCrossProposal.orange.estimated.locations.of.points.from.three.parts",{p1:estimates.length}));
 $('clean-axis-cross-view').hidden=false;$('clean-axis-line-view').hidden=true;
 bindText($('clean-axis-heading'),()=>t("app.cleaningSymmetryChanged.adjust.cross.position.and.rotation"));
 updateAxisGizmoPreview();return true;
}
function renderCleaningReview(result){
 let details=$('clean-backend-details');
 if(!details){details=document.createElement('details');details.id='clean-backend-details';$('clean-review').after(details);}
 backendDetails(result,details);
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
 bindText($('clean-face-label'),()=>t("app.renderCleaningReview.create.a.candidate.from.the.displayed.face.proposal"));
 bindText($('clean-accept'),()=>t("app.renderCleaningReview.create.a.new.cad.candidate.and.verify.step"));
 if(result.kind==='STATISTICAL_OUTLIER_REMOVAL'){
  const removed=(result.removed_preview||[]).map(item=>item.point).filter(point=>Array.isArray(point)&&point.length===3&&point.every(Number.isFinite));
  window.scan2cadViewer?.setProposalPreview(removed,()=>t("app.renderCleaningReview.orange.statistical.outliers.marked.for.review.only"));
  if(result.status==='REVIEW_REQUIRED'&&Array.isArray(result.display_points)&&result.display_points.length){
   window.scan2cadViewer?.setFixtureComparison({display_points:result.display_points,new_boundary_preview:[]});
   window.scan2cadViewer?.showFixtureComparison('after');$('clean-comparison').hidden=false;
   bindText($('clean-face-label'),()=>t("app.renderCleaningReview.after.sampled.preview.without.the.orange.points.the"));
   bindText($('clean-review'),()=>t("app.renderCleaningReview.before.original.scan.after.preview.without.statistical.outliers",{p1:result.removed_count,p2:removed.length,p3:result.protected_point_count||0}));
   const hasWorkflow=!!result.workflow_id&&!!result.proposal_sha256;
   bindText($('clean-face-label'),()=>t("app.renderCleaningReview.i.confirm.the.orange.points.are.noise.not"));
   bindText($('clean-accept'),()=>t("app.renderCleaningReview.save.a.new.cleaned.scan"));
   $('clean-confirm-wrap').hidden=!hasWorkflow;$('clean-accept').disabled=true;
  }else{
   $('clean-comparison').hidden=true;
   bindText($('clean-review'),()=>result.reason==='NO_OUTLIERS_DETECTED'?t("app.renderCleaningReview.no.outliers.found.the.original.scan.is.preserved"):t("app.renderCleaningReview.the.proposal.marked.too.many.points.tighten.the"));
   $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
  }
  $('clean-adjust').hidden=true;
  return;
 }
 bindText($('clean-face-label'),()=>t("app.renderCleaningReview.create.a.candidate.from.the.displayed.face.proposal"));
 bindText($('clean-accept'),()=>t("app.renderCleaningReview.create.a.new.cad.candidate.and.verify.step"));
 if(result.status!=='REVIEW_REQUIRED'){
   const limitedCutPreview=result.kind==='MANUAL_FIXTURE_CUT'&&result.mesh_review?.after_preview;
   if(limitedCutPreview){
    const mesh=result.mesh_review,deviation=mesh.after_preview.deviation;
    const formatMm=value=>Number.isFinite(value)?`${value.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4})} mm`:null;
    const deviationText=()=>(Number.isFinite(deviation?.max_mm)
     ?t("app.renderCleaningReview.sample.deviation.estimated.limit.this.is.not.calibrated",{p1:formatMm(deviation.max_mm),p2:formatMm(deviation.allowed_deviation_mm)}):'');
    window.scan2cadViewer?.setUnknownRegions(result.unknown_regions||[]);
    window.scan2cadViewer?.setProposalPreview(mesh.removed_preview||result.removed_preview||[],
     ()=>t("app.renderCleaningReview.orange.faces.proposed.for.removal.the.preview.exceeds"));
    window.scan2cadViewer?.setUncertaintyPreview(mesh.uncertain_preview||result.uncertain_preview||[]);
    window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);$('clean-comparison').hidden=false;
    bindText($('clean-face-label'),()=>t("app.renderCleaningReview.the.cut.preview.exceeds.the.deviation.limit.cad"));
    bindText($('clean-review'),()=>[cleaningGuidance(result),deviationText()].filter(Boolean).join(' '));
    $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
    $('clean-adjust').hidden=!result.workflow_id;$('clean-axis-controls').hidden=true;
    return;
   }
  window.scan2cadViewer?.clearProposalPreview();
  const confidence=()=>(' '+window.Scan2CADErrorCopy.cleaningScoreLabel(result.confidence)+'.');
  if(result.reason==='AUTO_FIT_HIDES_MISSING_SECTORS'){
   window.scan2cadViewer?.setProposalPreview(result.added_preview||[]);
   bindText($('clean-review'),()=>t("app.renderCleaningReview.before.original.scan.orange.estimated.added.points.from",{p1:result.added_count||0})+
    t("app.renderCleaningReview.automatic.translation.would.hide.this.area.is.the",{p1:confidence()}));
  }else if(result.kind==='MANUAL_FIXTURE_CUT'){
   const messages={get NO_FACES_SELECTED(){return t("app.renderCleaningReview.no.faces.beyond.the.boundary.would.be.removed")},
    get CUT_REMOVES_ALL_FACES(){return t("app.renderCleaningReview.the.boundary.would.select.the.entire.scan.move")},
    get CALIBRATION_REQUIRED(){return t("app.renderCleaningReview.confirm.scan.units.first")},get CALIBRATION_CHANGED(){return t("app.renderCleaningReview.scale.changed.create.a.new.proposal")},get MESH_REQUIRED(){return t("app.renderCleaningReview.use.an.stl.or.obj.scan.for.this")},
    get NONMANIFOLD_MESH(){return t("app.renderCleaningReview.the.mesh.has.ambiguous.connections.rescan.those.areas")}};
   bindText($('clean-review'),()=>messages[result.reason]||t("app.renderCleaningReview.the.proposal.could.not.be.prepared.check.the"));
  }else {
   const guidance=()=>(['FOUR_SECTOR_IMBALANCE','ROTATIONAL_INTENT_UNCLEAR'].includes(result.reason)
    ?t("app.renderCleaningReview.if.this.shape.is.intentional.mark.it.as"):'');
   bindText($('clean-review'),()=>cleaningGuidance(result)+guidance()+confidence());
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
 const confidence=()=>(window.Scan2CADErrorCopy.cleaningScoreLabel(result.confidence));
 const unknown=(result.unknown_regions||[]).length;
 const unknownBounds=()=>((result.unknown_regions||[]).map(r=>t("app.renderCleaningReview.to",{p1:fmtCleanVector(r.min||[]),p2:fmtCleanVector(r.max||[])})).join('; ')||t("app.renderCleaningReview.unknown"));
 window.scan2cadViewer?.setUnknownRegions(result.unknown_regions||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(result.observed_open_boundaries||[]);
 if(result.kind==='MANUAL_FIXTURE_CUT'){
  const mesh=result.mesh_review;
  const deviation=mesh.after_preview?.deviation;
  const deviationText=()=>(Number.isFinite(deviation?.max_mm)
   ?t("app.renderCleaningReview.the.mesh.is.simplified.the.maximum.sampled.deviation",{p1:deviation.max_mm.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4})}):'');
  const preservedText=()=>(mesh.remaining_geometry_preserved
   ?t("app.renderCleaningReview.simplification.would.exceed.the.safe.limit.so.all"):'');
  bindText($('clean-review'),()=>t("app.renderCleaningReview.orange.shows.a.sample.of.marked.faces.this",{p1:mesh.removed_face_count})+
   t("app.renderCleaningReview.faces.near.the.boundary.are.preserved.the.occluded",{p1:mesh.uncertain_face_count,p2:deviationText(),p3:preservedText()})+
   t("app.renderCleaningReview.are.the.orange.faces.only.the.lower.fixture"));
  window.scan2cadViewer?.setProposalPreview(mesh.removed_preview||[], ()=>t("app.renderCleaningReview.orange.faces.proposed.for.removal.yellow.uncertain.boundary"));
  window.scan2cadViewer?.setUncertaintyPreview(mesh.uncertain_preview||[]);
  updateManualCutGizmo();
  if(mesh.after_preview&&mesh.mask_sha256){
   window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);$('clean-comparison').hidden=false;
   bindText($('clean-face-label'),()=>t("app.renderCleaningReview.i.confirm.the.orange.faces.belong.only.to"));
  }
 $('clean-adjust').hidden=false;
 }else if(result.kind==='MANUAL_FIXTURE_REGION'){
  const mesh=result.mesh_review,ready=mesh?.status==='REVIEW_REQUIRED'&&mesh.after_preview&&mesh.mask_sha256;
  const deviation=mesh?.deviation;
  const deviationText=()=>(Number.isFinite(deviation?.max_mm)
   ?t("app.renderCleaningReview.the.mesh.was.simplified.estimated.maximum.sampled.deviation",{p1:deviation.max_mm.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4})}):'');
 const preservedText=()=>(mesh?.remaining_geometry_preserved
  ?t("app.renderCleaningReview.simplification.would.exceed.the.safe.limit.so.all.9601a8"):'');
 bindText($('clean-review'),()=>t("app.renderCleaningReview.before.original.scan.orange.faces.proposed.for.removal",{p1:mesh?.removed_face_count||0,p2:mesh?.uncertain_face_count||0,p3:mesh?.protected_face_count||0,p4:confidence(),p5:deviationText(),p6:preservedText()}));
  window.scan2cadViewer?.setProposalPreview(mesh?.removed_preview||[]);
  window.scan2cadViewer?.setUncertaintyPreview(mesh?.uncertain_preview||[]);
  if(ready){window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);$('clean-comparison').hidden=false;
   bindText($('clean-face-label'),()=>t("app.renderCleaningReview.i.confirm.the.faces.marked.for.removal.protected"));}
  $('clean-confirm-wrap').hidden=!ready;$('clean-adjust').hidden=!result.workflow_id;
 }else if(result.kind==='FIXTURE_REMOVAL'){
  bindText($('clean-face-label'),()=>t("app.renderCleaningReview.create.a.candidate.from.the.displayed.face.proposal"));
  bindText($('clean-review'),()=>t("app.renderCleaningReview.in.the.approximate.sample.points.match.the.stand",{p1:result.removed_count||0,p2:confidence()})+
   t("app.renderCleaningReview.protected.points.a.match.alone.does.not.prove",{p1:result.protected_count||0,p2:unknown})+
   window.Scan2CADErrorCopy.fixtureMeshReviewLabel(result.mesh_review));
  const list=$('clean-mask-controls');list.replaceChildren();const preview=result.removed_preview||[];
  window.scan2cadViewer?.setProposalPreview(preview.map(item=>item.point).filter(Array.isArray));
  if(result.mesh_review?.after_preview){
   window.scan2cadViewer?.setFixtureComparison(result.mesh_review.after_preview);
   $('clean-comparison').hidden=false;
  }
  if(!result.mesh_review?.after_preview||!result.mesh_review?.mask_sha256)
   appendText($('clean-review'),()=>t("app.renderCleaningReview.this.proposal.cannot.create.a.cad.model.yet"));
  $('clean-adjust').hidden=!result.workflow_id;
 }else if(result.kind==='MIRROR_CROSS'&&result.cross){
  const mesh=result.mesh_review,ready=mesh?.status==='REVIEW_REQUIRED'&&mesh.after_preview&&mesh.mask_sha256;
  const deviation=mesh?.simplification_deviation;
  const difference=deviation?.max_mm??deviation?.max_source_units;
  const simplification=()=>(Number.isFinite(difference)
   ?t("app.renderCleaningReview.the.mesh.was.simplified.from.faces.the.maximum",{p1:mesh.original_face_count,p2:difference.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4}),p3:deviation.max_mm!==undefined?'mm':t("copy.scan.units")}):'');
  bindText($('clean-review'),()=>t("app.renderCleaningReview.four.part.comparison.using.two.perpendicular.mirror.planes",{p1:confidence()})+
   (ready?t("app.renderCleaningReview.before.original.scan.after.estimated.additional.faces.from",{p1:mesh.added_face_count}):
    t("app.renderCleaningReview.this.result.is.approximate.the.proposal.cannot.create"))+simplification());
  renderCrossProposal(result);$('clean-axis-controls').hidden=false;$('clean-adjust').hidden=false;
  if(ready){window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);
   bindText($('clean-face-label'),()=>t("app.renderCleaningReview.i.confirm.both.planes.and.the.proposed.added"));
   $('clean-comparison').hidden=false;}
 }else if(result.plane){
  const mesh=['PREVIEW_ONLY','REVIEW_REQUIRED'].includes(result.mesh_review?.status)?result.mesh_review:null;
  const ready=mesh?.status==='REVIEW_REQUIRED'&&mesh.after_preview&&mesh.mask_sha256;
  const deviation=mesh?.simplification_deviation;
  const difference=deviation?.max_mm??deviation?.max_source_units;
  const simplification=()=>(Number.isFinite(difference)
   ?t("app.renderCleaningReview.the.mesh.was.simplified.from.faces.estimated.maximum",{p1:mesh.original_face_count,p2:difference.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4}),p3:deviation.max_mm!==undefined?'mm':t("copy.scan.units")}):'');
  const originalSupport=()=>(deviation&&Number.isFinite(mesh?.original_support_ratio)
   ?t("app.renderCleaningReview.match.with.original.scan",{p1:Math.round(mesh.original_support_ratio*100)}):'');
  const originalOverlap=()=>(mesh?.original_overlap_face_count>0
   ?t("app.renderCleaningReview.faces.were.not.added.because.they.might.overlap",{p1:mesh.original_overlap_face_count}):'');
  bindText($('clean-review'),()=>t("app.renderCleaningReview.before.original.scan.after.proposed.reflection.across.a",{p1:unit,p2:fmtCleanVector(result.plane.point)})+
   t("app.renderCleaningReview.normal.added.geometry.is.estimated.not.scanned.data",{p1:fmtCleanVector(result.plane.normal)})+
   (mesh?t("app.renderCleaningReview.proposed.faces.a.sample.is.shown.in.orange",{p1:mesh.added_face_count,p2:Math.round((mesh.support_ratio||0)*100)}):
    t("app.renderCleaningReview.orange.shows.a.sample.of.points",{p1:result.added_preview?.length||0}))+
   t("app.renderCleaningReview.unscanned.extent",{p1:mesh?'':confidence()+'. ',p2:unknownBounds()})+
   (ready?t("app.renderCleaningReview.reflection.adds.an.estimate.it.does.not.replace"): t("app.renderCleaningReview.this.proposal.cannot.create.cad.yet"))+
   originalSupport()+simplification()+originalOverlap()+(result.mesh_review?.status==='UNAVAILABLE'?t("app.renderCleaningReview.the.face.preview.could.not.be.prepared.safely"):''));
  window.scan2cadViewer?.setProposalPreview(mesh?.added_preview||result.added_preview||[]);
  if(ready){
   window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);
   bindText($('clean-face-label'),()=>t("app.renderCleaningReview.i.confirm.the.plane.and.additions.from.the"));
   $('clean-comparison').hidden=false;
  }
  cleanState.basePlanePoint=result.plane.point;cleanState.basePlaneNormal=result.plane.normal;
  ['px','py','pz'].forEach((k,i)=>$('clean-plane-'+k).value=result.plane.point[i]);
  ['nx','ny','nz'].forEach((k,i)=>$('clean-plane-'+k).value=result.plane.normal[i]);$('clean-adjust').hidden=false;
 }else if(result.axis){
  const mesh=result.mesh_review,ready=mesh?.status==='REVIEW_REQUIRED'&&mesh.after_preview&&mesh.mask_sha256;
  const deviation=mesh?.simplification_deviation;
  const difference=deviation?.max_mm??deviation?.max_source_units;
  const simplification=()=>(Number.isFinite(difference)
   ?t("app.renderCleaningReview.the.mesh.was.simplified.from.faces.the.maximum",{p1:mesh.original_face_count,p2:difference.toLocaleString(getIntlLocale(),{maximumSignificantDigits:4}),p3:deviation.max_mm!==undefined?'mm':t("copy.scan.units")}):'');
  const supportMessage=()=>(mesh?.reason==='FULL_RESOLUTION_SUPPORT_REQUIRED'
   ?t("app.renderCleaningReview.supporting.faces.cannot.be.verified.sufficiently.after.simplification") : '');
  bindText($('clean-review'),()=>ready
   ?t("app.renderCleaningReview.before.original.scan.after.estimated.added.faces.from",{p1:mesh.added_face_count,p2:confidence(),p3:simplification()})
   :!result.repair_available
   ?t("app.renderCleaningReview.an.axis.was.proposed.but.the.scan.shows",{p1:confidence()})+
    t("app.renderCleaningReview.the.original.scan.is.preserved")
   :t("app.renderCleaningReview.before.original.scan.after.rotary.repair.proposal.axis",{p1:fmtCleanVector(result.axis.origin),p2:unit})+
   t("app.renderCleaningReview.direction.overall.four.part.match",{p1:fmtCleanVector(result.axis.direction),p2:Math.round((result.four_sector_similarity||0)*100)})+
   t("app.renderCleaningReview.estimated.additions.points.not.a.measurement.orange.shows",{p1:result.added_count||0,p2:result.added_preview?.length||0})+
   t("app.renderCleaningReview.unscanned.extent.this.proposal.cannot.create.cad.yet",{p1:confidence(),p2:unknownBounds()}));
  appendText($('clean-review'),()=>supportMessage());
  window.scan2cadViewer?.setProposalPreview(ready?mesh.added_preview:(result.added_preview||[]));
  renderAxisProposal(result);$('clean-axis-controls').hidden=false;$('clean-adjust').hidden=false;
  if(ready){window.scan2cadViewer?.setFixtureComparison(mesh.after_preview);
   bindText($('clean-face-label'),()=>t("app.renderCleaningReview.i.confirm.the.axis.and.proposed.added.faces"));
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
  get label(){return t("app.updateManualCutGizmo.drag.the.removal.boundary")},get description(){return t("app.updateManualCutGizmo.adjustable.removal.boundary.in.the.scan.preview")}},moved=>{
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
  bindText($('clean-axis-center'),()=>t("app.updateAxisGizmoPreview.axis.center.dragging.adjusts.the.proposal.recalculate.before",{p1:fmtCleanVector(moved)}));
 });
}
function markCrossPreviewStale(){
 if(state.cleanWorkflow?.kind!=='MIRROR_CROSS')return;
 window.scan2cadViewer?.clearProposalPreview(()=>t("app.markCrossPreviewStale.the.cross.or.protected.region.changed.recalculate.the"));
 if($('clean-consensus-review'))bindText($('clean-consensus-review'),()=>t("app.markCrossPreviewStale.recalculate.the.comparison.after.changes"));
 bindText($('clean-review'),()=>t("app.markCrossPreviewStale.recalculate.the.proposal.after.changes"));
}
function markAxisChanged(){
 resetSymmetryMap();
 cleanGeneration++;cleanState.axisDirty=true;$('clean-confirm').checked=false;$('clean-accept').disabled=true;
 markCrossPreviewStale();
}
function selectedCleaningExclusions(){return cleanState.exclusions.map(x=>({center:[...x.center],radius:x.radius}))}
function renderCleaningExclusions(){
 const regions=selectedCleaningExclusions(),list=$('clean-exclusions-list');
 bindText($('clean-exclusions'),()=>regions.length?t("app.renderCleaningExclusions.excluded.regions.purple.outlines.are.approximate",{p1:regions.length}):t("app.renderCleaningExclusions.no.regions.are.excluded"));
 list.replaceChildren();
 regions.forEach((region,index)=>{
  const item=document.createElement('li'),label=document.createElement('span'),button=document.createElement('button');
  bindText(label,()=>t("app.renderCleaningExclusions.region.center.radius",{p1:index+1,p2:fmtCleanVector(region.center),p3:region.radius}));
  button.type='button';bindText(button,()=>t("ui.option.remove"));bindAttribute(button,'aria-label',()=>t("app.renderCleaningExclusions.remove.protected.region",{p1:index+1}));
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
  window.scan2cadViewer?.clearProposalPreview(()=>t("app.markCleaningChanged.the.boundary.changed.recalculate.the.proposal"));
  $('clean-comparison').hidden=true;
 }
 $('clean-adjust').hidden=false;bindText($('clean-review'),()=>t("app.markCleaningChanged.the.region.changed.preview.the.proposal.again.before"));
}
if($('cleaning-kind'))$('cleaning-kind').onchange=()=>{invalidateCleaningReview();clearCleaningExclusions();cleaningModeChanged()};
function cleaningHistoryOptions(items){
 const labels={get MANUAL_FIXTURE_CUT(){return t("app.cleaningHistoryOptions.stand.marking")},get FIXTURE_REMOVAL(){return t("app.cleaningHistoryOptions.stand.from.a.separate.scan")},
  get MANUAL_FIXTURE_REGION(){return t("app.cleaningHistoryOptions.manual.region.selection")},get STATISTICAL_OUTLIER_REMOVAL(){return t("app.cleaningHistoryOptions.outliers")},
  get MIRROR_PLANE(){return t("app.cleaningHistoryOptions.mirror")},get MIRROR_CROSS(){return t("app.cleaningHistoryOptions.symmetry.cross")},get ROTATIONAL_AXIS(){return t("app.cleaningHistoryOptions.rotational.symmetry")}};
 const options=[];
 for(const item of items){
  const payload=item.payload||{}, label=labels[payload.kind];
  if(!label||payload.candidate_id||!['REVIEW_REQUIRED','NEEDS_CLARIFICATION','NEEDS_REVIEW'].includes(item.status))continue;
  const when=new Date(item.updated_at);const date=Number.isNaN(when.getTime())?'':` · ${when.toLocaleString(getIntlLocale())}`;
  options.push({label:label+date,id:item.id});
 }
 return options;
}
if($('clean-history-refresh'))$('clean-history-refresh').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("app.module.choose.a.project.first")));
 const projectId=state.project.id,generation=cleanGeneration,items=await api(`/projects/${projectId}/workflows`);
 if(state.project?.id!==projectId||generation!==cleanGeneration)return;
 const menu=$('clean-history');menu.replaceChildren(translatedOption(()=>t("app.clearCleaningHistory.choose.a.proposal"),''));
 for(const item of cleaningHistoryOptions(items))menu.add(translatedOption(()=>item.label,item.id));
 report(()=>menu.options.length>1?t("app.module.choose.an.unfinished.proposal"):t("app.module.this.project.has.no.unfinished.proposals"));
});
async function openCleaningWorkflow(workflowId){
 const projectId=state.project?.id;
 if(!projectId||!workflowId)throw localizedError(()=>(t("app.openCleaningWorkflow.choose.an.unfinished.proposal.first")));
 invalidateCleaningReview();clearCleaningExclusions();const generation=cleanGeneration;
 const stored=await api(`/projects/${projectId}/scan-cleaning/${workflowId}`);
 if(generation!==cleanGeneration||state.project?.id!==projectId)return;
 const payload=stored.proposal||{},kind=payload.kind;
 if(payload.candidate_id||!['MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION','FIXTURE_REMOVAL','STATISTICAL_OUTLIER_REMOVAL','MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS'].includes(kind))
  throw localizedError(()=>(t("app.openCleaningWorkflow.this.proposal.can.no.longer.be.opened.for")));
 const assetId=kind==='FIXTURE_REMOVAL'?payload.part_asset_id:payload.asset_id;
 const assets=await refreshAssets();if(generation!==cleanGeneration||state.project?.id!==projectId)return;
 const asset=assets.find(a=>a.asset_id===assetId);if(!asset)throw localizedError(()=>(t("app.openCleaningWorkflow.the.proposal.s.source.scan.is.unavailable")));
 if(kind==='MANUAL_FIXTURE_REGION'&&!isOriginalRawCleaningAsset(asset))throw localizedError(()=>(t("app.openCleaningWorkflow.regions.can.only.be.edited.on.an.original")));
 $('asset-list').value=assetId;selectAsset(asset);resetCleaningRegionsForAsset();const loadGeneration=cleanGeneration;
 bindText($('wizard-stat-name'),()=>t("copy.scan")+asset.original_name);
 bindText($('wizard-stat-details'),()=>asset.source_kind==='DERIVED_CAD'?t("app.module.derived.model.in.mm.this.is.not.a"):asset.calibrated?t("app.selectAsset.scale.is.saved.in.the.project"):t("app.module.scale.is.not.confirmed.yet"));setWizardStep(2);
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
  if(!await loadAssetPreview(assetId,{cleaning:true,generation:loadGeneration}))throw localizedError(()=>(t("app.openCleaningWorkflow.the.source.scan.s.3d.preview.is.unavailable")));
  const result={...payload,...stored,kind,status:stored.status,revision:stored.revision};
  renderCleaningReview(result);
  return;
 }
 cleanState.exclusions=Array.isArray(payload.excluded_regions)?payload.excluded_regions.map(x=>({center:[...x.center],radius:x.radius})):[];
 renderCleaningExclusions();bindText($('clean-review'),()=>t("app.openCleaningWorkflow.checking.the.proposal.against.the.current.scan.again"));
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
  appendText($('clean-review'),()=>t("app.openCleaningWorkflow.the.3d.preview.could.not.be.loaded.so"));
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
 const asset=$('asset-list').value;if(!state.project||!asset)throw localizedError(()=>(t("app.module.choose.a.project.and.part.scan.first")));
 invalidateCleaningReview();const generation=cleanGeneration,projectId=state.project.id;
 const result=await api(`/projects/${projectId}/scan-cleaning/manual-cut/suggest`,'POST',{
  asset_id:asset,expected_revision:revision()});
 if(generation!==cleanGeneration||state.project?.id!==projectId||$('asset-list').value!==asset)return;
 if(result.status!=='REVIEW_REQUIRED'){
  bindText($('clean-review'),()=>cleaningGuidance(result,{boundary:true}));return;
 }
 ['px','py','pz'].forEach((key,i)=>$('clean-cut-'+key).value=cleaningInputValue(result.point[i],3));
 ['nx','ny','nz'].forEach((key,i)=>$('clean-cut-'+key).value=cleaningInputValue(result.normal[i],4));
 $('clean-cut-side').value=String(result.removed_side);$('clean-cut-margin').value=cleaningInputValue(result.margin,3);
 bindText($('clean-review'),()=>t("app.module.comparing.the.proposed.boundary.with.the.scan"));
 $('clean-propose').click();
});
if($('clean-cut-pick'))$('clean-cut-pick').onclick=()=>run(async()=>{
 const asset=$('asset-list').value;if(!asset)throw localizedError(()=>(t("app.module.choose.the.part.scan.first")));
 const generation=cleanGeneration;
 if(!await loadAssetPreview(asset,{cleaning:true,generation}))return;
 if(!window.scan2cadViewer?.startPointSelection(point=>{
  ['px','py','pz'].forEach((key,i)=>$('clean-cut-'+key).value=point[i].toFixed(3));markCleaningChanged();updateManualCutGizmo();
 }))throw localizedError(()=>(t("app.module.the.scan.preview.is.unavailable")));
 $('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'});
});
['clean-axis-tx','clean-axis-ty','clean-axis-tz','clean-axis-rx','clean-axis-ry','clean-axis-rz']
 .forEach(id=>$(id)?.addEventListener('input',()=>{
  markAxisChanged();updateAxisGizmoPreview();
 }));
if($('clean-add-exclusion'))$('clean-add-exclusion').onclick=()=>run(async()=>{
 const fields=['x','y','z','radius'].map(k=>$('clean-ex-'+k).value.trim());
 if(fields.some(value=>value===''))throw localizedError(()=>(t("app.module.enter.the.region.center.and.radius")));
 const center=fields.slice(0,3).map(Number),radius=Number(fields[3]);
 if(!center.every(Number.isFinite)||!Number.isFinite(radius)||radius<=0)throw localizedError(()=>(t("app.module.enter.the.center.and.a.positive.radius.in")));
 if(cleanState.exclusions.length>=32)throw localizedError(()=>(t("app.module.you.can.add.up.to.32.regions")));
 cleanState.exclusions.push({center,radius});renderCleaningExclusions();markCleaningChanged();
});
if($('clean-pick-exclusion'))$('clean-pick-exclusion').onclick=()=>run(async()=>{
 const current=state.cleanWorkflow,generation=cleanGeneration;
 if(!current?.workflow_id)throw localizedError(()=>(t("app.module.preview.the.proposal.over.the.scan.first")));
 window.scan2cadViewer?.showFixtureComparison('before');
 const started=window.scan2cadViewer?.startPointSelection(point=>{
  if(state.cleanWorkflow!==current||cleanGeneration!==generation)return;
  ['x','y','z'].forEach((key,i)=>$('clean-ex-'+key).value=Number(point[i].toFixed(6)));
  bindText($('clean-exclusions'),()=>t("app.module.center.selected.in.the.scan.check.it.enter"));
  $('clean-ex-radius').focus();
 });
 if(!started)throw localizedError(()=>(t("app.module.load.the.scan.preview.first")));
 report(()=>t("app.module.click.a.scan.point.in.the.preview.to"));
});
if($('clean-region-pick'))$('clean-region-pick').onclick=()=>run(async()=>{
 const assetId=$('asset-list').value,projectId=state.project?.id;
 const radius=Number($('clean-region-radius').value);
 if(!projectId||!assetId)throw localizedError(()=>(t("app.module.choose.a.project.and.part.scan")));
 if(state.asset?.asset_id!==assetId||!isOriginalRawCleaningAsset(state.asset))throw localizedError(()=>(t("app.module.regions.can.only.be.marked.on.an.original")));
 if(state.asset?.asset_id!==assetId||(!state.asset?.calibrated&&$('cleaning-kind').value!=='outlier'))throw localizedError(()=>(t("app.module.confirm.the.selected.scan.s.scale.first")));
 if(!Number.isFinite(radius)||radius<=0)throw localizedError(()=>(t("app.module.enter.a.positive.brush.radius")));
 resetCleaningRegionsForAsset();
 const generation=cleanGeneration;if(!await loadAssetPreview(assetId,{cleaning:true,generation}))return;
 const started=window.scan2cadViewer?.startMultiPointSelection(point=>{
  if(state.project?.id!==projectId)return false;
  const role=$('clean-region-role').value==='keep'?'keep':'remove',strokes=cleanRegionState[role];
  if(strokes.length>=32){bindText($('clean-region-status'),()=>t("app.module.you.can.mark.up.to.32.locations.of"));return true;}
  rememberCleaningRegionStep();
  strokes.push({center:point,radius});
  invalidateManualRegionReview({keepPicker:true});renderCleaningRegionStrokes();
  return true;
 });
 if(!started)throw localizedError(()=>(t("app.module.the.scan.preview.is.unavailable")));
 $('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'});
 report(()=>t("app.module.click.to.mark.surface.locations.change.mode.to"));
});
async function startCleaningAreaSelection(mode){
 const assetId=$('asset-list').value,projectId=state.project?.id;
 const radius=Number($('clean-region-radius').value);
 if(!projectId||!assetId)throw localizedError(()=>(t("app.module.choose.a.project.and.part.scan")));
 if(state.asset?.asset_id!==assetId||!isOriginalRawCleaningAsset(state.asset))throw localizedError(()=>(t("app.module.regions.can.only.be.marked.on.an.original")));
 if(state.asset?.asset_id!==assetId||(!state.asset?.calibrated&&$('cleaning-kind').value!=='outlier'))throw localizedError(()=>(t("app.module.confirm.the.selected.scan.s.scale.first")));
 if(!Number.isFinite(radius)||radius<=0)throw localizedError(()=>(t("app.module.enter.a.positive.brush.radius")));
 resetCleaningRegionsForAsset();
 const generation=cleanGeneration;if(!await loadAssetPreview(assetId,{cleaning:true,generation}))return;
 const role=$('clean-region-role').value==='keep'?'keep':'remove',strokes=cleanRegionState[role];
 const remaining=32-strokes.length;
 if(remaining<=0){bindText($('clean-region-status'),()=>t("app.module.you.can.mark.up.to.32.locations.of"));return;}
 const started=window.scan2cadViewer?.startAreaSelection(mode,points=>{
  if(state.project?.id!==projectId||$('asset-list').value!==assetId)return;
  if(!points.length){bindText($('clean-region-status'),()=>t("app.startCleaningAreaSelection.no.visible.scan.points.were.inside.the.selection"));return;}
  const currentRole=$('clean-region-role').value==='keep'?'keep':'remove';
  const current=cleanRegionState[currentRole],available=32-current.length;
  if(available<=0){bindText($('clean-region-status'),()=>t("app.module.you.can.mark.up.to.32.locations.of"));return;}
  rememberCleaningRegionStep();
  current.push(...points.slice(0,available).map(center=>({center,radius})));
  invalidateManualRegionReview();renderCleaningRegionStrokes();
  report(()=>t("app.startCleaningAreaSelection.selected.visible.locations.review.the.orange.preview.and",{p1:Math.min(points.length,available)}));
 },remaining);
 if(!started)throw localizedError(()=>(t("app.startCleaningAreaSelection.the.scan.preview.is.unavailable.or.its.layer")));
 $('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'});
 report(()=>mode==='rectangle'?t("app.startCleaningAreaSelection.drag.a.rectangle.around.visible.scan.points"):t("app.startCleaningAreaSelection.drag.an.outline.around.visible.scan.points"));
}
if($('clean-region-rectangle'))$('clean-region-rectangle').onclick=()=>run(()=>startCleaningAreaSelection('rectangle'));
if($('clean-region-lasso'))$('clean-region-lasso').onclick=()=>run(()=>startCleaningAreaSelection('lasso'));
if($('clean-region-stop'))$('clean-region-stop').onclick=()=>{window.scan2cadViewer?.cancelPointSelection();window.scan2cadViewer?.cancelAreaSelection();report(()=>t("app.module.marking.finished"));};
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
 const file=$('clean-fixture-file').files[0];if(!state.project||!file)throw localizedError(()=>(t("copy.choose.a.stand.scan.and.project")));
 const part=$('clean-part').value,selectedAsset=$('asset-list').value;
 const output=await api(`/projects/${state.project.id}/upload?expected_revision=${revision()}&filename=${encodeURIComponent(file.name)}`,'POST',await file.arrayBuffer(),true);
 updateRevision(output.revision);await refreshAssets();$('clean-fixture').value=output.asset_id;$('clean-part').value=part;$('asset-list').value=selectedAsset;
 report(()=>t("app.module.stand.scan.saved.in.the.project.confirm.its"));
});
if($('clean-propose'))$('clean-propose').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("app.module.choose.a.project.first")));
 if($('cleaning-kind').value==='region')resetCleaningRegionsForAsset();
 invalidateCleaningReview();
 const generation=cleanGeneration,expected_revision=revision(),projectId=state.project.id;let result;
 if($('cleaning-kind').value==='outlier'){
  resetCleaningRegionsForAsset();
  const asset_id=$('asset-list').value,nb_neighbors=Number($('clean-outlier-neighbors').value),std_ratio=Number($('clean-outlier-ratio').value);
  if(!asset_id)throw localizedError(()=>(t("app.module.choose.the.part.scan.first.959057")));
  if(!Number.isInteger(nb_neighbors)||nb_neighbors<2||!Number.isFinite(std_ratio)||std_ratio<0)throw localizedError(()=>(t("app.module.check.the.outlier.parameters")));
  result=await api(`/projects/${projectId}/scan-cleaning/outliers/preview`,'POST',{
   asset_id,expected_revision,nb_neighbors,std_ratio,protected_regions:cleanRegionState.keep,
  });
  result.kind='STATISTICAL_OUTLIER_REMOVAL';
 }else if($('cleaning-kind').value==='manual'){
  const asset_id=$('asset-list').value;if(!asset_id)throw localizedError(()=>(t("app.module.choose.the.part.scan.first.959057")));
  const fields=['px','py','pz','nx','ny','nz'].map(key=>$('clean-cut-'+key).value.trim());
  if(fields.some(value=>value===''))throw localizedError(()=>(t("app.module.select.the.boundary.point.and.direction")));
  const values=fields.map(Number), margin=Number($('clean-cut-margin').value);
  if(!values.every(Number.isFinite)||!Number.isFinite(margin)||margin<0)throw localizedError(()=>(t("app.module.check.the.point.direction.and.offset")));
  result=await api(`/projects/${state.project.id}/scan-cleaning/manual-cut/propose`,'POST',{
   asset_id,expected_revision,point:values.slice(0,3),normal:values.slice(3),removed_side:Number($('clean-cut-side').value),margin,excluded_regions:selectedCleaningExclusions()});
  result.kind='MANUAL_FIXTURE_CUT';
 }else if($('cleaning-kind').value==='region'){
  const asset_id=$('asset-list').value,remove_strokes=cleanRegionState.remove,keep_strokes=cleanRegionState.keep;
  if(!asset_id)throw localizedError(()=>(t("app.module.choose.the.part.scan.first.959057")));
  if(state.asset?.asset_id!==asset_id||!isOriginalRawCleaningAsset(state.asset))throw localizedError(()=>(t("app.openCleaningWorkflow.regions.can.only.be.edited.on.an.original")));
  if(!remove_strokes.length)throw localizedError(()=>(t("app.module.mark.at.least.one.location.for.removal")));
  result=await api(`/projects/${projectId}/scan-cleaning/manual-region/propose`,'POST',
   {asset_id,expected_revision,remove_strokes,keep_strokes,
    coordinate_frame_id:'SCAN_CALIBRATED',source_sha256:state.asset.sha256});
  result.kind='MANUAL_FIXTURE_REGION';
 }else if($('cleaning-kind').value==='fixture'){
  const part_asset_id=$('clean-part').value,fixture_asset_id=$('clean-fixture').value;
  if(!part_asset_id||!fixture_asset_id||part_asset_id===fixture_asset_id)throw localizedError(()=>(t("app.module.choose.two.different.scans")));
  result=await api(`/projects/${state.project.id}/scan-cleaning/fixture/propose`,'POST',{part_asset_id,fixture_asset_id,expected_revision,excluded_regions:selectedCleaningExclusions()});result.kind='FIXTURE_REMOVAL';
 }else{
  const asset_id=$('asset-list').value;if(!asset_id)throw localizedError(()=>(t("app.module.choose.the.part.scan.first.959057")));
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
 const current=state.cleanWorkflow;if(!state.project||!current?.workflow_id)throw localizedError(()=>(t("app.module.preview.the.proposal.first")));
 const generation=cleanGeneration,projectId=state.project.id;
 const body={expected_revision:revision(),excluded_regions:selectedCleaningExclusions()};
 if(current.kind==='FIXTURE_REMOVAL'){
  // Only the protected areas change; registration is re-evaluated by the server.
 }else if(current.kind==='MANUAL_FIXTURE_CUT'){
  const fields=['px','py','pz','nx','ny','nz'].map(key=>$('clean-cut-'+key).value.trim());
  if(fields.some(value=>value===''))throw localizedError(()=>(t("app.module.select.the.boundary.point.and.direction")));
  const values=fields.map(Number);if(!values.every(Number.isFinite))throw localizedError(()=>(t("app.module.check.the.boundary.point.and.direction")));
  body.plane_point=values.slice(0,3);body.plane_normal=values.slice(3);
 }else if(current.kind==='MANUAL_FIXTURE_REGION'){
  body.remove_strokes=cleanRegionState.remove;body.keep_strokes=cleanRegionState.keep;
  if(!body.remove_strokes.length)throw localizedError(()=>(t("app.module.mark.at.least.one.location.for.removal")));
 }else if(current.kind==='MIRROR_PLANE'){
  body.plane_point=['px','py','pz'].map(k=>Number($('clean-plane-'+k).value));
  body.plane_normal=['nx','ny','nz'].map(k=>Number($('clean-plane-'+k).value));
  if(![...body.plane_point,...body.plane_normal].every(Number.isFinite))throw localizedError(()=>(t("app.module.enter.a.plane.point.and.normal")));
 }else if(current.kind==='MIRROR_CROSS'){
  const base=cleanState.axisOrigin,normals=cleanState.crossNormals;if(!base||!normals)throw localizedError(()=>(t("app.module.the.cross.proposal.is.unavailable")));
  const rotation=['x','y','z'].map(k=>$('clean-axis-r'+k).value||0);
  body.cross_origin=base.map((v,i)=>v+Number($('clean-axis-t'+['x','y','z'][i]).value||0));
  body.normal_u=rotateCleanVector(normals[0],rotation);body.normal_v=rotateCleanVector(normals[1],rotation);
 }else{
  const base=cleanState.axisOrigin,direction=cleanState.axisDirection;if(!base||!direction)throw localizedError(()=>(t("app.module.the.axis.proposal.is.unavailable")));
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
 if(!['CREATED','ALREADY_EXISTS'].includes(derived.status))throw localizedError(()=>(t("app.useCandidateForCleaning.the.model.could.not.be.prepared.for.further")));
 updateRevision(derived.revision);
 if(state.asset?.asset_id!==sourceAssetId){report(()=>t("app.useCandidateForCleaning.the.model.is.saved.in.the.project.select"));return}
 invalidateCleaningReview();const assets=await refreshAssets();
 if(state.project?.id!==projectId||state.asset?.asset_id!==sourceAssetId)return;
 const asset=assets.find(x=>x.asset_id===derived.asset_id);
 if(!asset)throw localizedError(()=>(t("app.useCandidateForCleaning.the.derived.model.was.not.found")));$('asset-list').value=asset.asset_id;selectAsset(asset);resetCleaningRegionsForAsset();
 bindText($('wizard-stat-name'),()=>t("copy.model")+asset.original_name);bindText($('wizard-stat-details'),()=>t("app.module.derived.model.in.mm.this.is.not.a"));
 $('cleaning-kind').value='manual';cleaningModeChanged();setWizardStep(2);$('scan-cleaning-panel').open=true;
 $('scan-cleaning-panel').scrollIntoView({behavior:'smooth',block:'start'});
 bindText($('clean-review'),()=>t("app.useCandidateForCleaning.propose.or.select.a.boundary.for.the.next"));
 const generation=cleanGeneration;
 try{await loadAssetPreview(asset.asset_id,{cleaning:true,generation})}
 catch{if(generation===cleanGeneration)report(()=>t("app.useCandidateForCleaning.the.model.is.ready.but.its.preview.could"));return}
 if(generation===cleanGeneration)report(()=>t("app.useCandidateForCleaning.the.model.is.ready.for.further.manual.editing"));
}
if($('clean-accept'))$('clean-accept').onclick=()=>run(async()=>{
 const current=state.cleanWorkflow;if(!state.project||!current?.workflow_id||!$('clean-confirm').checked||cleanState.axisDirty)throw localizedError(()=>(t("app.module.review.and.preview.the.edited.proposal.again.first")));
 if(!current.proposal_sha256||current.proposal_revision!==revision())throw localizedError(()=>(t("app.module.the.proposal.is.out.of.date.preview.and")));
 const body={expected_revision:revision(),confirmed:true,proposal_sha256:current.proposal_sha256};
 if(['FIXTURE_REMOVAL','MIRROR_PLANE','MIRROR_CROSS','ROTATIONAL_AXIS','MANUAL_FIXTURE_CUT','MANUAL_FIXTURE_REGION'].includes(current.kind)){
  if(!$('clean-confirm-faces').checked||!current.mesh_review?.mask_sha256)throw localizedError(()=>(t("app.module.confirm.the.displayed.face.proposal.first")));
  body.mesh_mask_sha256=current.mesh_review.mask_sha256;
 }
 const result=await api(`/projects/${state.project.id}/scan-cleaning/${current.workflow_id}/confirm`,'POST',body);
 if(result.revision!==undefined)updateRevision(result.revision);
 if(current.kind==='STATISTICAL_OUTLIER_REMOVAL'){
  if(result.status!=='DERIVED_SOURCE_CREATED'){
   bindText($('clean-review'),()=>t("app.module.the.cleaned.scan.was.not.created.the.original",{p1:result.reason||result.status}));
   $('clean-confirm').checked=false;$('clean-accept').disabled=true;report(()=>$('clean-review').textContent);return;
  }
  const refreshedAssets=await refreshAssets();
  const cleanedAsset=refreshedAssets.find(asset=>asset.asset_id===result.derived_asset_id);
  state.cleanWorkflow={...current,status:'CONFIRMED'};
  $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;$('clean-download').replaceChildren();
  bindText($('clean-review'),()=>t("app.module.new.cleaned.scan.saved.removed.points.the.original",{p1:cleanedAsset?.original_name||result.derived_asset_id,p2:result.removed_count}));
  report(()=>$('clean-review').textContent);return;
 }
 const outcome=window.Scan2CADErrorCopy.cleaningConfirmationOutcome(result);
 const valid=outcome.valid;
 bindText($('clean-review'),()=>outcome.message);
 if(!valid){
  $('clean-confirm').checked=false;$('clean-accept').disabled=true;
  if(result.reason==='CALIBRATION_CHANGED'){
   $('clean-adjust').hidden=true;$('clean-axis-controls').hidden=true;$('clean-plane-controls').hidden=true;
   window.scan2cadViewer?.clearProposalPreview();window.scan2cadViewer?.clearAxisGizmo();
  }
  report(()=>outcome.message);return;
 }
 window.scan2cadViewer?.clearProposalPreview();
 $('clean-download').replaceChildren();const step=result.artifacts?.['model.step'];
 if(valid&&step?.id){const a=document.createElement('a');a.href=`/api/v1/projects/${state.project.id}/artifacts/${step.id}`;bindText(a,()=>isOpenSurfaceCandidate(result)?t("app.module.download.step.open.surface"):t("app.module.download.verified.step"));a.className='dl-card';$('clean-download').appendChild(a);await refreshCandidates();
  if(result.candidate_id){const button=document.createElement('button');button.type='button';bindText(button,()=>t("app.module.continue.editing.this.model"));button.onclick=()=>run(()=>useCandidateForCleaning(result.candidate_id));$('clean-download').appendChild(button)}
 }
 $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
 report(()=>valid?t("app.module.new.cad.candidate.created.the.original.scan.and"):t("app.module.proposal.stopped.the.result.has.not.been.verified"));
});
cleaningModeChanged();renderCleaningExclusions();

export { renderCleaningReview, state };
