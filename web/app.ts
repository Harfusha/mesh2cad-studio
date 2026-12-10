import { appendCopilotMessage } from './safe-render.js';
import { loadPhotoAnnotationImage } from './app/photo-annotation-image.mjs';
import { waitForViewer } from './app/viewer-readiness.mjs';
import { createFriendlyErrorMessage, createRunErrorReporting } from './app/run-error-reporting.mjs';
import { copilotDisplayValue } from './app/copilot-display-value.mjs';
import { formatCleanVector } from './app/clean-vector-format.mjs';
import { createCleaningRegionState } from './app/cleaning-history.mjs';
import { clearStudioCheckbox, createStudioElementAccessor, readStudioControlValue, studioCheckboxChecked, studioCheckboxControl, studioDisabledControl, studioValueControl } from './app/studio-element-accessor.mjs';
import { createCleaningRegionHistoryActions } from './app/cleaning-region-history-actions.mjs';
import { isOriginalRawAsset as isOriginalRawCleaningAsset } from './app/cleaning-source.mjs';
import { createCleaningUnits } from './app/cleaning-units.mjs';
import { invalidateSymmetryForCalibration as invalidateSymmetryForCalibrationModule } from './app/cleaning-calibration-invalidation.mjs';
import { createCleaningReviewChangeActions } from './app/cleaning-review-change-actions.mjs';
import { renderAxisProposal as renderAxisProposalModule, renderCrossProposal as renderCrossProposalModule } from './app/cleaning-sector-review.mjs';
import { confirmSymmetryHeatmap, configureSymmetryMapControls as configureSymmetryMapControlsModule, resetSymmetryMap as resetSymmetryMapModule } from './app/cleaning-symmetry-map.mjs';
import { parseCleaningExclusions, renderCleaningExclusions as renderCleaningExclusionsModule, selectedCleaningExclusions as selectedCleaningExclusionsModule, type CleaningExclusion } from './app/cleaning-exclusions.mjs';
import type { CleaningProposalInput } from './app/cleaning-proposal-request.mjs';
import type { CleaningResumeInput } from './app/cleaning-resume-request.mjs';
import type { CleaningWorkflowResponse } from './app/cleaning-workflow-response.mjs';
import type { Scan2CADPoint3 } from './types';
import { renderCleaningRegionStrokes as renderCleaningRegionStrokesModule } from './app/cleaning-region-strokes.mjs';
import { renderDesignProposal as renderDesignProposalModule } from './app/design-proposal.mjs';
import { createDesignAroundActions, type DesignProposalRef } from './app/design-around-actions.mjs';
import { createCleaningDerivedSourceAction } from './app/cleaning-derived-source.mjs';
import { createAiAssistantActions } from './app/ai-assistant-actions.mjs';
import { createConstraintActions } from './app/constraint-actions.mjs';
import { createCompilerBuildAction } from './app/compiler-build-action.mjs';
import { createCalibrationActions } from './app/calibration-actions.mjs';
import { createAnalysisActions } from './app/analysis-actions.mjs';
import { createCadBuildAction } from './app/cad-build-action.mjs';
import { createCadInspectionActions } from './app/cad-inspection-actions.mjs';
import { createEditorCopyAction } from './app/editor-copy-action.mjs';
import { createWizardNewScanAction } from './app/wizard-new-scan-action.mjs';
import { createCandidateAutotuneAction } from './app/candidate-autotune-action.mjs';
import { createCandidateLibraryActions } from './app/candidate-library-actions.mjs';
import { createCandidateLoadAction } from './app/candidate-load-action.mjs';
import { createCandidateRebuildAction } from './app/candidate-rebuild-action.mjs';
import { createCandidateSelectionChangeHandler } from './app/candidate-selection-change.mjs';
import { createCandidateFeatureSelectionAction } from './app/candidate-feature-selection-action.mjs';
import { createProjectScanUpload } from './app/project-scan-upload.mjs';
import { invalidateDesignProposal } from './app/design-proposal-invalidation.mjs';
import { renderWizardResultCopy } from './app/wizard-result-copy.mjs';
import { getControlAvailability } from './app/control-availability.mjs';
import { clearDraft as clearDraftModule } from './app/clear-draft.mjs';
import { applyCopilotResponse } from './app/copilot-message-actions.mjs';
import { createCopilotMessageHandler } from './app/copilot-message.mjs';
import { createSingleScanUploadHandler } from './app/scan-upload-workflow.mjs';
import { createCleaningAreaSelection } from './app/cleaning-area-selection.mjs';
import { createManualCutSuggestAction } from './app/manual-cut-suggest-action.mjs';
import { createManualCutPointPicker } from './app/manual-cut-point-picker.mjs';
import { createFixtureScanUpload } from './app/fixture-scan-upload.mjs';
import { buildCleaningProposalRequest } from './app/cleaning-proposal-request.mjs';
import { buildCleaningResumeRequest } from './app/cleaning-resume-request.mjs';
import { canConfirmCleaning, buildCleaningConfirmationRequest } from './app/cleaning-confirmation-gate.mjs';
import { parseCleaningConfirmationResponse } from './app/cleaning-confirmation-response.mjs';
import { parseCleaningWorkflowResponse } from './app/cleaning-workflow-response.mjs';
import { createAddCleaningExclusion, createPickCleaningExclusion } from './app/cleaning-exclusion-actions.mjs';
import { createCleaningRegionBrushPicker } from './app/cleaning-region-brush-picker.mjs';
import { createCleaningWorkflowLoader } from './app/cleaning-workflow-loader.mjs';
import { createCleaningWorkflowRestorer } from './app/cleaning-workflow-restorer.mjs';
import { createWizardCleaningOpenAction } from './app/wizard-cleaning-open-action.mjs';
import { createSavedMultiscanOpenAction } from './app/saved-multiscan-open-action.mjs';
import { createStudioState, requireStudioProject, type StudioProposal } from './app/studio-state.mjs';
import { createProjectSnapshotApplier } from './app/project-snapshot-applier.mjs';
import { createFrameRegistrationController } from './app/frame-registration.mjs';
import { createProExportHubUpdater } from './app/pro-export-hub.mjs';
import { createCandidatePreviewUi } from './app/candidate-preview-ui.mjs';
import { createCandidateReviewController, createWizardSavedModelOpenAction } from './app/candidate-review.mjs';
import { createCandidateConfirmation } from './app/candidate-confirmation.mjs';
import { createAssetPreviewLoader, createScanViewLoadAction } from './app/asset-preview-loader.mjs';
import { createWorkspaceBackupExporter } from './app/workspace-backup-export.mjs';
import { createProjectMediaLoader } from './app/project-media-loader.mjs';
import { createCleaningGizmoController } from './app/cleaning-gizmos.mjs';
import { rotateVector } from './app/cleaning-transform.mjs';
import { createErrorCopy } from './app/error-copy.mjs';
import { renderCadFeatureTree as renderCadFeatureTreeModule } from './app/cad-feature-tree.mjs';
import { renderDraft as renderDraftModule } from './app/draft-renderer.mjs';
import { mergeCleaningResumeResult } from './cleaning-resume.mjs';
import { setupDiagnosticsDrawer, setupEditorWorkspace, setupStudioNavigation, setWorkspaceStage, syncWorkspaceProjectVisibility } from './app/layout.mjs';
import { canVisitStage, nextAction, ACTIVE_JOB_STATES } from './app/workflow.mjs';
import { createWorkflowStepNavigator, deriveWorkflowReadinessFromStudio, renderStudioWorkflowState as renderWorkflowUi } from './app/workflow-ui.mjs';
import { createScaleControls } from './app/scale-controls.mjs';
import { createStudioAssetSelector } from './app/asset-selection.mjs';
import { updateCleaningMode, updateCleaningSymmetryControls } from './app/cleaning-mode.mjs';
import { invalidateCleaningReview as invalidateCleaningReviewModule, invalidateManualRegionReview as invalidateManualRegionReviewModule } from './app/cleaning-review-invalidation.mjs';
import { renderCleaningFailureSummary, renderFixtureRemovalReview, renderLimitedCutPreview, renderManualMeshReview, renderMirrorCrossReview, renderMirrorPlaneReview, renderRotationalAxisReview, renderStatisticalOutlierReview } from './app/cleaning-review.mjs';
import { createReconstructionProgressController, RECONSTRUCTION_JOB_TITLES } from './app/reconstruction-progress.mjs';
import { createReconstructionJobPoller, parseReconstructionJob } from './app/reconstruction-poller.mjs';
import { createReconstructionJobStarter } from './app/reconstruction-start.mjs';
import { createCandidateResultController, readCandidateBuildReference, renderCandidateView, type CandidateResultDocument } from './app/candidate-result.mjs';
import { createCandidateModelPreviewLoader, createCandidatePreviewLoader } from './app/candidate-preview.mjs';
import { ArtifactByteLimitError, createDeviationHeatmapLoader } from './app/deviation-heatmap-loader.mjs';
import { createMultiscanReviewRenderer } from './app/multiscan-review-view.mjs';
import { createMultiscanUploader } from './app/multiscan-uploader.mjs';
import { createWorkflowFeedbackController } from './app/workflow-feedback.mjs';
import { setupToolFinder } from './app/tool-finder.mjs';
import { readProjectSnapshot, parseProjectAssets, filterProjects } from './app/project-library.mjs';
import { createProjectCreator, createProjectOpener } from './app/project-controller.mjs';
import { createSavedScanOpener } from './app/saved-scan-opener.mjs';
import { createProjectRevisionController } from './app/project-revision.mjs';
import { createApiClient } from './app/api-client.mjs';
import { createStudioStageSynchronizer } from './app/studio-stage-sync.mjs';
import { createMultiscanCapabilityChecker } from './app/multiscan-capability.mjs';
import { createWizardDownloadRenderer } from './app/wizard-download-options.mjs';
import { createProjectListController } from './app/project-list-controller.mjs';
import { createProjectOverviewRenderer } from './app/project-overview.mjs';
import { createProjectChoiceLabeler } from './app/project-choice.mjs';
import { createProjectFeedbackController } from './app/project-feedback.mjs';
import { createProjectActionSynchronizer } from './app/project-actions.mjs';
import { createProjectResumeRenderer, type AdaptiveWorkflowAction } from './app/project-resume.mjs';
import { cleaningHistoryOptions, createCleaningHistoryRefreshAction, createSavedItemsRefresher, createSavedItemsRenderer } from './app/saved-items.mjs';
import { createSavedSurfaceQuestionRenderer } from './app/saved-questions.mjs';
import { createCandidateListController } from './app/candidate-list.mjs';
import { createCandidateEditableParameterCheck, createParameterLabels, parameterKeys, usesStoredProposalIr } from './app/cad-parameter-policy.mjs';
import { listPendingMultiscanReviews, resolveConfirmedMultiscanAsset, originalScanAssetIds,
 confirmedCommonScanScale, confirmedMultiscanCandidateReadiness,
 refreshPendingMultiscanReview as refreshPendingMultiscanReviewModule,
 resetMultiscanSource as resetMultiscanSourceModule } from './app/multiscan-review.mjs';
import { createMultiscanReviewActions } from './app/multiscan-review-actions.mjs';
import { createMultiscanAdjustmentAction } from './app/multiscan-adjustment-action.mjs';
import { t, localizedError, getLocale, getIntlLocale, onLocaleChange, bindText, appendText, bindAttribute, translatedOption, setupLocalization } from './app/i18n.mjs';
import { questionPrompt, questionReason, photoPoseTitle, photoProjectionTitle, photoReviewHints, cleaningGuidance } from './app/backend-copy.mjs';
import { updatePhotoPoseControls as applyPhotoPoseControls } from './app/photo-pose-controls.mjs';
import { createPhotoResultsRenderer } from './app/photo-results.mjs';
import { createPhotoPoseEstimator } from './app/photo-pose-estimator.mjs';
import { createPhotoPoseConfirmer } from './app/photo-pose-confirmer.mjs';
import { createPhotoPoseRestorer } from './app/photo-pose-restorer.mjs';
import { createPhotoRegionProjector } from './app/photo-region-projector.mjs';
import { createPhotoAnnotationSaver } from './app/photo-annotation-saver.mjs';
import { drawPhotoAnnotationCanvas as renderPhotoAnnotationCanvas } from './app/photo-annotation-canvas.mjs';
import { bindPhotoAnnotationEvents } from './app/photo-annotation-events.mjs';
import { loadPhotoAnnotationData } from './app/photo-annotation-data-loader.mjs';
import { uploadScanFile as uploadScanFileData } from './app/scan-file-uploader.mjs';
import { createReferencePhotoUploader } from './app/reference-photo-uploader.mjs';
import { renderPhotoAnnotationList as renderPhotoAnnotationListModule } from './app/photo-annotation-list.mjs';
import { renderReferencePhotoGallery } from './app/reference-photo-gallery.mjs';
import { setupPcvrControls } from './app/pcvr-controls.mjs';
import { setupTerminalController } from './app/terminal-controller.mjs';
import { createArtifactDownloader, renderDownloadLinks } from './app/artifact-downloader.mjs';
import { renderAssetSelectors } from './app/asset-selectors.mjs';
import { isOpenSurfaceCandidate } from './app/candidate-guards.mjs';
import { createClearAsset } from './app/clear-asset.mjs';
import { createPhotoAnnotationEditor, type PhotoAnnotationEditorState } from './app/photo-annotation-editor.mjs';
import { createLocalizedCopilotMessageAppender } from './app/localized-copilot-message.mjs';
import { createCopilotChangePreviewRenderer, type PendingCopilotChange } from './app/copilot-change-preview.mjs';
import { createCopilotChangeActions } from './app/copilot-change-actions.mjs';
const $=createStudioElementAccessor(document);
/** @param {string} id */
function requiredStudioValueControl(id: string){
 const control=studioValueControl($(id));
 if(!control)throw new Error(`Studio value control is invalid: ${id}`);
 return control;
}
/** @param {string} id */
function requiredStudioInput(id: string){
 const input=$(id);
 if(!(input instanceof HTMLInputElement))throw new Error(`Studio input is invalid: ${id}`);
 return input;
}
/** @param {string} id */
function requiredStudioCheckbox(id: string){
 const control=studioCheckboxControl($(id));
 if(!control)throw new Error(`Studio checkbox is invalid: ${id}`);
 return control;
}
setupLocalization(document,window);
const photoResults=createPhotoResultsRenderer({document,panel:id=>$(id),bindText,appendText,
 translate:(key,values)=>t(key,values),photoPoseTitle,photoProjectionTitle,photoReviewHints});
const {backendDetails,photoAnnotationTypeLabel,renderPhotoCameraPoseResult,renderPhotoRegionProjectionResult}=photoResults;
setupEditorWorkspace(document);
setupStudioNavigation(document,window);
setupDiagnosticsDrawer(document);
const state=createStudioState();
setupPcvrControls(document,window,()=>{
 const modelPreview=$('viewer-mode-model');
 return modelPreview instanceof HTMLButtonElement&&!modelPreview.disabled
  ? state.candidate?.candidate_id
  : undefined;
});
const renderWizardDownloads=createWizardDownloadRenderer({
 document,grid:()=>$('wizard-downloads-grid'),projectId:()=>requireStudioProject(state.project).id,
 openSurface:isOpenSurfaceCandidate,translate:key=>t(key),bindText,bindAttribute,
 download:(url,filename,sha256,integrityRequired)=>downloadFileFromUrl(url,filename,sha256,integrityRequired),
 updateProExportHub:candidate=>updateProExportHub(candidate)
});
let candidatePreviewGeneration=0;
let assetPreviewGeneration=0;
const candidatePreviewUi=createCandidatePreviewUi({
 element:id=>$(id),button:id=>$(id),bindText,translate:key=>t(key),
 incrementGeneration:()=>++candidatePreviewGeneration,viewer:()=>window.scan2cadViewer,
 candidateUnknownRegions:doc=>window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(doc),
 candidateObservedOpenBoundaries:doc=>window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(doc)
});
const {setFeedback:setCandidatePreviewFeedback,reset:resetCandidatePreview,begin:beginCandidatePreview,restoreEvidence:restoreCandidatePreviewEvidence}=candidatePreviewUi;
const loadAssetPreview=createAssetPreviewLoader({
 projectId:()=>state.project?.id,projectGeneration:()=>projectSelectionGeneration,
 candidateGeneration:()=>candidateSelectionGeneration,nextPreviewGeneration:()=>++assetPreviewGeneration,
 previewGeneration:()=>assetPreviewGeneration,cleaningGeneration:()=>cleanGeneration,
 selectedAssetId:()=>$('asset-list')?.value,invalidateCleaningReview,resetCleaningRegions:resetCleaningRegionsForAsset,
 requestPreview:path=>api(path),waitForViewer:()=>waitForViewer(window),
 renderCleaningRegions:renderCleaningRegionStrokes,
 missingSelectionError:()=>localizedError(()=>(t("copy.choose.a.scan.first")))
});
const errorCopy=createErrorCopy({t,getIntlLocale});
const cleaningUnits=createCleaningUnits({t,localizedError});
// shortcut: viewer still consumes this global; remove when viewer becomes an ES module.
window.Scan2CADCleaningUnits=cleaningUnits;
const projectErrorMessage=createFriendlyErrorMessage({
 friendlyErrorMessage:error=>errorCopy.friendlyErrorMessage(error),
 fallbackMessage:()=>t('workflow.failure')
});
const clearAsset=createClearAsset({
 state,
 resetCandidatePreview,
 clearViewer:()=>window.scan2cadViewer?.clear(),
 clearEditorAssetId:()=>{const editor=$('editor-panel');if(editor)delete editor.dataset['pcvrAssetId'];},
 updateAssetLabel:message=>bindText($('asset'),message),
 clearAssetList:()=>$('asset-list').replaceChildren(translatedOption(()=>t("app.clearAsset.choose.a.saved.scan"),'')),
 clearDraft,
 unknownAssetMessage:()=>t("app.clearAsset.no.scan.selected.yet")
});
const projectChoiceLabels=createProjectChoiceLabeler({projects:()=>state.projects,intlLocale:getIntlLocale,translate:(key,values)=>t(key,values)});
const {projectChoiceName,projectChoiceLabel}=projectChoiceLabels;
const projectFeedbackController=createProjectFeedbackController({
 projectFeedback:()=>$('projects-overview-feedback'),retryButton:()=>$('projects-overview-retry'),
 createFeedback:()=>$('projects-create-feedback'),bindText
});
const {setProjectFeedback,setCreateFeedback}=projectFeedbackController;
const syncProjectActions=createProjectActionSynchronizer({
 document,projectCreatePending:()=>projectCreatePending,projectsRefreshPending:()=>projectsRefreshPending,
 pendingProjectId:()=>pendingProjectId,currentProjectId:()=>state.project?.id,projects:()=>state.projects,
 projectChoiceName,bindText,bindAttribute,translate:(key,values)=>t(key,values)
});
const renderProjectResume=createProjectResumeRenderer({
 document,panel:()=>$('wizard-resume'),actions:()=>$('wizard-resume-actions'),
  savedSnapshot:()=>savedResumeSnapshot,setSavedSnapshot:(snapshot:unknown)=>{savedResumeSnapshot=snapshot;},
 currentProjectId:()=>state.project?.id,hasWorkspaceContent:()=>Boolean(state.asset||state.candidate||state.reconstructionJob),
 controlWorkflow:(projectId,workflowId,action)=>controlAdaptiveWorkflow(projectId,workflowId,action),
 reportWorkflowError:error=>report(()=>projectErrorMessage(error),'error'),
 pendingAlignments:workflows=>listPendingMultiscanReviews(workflows).length,
 pendingEdits:workflows=>cleaningHistoryOptions(workflows,(key)=>t(key),getIntlLocale()).length,
 bindText,translate:(key,values)=>t(key,values),
 editorWorkspace:()=>$('editor-workspace'),sourcesToggle:()=>$('workspace-sources-toggle'),
 savedProjects:()=>$('wizard-saved-projects'),target:id=>$(id)
});
const renderSavedItems=createSavedItemsRenderer({
 select:id=>$(id),panel:id=>$(id),button:id=>$(id),statusElement:()=>$('wizard-saved-status'),
 translate:(key,values)=>t(key,values),locale:getIntlLocale,translatedOption,bindText,
 currentCandidateId:()=>state.candidate?.candidate_id,currentAssetId:()=>state.asset?.asset_id,
 savedQuestionsSignature:()=>savedQuestionsSignature,setSavedQuestionsSignature:value=>{savedQuestionsSignature=value;},
 renderSavedQuestions:(questions,assets,projectId)=>renderSavedSurfaceQuestions(questions,assets,projectId),
 setSavedItemsStatus:render=>{savedItemsStatus=render;},renderProjectResume:snapshot=>renderProjectResume(snapshot)
});
const refreshCurrentSavedItems=createSavedItemsRefresher({
 currentProject:()=>state.project,projectSelectionGeneration:()=>projectSelectionGeneration,
 savedProjectGeneration:()=>savedProjectGeneration,api:path=>api(path),
 projectSelector:()=>$('wizard-project-select'),
 projectOption:project=>translatedOption(()=>projectChoiceName(project),project.id),
 renderSavedItems
});
const candidateListController=createCandidateListController({
 api:path=>api(path),currentProjectId:()=>state.project?.id,
 projectSelectionGeneration:()=>projectSelectionGeneration,candidateSelectionGeneration:()=>candidateSelectionGeneration,
 currentCandidate:()=>state.candidate,currentAsset:()=>state.asset,
 candidateSelect:()=>$('candidate-list'),identity:()=>$('wizard-model-identity'),
 translatedOption,translate:(key,values)=>t(key,values),bindText,controls
});
const refreshCandidates=candidateListController.refresh;
const renderCandidates=candidateListController.render;
const updateModelIdentity=candidateListController.updateModelIdentity;
let currentWizardStep = 1;
let studioStageSync: ReturnType<typeof createStudioStageSynchronizer> | null = null;
const reconstructionCommands = new Set();
const workflowFeedbackController=createWorkflowFeedbackController({element:id=>$(id),getLocale,bindText});
const {render:renderWorkflowFeedback,report,clear:clearWorkflowFeedback}=workflowFeedbackController;
const setWizardStep=createWorkflowStepNavigator({
 currentStep:()=>currentWizardStep,setCurrentStep:step=>{currentWizardStep=step;},document,element:id=>$(id),
 setWorkspaceStage:step=>{setWorkspaceStage(document,step);void studioStageSync?.localStepChanged(step);},renderWorkflowState,renderWorkflowFeedback
});
syncWorkspaceProjectVisibility(document,state.project,bindText,key=>t(key));
let projectSelectionGeneration=0;
let candidateSelectionGeneration=0;
const projectMedia=createProjectMediaLoader({
 currentProjectId:()=>requireStudioProject(state.project).id,currentProject:()=>state.project,
 selectionGeneration:()=>projectSelectionGeneration,
 readAssets:id=>api(`/projects/${id}/assets`),renderAssets,
 hasReferencePhotoGallery:()=>Boolean($('wizard-reference-photos')),
 readReferencePhotos:id=>api(`/projects/${id}/reference-photos`),renderReferencePhotos
});
const {refreshAssets,refreshReferencePhotos}=projectMedia;
Object.assign(window,{state});
const photoAnnotationState: PhotoAnnotationEditorState={photoId:null,projectId:null,annotations:[],points:[],correspondences:[],image:null,cameraPoseProposal:null,confirmedPoseWorkflowId:null};
let designGeneration=0;
let savedProjectGeneration=0;
let savedQuestionsSignature='';
let exportHubGeneration=0;
let projectsRefreshGeneration=0;
let projectsRefreshPending=false;
let projectOpenGeneration=0;
let pendingProjectId='';
let projectCreatePending=false;
let compilerBuildPending=false;
let scriptBuildPending=false;
let savedResumeSnapshot: unknown = null;
let savedItemsStatus: (() => string) | null = null;
const labels=createParameterLabels(t);
const candidateHasEditableParameters=createCandidateEditableParameterCheck(
 candidate=>errorCopy.isCompilerCandidate(candidate)===true
);
function controls(){
 const compare=$('reference-compare');
 if(compare&&compare.dataset['projectId']!==(state.project?.id||'')){
  compare.hidden=true;compare.open=false;compare.dataset['projectId']='';
  $('reference-compare-choices').replaceChildren();$('reference-compare-image').removeAttribute('src');
 }
 const availability=getControlAvailability({
  hasProject:Boolean(state.project),hasAsset:Boolean(state.asset),derivedAsset:state.asset?.source_kind==='DERIVED_CAD',
  calibratedAsset:Boolean(state.asset?.calibrated),hasFrame:Boolean(state.frame),hasProposal:Boolean(state.proposal),
  hasCandidate:Boolean(state.candidate),candidateSelected:Boolean($('candidate-list').value),
  editableCandidate:candidateHasEditableParameters(state.candidate),openSurfaceCandidate:isOpenSurfaceCandidate(state.candidate),
  hasDesignProposal:Boolean(state.designProposal),designCollision:state.designProposal?.collision_result==='POSSIBLE_COLLISION',
  compilerBuildPending,scriptBuildPending,candidateHasScript:Boolean(state.candidate?.artifacts?.['model.py']),
  candidateHasMeshScript:Boolean(state.candidate?.artifacts?.['model.mesh.py']),
 });
 for(const [id,disabled] of Object.entries(availability.disabled)){
   const control=$(id);if(control instanceof HTMLButtonElement)control.disabled=disabled;
 }
 const codeEditor=$('hub-code-editor');if(codeEditor)codeEditor.readOnly=availability.scriptEditorReadOnly;
 applyCleaningCoordinateSpace(state.asset?.calibrated?'MM':'SOURCE_UNITS');
 updateWizardRunAvailability();renderProjectResume();
}
function clearDraft(){
 clearDraftModule({
  state,cleaning:cleanState,
  incrementDesignGeneration:()=>{designGeneration++},incrementExportHubGeneration:()=>{exportHubGeneration++},
  element:id=>$(id),valueControl:id=>studioValueControl($(id)),checkbox:id=>studioCheckboxControl($(id)),disabledControl:id=>studioDisabledControl($(id)),
  bindText,translate:key=>t(key),translatedOption,controls,
 });
}
const projectRevision=createProjectRevisionController({
 currentProject:()=>state.project,element:id=>$(id),translate:key=>t(key),localizedError,bindText,
 projectChoiceLabel:projectChoiceLabels.projectChoiceLabel,
});
const {revision,updateRevision}=projectRevision;
const api=createApiClient();
studioStageSync=createStudioStageSynchronizer({
 projectId:()=>state.project?.id||null,currentStep:()=>currentWizardStep,setStep:setWizardStep,
 isActive:()=>document.body.dataset['studioView']==='workspace',
 request:(path,method,body)=>api(path,method,body,false,5000),
 onError:error=>report(()=>errorCopy.friendlyErrorMessage(error)||t('workflow.failure'),'error'),
});
studioStageSync.start();
const uploadReferencePhotos=createReferencePhotoUploader({
 api,current:()=>({projectId:state.project?.id||null,projectSelectionGeneration,revision:state.project?.revision??-1}),
 isCurrent:snapshot=>state.project?.id===snapshot.projectId&&projectSelectionGeneration===snapshot.projectSelectionGeneration,
 updateRevision,
  refreshReferencePhotos:async()=>{await refreshReferencePhotos();},
 localizedError,
 translate:(key,params)=>t(key,params),
 report,
});
const estimatePhotoCameraPose=createPhotoPoseEstimator({
 api,current:()=>({projectId:photoAnnotationState.projectId,photoId:photoAnnotationState.photoId,
  assetId:$('photo-correspondence-asset')?.value||'',registrationWorkflowId:$('photo-camera-pose-registration')?.value||null,
  enabled:$('photo-camera-pose-estimate')?.disabled===false}),
 isCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId
  &&$('photo-correspondence-asset')?.value===snapshot.assetId
  &&($('photo-camera-pose-registration')?.value||null)===snapshot.registrationWorkflowId,
 setButtonDisabled:disabled=>{const button=$('photo-camera-pose-estimate');if(button)button.disabled=disabled;},
 applyResult:result=>{photoAnnotationState.cameraPoseProposal=result;photoAnnotationState.confirmedPoseWorkflowId=null;},
 renderResult:renderPhotoCameraPoseResult,
 setStatus:setPhotoAnnotationStatus,
 translate:key=>t(key),
 updateControls:updatePhotoPoseControls,
});
const confirmPhotoCameraPose=createPhotoPoseConfirmer({
 api,current:()=>({projectId:photoAnnotationState.projectId,photoId:photoAnnotationState.photoId,
  assetId:$('photo-correspondence-asset')?.value||'',registrationWorkflowId:$('photo-camera-pose-registration')?.value||null,
  proposal:photoAnnotationState.cameraPoseProposal,
  enabled:$('photo-camera-pose-confirm')?.disabled===false}),
 isPhotoCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId,
 isCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId
  &&photoAnnotationState.cameraPoseProposal===snapshot.proposal
  &&$('photo-correspondence-asset')?.value===snapshot.assetId
  &&($('photo-camera-pose-registration')?.value||null)===snapshot.registrationWorkflowId,
 setButtonDisabled:disabled=>{const button=$('photo-camera-pose-confirm');if(button)button.disabled=disabled;},
 applyConfirmation:(workflowId,revision)=>{photoAnnotationState.confirmedPoseWorkflowId=workflowId;updateRevision(revision);},
 setStatus:setPhotoAnnotationStatus,
 translate:key=>t(key),
 updateControls:updatePhotoPoseControls,
});
const restoreConfirmedPhotoPose=createPhotoPoseRestorer({
 api,current:()=>({projectId:photoAnnotationState.projectId,photoId:photoAnnotationState.photoId,
  assetId:$('photo-correspondence-asset')?.value||'',registrationWorkflowId:$('photo-camera-pose-registration')?.value||null}),
 isPhotoCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId,
 isCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId
  &&$('photo-correspondence-asset')?.value===(snapshot.assetId||'')
  &&($('photo-camera-pose-registration')?.value||null)===snapshot.registrationWorkflowId,
 hasAsset:assetId=>Array.from($('photo-correspondence-asset')?.options||[]).some(option=>option.value===assetId),
 hasRegistration:workflowId=>Array.from($('photo-camera-pose-registration')?.options||[]).some(option=>option.value===workflowId),
 applyApproval:(pose,workflowId,assetId,registrationWorkflowId)=>{
  const assetMenu=$('photo-correspondence-asset'),registrationMenu=$('photo-camera-pose-registration');
  if(!assetMenu.value)assetMenu.value=assetId;
  if(!registrationMenu.value&&registrationWorkflowId)registrationMenu.value=registrationWorkflowId;
  photoAnnotationState.cameraPoseProposal=pose;photoAnnotationState.confirmedPoseWorkflowId=workflowId;
 },
 renderResult:renderPhotoCameraPoseResult,setStatus:setPhotoAnnotationStatus,translate:key=>t(key),updateControls:updatePhotoPoseControls,
});
const projectPhotoRegions=createPhotoRegionProjector({
 api,current:()=>({projectId:photoAnnotationState.projectId,photoId:photoAnnotationState.photoId,
  assetId:$('photo-correspondence-asset')?.value||'',registrationWorkflowId:$('photo-camera-pose-registration')?.value||null,
  confirmedPoseWorkflowId:photoAnnotationState.confirmedPoseWorkflowId,proposal:photoAnnotationState.cameraPoseProposal,
  enabled:$('photo-region-project')?.disabled===false}),
 isPhotoCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId,
 isCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId
  &&photoAnnotationState.cameraPoseProposal===snapshot.proposal
  &&photoAnnotationState.confirmedPoseWorkflowId===snapshot.confirmedPoseWorkflowId
  &&$('photo-correspondence-asset')?.value===snapshot.assetId
  &&($('photo-camera-pose-registration')?.value||null)===snapshot.registrationWorkflowId,
 setButtonDisabled:disabled=>{const button=$('photo-region-project');if(button)button.disabled=disabled;},
 renderResult:renderPhotoRegionProjectionResult,setStatus:setPhotoAnnotationStatus,translate:key=>t(key),updateControls:updatePhotoPoseControls,
});
const savePhotoAnnotation=createPhotoAnnotationSaver({
 api,current:()=>({projectId:photoAnnotationState.projectId,photoId:photoAnnotationState.photoId,
  polygon:photoAnnotationState.points.map(point=>[point[0],point[1]]),
  correspondences:photoAnnotationState.correspondences.map(item=>({image_point:[...item.image_point],scan_point_mm:[...item.scan_point_mm]})),
  regionType:$('photo-annotation-type')?.value||'',note:$('photo-annotation-note')?.value||'',
  assetId:$('photo-correspondence-asset')?.value||'',enabled:$('photo-annotation-save')?.disabled===false}),
 isProjectCurrent:snapshot=>state.project?.id===snapshot.projectId,
 isPhotoCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId,
 isCurrent:snapshot=>photoAnnotationState.projectId===snapshot.projectId&&photoAnnotationState.photoId===snapshot.photoId
  &&$('photo-annotation-type')?.value===snapshot.regionType&&$('photo-annotation-note')?.value===snapshot.note
  &&($('photo-correspondence-asset')?.value||'')===snapshot.assetId
  &&JSON.stringify(photoAnnotationState.points)===JSON.stringify(snapshot.polygon)
  &&JSON.stringify(photoAnnotationState.correspondences)===JSON.stringify(snapshot.correspondences),
 hasAsset:assetId=>Array.from($('photo-correspondence-asset')?.options||[]).some(option=>option.value===assetId),
 setButtonDisabled:disabled=>{const button=$('photo-annotation-save');if(button)button.disabled=disabled;},
 applyRevision:(projectId,revision)=>{if(state.project?.id===projectId)updateRevision(revision);},
 clearDraft:()=>{photoAnnotationState.points=[];photoAnnotationState.correspondences=[];$('photo-annotation-note').value='';},
 reloadEditor:async(projectId,photoId)=>loadPhotoAnnotationEditor(projectId,{photo_id:photoId,url:`/api/v1/projects/${projectId}/reference-photos/${photoId}`}),
 setStatus:setPhotoAnnotationStatus,translate:key=>t(key),
 updateControls:()=>{const button=$('photo-annotation-save');if(button)button.disabled=photoAnnotationState.points.length<3
  ||(photoAnnotationState.correspondences.length>0&&photoAnnotationState.correspondences.length<6);updatePhotoPoseControls();},
});
const loadPhotoAnnotationEditor=createPhotoAnnotationEditor({
 state:photoAnnotationState,api,
 getControls:()=>({canvas:$('photo-annotation-canvas'),inputMode:$('photo-annotation-input-mode'),cancelPoint:$('photo-correspondence-cancel-point'),
  correspondenceControls:$('photo-correspondence-controls'),asset:$('photo-correspondence-asset'),
  coordinates:{x:$('photo-correspondence-x'),y:$('photo-correspondence-y'),z:$('photo-correspondence-z')},
  pointStatus:$('photo-correspondence-point-status'),pickPoint:$('photo-correspondence-pick-point'),undo:$('photo-annotation-undo'),
  clear:$('photo-annotation-clear'),save:$('photo-annotation-save'),estimate:$('photo-camera-pose-estimate'),
  confirm:$('photo-camera-pose-confirm'),project:$('photo-region-project')}),
 getCameraPoseResult:()=>$('photo-camera-pose-result'),getRegionProjectionResult:()=>$('photo-region-projection-result'),
 getAnnotationNote:()=>$('photo-annotation-note'),getRegistrationMenu:()=>$('photo-camera-pose-registration'),
 getCorrespondenceControls:()=>$('photo-correspondence-controls'),getCorrespondencePointStatus:()=>$('photo-correspondence-point-status'),
 viewer:()=>window.scan2cadViewer,pointPicked:{get:()=>photoScanPointPicked,set:value=>{photoScanPointPicked=value;}},
 currentAssetId:()=>state.asset?.asset_id||null,draw:drawPhotoAnnotationCanvas,setStatus:setPhotoAnnotationStatus,
 bindText,bindAttribute,translate:(key,params)=>t(key,params),translatedOption,
 renderAnnotationList:renderPhotoAnnotationList,updateControls:updatePhotoPoseControls,
 restoreConfirmedPhotoPose:()=>restoreConfirmedPhotoPose(),save:()=>savePhotoAnnotation(),estimate:()=>estimatePhotoCameraPose(),
 confirm:()=>confirmPhotoCameraPose(),project:()=>projectPhotoRegions(),createImage:()=>new Image(),
 bindEvents:bindPhotoAnnotationEvents,loadData:loadPhotoAnnotationData,loadImage:loadPhotoAnnotationImage,
});
const reconstructionProgress=createReconstructionProgressController({
 state,activeJobStates:ACTIVE_JOB_STATES,reconstructionJobTitles:RECONSTRUCTION_JOB_TITLES,
 element:id=>$(id),translate:(key,values)=>t(key,values),bindText,projectErrorMessage,
 commandPending:id=>reconstructionCommands.has(id||state.reconstructionJobId),renderWorkflowState
});
const renderReconstructionProgress=reconstructionProgress.render;
const reconstructionJobPoller=createReconstructionJobPoller({
 fetchJob:(projectId,jobId)=>api(`/projects/${projectId}/smart-gpu/reconstruction-jobs/${jobId}`,'GET',null,false,30000),
 currentProjectId:()=>state.project?.id,activeJobStates:ACTIVE_JOB_STATES,
 renderProgress:renderReconstructionProgress,translate:(key,values)=>t(key,values),
 wait:milliseconds=>new Promise(resolve=>setTimeout(resolve,milliseconds))
});
const pollReconstructionJob=reconstructionJobPoller.poll;
const loadModelPreview=createCandidateModelPreviewLoader({
 projectId:()=>state.project?.id,projectGeneration:()=>projectSelectionGeneration,
 candidateGeneration:()=>candidateSelectionGeneration,previewGeneration:()=>candidatePreviewGeneration,
 beginPreview:()=>beginCandidatePreview(),
 requestPreview:(projectId,candidateId)=>api(`/projects/${projectId}/cad/candidates/${encodeURIComponent(candidateId)}/preview`,'GET',null,false,20_000),
 waitForViewer:()=>waitForViewer(window),currentCandidate:()=>state.candidate,
 restoreEvidence:restoreCandidatePreviewEvidence,clearCadPreview:()=>window.scan2cadViewer?.clearCadPreview?.(),
 setFeedback:setCandidatePreviewFeedback
});
const showCandidateResult=createCandidateResultController({
 state,currentProject:()=>state.project,projectGeneration:()=>projectSelectionGeneration,
 candidateGeneration:()=>candidateSelectionGeneration,updateRevision,
 clearCadPreview:()=>window.scan2cadViewer?.clearCadPreview?.(),renderCandidate,renderWizardDownloads,
 refreshCandidates,element:id=>$(id),designIntentEnabled:()=>$('wizard-design-intent')?.checked===true,
 loadModelPreview,showDownloads,candidateUnknownRegions:candidate=>window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(candidate)||[],
 candidateObservedOpenBoundaries:candidate=>window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(candidate)||[],
 setUnknownRegions:regions=>window.scan2cadViewer?.setUnknownRegions(regions),
 setObservedOpenBoundaries:boundaries=>window.scan2cadViewer?.setObservedOpenBoundaries?.(boundaries),
 setGeometryEvidence:evidence=>window.scan2cadViewer?.setGeometryEvidence(evidence),
 bindText,translate:(key,values)=>t(key,values),intlLocale:getIntlLocale,
 metrologyStatusLabel:metrology=>errorCopy.metrologyStatusLabel(metrology),
 isOpenSurfaceCandidate,setWizardResultCopy,setWizardStep,
 selectCandidate:id=>{$('candidate-list').value=id;},report
});
const startReconstructionJob=createReconstructionJobStarter({
 state,projectGeneration:()=>projectSelectionGeneration,candidateGeneration:()=>candidateSelectionGeneration,
 activeJobStates:ACTIVE_JOB_STATES,getServer:()=>api('/version'),
 createJob:(projectId,body)=>api(`/projects/${projectId}/smart-gpu/reconstruction-jobs?queue_if_busy=true`,'POST',body),
 setWizardStep,renderProgress:renderReconstructionProgress,poll:pollReconstructionJob,showCandidateResult,
 renderWorkflowState,localizedError,translate:key=>t(key)
});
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
     const job=parseReconstructionJob(await api(`/projects/${projectId}/smart-gpu/reconstruction-jobs/${id}`));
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
const run=createRunErrorReporting({
 report,
 friendlyErrorMessage:error=>errorCopy.friendlyErrorMessage(error),
 fallbackMessage:()=>t('workflow.failure')
});
async function controlAdaptiveWorkflow(projectId:string,workflowId:string,action:AdaptiveWorkflowAction):Promise<void>{
 const generation=projectSelectionGeneration;
 const isCurrent=()=>projectSelectionGeneration===generation&&state.project?.id===projectId;
 if(!isCurrent())return;
 await api(`/projects/${encodeURIComponent(projectId)}/workflows/${encodeURIComponent(workflowId)}/${action}`,'POST');
 if(isCurrent())await refreshCurrentSavedItems();
}
const renderProjectsOverview=createProjectOverviewRenderer({
 document,list:()=>$('projects-overview-list'),status:()=>$('projects-overview-status'),
 search:()=>$('projects-overview-search'),clearButton:()=>$('projects-overview-clear'),onboarding:()=>$('projects-onboarding'),
 projectsRefreshPending:()=>projectsRefreshPending,currentProjectId:()=>state.project?.id,
 filterProjects:(projects,query)=>filterProjects(projects,query),projectChoiceName,
 bindText,bindAttribute,translate:(key,values)=>t(key,values),intlLocale:getIntlLocale,
 syncProjectActions,openProject:(id,options)=>openProject(id,options)
});
const projectLists=createProjectListController({
 state,refresh:{get generation(){return projectsRefreshGeneration;},set generation(value){projectsRefreshGeneration=value;},get pending(){return projectsRefreshPending;},set pending(value){projectsRefreshPending=value;}},
 readProjectList:()=>api('/projects','GET',null,false,20_000),
 selectors:()=>({list:$('project-list'),saved:$('wizard-project-select')}),translatedOption,translate:key=>t(key),
 projectChoiceName,projectChoiceLabel,renderProjectsOverview,setProjectFeedback,
 isProjectFeedbackCurrent:projectFeedbackController.isCurrentGeneration,projectErrorMessage
});
const {renderProjectChoices,refreshProjectLibrary}=projectLists;
const projectLibraryReady=$('projects-overview')?refreshProjectLibrary():Promise.resolve();
window.addEventListener('scan2cad:projects-view',()=>void refreshProjectLibrary());
$('projects-overview-search')?.addEventListener('input',()=>renderProjectsOverview(state.projects));
$('projects-overview-clear')?.addEventListener('click',()=>{
 $('projects-overview-search').value='';renderProjectsOverview(state.projects);$('projects-overview-search').focus();
});
function renderAssets(list: unknown){
 const assetList=$('asset-list'),part=$('clean-part'),fixture=$('clean-fixture');
 const fixtureUpload=$('clean-fixture-upload'),propose=$('clean-propose');
 if(!(assetList instanceof HTMLSelectElement)||!(part instanceof HTMLSelectElement)
  ||!(fixture instanceof HTMLSelectElement)||!(fixtureUpload instanceof HTMLButtonElement)
  ||!(propose instanceof HTMLButtonElement))return;
 renderAssetSelectors({assetList,part,fixture,fixtureUpload,propose,assets:list,
  hasProject:Boolean(state.project),translatedOption,translate:key=>t(key)});
}
function renderReferencePhotos(result: unknown,projectId: string){
 return renderReferencePhotoGallery({document,projectId,result,gallery:$('wizard-reference-photos'),
  compare:$('reference-compare'),choices:$('reference-compare-choices'),preview:$('reference-compare-image'),
  bindText,bindAttribute,translate:(key,params)=>t(key,params),loadPhotoAnnotationEditor,
  setStatus:setPhotoAnnotationStatus});
}
let photoScanPointPicked=false;
function setPhotoAnnotationStatus(message: string){const status=$('photo-annotation-status');if(status)bindText(status,()=>message)}
function updatePhotoPoseControls(){
 const estimateButton=$('photo-camera-pose-estimate');if(!estimateButton)return;
 const registration=$('photo-camera-pose-registration'),registrationLabel=$('photo-camera-pose-registration-label');
 applyPhotoPoseControls(photoAnnotationState,{
  assetSelect:$('photo-correspondence-asset'),registration,registrationLabel,
  estimateButton,confirmButton:$('photo-camera-pose-confirm'),
  projectionButton:$('photo-region-project')
 });
}
function drawPhotoAnnotationCanvas(){
 renderPhotoAnnotationCanvas({canvas:$('photo-annotation-canvas'),image:photoAnnotationState.image,
  annotations:photoAnnotationState.annotations,points:photoAnnotationState.points,correspondences:photoAnnotationState.correspondences,
  saveButton:$('photo-annotation-save'),correspondenceCount:$('photo-correspondence-count'),bindText,
  translate:(key,params)=>t(key,params)});
}
function renderPhotoAnnotationList(){
 renderPhotoAnnotationListModule({document,list:$('photo-annotation-list'),annotations:photoAnnotationState.annotations,
  bindText,annotationTypeLabel:photoAnnotationTypeLabel,translate:(key,params)=>t(key,params),updateControls:updatePhotoPoseControls});
}
function selectAsset(a: Parameters<typeof selectAssetInStudio>[0]){selectAssetInStudio(a)}
function renderDraft(doc: StudioProposal){state.proposal=doc;
 renderDraftModule({document,proposal:$('proposal'),params:$('params'),
  confirmation:$('cad-confirm'),confirmationLabel:$('cad-confirm-label'),labels,bindText,
  translate:key=>t(key),usesStoredProposalIr,parameterKeys,updateControls:controls},doc);
}
const renderSavedSurfaceQuestions=createSavedSurfaceQuestionRenderer({
 document,section:()=>$('wizard-saved-questions'),host:()=>$('wizard-saved-questions-list'),
 translate:(key,values)=>t(key,values),bindText,bindAttribute,translatedOption,localizedError,
 questionPrompt,questionReason,activeProjectId:()=>state.project?.id,
 projectRevision:()=>state.project?.revision,updateRevision,
 projectSelector:()=>$('wizard-project-select'),api:(path,method,body)=>api(path,method,body),
 fetchPhoto:(url,init)=>fetch(url,init),openProject:(id,options)=>openProject(id,options),run,
 clearNbvOverlay:()=>window.scan2cadViewer?.clearNbvOverlay?.(),
 setNbvOverlay:hint=>window.scan2cadViewer?.setNbvOverlay?.(hint),
 formatNbvGuidance:hint=>window.Scan2CADNbvOverlay?.formatNbvGuidance?.(hint)
});
const savedProjects=$('wizard-saved-projects');
if(savedProjects)savedProjects.addEventListener('toggle',()=>{
 if(savedProjects.open){if(state.project)run(refreshCurrentSavedItems);else void refreshProjectLibrary();}
});
$('workspace-sources-toggle')?.addEventListener('click',()=>{
 if($('editor-workspace')?.dataset['sourcesCollapsed']==='false')run(refreshCurrentSavedItems);
});
function enterProjectWorkspace(){
  /** @type {HTMLAnchorElement | null} */
  const editorLink=document.querySelector<HTMLAnchorElement>('#studio-primary-nav a[href="#editor-panel"]');
  editorLink?.click();
 if(currentWizardStep===1&&!$('wizard-resume')?.hidden)$('wizard-resume-title')?.focus({preventScroll:true});
}
function showScanUploadProgress(generation: string | number){
 const progress=$('wizard-upload-progress');
 if(!progress)return;
 progress.dataset['uploadGeneration']=String(generation);
 progress.hidden=false;
}
function clearScanUploadProgress(generation: string | number){
 const progress=$('wizard-upload-progress');
 if(!progress||progress.dataset['uploadGeneration']!==String(generation))return;
 progress.hidden=true;delete progress.dataset['uploadGeneration'];
}
const renderProjectSnapshot=createProjectSnapshotApplier({
 uploadGeneration:()=>$('wizard-upload-progress')?.dataset['uploadGeneration'],
 clearUploadProgress:clearScanUploadProgress,
 resetCleaning:()=>{invalidateCleaningReview();clearCleaningExclusions();clearCleaningHistory();},
 advanceGenerations:()=>{projectSelectionGeneration++;candidateSelectionGeneration++;savedProjectGeneration++;},
 clearSavedState:()=>{savedResumeSnapshot=null;savedItemsStatus=null;},
 setProject:project=>{state.project=project;},clearMultiscan:()=>{state.multiscan=null;},
 clearCompilerState:()=>{$('compiler-downloads')?.replaceChildren();if($('compiler-validation'))bindText($('compiler-validation'),()=> '');},
 clearPendingMultiscan:()=>{state.pendingMultiscanAssetIds=null;state.pendingMultiscanCalibratedIds=null;},
 syncWorkspaceVisibility:project=>syncWorkspaceProjectVisibility(document,project,bindText,key=>t(key)),
 clearAsset,updateRevision,
 setProjectSelectors:id=>{$('project-list').value=id;$('wizard-project-select').value=id;},
 renderAssets,renderCandidates,renderReferencePhotos,setWizardStep,clearWorkflowFeedback,
 selectAsset:asset=>selectAsset(asset),setSelectedAssetId:id=>{$('asset-list').value=id;},
 setReconstructionJob:(id,prompt)=>{state.reconstructionJobId=id;state.reconstructionPrompt=prompt;},
 renderReconstructionProgress,
 renderSavedItems:snapshot=>renderSavedItems({assets:snapshot.assets,candidates:snapshot.candidates,workflows:snapshot.workflows,questions:snapshot.questions,projectId:snapshot.project['id']}),
 renderProjectsOverview:()=>renderProjectsOverview(state.projects),
 currentProjectId:()=>state.project?.id,projectSelectionGeneration:()=>projectSelectionGeneration,
 candidateSelectionGeneration:()=>candidateSelectionGeneration,activeJobStates:ACTIVE_JOB_STATES,
 pollReconstructionJob,reconstructionPrompt:()=>state.reconstructionPrompt,
 makeReconstructionPrompt:()=>()=>t('app.module.reconstruction.finished.review.the.proposal.and.available.evidence'),
 showCandidateResult:(result,prompt)=>showCandidateResult(result,prompt),
 reportError:error=>report(()=>projectErrorMessage(error),'error')
});
function applyProjectSnapshot(snapshot: Parameters<typeof renderProjectSnapshot>[0]): void {
 if(studioStageSync) studioStageSync.hydrateProject(()=>renderProjectSnapshot(snapshot));
 else renderProjectSnapshot(snapshot);
}
const projectOpeningState={
 get generation(){return projectOpenGeneration},set generation(value){projectOpenGeneration=value},
 get pendingId(){return pendingProjectId},set pendingId(value){pendingProjectId=value}
};
const openProject=createProjectOpener({
 opening:projectOpeningState,currentProjectId:()=>state.project?.id,projects:()=>state.projects,
 setProjectSelectors:id=>{$('project-list').value=id;$('wizard-project-select').value=id;},
 get savedItemsStatus(){return savedItemsStatus;},
 readProjectSnapshot:id=>readProjectSnapshot(path=>api(path,'GET',null,false,20_000),id),
 setProjectFeedback,bindSavedStatus:render=>bindText($('wizard-saved-status'),render),syncProjectActions,enterProjectWorkspace,
 applyProjectSnapshot,translate:(key,values)=>t(key,values),projectErrorMessage,
 studioView:()=>document.body.dataset['studioView'],report
});
const projectHandoff=new URLSearchParams(location.search);
const projectHandoffId=projectHandoff.get('project_id');
const assetHandoffId=projectHandoff.get('asset_id');
const candidateHandoffId=projectHandoff.get('candidate_id');
if(projectHandoffId)void projectLibraryReady.then(async()=>{
 const opened=await openProject(projectHandoffId,{enterWorkspace:true});
 if(!opened||state.project?.id!==projectHandoffId)return;
 if(candidateHandoffId){
  const models=$('wizard-model-select');
  if(!(models instanceof HTMLSelectElement)||![...models.options].some(option=>option.value===candidateHandoffId)){
   report(()=>t('app.module.the.model.could.not.be.loaded.or.verified'),'error');
   return;
  }
  models.value=candidateHandoffId;
  await run(()=>openSavedModel({preserveStage:true}));
 }else if(assetHandoffId){
  await openSavedScan(assetHandoffId,{preserveStage:true});
 }
});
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
const openSavedCleaning=createWizardCleaningOpenAction({
 workflowId:()=>$('wizard-cleaning-select').value,projectId:()=>state.project?.id,
 generation:()=>savedProjectGeneration,nextGeneration:()=>++savedProjectGeneration,
 openAdvancedTools:()=>{$('advanced-tools-section').open=true;},
 openCleaningPanel:()=>{$('scan-cleaning-panel').open=true;},restore:workflowId=>restoreCleaningWorkflow(workflowId),
 scrollCleaningPanel:()=> $('scan-cleaning-panel').scrollIntoView({block:'start'}),
 missingSelectionError:()=>localizedError(()=>(t("app.module.choose.an.unfinished.edit")))
});
if($('wizard-open-cleaning'))$('wizard-open-cleaning').onclick=()=>run(openSavedCleaning);
if($('wizard-open-scan'))$('wizard-open-scan').onclick=()=>openSavedScan($('wizard-scan-select').value);
const openSavedMultiscan=createSavedMultiscanOpenAction({
 workflowId:()=>$('wizard-multiscan-select').value,projectId:()=>state.project?.id,
 generation:()=>savedProjectGeneration,nextGeneration:()=>++savedProjectGeneration,
 request:path=>api(path),setButtonDisabled:disabled=>{$('wizard-open-multiscan').disabled=disabled;},
 updateRevision,renderReview:review=>renderMultiscanReview(review),setWizardStep,
 setSavedStatus:render=>bindText($('wizard-saved-status'),render),
 missingSelectionError:()=>localizedError(()=>(t("app.module.choose.an.unfinished.scan.alignment"))),
 notAwaitingReviewError:()=>localizedError(()=>(t("app.module.this.proposal.is.no.longer.awaiting.review.reload"))),
 changedDuringRestoreError:()=>localizedError(()=>(t("app.module.the.project.changed.while.restoring.the.proposal.reload")))
});
if($('wizard-open-multiscan'))$('wizard-open-multiscan').onclick=()=>run(openSavedMultiscan);
const openSavedModel=createWizardSavedModelOpenAction({
 projectId:()=>state.project?.id,candidateId:()=>$('wizard-model-select').value,
 generation:()=>savedProjectGeneration,nextGeneration:()=>++savedProjectGeneration,
 incrementCandidateGeneration:()=>{candidateSelectionGeneration++;},
 readCandidate:(projectId,candidateId)=>readCandidateForReview(projectId,candidateId),
 savedValidation:candidate=>errorCopy.savedCandidateValidation(candidate),
 renderCandidate:(candidate,validation,options)=>renderReviewedCandidate(candidate,validation,options),
 loadPreviews:(candidate,projectId,candidateId,isCurrent)=>{void loadCandidatePreviews(candidate,projectId,candidateId,isCurrent);},
 setButtonDisabled:disabled=>{$('wizard-open-model').disabled=disabled;},
 setSavedStatus:render=>bindText($('wizard-saved-status'),render),
 missingSelectionError:()=>localizedError(()=>(t("app.module.choose.a.saved.model"))),
 translate:key=>t(key),isTimeoutError:error=>typeof error==='object'&&error!==null&&'name'in error&&error.name==='TimeoutError'
});
if($('wizard-open-model'))$('wizard-open-model').onclick=()=>run(openSavedModel);
const candidateReview=createCandidateReviewController({
 request:(path,timeout)=>api(path,'GET',null,false,timeout),
 mergeValidation:(stored,verified)=>errorCopy.mergeCandidateValidation(stored,verified),
 element:id=>$(id),bindText,translate:(key,values)=>t(key,values),locale:getIntlLocale,
 metrologyStatusLabel:metrology=>errorCopy.metrologyStatusLabel(metrology),
 selectCandidate:id=>{ $('candidate-list').value=id; },renderCandidate,
 setResultCopy:setWizardResultCopy,renderDownloads:renderWizardDownloads,setWizardStep
});
const {read:readCandidateForReview,render:renderReviewedCandidate}=candidateReview;
const loadCandidatePreviews=createCandidatePreviewLoader({
 generation:()=>candidatePreviewGeneration,beginPreview:beginCandidatePreview,
 sourceAssetId:(candidate,assets)=>errorCopy.candidateSourceAssetId(candidate,assets),
 assets:()=>state.project?.assets,requestPreview:path=>api(path,'GET',null,false,20_000),
 waitForViewer:()=>waitForViewer(window),restoreEvidence:restoreCandidatePreviewEvidence,
 setFeedback:setCandidatePreviewFeedback,bindText,element:id=>$(id),translate:(key,values)=>t(key,values)
});
function renderCandidate(doc: CandidateResultDocument){
 state.candidate=doc;
 renderCandidateView({document,element:id=>$(id),input:id=>{const el=$(id);return el instanceof HTMLInputElement?el:null;},button:id=>{const el=$(id);return el instanceof HTMLButtonElement?el:null;},bindText,
  translate:(key,values)=>t(key,values),intlLocale:getIntlLocale,
  isCompilerCandidate:candidate=>errorCopy.isCompilerCandidate(candidate)===true,
  isOpenSurfaceCandidate,candidateCannotConfirmReason:candidate=>errorCopy.candidateCannotConfirmReason?.(candidate)||'',
  hasEditableParameters:candidate=>candidateHasEditableParameters(candidate),parameterKeys,labels,updateModelIdentity,
  viewer:()=>window.scan2cadViewer??null,
  candidateUnknownRegions:candidate=>window.Scan2CADUnknownRegionGeometry?.candidateUnknownRegions(candidate)||[],
  candidateObservedOpenBoundaries:candidate=>window.Scan2CADUnknownRegionGeometry?.candidateObservedOpenBoundaries(candidate)||[],
  updateProExportHub,controls
 },doc);
}
function renderCadFeatureTree(preview: unknown,candidateId: string){
 return renderCadFeatureTreeModule({document,tree:$('cad-feature-tree'),status:$('cad-feature-select-status'),
  candidate:state.candidate,candidateId,preview,labels,editableParameterKeys:new Set(parameterKeys(state.candidate?.cad_ir?.['family']||'')),bindText,translate:(key,values)=>t(key,values),
   viewer:()=>window.scan2cadViewer??null,parameterInput:key=>$('edit-'+key)});
}
const deviationHeatmap=createDeviationHeatmapLoader({
 fetch:(url,init)=>fetch(url,init),
 verifyDigest:(bytes,sha256,subtleCrypto)=>{
  if(!window.Scan2CADDownloadIntegrity)throw new Error('Artifact digest verification is unavailable.');
  return window.Scan2CADDownloadIntegrity.verifyArtifactDigest(bytes,sha256,subtleCrypto);
 },
 subtleCrypto:()=>window.crypto?.subtle,
 parse:bytes=>{
  if(!window.Scan2CADDeviationHeatmap)throw new Error('Deviation heatmap parsing is unavailable.');
  return window.Scan2CADDeviationHeatmap.parseDeviationPly(bytes);
 },
 setAvailable:available=>window.scan2cadViewer?.setDeviationAvailable?.(available),
 setHeatmap:value=>window.scan2cadViewer?.setDeviationHeatmap(value),
 reportError:error=>{
  const select=$('viewer-heatmap-mode'),tolRow=$('heatmap-tolerance-row');
  if(select)select.value='scan';if(tolRow)tolRow.hidden=true;
  report(()=>t('app.module.the.cad.scan.map.could.not.be.loaded',{p1:error instanceof ArtifactByteLimitError
   ?t('app.module.the.ply.file.exceeds.the.100.mb.limit'):error instanceof Error?error.message:t('copy.file.error')}));
 }
});
function showDownloads(artifacts: unknown,target='downloads'){
 renderDownloadLinks({document,container:$(target),artifacts,projectId:$('project-list')?.value||'',
  setArtifacts:(value,projectId)=>deviationHeatmap.setArtifacts(value,projectId),bindText,download:downloadFileFromUrl,
  reportError:error=>report(()=>errorCopy.friendlyErrorMessage(error)||t("app.showDownloads.the.download.could.not.be.verified.safely.please"))});
}
window.addEventListener('scan2cad-heatmap-change',event=>{
 const tolRow=$('heatmap-tolerance-row');
  if(tolRow)tolRow.hidden=(event.detail?.mode!=='deviation');
  void deviationHeatmap.setMode(event.detail?.mode);
});
const heatmapToleranceSlider=$('heatmap-tolerance-slider');
if(heatmapToleranceSlider instanceof HTMLInputElement)heatmapToleranceSlider.addEventListener('input',()=>{
 const val=Number(heatmapToleranceSlider.value);
 const label=$('heatmap-tolerance-val');
 if(label)bindText(label,()=>`±${val.toFixed(3)} mm`);
 window.scan2cadViewer?.setDeviationTolerance?.(val);
});
const viewerHeatmapMode=$('viewer-heatmap-mode');
if(viewerHeatmapMode instanceof HTMLSelectElement)viewerHeatmapMode.addEventListener('change',()=>{
 const tolRow=$('heatmap-tolerance-row');
  if(tolRow)tolRow.hidden=(viewerHeatmapMode.value!=='deviation');
});
const exportWorkspaceBackup=createWorkspaceBackupExporter({
 confirmed:()=>$('backup-confirm').checked,confirmBox:()=>$('backup-confirm'),button:()=>$('backup-export'),
 fetch:(url,init)=>fetch(url,init),createObjectURL:blob=>URL.createObjectURL(blob),revokeObjectURL:url=>URL.revokeObjectURL(url),
 createDownloadLink:()=>document.createElement('a'),setTimeout:(callback,delay)=>window.setTimeout(callback,delay),
 translate:key=>t(key),report
});
$('backup-export').onclick=()=>run(exportWorkspaceBackup);
const loadScanView=createScanViewLoadAction({
 hasSelection:()=>Boolean(state.project&&state.asset),assetId:()=>state.asset?.asset_id,loadAssetPreview,
  displayedCount:()=>window.scan2cadViewer?.displayedCount??0,
 missingSelectionError:()=>localizedError(()=>(t("copy.choose.a.scan.first"))),translate:key=>t(key),report
});
$('scan-view-load').onclick=()=>run(loadScanView);
const createProject=createProjectCreator({
 opening:projectOpeningState,creating:{get pending(){return projectCreatePending;},set pending(value){projectCreatePending=value;}},
 projects:()=>state.projects,createProjectRequest:name=>api('/projects','POST',{name},false,20_000),
 markProjectNameInvalid:invalid=>{if(invalid)$('projects-overview-name')?.setAttribute('aria-invalid','true');else $('projects-overview-name')?.removeAttribute('aria-invalid');},
 focusProjectName:()=>$('projects-overview-name')?.focus(),
 clearProjectNameIfMatches:name=>{const input=$('projects-overview-name');if(input?.value.trim()===name)input.value='';},
 isProjectsView:()=>document.body.dataset['studioView']==='projects',
 setProjectFeedback,setCreateFeedback,syncProjectActions,
 invalidateProjectRefresh:()=>{projectsRefreshGeneration++;projectsRefreshPending=false;},
 renderProjectChoices,applyProjectSnapshot,report,enterProjectWorkspace,
 refreshProjectLibrary:()=>refreshProjectLibrary({created:true}),translate:key=>t(key),projectErrorMessage,openProject
});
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
const projectScanUpload=createProjectScanUpload({
 projectId:()=>state.project?.id,projectGeneration:()=>projectSelectionGeneration,
 file:()=>{const input=$('file');return input instanceof HTMLInputElement?input.files?.[0]??null:null;},revision,updateRevision,api,refreshAssets,
 setSelectedAssetId:id=>{$('asset-list').value=id;},selectAsset,
 translate:(key,values)=>t(key,values),report,localizedError,
 invalidResponse:()=>new Error('INVALID_SCAN_UPLOAD_RESPONSE'),
});
$('upload').onclick=()=>run(projectScanUpload.upload);
const openSavedScan=createSavedScanOpener({
 currentProjectId:()=>state.project?.id,
 projectSelectionGeneration:()=>projectSelectionGeneration,
 savedScanGeneration:()=>savedProjectGeneration,
 beginSavedScanGeneration:()=>++savedProjectGeneration,
 incrementCandidateSelectionGeneration:()=>{candidateSelectionGeneration++;},
 resetCandidatePreview,
 run,
  loadAssets:(projectId,timeoutMs)=>api(`/projects/${projectId}/assets`,'GET',null,false,timeoutMs).then(parseProjectAssets),
 chooseSavedScanError:()=>localizedError(()=>t('app.module.choose.a.saved.scan')),
 scanNotFoundError:()=>localizedError(()=>t('copy.the.scan.was.not.found')),
 invalidateCleaningReview,
 clearCleaningExclusions,
 renderAssets,
 setSelectedAssetId:id=>{$('asset-list').value=id;},
 selectAsset,
 element:$,
 bindText,
 translate:key=>t(key),
 setWizardStep,
 refreshReferencePhotos,
 loadAssetPreview,
 report,
});
$('asset-list').onchange=()=>openSavedScan($('asset-list').value);
const calibrationActions=createCalibrationActions({
 projectId:()=>state.project?.id,projectGeneration:()=>projectSelectionGeneration,
  assetId:()=>state.asset?.asset_id,value:id=>readStudioControlValue($(id)),
  confirmed:id=>studioCheckboxChecked($(id)),clearConfirmation:id=>clearStudioCheckbox($(id)),revision,updateRevision,
 markAssetCalibrated:id=>{if(state.asset?.asset_id===id)state.asset.calibrated=true;},invalidateSymmetry:invalidateSymmetryForCalibration,
 refreshControls:controls,refreshReferencePhotos,api,
 bindReport:render=>bindText($('calibration-report'),render),translate:key=>t(key),report,localizedError,
});
$('calibrate').onclick=()=>run(calibrationActions.calibrate);
$('calibrate-multi').onclick=()=>run(calibrationActions.calibrateMultiple);
$('load-calibration').onclick=()=>run(calibrationActions.load);
const frameRegistration=createFrameRegistrationController({
 projectId:()=>state.project?.id||null,
 asset:()=>state.asset?{asset_id:state.asset.asset_id,calibrated:state.asset.calibrated===true}:null,
 frame:()=>state.frame,setFrame:frame=>{state.frame=frame;},api,revision,updateRevision,
  input:id=>readStudioControlValue($('frame-'+id)),confirmed:()=>studioCheckboxChecked($('frame-confirm')),
  clearConfirmation:()=>clearStudioCheckbox($('frame-confirm')),
 bindReport:render=>bindText($('frame-report'),render),controls,clearDraft,
 clearViewer:()=>window.scan2cadViewer?.clear(),run,localizedError,
 translate:key=>t(key),report
});
$('frame-load').onclick=frameRegistration.load;
$('frame-register').onclick=frameRegistration.register;
$('analysis-family').onchange=()=>{clearDraft();};
const analysisActions=createAnalysisActions({
 projectId:()=>state.project?.id,assetId:()=>state.asset?.asset_id,projectGeneration:()=>projectSelectionGeneration,
  family:()=>readStudioControlValue($('analysis-family')),frameAvailable:()=>Boolean(state.frame),revision,updateRevision,api,
 startReconstructionJob:async(request,prompt)=>{await startReconstructionJob(request,prompt);},renderDraft,translate:(key,values)=>t(key,values),report,localizedError,
});
$('analyze').onclick=()=>run(analysisActions.analyze);
$('load-proposal').onclick=()=>run(analysisActions.loadProposal);
const cadBuildAction=createCadBuildAction({
 projectId:()=>state.project?.id,assetId:()=>state.asset?.asset_id,projectGeneration:()=>projectSelectionGeneration,
  proposal:()=>state.proposal,confirmed:()=>studioCheckboxChecked($('cad-confirm')),value:key=>readStudioControlValue($('value-'+key)),
  parameterKeys,usesStoredProposalIr,revision,updateRevision,clearConfirmation:()=>clearStudioCheckbox($('cad-confirm')),api,
 bindValidation:render=>bindText($('validation'),render),showDownloads,refreshCandidates,
 translate:key=>t(key),report,localizedError,
});
$('build').onclick=()=>run(cadBuildAction.build);
const candidateLibraryActions=createCandidateLibraryActions({
 currentProjectId:()=>state.project?.id??null,selectedCandidateId:()=>$('candidate-list')?.value??null,
 projectGeneration:()=>projectSelectionGeneration,candidateGeneration:()=>candidateSelectionGeneration,
 readCandidateForReview,refreshCandidates,renderReviewedCandidate,loadCandidatePreviews,localizedError,
 useCandidateForCleaning:candidateId=>useCandidateForCleaning(candidateId),translate:key=>t(key),report,
});
 $('load-exports').onclick=()=>run(candidateLibraryActions.loadExports);
$('refresh-candidates').onclick=()=>run(candidateLibraryActions.refreshCandidates);
$('cad-autotune').onclick=()=>run(candidateAutotuneAction);
const candidateSelectionChange=createCandidateSelectionChangeHandler({
 incrementGeneration:()=>{candidateSelectionGeneration++;},
 clearViewerNbvOverlay:()=>window.scan2cadViewer?.clearNbvOverlay?.(),
 hideAutotune:()=>{$('cad-autotune').hidden=true;},
 clearCandidate:()=>{state.candidate=null;},updateModelIdentity,
 clearRebuildParameters:()=>{$('rebuild-params').replaceChildren();},
 pendingChange:()=>pendingCopilotChange,selectedCandidateId:()=>$('candidate-list').value,
 setRebaseDisabled:disabled=>{$('copilot-change-rebase').disabled=disabled;},
 cancelFeatureSelection:()=>window.scan2cadViewer?.cancelCadFeatureSelection?.(),
 disableFeatureSelection:()=>{$('cad-feature-select').disabled=true;},
 clearFeatureTree:()=>{$('cad-feature-tree').replaceChildren();$('cad-feature-tree').hidden=true;},
 setFeatureStatus:render=>bindText($('cad-feature-select-status'),render),controls,translate:key=>t(key),
});
$('candidate-list').onchange=candidateSelectionChange;
const candidateFeatureSelectionAction=createCandidateFeatureSelectionAction({
 startCadFeatureSelection:callback=>window.scan2cadViewer?.startCadFeatureSelection?.(callback),
 input:key=>{const input=$('edit-'+key);return input&&'focus' in input?{focus:()=>input.focus()}:null;},
 hasParameter:key=>{
  const parameters=state.candidate?.cad_ir?.['parameters'];
  return typeof parameters==='object'&&parameters!==null&&!Array.isArray(parameters)
   &&Boolean(Object.getOwnPropertyDescriptor(parameters,key)?.value);
 },
 selectFeature:featureId=>$('cad-feature-tree').querySelectorAll('button[data-feature-id]').forEach(node=>{
  if(node instanceof HTMLButtonElement)node.setAttribute('aria-pressed',String(node.dataset['featureId']===featureId));
 }),
 setStatus:render=>bindText($('cad-feature-select-status'),render),
 translate:(key,values)=>t(key,values),parameterLabel:key=>{
  const label=Object.getOwnPropertyDescriptor(labels,key)?.value;
  return typeof label==='string'?label:undefined;
 },
});
$('cad-feature-select').onclick=candidateFeatureSelectionAction;
$('continue-candidate').onclick=()=>run(candidateLibraryActions.continueCandidateToCleaning);
const candidateLoadAction=createCandidateLoadAction({
 currentProjectId:()=>state.project?.id??null,selectedCandidateId:()=>$('candidate-list').value,
 projectGeneration:()=>projectSelectionGeneration,candidateGeneration:()=>candidateSelectionGeneration,
 advanceCandidateGeneration:()=>++candidateSelectionGeneration,run,readCandidateForReview,
 renderCandidate,setWizardResultCopy,renderWizardDownloads,setWizardStep,loadCandidatePreviews,localizedError,
 translate:key=>t(key),report,
});
$('load-candidate').onclick=candidateLoadAction;
const candidateRebuildAction=createCandidateRebuildAction({
 currentProjectId:()=>state.project?.id??null,currentCandidate:()=>state.candidate,
 projectGeneration:()=>projectSelectionGeneration,candidateGeneration:()=>candidateSelectionGeneration,
  confirmed:()=>studioCheckboxChecked($('rebuild-confirm')),unlocked:()=>studioCheckboxChecked($('unlock-edited')),
  parameterKeys,value:key=>readStudioControlValue($('edit-'+key)),revision,updateRevision,api,
  clearConfirmation:()=>{clearStudioCheckbox($('rebuild-confirm'));clearStudioCheckbox($('unlock-edited'));},
 bindValidation:render=>bindText($('validation'),render),showDownloads,refreshCandidates,
 readCandidateForReview,renderReviewedCandidate,loadCandidatePreviews,
 translate:key=>t(key),localizedError,report,
});
$('rebuild').onclick=()=>run(candidateRebuildAction);
const confirmCandidate=createCandidateConfirmation({
 candidate:()=>state.candidate,project:()=>state.project,projectGeneration:()=>projectSelectionGeneration,
 candidateGeneration:()=>candidateSelectionGeneration,revision,api,updateRevision,renderCandidate,
 localizedError,translate:key=>t(key),report,
});
if($('candidate-confirm'))$('candidate-confirm').onclick=()=>run(confirmCandidate);
function invalidateDesign(){
 invalidateDesignProposal({state,advanceGeneration:()=>{designGeneration++},element:id=>$(id),valueControl:requiredStudioValueControl,checkbox:requiredStudioCheckbox,bindText:(element,render)=>{if(element)bindText(element,render);},translate:key=>t(key),clearDownloads:()=>$('da-downloads').replaceChildren(),controls});
}
for(const id of ['da-clearance','da-wall','da-height','da-hole','da-travel','da-forbidden'])
 requiredStudioValueControl(id).addEventListener('input',invalidateDesign);
$('da-mounts').addEventListener('input',()=>{designGeneration++;$('da-build-confirm').checked=false});
function renderDesignProposal(doc: DesignProposalRef){
 state.designProposal=doc;
 renderDesignProposalModule({
  valueControl:requiredStudioValueControl,checkbox:requiredStudioCheckbox,element:id=>$(id),bindText:(element,render)=>{if(element)bindText(element,render);},
  translate:(key,values)=>t(key,values),controls,
 },doc);
}
const designAroundActions=createDesignAroundActions({
 project:()=>state.project,asset:()=>state.asset,proposal:()=>state.designProposal,
 revision,generation:()=>designGeneration,invalidate:invalidateDesign,
 value:id=>readStudioControlValue($(id)),checked:id=>studioCheckboxChecked($(id)),setChecked:(id,value)=>{requiredStudioCheckbox(id).checked=value;},
 setValidation:render=>bindText($('da-validation'),render),translate:(key,values)=>t(key,values),
 localizedError,api,updateRevision,renderProposal:renderDesignProposal,report,showDownloads,
});
$('da-propose').onclick=()=>run(designAroundActions.propose);
$('da-load-proposal').onclick=()=>run(designAroundActions.loadProposal);
$('da-build').onclick=()=>run(designAroundActions.build);
$('da-load-exports').onclick=()=>run(designAroundActions.loadExports);$('cad-view-load').onclick=()=>{
 const cid=state.candidate?.candidate_id||$('candidate-list').value;
 const projectId=state.project?.id,projectGeneration=projectSelectionGeneration,candidateGeneration=++candidateSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration;
 return run(async()=>{
 if(!cid)throw localizedError(()=>(t("copy.choose.a.cad.model.first")));
 if(!projectId)throw localizedError(()=>(t('copy.choose.a.project.first')));
 const data=await loadModelPreview(projectId,cid,isCurrent);
 if(!data||!isCurrent())return;
 const hasEditableBinding=renderCadFeatureTree(data,cid);
 $('cad-feature-select').disabled=!hasEditableBinding;
 bindText($('cad-feature-select-status'),()=>hasEditableBinding?t("app.module.you.can.select.a.face.with.a.unique"):t("app.module.this.model.has.no.loaded.unique.link.between"));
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
const aiAssistantActions=createAiAssistantActions({
 value:id=>readStudioControlValue($(id)),hasControl:id=>Boolean($(id)),
 setValue:(id,value)=>{const control=$(id);if(control&&'value' in control&&typeof control['value']==='string')control['value']=value;},
 disabled:id=>{const control=$(id);return Boolean(control&&'disabled' in control&&control['disabled']===true);},
 setDisabled:(id,value)=>{const control=$(id);if(control&&'disabled' in control&&typeof control['disabled']==='boolean')control['disabled']=value;},
  setHidden:(id,value)=>{const element=$(id);if(element)element.hidden=value;},bindText:(id,render)=>bindText($(id),render),
 renderModels:models=>$('ai-model-list').replaceChildren(...models.map(model=>{
  const item=document.createElement('li');item.textContent=`${model.model_id} (${model.runtime})`;return item;
 })),
 translate:(key,values)=>t(key,values),projectErrorMessage,report,localizedError,api,
 projectId:()=>state.project?.id,assetId:()=>state.asset?.asset_id,parameterKeys,renderDraft,
});
$('ai-check-status').onclick=()=>aiAssistantActions.checkStatus();
$('ai-interpret-btn').onclick=()=>run(aiAssistantActions.interpret);
$('ai-hypotheses-btn').onclick=()=>run(aiAssistantActions.hypotheses);
$('ai-repair-btn').onclick=()=>run(aiAssistantActions.repair);
const constraintActions=createConstraintActions({
  value:id=>readStudioControlValue($(id)),projectId:()=>state.project?.id,revision,updateRevision,api,
 bindReport:render=>bindText($('const-report'),render),translate:t,report,localizedError,
});
if($('const-add'))$('const-add').onclick=()=>run(constraintActions.add);
if($('const-list'))$('const-list').onclick=()=>run(constraintActions.list);
if($('const-solve'))$('const-solve').onclick=()=>run(constraintActions.solve);
const compilerBuildAction=createCompilerBuildAction({
 projectId:()=>state.project?.id,projectGeneration:()=>projectSelectionGeneration,
 confirmed:()=>$('compiler-confirm').checked,cadIrJson:()=>$('compiler-ir-json').value.trim(),
 revision,updateRevision,setConfirmed:value=>{$('compiler-confirm').checked=value;},
 pending:()=>compilerBuildPending,setPending:value=>{compilerBuildPending=value;},
 refreshControls:controls,bindValidation:render=>bindText($('compiler-validation'),render),
 translate:(key,values)=>t(key,values),localizedError,api,run,
 onCompiled:(res,isCurrent)=>{
  const links=$('compiler-downloads');links.replaceChildren();
  const review=document.createElement('button');review.type='button';review.id='compiler-review-model';
  bindText(review,()=>t('compiler.review'));
  review.onclick=()=>run(async()=>{
   if(!isCurrent())return;
   review.disabled=true;
   try{
    await refreshCurrentSavedItems();
    if(!isCurrent())return;
     const selector=$('wizard-model-select');if(!(selector instanceof HTMLSelectElement))throw localizedError(()=>t('app.module.the.model.could.not.be.loaded.or.verified'));selector.value=res.candidate_id;
    if(!selector.value)throw localizedError(()=>t('app.module.the.model.could.not.be.loaded.or.verified'));
     const change=selector.onchange;const openButton=$('wizard-open-model');
     if(!change||!(openButton instanceof HTMLButtonElement)||!openButton.onclick)throw localizedError(()=>t('app.module.the.model.could.not.be.loaded.or.verified'));
     change.call(selector,new Event('change'));await openButton.onclick.call(openButton,new PointerEvent('click'));
   }finally{review.disabled=false;}
  },isCurrent);
  links.append(review);
  for(const [name,meta] of Object.entries(res.artifacts||{})){
   const link=document.createElement('a');link.href=meta.url;link.download=name;
   bindText(link,()=>name+' ('+meta.sha256.slice(0,8)+')');links.append(link);
  }
 },report:render=>report(render),
});
if($('compiler-build'))$('compiler-build').onclick=()=>compilerBuildAction.build();

const terminalElements={
 status:$('terminal-status'),connectButton:$('terminal-connect-btn'),clearButton:$('terminal-clear-btn'),
 screen:$('terminal-screen'),input:$('terminal-input'),sendButton:$('terminal-send-btn'),
};
if(Object.values(terminalElements).every(element=>element instanceof HTMLElement))setupTerminalController({
 elements:terminalElements,location,WebSocket,translate:key=>t(key),bindText,report,
});

const scaleControls=createScaleControls({
 document,isCalibrated:()=>state.asset?.calibrated===true,renderWorkflowState,
 translate:key=>t(key),bindText:(element,render)=>{bindText(element??null,render);}
});
const updateWizardRunAvailability=scaleControls.updateAvailability;
const resetScaleCalculator=scaleControls.resetCalculator;
const selectAssetInStudio=createStudioAssetSelector({
 state,document,element:id=>$(id),incrementSelectionGeneration:()=>{candidateSelectionGeneration++;},
 resetCandidatePreview,viewer:()=>window.scan2cadViewer,clearDraft,resetScaleCalculator,
 bindText,translate:key=>t(key),controls,updateWizardRunAvailability,
});
controls();


/* ========================================================
   INTEGROVANÝ PRŮVODCE SCAN-TO-CAD
   ======================================================== */
function renderWorkflowState() {
 renderWorkflowUi({
  document,state,currentStep:currentWizardStep,reconstructionJobTitles:RECONSTRUCTION_JOB_TITLES,
   locale:getIntlLocale,element:id=>$(id),translate:(key,values)=>t(key,values),
   bindText:(element,render)=>{bindText(element??null,render);},
   bindAttribute:(element,name,render)=>{bindAttribute(element??null,name,render);},
  designIntentEnabled:()=>Boolean($('wizard-design-intent')?.checked),
 });
}
function syncInspectorScrollCue(){
 const inspector=$('editor-inspector'),cue=$('editor-inspector-scroll-cue');
 if(!inspector||!cue)return;
 cue.hidden=getComputedStyle(inspector).overflowY==='visible'||inspector.scrollHeight-inspector.clientHeight-inspector.scrollTop<=8;
}
const taskInspector=$('editor-inspector'),taskInspectorContent=$('editor-inspector-content');
if(taskInspector){
 taskInspector.addEventListener('scroll',syncInspectorScrollCue,{passive:true});
 if(typeof ResizeObserver!=='undefined'){
  const inspectorObserver=new ResizeObserver(syncInspectorScrollCue);inspectorObserver.observe(taskInspector);
  if(taskInspectorContent)inspectorObserver.observe(taskInspectorContent);
 }
}
$('wizard-design-intent')?.addEventListener('change',renderWorkflowState);
window.jumpToWizardStep = (/** @type {number} */ n) => {
 const flow=deriveWorkflowReadinessFromStudio(document,state);
 if(!canVisitStage(flow,n)){
  const reason=flow.stageReasons[n-1]||'workflow.needScan';report(()=>t(reason));return;
 }
 if(n!==currentWizardStep)workflowFeedbackController.dismiss();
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
 const next=nextAction(deriveWorkflowReadinessFromStudio(document,state),currentWizardStep);
 if(next.disabled)return;
 if(next.action==='project'){const link=document.querySelector('#studio-primary-nav a[href="#projects-overview"]');if(link instanceof HTMLAnchorElement)link.click();$('projects-overview-name')?.focus();}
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
  workflow:deriveWorkflowReadinessFromStudio(document,state),stage:currentWizardStep,
  derived:state.asset?.source_kind==='DERIVED_CAD',
  hasPhotos:!!$('reference-compare')&&!$('reference-compare').hidden,
  canMeasurePreview:$('caliper-toggle')?.disabled===false,
 }),
 navigateStage:stage=>window.jumpToWizardStep(stage),
});
for(const [button,input] of /** @type {const} */ ([['wizard-add-photos-btn','wizard-reference-photo-input'],['wizard-add-scans-btn','wizard-add-scans-input']]) as readonly [string,string][]){
 const trigger=$(button),fileInput=$(input);
 if(trigger instanceof HTMLButtonElement&&fileInput instanceof HTMLInputElement)trigger.addEventListener('click',()=>fileInput.click());
}

const downloadFileFromUrl = createArtifactDownloader({
 fetch:(url,init)=>fetch(url,init),document,
 url:{createObjectURL:blob=>URL.createObjectURL(blob),revokeObjectURL:objectUrl=>URL.revokeObjectURL(objectUrl)},
 setTimeout:(callback,delay)=>window.setTimeout(callback,delay),
 verifyArtifactDigest:(bytes,expected,subtle)=>{
  const verifier=window.Scan2CADDownloadIntegrity;
  if(!verifier)throw new Error('Artifact integrity verifier unavailable');
  return verifier.verifyArtifactDigest(bytes,expected,subtle);
 },
 getSubtleCrypto:()=>window.crypto?.subtle,
 translate:(key,values)=>t(key,values),
 friendlyErrorMessage:error=>errorCopy.friendlyErrorMessage(error)||'',
 report,
});

const dropzone = $('wizard-dropzone');
const wizardFileInput = $('wizard-file-input');

if (dropzone && wizardFileInput) {
 dropzone.onclick = () => wizardFileInput.click();
 dropzone.ondragover = (e) => { e.preventDefault(); dropzone.classList.add('dragover'); };
 dropzone.ondragleave = () => dropzone.classList.remove('dragover');
 dropzone.ondrop = (e) => {
  e.preventDefault();
  dropzone.classList.remove('dragover');
  const transfer=e.dataTransfer;
  if (transfer?.files.length) {
   uploadScanFiles(Array.from(transfer.files));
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

const uploadScanFile=createSingleScanUploadHandler({
 nextGeneration:()=>++savedProjectGeneration,currentGeneration:()=>savedProjectGeneration,
 currentProjectId:()=>state.project?.id||null,projectSelectionGeneration:()=>projectSelectionGeneration,
 currentAssetId:()=>state.asset?.asset_id||null,run,
 upload:(file,isCurrent,onProjectCreated)=>uploadScanFileData({
   api,file,currentProject:()=>state.project?{id:state.project.id,name:state.project.name,revision:state.project.revision}:null,
   isCurrent,projectName:fileName=>t("copy.project")+fileName.replace(/\.[^/.]+$/,''),
   applyCreatedProject:onProjectCreated,
   applyUploadedAsset:asset=>{updateRevision(asset.revision);selectAsset(asset);},
   hasReferencePhotoControl:()=>!!$('wizard-reference-photos'),refreshReferencePhotos:async()=>{await refreshReferencePhotos();},
   uploadComplete:()=>{if($('wizard-upload-bar')){$('wizard-upload-bar').value=100;bindText($('wizard-upload-percent'),()=>'100%');}},
   previewStarting:()=>report(()=>t("app.uploadScanFile.loading.the.3d.point.cloud.preview")),
   setPreview:preview=>window.scan2cadViewer?.setPreview(preview),
   previewFailed:error=>console.warn('Preview error:',error),
   invalidResponse:()=>localizedError(()=>t("app.uploadScanFile.the.server.returned.invalid.project.or.upload.receipt")),
  }),
 onProjectCreated:created=>{
  state.project=created;syncWorkspaceProjectVisibility(document,state.project,bindText,key=>t(key));const editorLink=document.querySelector('#studio-primary-nav a[href="#editor-panel"]');if(editorLink instanceof HTMLAnchorElement)editorLink.click();
  projectSelectionGeneration++;updateRevision(created.revision);
  bindText($('project'),()=>t("copy.revision.c782b8",{p1:created.name,p2:created.revision}));
 },
 start:(file,generation)=>{
  report(()=>t("app.uploadScanFile.starting.upload.of",{p1:file.name}));
  if ($('wizard-upload-progress')) {
   showScanUploadProgress(generation);
   bindText($('wizard-upload-filename'),()=>t("app.uploadScanFile.uploading.kb",{p1:file.name,p2:(file.size / 1024).toFixed(1)}));
   $('wizard-upload-bar').removeAttribute('value');
   bindText($('wizard-upload-percent'),()=>t("app.uploadScanFile.transferring"));
  }
 },
 render:(file,result)=>{
  const {asset,metadataScaleDetected,previewBounds,previewUnits}=result;
  const extentsStr=()=>previewBounds
   ?previewBounds.map(value=>value.toLocaleString(getIntlLocale(),{minimumFractionDigits:1,maximumFractionDigits:1})).join(' × ')+(previewUnits==='mm'?' mm':t('copy.source.units'))
   :'—';
  if($('wizard-stat-name'))bindText($('wizard-stat-name'),()=>t("copy.scan.e99d13",{p1:file.name}));
  if($('wizard-stat-details')){
    const unitMetadata=asset['unit_metadata'];
    const unit=unitMetadata!==null&&typeof unitMetadata==='object'&&'unit' in unitMetadata?unitMetadata['unit']:null;
    const unitEvidence=()=>metadataScaleDetected&&typeof unit==='string'?t("app.uploadScanFile.units.declared.in.the.file.header",{p1:unit}):'';
   bindText($('wizard-stat-details'),()=>t("copy.approximate.size",{p1:extentsStr(),p2:unitEvidence()}));
  }
  setWizardStep(2);
  if(metadataScaleDetected){report(()=>t('workflow.scaleSaved'));updateWizardRunAvailability();setWizardStep(3)}
  else report(()=>t(previewBounds?'workflow.scanReady':'workflow.previewUnavailable'));
 },
 clear:clearScanUploadProgress,
});
const renderMultiscanReview=createMultiscanReviewRenderer({
 document,element:id=>$(id),intlLocale:getIntlLocale,setWizardStep,
 current:()=>state.multiscan||null,setCurrent:review=>{state.multiscan=review;},
 setPreview:preview=>window.scan2cadViewer?.setPreview(preview),backendDetails,
 report:render=>report(render),
});
const multiscanReviewActions=createMultiscanReviewActions({
 current:()=>state.multiscan||null,projectId:()=>state.project?.id||null,
 projectSelectionGeneration:()=>projectSelectionGeneration,revision,api,updateRevision,renderAssets,
 selectAsset:asset=>{$('asset-list').value=asset['asset_id'];selectAsset(asset);},
 setPreview:preview=>window.scan2cadViewer?.setPreview(preview),
 setReviewVisible:visible=>{$('wizard-multiscan-review').hidden=!visible;},
 setCurrent:review=>{state.multiscan=review;},clearViewer:()=>window.scan2cadViewer?.clear(),setWizardStep,
 readiness:confirmedMultiscanCandidateReadiness,resolveAsset:resolveConfirmedMultiscanAsset,
 localizedError,translate:key=>t(key),report:render=>report(render),run,
});

/** @param {readonly File[]} files */
function uploadScanFiles(files: readonly File[]) {
 if (files.length > 1) return uploadMultipleScans(files);
 if (files.length === 1) {const file=files[0];if(file)return uploadScanFile(file);}
}

/** @param {Parameters<typeof refreshPendingMultiscanReviewModule>[1]} current @param {string} projectId */
function refreshPendingMultiscanReview(current: Parameters<typeof refreshPendingMultiscanReviewModule>[1],projectId: string){
 return refreshPendingMultiscanReviewModule({api,renderReview:renderMultiscanReview},current,projectId);
}
/** @param {string} assetId */
function resetMultiscanSource(assetId: string){
 return resetMultiscanSourceModule({api,renderReview:renderMultiscanReview,updateRevision},
  state.multiscan,state.project?.id??null,assetId,revision());
}

document.addEventListener('click',event=>{
 if(!(event.target instanceof HTMLElement))return;
 const reset=event.target.closest('[data-reset-multiscan-asset]');
 const assetId=reset instanceof HTMLElement?reset.dataset['resetMultiscanAsset']:undefined;
 if(assetId)run(()=>resetMultiscanSource(assetId));
});

if($('wizard-multiscan-preview-toggle'))$('wizard-multiscan-preview-toggle').onclick=()=>{
 const current=state.multiscan;if(!current)return;
 current['showingBaseline']=!current['showingBaseline'];
 window.scan2cadViewer?.setPreview(current['showingBaseline']?current['baselinePreview']:current['proposal']['preview']);
 bindText($('wizard-multiscan-preview-toggle'),()=>current['showingBaseline']
  ?t("app.module.show.the.adjusted.position"):t("app.renderMultiscanReview.compare.with.the.previous.position"));
};

const multiscanAdjustmentAction=createMultiscanAdjustmentAction({
 current:()=>state.multiscan||null,projectId:()=>state.project?.id||null,revision,api,updateRevision,
 adjustmentControls:()=>Array.from($('wizard-multiscan-adjust-controls').querySelectorAll('fieldset')),
 applyButton:()=>$('wizard-multiscan-adjust-apply'),disableConfirmation:()=>{$('wizard-multiscan-confirm').disabled=true;},
 refreshPendingReview:refreshPendingMultiscanReview,renderReview:renderMultiscanReview,
 localizedError,translate:key=>t(key),report:render=>report(render),
});
if($('wizard-multiscan-adjust-apply'))$('wizard-multiscan-adjust-apply').onclick=()=>run(multiscanAdjustmentAction);
const multipleScanUploader=createMultiscanUploader({
 api,element:id=>$(id),bindText,translateOption:translatedOption,
 getProject:()=>state.project,setProject:project=>{state.project=project;},
 projectSelectionGeneration:()=>projectSelectionGeneration,
 nextUploadGeneration:()=>++savedProjectGeneration,currentUploadGeneration:()=>savedProjectGeneration,
 revision,updateRevision,showProgress:showScanUploadProgress,clearProgress:clearScanUploadProgress,
 setPendingAssetIds:ids=>{state.pendingMultiscanAssetIds=ids;},
 setPendingCalibratedIds:ids=>{state.pendingMultiscanCalibratedIds=[...ids];},
 selectAsset,setWizardStep,updateWizardRunAvailability,
 setPreview:preview=>window.scan2cadViewer?.setPreview(preview),
 originalScanAssetIds,confirmedCommonScanScale,
 onProjectCreated:(project,revision)=>{
  syncWorkspaceProjectVisibility(document,project,bindText,key=>t(key));updateRevision(revision);
  bindText($('project'),()=>t('copy.revision.c782b8',{p1:project.name,p2:revision}));
 },report:render=>report(render),run,
});
/** @param {readonly File[]} files */
function uploadMultipleScans(files: readonly File[]){multipleScanUploader(files);}
if($('wizard-multiscan-confirm'))$('wizard-multiscan-confirm').onclick=()=>multiscanReviewActions.confirm();
if($('wizard-multiscan-cancel'))$('wizard-multiscan-cancel').onclick=()=>multiscanReviewActions.cancel();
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

const checkMultiscanCapability=createMultiscanCapabilityChecker({
 getVersion:()=>api('/version'),state,element:$,bindText,translate:key=>t(key),report,
 updateWizardRunAvailability,
});
checkMultiscanCapability();

if($('wizard-prepare-btn'))$('wizard-prepare-btn').onclick=()=>{
 const focusOrigin=document.activeElement,startStep=currentWizardStep;
 const projectId=state.project?.id,assetId=state.asset?.asset_id,generation=projectSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===generation&&state.asset?.asset_id===assetId;
 return run(async()=>{
  const flow=deriveWorkflowReadinessFromStudio(document,state);
  if(!flow.canPrepare)throw localizedError(()=>(t(flow.readinessReason||'workflow.needScale')));
  if(!projectId||!assetId||!isCurrent())return;
  const asset=state.asset;
  if(!asset)throw localizedError(()=>(t('workflow.needScan')));
  const pendingMultiscan=flow.multiple;
  const scale=asset.calibrated?null:Number(readStudioControlValue($('wizard-scale-input')));
  const reference=$('wizard-scale-reference')?.value.trim()||'';
  const sourceCoordinateUnit=()=>{
   const preset=document.querySelector('.scale-preset-btn[aria-pressed="true"]');
   const unit=preset instanceof HTMLElement?preset.dataset['unit']:undefined;
   return unit==='in'?'inch':unit==='mm'||unit==='cm'||unit==='m'?unit:'unknown';
  };
  state.workflowBusy=true;renderWorkflowState();
  try{
  if(pendingMultiscan){
   const pendingAssetIds=state.pendingMultiscanAssetIds;
   if(!pendingAssetIds)throw localizedError(()=>(t('workflow.needScan')));
   const calibrated=new Set(state.pendingMultiscanCalibratedIds||[]);
   if(asset.calibrated&&!calibrated.has(asset.asset_id)){
    calibrated.add(asset.asset_id);state.pendingMultiscanCalibratedIds=[...calibrated];
   }
   if(!asset.calibrated&&!calibrated.has(asset.asset_id)){
    const response=await api(`/projects/${projectId}/calibrate`,'POST',{
     expected_revision:revision(),asset_id:asset.asset_id,
     scale_mm_per_source_unit:scale,reference_id:reference,user_confirmed:true,
     source_coordinate_unit:sourceCoordinateUnit(),
    });
    if(!isCurrent())return;
    const result=response&&typeof response==='object'&&!Array.isArray(response)
     ?(response as Record<string, unknown>)['revision']:undefined;
    if(typeof result!=='number'||!Number.isInteger(result))throw localizedError(()=>(t("app.module.scale.could.not.be.saved.original.scans.are")));
    updateRevision(result);calibrated.add(asset.asset_id);state.pendingMultiscanCalibratedIds=[...calibrated];asset.calibrated=true;
   }
   const remaining=pendingAssetIds.filter(pendingId=>!calibrated.has(pendingId));
   if(remaining.length){
    const assets=parseProjectAssets(await api(`/projects/${projectId}/assets`));
    if(!isCurrent())return;
    const next=assets.find(/** @param {Parameters<typeof selectAssetInStudio>[0]} asset */ asset=>asset.asset_id===remaining[0]);
    if(next){$('asset-list').value=next.asset_id;selectAsset(next);}
    report(()=>t("app.module.of.scans.are.calibrated.select.each.remaining.scan",{p1:pendingAssetIds.length-remaining.length,p2:pendingAssetIds.length}));
    return;
   }
   report(()=>t("app.module.all.scans.have.individual.calibration.calculating.overlap",{p1:pendingAssetIds.length}));
   const proposalValue=await api(`/projects/${projectId}/multiscan/propose`,'POST',{
    expected_revision:revision(),asset_ids:[...pendingAssetIds],
   });
   if(!isCurrent())return;
   if(!proposalValue||typeof proposalValue!=='object'||Array.isArray(proposalValue))throw localizedError(()=>(t('backend.multiscan.fallback')));
   const proposal=proposalValue as Record<string, unknown>;
   const proposalRevision=proposal['revision'];
   if(typeof proposalRevision==='number'&&Number.isInteger(proposalRevision))updateRevision(proposalRevision);
   if(proposal['status']!=='REVIEW_REQUIRED'){
    const reasons={get CALIBRATION_MISSING(){return t("app.module.each.scan.needs.its.own.confirmed.calibration")},
     get SCALE_CONFLICT(){return t("app.module.scans.have.different.scales")},get AMBIGUOUS_ALIGNMENT(){return t("app.module.this.shape.cannot.be.aligned.automatically.with.sufficient")},
     get LOW_OVERLAP(){return t("app.module.the.scans.do.not.share.enough.geometry")},get INSUFFICIENT_GEOMETRY(){return t("app.module.a.scan.contains.too.little.geometry")}};
    const reason=proposal['reason'];
    const message=reason==='CALIBRATION_MISSING'||reason==='SCALE_CONFLICT'||reason==='AMBIGUOUS_ALIGNMENT'
     ||reason==='LOW_OVERLAP'||reason==='INSUFFICIENT_GEOMETRY'?reasons[reason]:t('backend.multiscan.fallback');
    throw localizedError(()=>message);
   }
   setWizardStep(1);
   renderMultiscanReview({...proposal,workflow_id:proposal['workflow_id']||proposal['id']});
   return;
  }

   if(!asset.calibrated){
    report(()=>t('workflow.scaleSaving'));
    const response=await api(`/projects/${projectId}/calibrate`,'POST',{
     expected_revision:revision(),asset_id:asset.asset_id,scale_mm_per_source_unit:scale,
     reference_id:reference,user_confirmed:true,
     source_coordinate_unit:sourceCoordinateUnit(),
    });
    if(!isCurrent())return;
    const result=response&&typeof response==='object'&&!Array.isArray(response)
     ?(response as Record<string, unknown>)['revision']:undefined;
    if(typeof result!=='number'||!Number.isInteger(result))throw localizedError(()=>(t('workflow.failure')));
    updateRevision(result);invalidateSymmetryForCalibration(asset.asset_id);
    asset.calibrated=true;asset.scale_mm_per_source_unit=scale;
   }
   if(!isCurrent())return;
   setWizardStep(3);report(()=>t('workflow.scaleSaved'));
  }finally{
   if(state.project?.id===projectId&&projectSelectionGeneration===generation){
    state.workflowBusy=false;updateWizardRunAvailability();
    if(document.body.dataset['studioView']==='workspace'&&
      (focusOrigin===$('wizard-prepare-btn')||focusOrigin===$('workflow-next-action'))&&
      (document.activeElement===document.body||document.activeElement===focusOrigin)){
     const target=currentWizardStep!==startStep?$('workflow-stage-title'):focusOrigin;
     if(target instanceof HTMLElement)target.focus({preventScroll:true});
    }
   }
  }
 },isCurrent);
};

if($('wizard-run-btn'))$('wizard-run-btn').onclick=()=>{
 const projectId=state.project?.id,assetId=state.asset?.asset_id,generation=projectSelectionGeneration;
 const isCurrent=()=>state.project?.id===projectId&&projectSelectionGeneration===generation&&state.asset?.asset_id===assetId;
 return run(async()=>{
  const flow=deriveWorkflowReadinessFromStudio(document,state);
  if(!flow.canBuild)throw localizedError(()=>(t(flow.readinessReason||'workflow.needScale')));
  state.reconstructionJob=null;state.reconstructionJobId=null;
  setWizardStep(3);reconstructionProgress.reset();
  report(()=>t('workflow.processing'));
  try{
   await startReconstructionJob({
    expected_revision:revision(),asset_id:assetId,user_confirmed:true,
    enable_design_intent:$('wizard-design-intent')?.checked||false,
   },()=>t('workflow.reviewHelp'));
  }catch(error){
   if(!isCurrent())return;
   const errorRecord=error!==null&&typeof error==='object'&&!Array.isArray(error)?error as Record<string, unknown>:{};
   const data=errorRecord['data'];
   const detail=data!==null&&typeof data==='object'&&!Array.isArray(data)?(data as Record<string, unknown>)['detail']:undefined;
   const getCurrentJob=()=>state.reconstructionJob;
   const currentJob=getCurrentJob();
   const observedFailure=currentJob?.status==='FAILED_TERMINAL';
   const job=observedFailure&&currentJob?currentJob:{status:'FAILED_TERMINAL',request_failure:true,error:detail&&typeof detail==='object'&&'code' in detail?detail:{code:'REQUEST_FAILED'}};
   if(!observedFailure)state.reconstructionJob=job;
   renderReconstructionProgress(job);
   setWizardStep(3);
   report(()=>observedFailure?t('workflow.originalScanSafe'):projectErrorMessage(error)+' '+t('workflow.originalScanSafe'),observedFailure?'info':'error');
  }
 },isCurrent);
};

/** @param {unknown} recDoc */
function setWizardResultCopy(recDoc: unknown){
 renderWizardResultCopy({element:id=>$(id),bindText,translate:(key,values)=>t(key,values),locale:getIntlLocale,
  candidateResultCopy:candidate=>errorCopy.candidateResultCopy(candidate)},recDoc);
}

const updateProExportHub=createProExportHubUpdater({
 element:id=>$(id),button:id=>{const button=$(id);return button instanceof HTMLButtonElement?button:null;},editor:()=>$('hub-code-editor'),
 projectId:()=>state.project?.id,candidateId:()=>state.candidate?.candidate_id,
 nextGeneration:()=>++exportHubGeneration,generation:()=>exportHubGeneration,
 scriptBuildPending:()=>scriptBuildPending,isOpenSurfaceCandidate,
 download:downloadFileFromUrl,fetch:(url,init)=>fetch(url,init),
 writeClipboard:text=>navigator.clipboard.writeText(text),setTimeout:(callback,delay)=>window.setTimeout(callback,delay),
 bindText,bindAttribute,translate:(key,values)=>t(key,values),report
});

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
  let candidateId=state.candidate?.candidate_id||null;
  let savedId: string | null = null;
  const stillSelected=()=>state.project?.id===projectId&&
   projectSelectionGeneration===projectGeneration&&candidateSelectionGeneration===candidateGeneration&&
   (state.candidate?.candidate_id||null)===candidateId;
  const reviewSavedResult=async()=>{
    if(!savedId)throw localizedError(()=>t('app.module.the.model.could.not.be.loaded.or.verified'));
   const doc=await readCandidateForReview(projectId,savedId);
   if(!stillSelected())return;
   const checked=errorCopy.savedCandidateValidation(doc);
   if(!checked||!['VALID','OPEN_SURFACE'].includes(checked['status']))throw localizedError(()=>t('app.module.the.model.could.not.be.verified.try.another'));
   candidateId=doc['candidate_id'];
   renderReviewedCandidate(doc,checked);
   if(review)review.hidden=true;
   await loadCandidatePreviews(doc,projectId,doc['candidate_id'],stillSelected);
   if(!stillSelected())return;
   if(status)bindText(status,()=>t('app.module.model.compiled.and.updated.in.the.3d.viewer',{p1:Math.round(doc['validation']?.volume_mm3||0)}));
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
     const res = readCandidateBuildReference(await api(`/projects/${projectId}/cad/compile-script`, 'POST', {
     script_code: scriptCode,
     expected_revision: expectedRevision,
     user_confirmed: true,
     }));
    if(!stillSelected())return;
    updateRevision(res.revision);
    savedId=res.candidate_id;
    await reviewSavedResult();
   } catch (err) {
    if(!stillSelected())return;
    if(savedId){offerSavedReview();return;}
     if(status)bindText(status,()=>errorCopy.friendlyErrorMessage(err)||t('copy.compilation.failed',{p1:err instanceof Error?err.message:String(err)}));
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

const editorCopyAction=createEditorCopyAction({
 editor:()=>studioValueControl($('hub-code-editor')),button:()=>$('hub-copy-editor-script'),
 writeText:text=>navigator.clipboard.writeText(text),bindText,translate:key=>t(key),report,
 errorMessage:projectErrorMessage,schedule:(callback,delayMs)=>{setTimeout(callback,delayMs);},
});
if ($('hub-copy-editor-script')) $('hub-copy-editor-script').onclick=()=>run(editorCopyAction);

const cadInspectionActions=createCadInspectionActions({
 projectId:()=>state.project?.id,api,editor:()=>studioValueControl($('hub-code-editor')),
 codeDetails:()=>{const element=$('hub-code-details');return element instanceof HTMLDetailsElement?element:null;},
 status:()=>$('hub-code-status'),sectionDetails:()=>{const element=$('hub-section-details');return element instanceof HTMLDetailsElement?element:null;},
 sectionPerimeter:()=>$('section-perimeter'),sectionEntities:()=>$('section-entities'),sectionCode:()=>studioValueControl($('section-sketch-code')),
 showSvg:svg=>{const wrap=$('section-svg-wrap');if(!wrap)return;const node=new DOMParser().parseFromString(svg,'image/svg+xml').documentElement;if(node)wrap.replaceChildren(node);},
 bindText,translate:(key,values)=>t(key,values),report,errorMessage:error=>projectErrorMessage(error),
});
if ($('hub-symmetry-detect')) $('hub-symmetry-detect').onclick=()=>run(cadInspectionActions.detectSymmetry);
if ($('hub-section-slice')) $('hub-section-slice').onclick=()=>run(cadInspectionActions.extractSection);

if ($('audio-sonification-toggle')) {
 const audioBtn = $('audio-sonification-toggle');
 audioBtn.disabled=true;
 bindAttribute(audioBtn,"title",()=>t("app.module.audio.inspection.will.be.available.when.a.valid"));
 bindText(audioBtn,()=>t("app.module.audio.inspection.unavailable"));
}

const viewportCanvas = $('scan-viewport');
if (viewportCanvas) {
  viewportCanvas.addEventListener('pointermove', () => {
  window.Scan2CADAuditoryInspection?.updateDeviation(null, 0.05);
 });
 viewportCanvas.addEventListener('pointerleave', () => {
  if (window.Scan2CADAuditoryInspection?.isActive()) {
   window.Scan2CADAuditoryInspection.updateDeviation(null, 0.05);
  }
 });
}

const wizardNewScan=createWizardNewScanAction({
 projectId:()=>state.project?.id,selectionGeneration:()=>projectSelectionGeneration,savedGeneration:()=>savedProjectGeneration,
 currentProjectId:()=>state.project?.id,setWizardStep,clearFile:()=>{const input=$('wizard-file-input');if(input instanceof HTMLInputElement)input.value='';},
 readAssets:projectId=>api(`/projects/${projectId}/assets`),
 setScans:assets=>{const scans=$('wizard-scan-select');if(!(scans instanceof HTMLSelectElement))return;scans.replaceChildren(new Option('Vyberte sken…',''));for(const asset of assets)scans.add(new Option(asset.original_name,asset.asset_id));},
 showSavedScans:visible=>{$('wizard-saved-scans').hidden=!visible;},disableOpenScan:()=>{$('wizard-open-scan').disabled=true;},
});
if ($('wizard-new-scan-btn')) $('wizard-new-scan-btn').onclick=()=>run(wizardNewScan);
if ($('wizard-inspect-cad-btn')) {
 $('wizard-inspect-cad-btn').onclick = () => {
  const canvas = $('scan-viewport');
  if (canvas) canvas.scrollIntoView({ behavior: 'smooth' });
 };
}


/* ========================================================
   LOKÁLNÍ AI CAD CO-PILOT & INTERAKTIVNÍ LADĚNÍ (RTX 5070 Ti)
   ======================================================== */
let pendingCopilotChange: PendingCopilotChange | null = null;
 const appendLocalizedCopilotMessage = createLocalizedCopilotMessageAppender({
  appendMessage: appendCopilotMessage, bindText, document,
 });
const showCopilotChangePreview = createCopilotChangePreviewRenderer({
 document, element: id => $(id), bindText, translate: (key,values) => t(key,values),
  formatValue: copilotDisplayValue, currentProjectId: () => state.project?.id ?? null,
 setPending: proposal => { pendingCopilotChange = proposal; },
});
const candidateAutotuneAction=createCandidateAutotuneAction({
 currentProjectId:()=>state.project?.id??null,selectedCandidateId:()=>$('candidate-list')?.value??null,
 currentCandidate:()=>state.candidate,projectGeneration:()=>projectSelectionGeneration,candidateGeneration:()=>candidateSelectionGeneration,
 revision,updateRevision,api,showChangePreview:showCopilotChangePreview,report,translate:(key,values)=>t(key,values),localizedError,
});
const copilotChangeActions = createCopilotChangeActions({
 getPending: () => pendingCopilotChange,
 setPending: proposal => { pendingCopilotChange = proposal; },
 currentProjectId: () => state.project?.id ?? null,
 projectGeneration: () => projectSelectionGeneration,
 candidateGeneration: () => candidateSelectionGeneration,
 run,
 get: path => api(path),
 post: (path, body) => api(path, 'POST', body),
 revision, updateRevision,
 readCandidateForReview,
 renderCandidate, setWizardResultCopy, renderWizardDownloads, setWizardStep,
 loadCandidatePreviews,
 refreshCandidates,
 element: id => $(id),
  button: id => { const element=$(id);return element instanceof HTMLButtonElement?element:null; },
 setStaleWarning: render => { bindText($('copilot-change-warning'), render); },
 selectedCandidateId: () => $('candidate-list')?.value ?? null,
 setSelectedCandidateId: candidateId => { $('candidate-list').value = candidateId; },
 setCopilotInput: value => { $('copilot-input').value = value ?? ''; },
 setProject: project => { state.project = project; },
 setCandidate: candidate => { state.candidate = candidate; },
 syncProjectVisibility: project => syncWorkspaceProjectVisibility(document, project, bindText, key => t(key)),
 report,
 translate: (key, values) => t(key, values),
 sendCopilotMessage: () => { void sendCopilotMessage(); },
});

const sendCopilotMessage=createCopilotMessageHandler({
 document,
 input:()=>{const input=$('copilot-input');return input instanceof HTMLInputElement?input:null;},
 history:()=>$('copilot-chat-history'),element:id=>$(id),
 currentProject:()=>state.project?{id:state.project.id}:null,
 currentCandidateId:()=>state.candidate?.candidate_id||$('candidate-list')?.value||null,
 projectSelectionGeneration:()=>projectSelectionGeneration,candidateSelectionGeneration:()=>candidateSelectionGeneration,
 revision,api:(path,method,body)=>api(path,method,body),run,
 appendMessage:appendLocalizedCopilotMessage,bindText,translate:(key,values)=>t(key,values),report,
 applyResponse:(response,message,projectId,isCurrent)=>applyCopilotResponse(response,message,{
  projectId,revision,current:isCurrent,currentCandidate:()=>state.candidate,setCandidate:candidate=>{state.candidate=candidate;},
  readCandidateForReview,
  api:path=>api(path),updateRevision,showChangePreview:showCopilotChangePreview,
   loadModelPreview:async(projectId,candidateId,current)=>{await loadModelPreview(projectId,candidateId,current);},renderWizardDownloads,
  setVolume:volume=>{if($('m-stat-volume'))bindText($('m-stat-volume'),()=>`${Math.round(volume).toLocaleString()} mm³`);},
  refreshCandidates,setSelectedCandidateId:candidateId=>{$('candidate-list').value=candidateId;},
  report:key=>report(()=>t(key)),
 }),
});

document.querySelectorAll('.copilot-quick-btn').forEach(element => {
 if (!(element instanceof HTMLButtonElement)) return;
 const btn=element;
 btn.onclick = () => {
  if ($('copilot-input')) {
   $('copilot-input').value = btn.dataset['prompt'] ?? '';
   sendCopilotMessage();
  }
 };
});

if ($('copilot-send-btn')) $('copilot-send-btn').onclick = sendCopilotMessage;
if ($('copilot-change-confirm')) $('copilot-change-confirm').onclick = copilotChangeActions.confirm;
if ($('copilot-change-reject')) $('copilot-change-reject').onclick = copilotChangeActions.reject;
if ($('copilot-change-refresh')) $('copilot-change-refresh').onclick = copilotChangeActions.refreshForRebase;
if ($('copilot-change-rebase')) $('copilot-change-rebase').onclick = copilotChangeActions.rebase;
if ($('copilot-input')) $('copilot-input').onkeydown = (e) => {
 if (e.key === 'Enter') sendCopilotMessage();
};

const cleanState: {axisOrigin: Scan2CADPoint3 | null; axisDirection: Scan2CADPoint3 | null; crossNormals: [Scan2CADPoint3, Scan2CADPoint3] | null; basePlanePoint: unknown; basePlaneNormal: unknown; exclusions: CleaningExclusion[]; axisDirty: boolean} = {axisOrigin:null,axisDirection:null,crossNormals:null,basePlanePoint:null,basePlaneNormal:null,exclusions:[],axisDirty:false};
function resetSymmetryMap(){
 resetSymmetryMapModule($('clean-symmetry-map-confirm'),window.scan2cadViewer);
}
/** @param {string | null} kind */
function configureSymmetryMapControls(kind: string | null){
 configureSymmetryMapControlsModule(kind,$('clean-symmetry-map-controls'),$('clean-symmetry-map-confirm'),window.scan2cadViewer);
}
function confirmSymmetryMap(){
 const control=$('clean-symmetry-map-confirm');
 if(!control.checked){resetSymmetryMap();return;}
 const workflow=state.cleanWorkflow,viewer=window.scan2cadViewer;
 const error=confirmSymmetryHeatmap(workflow,viewer,selectedCleaningExclusions(),{
  point:cleanState.basePlanePoint,normal:cleanState.basePlaneNormal,
 });
 if(error){
  control.checked=false;resetSymmetryMap();
  bindText($('clean-review'),()=>t(error));
 }
}
$('clean-symmetry-map-confirm')?.addEventListener('change',confirmSymmetryMap);
const cleanRegionController=createCleaningRegionState(50);
const cleanRegionState=cleanRegionController.state;
let cleanGeneration=0;
const cleanRegionHistory=createCleaningRegionHistoryActions({
 controller:cleanRegionController,incrementGeneration:()=>{cleanGeneration++;},
 cancelAreaSelection:()=>window.scan2cadViewer?.cancelAreaSelection(),
 cancelPointSelection:()=>window.scan2cadViewer?.cancelPointSelection(),
 invalidateReview:invalidateManualRegionReview,renderStrokes:renderCleaningRegionStrokes,
 clearHistorySelection:()=> $('clean-history')?.replaceChildren(translatedOption(()=>t("app.clearCleaningHistory.choose.a.proposal"),'')),
 reportFinished:()=>report(()=>t("app.module.marking.finished")),
});
function resetCleaningRegionsForAsset(){
 cleanRegionHistory.reset($('asset-list')?.value||'');
}
function rememberCleaningRegionStep(){
 cleanRegionHistory.remember($('asset-list')?.value||'');
}
function undoCleaningRegionStep(){
 cleanRegionHistory.undo($('asset-list')?.value||'');
}
if($('asset-list'))$('asset-list').addEventListener('change',resetCleaningRegionsForAsset);
function renderCleaningRegionStrokes(){
 renderCleaningRegionStrokesModule({
  document,list:$('clean-region-strokes'),status:$('clean-region-status'),undoButton:$('clean-region-undo'),state:cleanRegionState,
  outlierMode:$('cleaning-kind')?.value==='outlier',
  canUndo:cleanRegionController.canUndo($('asset-list')?.value||''),bindText,bindAttribute,
  translate:(key,values)=>t(key,values),formatVector:fmtCleanVector,
  removeStroke:(role,index)=>{resetCleaningRegionsForAsset();rememberCleaningRegionStep();cleanRegionState[role].splice(index,1);invalidateManualRegionReview();renderCleaningRegionStrokes()},
  setProposalPreview:points=>window.scan2cadViewer?.setProposalPreview(points),
  setProtectedRegions:regions=>window.scan2cadViewer?.setProtectedRegions(regions),
 });
}
function invalidateManualRegionReview({keepPicker=false}={}){
 invalidateManualRegionReviewModule({
  state,element:id=>$(id),bindText,translate:key=>t(key),viewer:()=>window.scan2cadViewer,
  incrementGeneration:()=>{cleanGeneration++;},invalidateCleaningReview,
 },{keepPicker});
}
function clearCleaningHistory(){
 cleanRegionHistory.clearAll();
}
function invalidateCleaningReview({keepPicker=false}={}){
 invalidateCleaningReviewModule({
  state,cleanState,element:id=>$(id),bindText,translate:key=>t(key),
  configureSymmetryMapControls,viewer:()=>window.scan2cadViewer,incrementGeneration:()=>{cleanGeneration++;},
 },{keepPicker});
}
/** @param {string} assetId */
function invalidateSymmetryForCalibration(assetId: string){
 invalidateSymmetryForCalibrationModule({
  state,invalidateCleaningReview,clearCleaningExclusions,
  showScaleChanged:()=>bindText($('clean-review'),()=>t("app.invalidateSymmetryForCalibration.scale.changed.create.a.new.proposal.and.mark")),
 },assetId);
}
function cleaningModeChanged(){
 updateCleaningMode({
  mode:$('cleaning-kind')?.value||'',calibrated:state.asset?.calibrated===true,element:id=>$(id),bindText,
  translate:key=>t(key),applyCoordinateSpace:applyCleaningCoordinateSpace,
  renderRegionStrokes:renderCleaningRegionStrokes,cleaningSymmetryChanged,
  clearAxisGizmo:()=>window.scan2cadViewer?.clearAxisGizmo(),
 });
}
function cleaningSymmetryChanged(){
 updateCleaningSymmetryControls({
  mode:$('clean-symmetry-mode')?.value||'',element:id=>$(id),bindText,translate:key=>t(key),
  updateAxisGizmoPreview,clearAxisGizmo:()=>window.scan2cadViewer?.clearAxisGizmo(),
 });
}
/** @param {unknown} vector */
function fmtCleanVector(vector: unknown){return formatCleanVector(vector,getIntlLocale,()=>t("app.fmtCleanVector.unknown"))}
/** @param {string} space */
function applyCleaningCoordinateSpace(space: string){
 const unit=()=>(cleaningUnits.coordinateUnitLabel(space));
 document.querySelectorAll('[data-clean-unit]').forEach(node=>bindText(node,()=>unit()));
 if($('clean-coordinate-space'))bindText($('clean-coordinate-space'),()=>space==='MM'
  ?t("app.applyCleaningCoordinateSpace.scale.confirmed.proposal.coordinates.are.in.millimeters")
  :t("app.applyCleaningCoordinateSpace.scale.is.not.confirmed.coordinates.use.scan.units"));
 return unit();
}
/** @param {Parameters<typeof renderAxisProposalModule>[1]} result */
function renderAxisProposal(result: Parameters<typeof renderAxisProposalModule>[1]){
 return renderAxisProposalModule({
  container:$('clean-sector-review'),createCard:()=>document.createElement('div'),bindText,
   translate:(key,values)=>t(key,values),element:id=>$(id),input:id=>requiredStudioInput(id),
  axisState:cleanState,applyCoordinateSpace:applyCleaningCoordinateSpace,
  coordinateUnitLabel:space=>cleaningUnits.coordinateUnitLabel(space),formatVector:fmtCleanVector,
  updateAxisGizmoPreview
 },result);
}
/** @param {Parameters<typeof renderCrossProposalModule>[1]} result */
function renderCrossProposal(result: Parameters<typeof renderCrossProposalModule>[1]){
 return renderCrossProposalModule({
  container:$('clean-sector-review'),createCard:()=>document.createElement('div'),bindText,
   translate:(key,values)=>t(key,values),element:id=>$(id),input:id=>requiredStudioInput(id),
  axisState:cleanState,applyCoordinateSpace:applyCleaningCoordinateSpace,
  coordinateUnitLabel:space=>cleaningUnits.coordinateUnitLabel(space),formatVector:fmtCleanVector,
  updateAxisGizmoPreview,createConsensus:()=>document.createElement('p'),appendText,
  setProposalPreview:(points,describe)=>window.scan2cadViewer?.setProposalPreview(points,describe)
 },result);
}
function renderCleaningReview(result: CleaningWorkflowResponse){
 const currentDetails=$('clean-backend-details');
 const details=currentDetails instanceof HTMLDetailsElement?currentDetails:document.createElement('details');
 if(details!==currentDetails){details.id='clean-backend-details';$('clean-review')?.after(details);}
 backendDetails(result,details);
 const consensusReview=$('clean-consensus-review');if(consensusReview)consensusReview.hidden=true;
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
 if(renderStatisticalOutlierReview(result,{
  element:id=>$(id),bindText,translate:(key,values)=>t(key,values),viewer:()=>window.scan2cadViewer,
 }))return;
 bindText($('clean-face-label'),()=>t("app.renderCleaningReview.create.a.candidate.from.the.displayed.face.proposal"));
 bindText($('clean-accept'),()=>t("app.renderCleaningReview.create.a.new.cad.candidate.and.verify.step"));
 if(result.status!=='REVIEW_REQUIRED'){
   if(renderLimitedCutPreview(result,{
    element:id=>$(id),bindText,translate:(key,values)=>t(key,values),locale:getIntlLocale,
    cleaningGuidance:()=>cleaningGuidance(result),viewer:()=>window.scan2cadViewer,
   }))return;
  window.scan2cadViewer?.clearProposalPreview();
  const failureSummary=renderCleaningFailureSummary(result,{
   element:id=>$(id),bindText,translate:(key,values)=>t(key,values),
   confidenceLabel:()=>(' '+errorCopy.cleaningScoreLabel(result.confidence)+'.'),viewer:()=>window.scan2cadViewer,
  });
  if(!failureSummary){
   const confidence=()=>(' '+errorCopy.cleaningScoreLabel(result.confidence)+'.');
    const guidance=()=>(['FOUR_SECTOR_IMBALANCE','ROTATIONAL_INTENT_UNCLEAR'].includes(result.reason??'')
    ?t("app.renderCleaningReview.if.this.shape.is.intentional.mark.it.as"):'');
   bindText($('clean-review'),()=>cleaningGuidance(result)+guidance()+confidence());
  }
  if(result.kind==='MIRROR_CROSS'&&result.cross){
   renderCrossProposal(result);
   $('clean-axis-controls').hidden=false;$('clean-adjust').hidden=!result.workflow_id;
  }else if(result.kind==='ROTATIONAL_AXIS'&&result.axis){
   renderAxisProposal(result);
   $('clean-axis-controls').hidden=false;$('clean-adjust').hidden=!result.workflow_id;
  }else if(result.kind==='MIRROR_PLANE'&&result.plane){
   const plane=result.plane;
   $('clean-axis-controls').hidden=true;$('clean-plane-controls').hidden=false;
   cleanState.basePlanePoint=plane.point;cleanState.basePlaneNormal=plane.normal;
   ['px','py','pz'].forEach((k,i)=>requiredStudioInput('clean-plane-'+k).value=String(plane.point[i]));
   ['nx','ny','nz'].forEach((k,i)=>requiredStudioInput('clean-plane-'+k).value=String(plane.normal[i]));
   $('clean-adjust').hidden=!result.workflow_id;
  }else $('clean-axis-controls').hidden=true;
  $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
  $('clean-adjust').hidden=!result.workflow_id||result.reason==='CALIBRATION_CHANGED';return;
 }
 const confidence=()=>(errorCopy.cleaningScoreLabel(result.confidence));
 const unknown=(result.unknown_regions||[]).length;
 const unknownBounds=()=>((Array.isArray(result['unknown_regions'])?result['unknown_regions']:[]).map(region=>{const bounds=region!==null&&typeof region==='object'&&!Array.isArray(region)?/** @type {Record<string, unknown>} */(region):{};return t("app.renderCleaningReview.to",{p1:fmtCleanVector(bounds['min']||[]),p2:fmtCleanVector(bounds['max']||[])});}).join('; ')||t("app.renderCleaningReview.unknown"));
 window.scan2cadViewer?.setUnknownRegions(result.unknown_regions||[]);
 window.scan2cadViewer?.setObservedOpenBoundaries(result.observed_open_boundaries||[]);
 if(result.kind==='MANUAL_FIXTURE_CUT'||result.kind==='MANUAL_FIXTURE_REGION'){
  renderManualMeshReview(result,{
   element:id=>$(id),bindText,translate:(key,values)=>t(key,values),locale:getIntlLocale,
   confidenceLabel:confidence,updateManualCutGizmo,viewer:()=>window.scan2cadViewer,
  });
 }else if(result.kind==='FIXTURE_REMOVAL'){
  renderFixtureRemovalReview(result,{
   element:id=>$(id),bindText,appendText,translate:(key,values)=>t(key,values),
    confidenceLabel:confidence,unknownSummary:()=>String(unknown),
   fixtureMeshReviewLabel:mesh=>errorCopy.fixtureMeshReviewLabel(mesh),
   clearMaskControls:()=>$('clean-mask-controls').replaceChildren(),viewer:()=>window.scan2cadViewer,
  });
 }else if(result.kind==='MIRROR_CROSS'&&result.cross){
  renderMirrorCrossReview(result,{
   element:id=>$(id),bindText,translate:(key,values)=>t(key,values),locale:getIntlLocale,
   confidenceLabel:confidence,renderCrossProposal,viewer:()=>window.scan2cadViewer,
  });
 }else if(result.plane){
  renderMirrorPlaneReview(result,{
   element:id=>$(id),bindText,translate:(key,values)=>t(key,values),confidenceLabel:confidence,
   coordinateUnitLabel:()=>unit,locale:getIntlLocale,formatVector:fmtCleanVector,unknownSummary:unknownBounds,
   setBasePlane:(point,normal)=>{cleanState.basePlanePoint=point;cleanState.basePlaneNormal=normal;},
   setPlaneControl:(axis,value)=>{requiredStudioInput('clean-plane-'+axis).value=String(value);},viewer:()=>window.scan2cadViewer,
  });
 }else if(result.axis){
  renderRotationalAxisReview(result,{
   element:id=>$(id),bindText,appendText,translate:(key,values)=>t(key,values),
   confidenceLabel:confidence,coordinateUnitLabel:()=>unit,locale:getIntlLocale,
   formatVector:fmtCleanVector,unknownSummary:unknownBounds,renderAxisProposal,viewer:()=>window.scan2cadViewer,
  });
  } $('clean-mask-controls').hidden=true;
  $('clean-confirm-wrap').hidden=['MIRROR_CROSS','ROTATIONAL_AXIS'].includes(result.kind)&&!(result.mesh_review?.['status']==='REVIEW_REQUIRED'&&result.mesh_review?.['mask_sha256']&&result.mesh_review?.['after_preview']);$('clean-accept').disabled=true;
}
const cleaningGizmoController=createCleaningGizmoController({
 translate:(key,values)=>t(key,values),formatVector:vector=>fmtCleanVector(vector),
  getManualCut:()=>({active:$('cleaning-kind')?.value==='manual',fields:['px','py','pz','nx','ny','nz'].map(key=>requiredStudioInput('clean-cut-'+key).value.trim())}),
 clearAxisGizmo:()=>window.scan2cadViewer?.clearAxisGizmo(),
 setAxisGizmo:(spec,moved)=>window.scan2cadViewer?.setAxisGizmo(spec,moved),
 setManualCutOrigin:values=>['px','py','pz'].forEach((key,index)=>{requiredStudioInput('clean-cut-'+key).value=String(values[index]??0);}),
 markManualChanged:()=>markCleaningChanged(),updateManual:()=>updateManualCutGizmo(),
 getAxisEdit:()=>({
  base:cleanState.axisOrigin||null,direction:cleanState.axisDirection||null,normals:cleanState.crossNormals||null,
  mode:$('clean-symmetry-mode')?.value||'',translation:[
   Number(requiredStudioValueControl('clean-axis-tx').value||0),Number(requiredStudioValueControl('clean-axis-ty').value||0),Number(requiredStudioValueControl('clean-axis-tz').value||0),
  ],rotation:[
   Number(requiredStudioInput('clean-axis-rx').value||0),Number(requiredStudioInput('clean-axis-ry').value||0),Number(requiredStudioInput('clean-axis-rz').value||0),
  ],gizmo:$('clean-axis-gizmo').value,
 }),
 rotateVector,
 setAxisTranslation:values=>['tx','ty','tz'].forEach((key,index)=>{requiredStudioValueControl('clean-axis-'+key).value=String(values[index]??0);}),
 markAxisChanged:()=>markAxisChanged(),bindAxisCenter:message=>bindText($('clean-axis-center'),message),
});
function updateManualCutGizmo(){
 cleaningGizmoController.updateManual();
}
function updateAxisGizmoPreview(){
 cleaningGizmoController.updateAxis();
}
function markCrossPreviewStale(){
 if(state.cleanWorkflow?.kind!=='MIRROR_CROSS')return;
 window.scan2cadViewer?.clearProposalPreview(()=>t("app.markCrossPreviewStale.the.cross.or.protected.region.changed.recalculate.the"));
 if($('clean-consensus-review'))bindText($('clean-consensus-review'),()=>t("app.markCrossPreviewStale.recalculate.the.comparison.after.changes"));
 bindText($('clean-review'),()=>t("app.markCrossPreviewStale.recalculate.the.proposal.after.changes"));
}
const cleaningReviewChangeActions=createCleaningReviewChangeActions({
 workflow:()=>state.cleanWorkflow?{kind:state.cleanWorkflow.kind}:null,
 resetSymmetryMap,incrementGeneration:()=>{cleanGeneration++;},markAxisDirty:()=>{cleanState.axisDirty=true;},
 clearConfirmation:()=>{$('clean-confirm').checked=false;$('clean-accept').disabled=true;},
 markCrossPreviewStale,
 clearManualCutPreview:()=>window.scan2cadViewer?.clearProposalPreview(()=>t("app.markCleaningChanged.the.boundary.changed.recalculate.the.proposal")),
 hideComparison:()=>{$('clean-comparison').hidden=true;},showAdjust:()=>{$('clean-adjust').hidden=false;},
 showReviewMessage:key=>bindText($('clean-review'),()=>t(key)),
});
function markAxisChanged(){cleaningReviewChangeActions.markAxisChanged()}
function selectedCleaningExclusions(){return selectedCleaningExclusionsModule(cleanState.exclusions)}
function renderCleaningExclusions(){
 return renderCleaningExclusionsModule({document,list:$('clean-exclusions-list'),summary:$('clean-exclusions'),
  bindText,bindAttribute,translate:(key,values)=>t(key,values),formatVector:fmtCleanVector,
  setProtectedRegions:regions=>window.scan2cadViewer?.setProtectedRegions?.(regions),markChanged:markCleaningChanged},cleanState.exclusions);
}
function clearCleaningExclusions(){cleanState.exclusions=[];renderCleaningExclusions()}
function markCleaningChanged(){cleaningReviewChangeActions.markCleaningChanged()}
if($('cleaning-kind'))$('cleaning-kind').onchange=()=>{invalidateCleaningReview();clearCleaningExclusions();cleaningModeChanged()};
const refreshCleaningHistory=createCleaningHistoryRefreshAction({
 projectId:()=>state.project?.id,generation:()=>cleanGeneration,
 requestWorkflows:projectId=>api(`/projects/${projectId}/workflows`),menu:()=>$('clean-history'),
 translate:key=>t(key),locale:getIntlLocale,translatedOption,report,
 missingProjectError:()=>localizedError(()=>(t("app.module.choose.a.project.first")))
});
if($('clean-history-refresh'))$('clean-history-refresh').onclick=()=>run(refreshCleaningHistory);
const loadCleaningWorkflow=createCleaningWorkflowLoader({
 projectId:()=>state.project?.id,generation:()=>cleanGeneration,
 invalidateReview:invalidateCleaningReview,clearExclusions:clearCleaningExclusions,
 readWorkflow:(projectId,workflowId)=>api(`/projects/${projectId}/scan-cleaning/${workflowId}`),
 refreshAssets:async()=>parseProjectAssets(await refreshAssets()),
 isOriginalRawAsset:isOriginalRawCleaningAsset,localizedError,translate:key=>t(key),
});
const restoreCleaningWorkflow=createCleaningWorkflowRestorer({
 loadPlan:loadCleaningWorkflow,projectMatches:projectId=>state.project?.id===projectId,generation:()=>cleanGeneration,
 selectAsset:(assetId,asset)=>{$('asset-list').value=assetId;selectAsset(asset);},resetRegions:resetCleaningRegionsForAsset,
 showAssetStatistics:asset=>{
  bindText($('wizard-stat-name'),()=>t("copy.scan")+asset.original_name);
  bindText($('wizard-stat-details'),()=>asset.source_kind==='DERIVED_CAD'?t("app.module.derived.model.in.mm.this.is.not.a"):asset.calibrated?t("app.selectAsset.scale.is.saved.in.the.project"):t("app.module.scale.is.not.confirmed.yet"));setWizardStep(2);
 },
 setCleaningMode:mode=>{$('cleaning-kind').value=mode;},
 setFixtureAssets:(assetId,fixtureAssetId)=>{$('clean-part').value=assetId;$('clean-fixture').value=String(fixtureAssetId||'');},
 setSymmetryMode:kind=>{$('clean-symmetry-mode').value=kind;},
 setAxisGizmo:gizmo=>{$('clean-axis-gizmo').value=gizmo;},
 cleaningModeChanged,
 restoreManualCut:payload=>{
  const point=Array.isArray(payload['plane_point'])?payload['plane_point']:[];
  const normal=Array.isArray(payload['plane_normal'])?payload['plane_normal']:[];
  ['px','py','pz'].forEach((key,i)=>requiredStudioInput('clean-cut-'+key).value=cleaningUnits.formatInputValue(point[i],3));
  ['nx','ny','nz'].forEach((key,i)=>requiredStudioInput('clean-cut-'+key).value=cleaningUnits.formatInputValue(normal[i],4));
  $('clean-cut-side').value=String(payload['removed_side']);$('clean-cut-margin').value=cleaningUnits.formatInputValue(payload['margin']??0,3);updateManualCutGizmo();
 },
 restoreManualRegions:payload=>{
  const parseStrokes=(value: unknown): CleaningRegionState['remove']=>{
   if(value===undefined)return [];
   const parsed=parseCleaningExclusions(value);
   if(!parsed)throw localizedError(()=>(t("app.openCleaningWorkflow.this.proposal.can.no.longer.be.opened.for")));
   return parsed.map(region=>({center:[...region.center] as [number,number,number],radius:region.radius}));
  };
  cleanRegionState.remove=parseStrokes(payload['remove_strokes']);
  cleanRegionState.keep=parseStrokes(payload['keep_strokes']);
  renderCleaningRegionStrokes();
 },
 setOutlierParameters:(neighbors,standardRatio)=>{$('clean-outlier-neighbors').value=String(neighbors);$('clean-outlier-ratio').value=String(standardRatio);},
 loadPreview:async(assetId,generation)=>Boolean(await loadAssetPreview(assetId,{cleaning:true,generation})),
 previewUnavailableError:()=>localizedError(()=>(t("app.openCleaningWorkflow.the.source.scan.s.3d.preview.is.unavailable"))),
 resume:(projectId,workflowId,expectedRevision)=>api(`/projects/${projectId}/scan-cleaning/${workflowId}/resume`,'POST',{expected_revision:expectedRevision}),
 mergeResume:mergeCleaningResumeResult,updateRevision,
 setExclusions:regions=>{cleanState.exclusions=regions.map(({center,radius})=>({center:[...center],radius}));},
 showRechecking:()=>{renderCleaningExclusions();bindText($('clean-review'),()=>t("app.openCleaningWorkflow.checking.the.proposal.against.the.current.scan.again"));},
 clearReviewConfirmation:()=>{$('clean-confirm-wrap').hidden=true;$('clean-confirm').checked=false;$('clean-confirm-faces').checked=false;$('clean-accept').disabled=true;},
 appendPreviewUnavailable:()=>appendText($('clean-review'),()=>t("app.openCleaningWorkflow.the.3d.preview.could.not.be.loaded.so")),
 renderReview:renderCleaningReview,updateManualCutGizmo,revision,
});
if($('clean-history-load'))$('clean-history-load').onclick=()=>run(()=>restoreCleaningWorkflow($('clean-history').value));
if($('clean-symmetry-mode'))$('clean-symmetry-mode').onchange=()=>{invalidateCleaningReview();cleaningSymmetryChanged()};
if($('clean-axis-gizmo'))$('clean-axis-gizmo').onchange=()=>{invalidateCleaningReview();cleaningSymmetryChanged()};
for(const id of ['clean-part','clean-fixture']){const element=$(id);if(element)element.onchange=()=>{invalidateCleaningReview();clearCleaningExclusions()};}
['px','py','pz','nx','ny','nz'].forEach(key=>$('clean-cut-'+key)?.addEventListener('input',()=>{markCleaningChanged();updateManualCutGizmo()}));
for(const id of ['clean-cut-side','clean-cut-margin'])$(id)?.addEventListener('change',()=>invalidateCleaningReview());
const suggestManualCut=createManualCutSuggestAction({
 projectId:()=>state.project?.id,assetId:()=>$('asset-list').value,revision,generation:()=>cleanGeneration,
 invalidateReview:invalidateCleaningReview,
 request:(projectId,assetId,expectedRevision)=>api(`/projects/${projectId}/scan-cleaning/manual-cut/suggest`,'POST',{
  asset_id:assetId,expected_revision:expectedRevision}),
 applySuggestion:(point,normal,side,margin)=>{
  ['px','py','pz'].forEach((key,index)=>requiredStudioInput('clean-cut-'+key).value=cleaningUnits.formatInputValue(point[index],3));
  ['nx','ny','nz'].forEach((key,index)=>requiredStudioInput('clean-cut-'+key).value=cleaningUnits.formatInputValue(normal[index],4));
  $('clean-cut-side').value=String(side);$('clean-cut-margin').value=cleaningUnits.formatInputValue(margin,3);
 },
 showGuidance:result=>bindText($('clean-review'),()=>cleaningGuidance(result,{boundary:true})),
 showComparing:()=>bindText($('clean-review'),()=>t("app.module.comparing.the.proposed.boundary.with.the.scan")),
 startProposal:()=>{$('clean-propose').click();},
 missingSelectionError:()=>localizedError(()=>(t("app.module.choose.a.project.and.part.scan.first"))),
 invalidSuggestionError:()=>localizedError(()=>(t('workflow.failure')))
});
if($('clean-cut-suggest'))$('clean-cut-suggest').onclick=()=>run(suggestManualCut);
const pickManualCutPoint=createManualCutPointPicker({
 projectId:()=>state.project?.id,assetId:()=>$('asset-list').value,generation:()=>cleanGeneration,
 loadPreview:(assetId,options)=>loadAssetPreview(assetId,options),
 startPointSelection:callback=>window.scan2cadViewer?.startPointSelection(point=>{callback(point);return true;})||false,
 setPoint:point=>{
  requiredStudioInput('clean-cut-px').value=point[0].toFixed(3);
  requiredStudioInput('clean-cut-py').value=point[1].toFixed(3);
  requiredStudioInput('clean-cut-pz').value=point[2].toFixed(3);
 },
 markChanged:markCleaningChanged,updateGizmo:updateManualCutGizmo,
 scrollToViewport:()=> $('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'}),
 missingAssetError:()=>localizedError(()=>(t("app.module.choose.the.part.scan.first"))),
 unavailablePreviewError:()=>localizedError(()=>(t("app.module.the.scan.preview.is.unavailable")))
});
if($('clean-cut-pick'))$('clean-cut-pick').onclick=()=>run(pickManualCutPoint);
['clean-axis-tx','clean-axis-ty','clean-axis-tz','clean-axis-rx','clean-axis-ry','clean-axis-rz']
 .forEach(id=>$(id)?.addEventListener('input',()=>{
  markAxisChanged();updateAxisGizmoPreview();
 }));
const addCleaningExclusion=createAddCleaningExclusion({
 fields:()=>['x','y','z','radius'].map(key=>requiredStudioInput('clean-ex-'+key).value.trim()),count:()=>cleanState.exclusions.length,
 add:exclusion=>cleanState.exclusions.push({center:[exclusion.center[0],exclusion.center[1],exclusion.center[2]],radius:exclusion.radius}),
 render:renderCleaningExclusions,markChanged:markCleaningChanged,
 invalidInputError:reason=>localizedError(()=>t(({empty:"app.module.enter.the.region.center.and.radius",invalid:"app.module.enter.the.center.and.a.positive.radius.in",limit:"app.module.you.can.add.up.to.32.regions"})[reason]))
});
if($('clean-add-exclusion'))$('clean-add-exclusion').onclick=()=>run(addCleaningExclusion);
const pickCleaningExclusion=createPickCleaningExclusion({
 workflow:()=>{
  const workflowId=state.cleanWorkflow?.['workflow_id'];
  return typeof workflowId==='string'?{workflow_id:workflowId}:null;
 },generation:()=>cleanGeneration,
 showBefore:()=>window.scan2cadViewer?.showFixtureComparison('before'),
 startPointSelection:callback=>window.scan2cadViewer?.startPointSelection(point=>{callback(point);return true;})||false,
  setCoordinate:(axis,value)=>{requiredStudioInput('clean-ex-'+axis).value=String(value);},
 showInstruction:()=>bindText($('clean-exclusions'),()=>t("app.module.center.selected.in.the.scan.check.it.enter")),
 focusRadius:()=> $('clean-ex-radius').focus(),reportStarted:()=>report(()=>t("app.module.click.a.scan.point.in.the.preview.to")),
 unavailableWorkflowError:()=>localizedError(()=>(t("app.module.preview.the.proposal.over.the.scan.first"))),
 unavailablePreviewError:()=>localizedError(()=>(t("app.module.load.the.scan.preview.first")))
});
if($('clean-pick-exclusion'))$('clean-pick-exclusion').onclick=()=>run(pickCleaningExclusion);
const pickCleaningRegion=createCleaningRegionBrushPicker({
 projectId:()=>state.project?.id,assetId:()=>$('asset-list').value,asset:()=>state.asset,
 isOriginalRaw:isOriginalRawCleaningAsset,cleaningKind:()=>$('cleaning-kind').value,
 radius:()=>Number($('clean-region-radius').value),generation:()=>cleanGeneration,
 resetRegions:resetCleaningRegionsForAsset,loadPreview:loadAssetPreview,
 startMultiPointSelection:callback=>window.scan2cadViewer?.startMultiPointSelection(callback)||false,
 role:()=>$('clean-region-role').value==='keep'?'keep':'remove',strokes:role=>cleanRegionState[role],
 rememberStep:rememberCleaningRegionStep,invalidateReview:options=>invalidateManualRegionReview(options),renderStrokes:renderCleaningRegionStrokes,
 showLimit:()=>bindText($('clean-region-status'),()=>t("app.module.you.can.mark.up.to.32.locations.of")),
 scrollToViewport:()=>$('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'}),
 reportStarted:()=>report(()=>t("app.module.click.to.mark.surface.locations.change.mode.to")),
 invalidInputError:reason=>localizedError(()=>t(({
  'project-asset':"app.module.choose.a.project.and.part.scan",
  original:"app.module.regions.can.only.be.marked.on.an.original",
  calibration:"app.module.confirm.the.selected.scan.s.scale.first",
  radius:"app.module.enter.a.positive.brush.radius",
 })[reason])),
 unavailablePreviewError:()=>localizedError(()=>(t("app.module.the.scan.preview.is.unavailable")))
});
if($('clean-region-pick'))$('clean-region-pick').onclick=()=>run(pickCleaningRegion);
const startCleaningAreaSelection=createCleaningAreaSelection({
 projectId:()=>state.project?.id||null,assetId:()=>$('asset-list').value,asset:()=>state.asset||null,
 isOriginalRawAsset:isOriginalRawCleaningAsset,cleaningKind:()=>$('cleaning-kind').value,
 radius:()=>Number($('clean-region-radius').value),generation:()=>cleanGeneration,
 resetRegions:resetCleaningRegionsForAsset,loadPreview:loadAssetPreview,
 role:()=>$('clean-region-role').value==='keep'?'keep':'remove',strokes:role=>cleanRegionState[role],
 startAreaSelection:(mode,callback,limit)=>window.scan2cadViewer?.startAreaSelection(mode,callback,limit)||false,
 rememberStep:rememberCleaningRegionStep,invalidateReview:invalidateManualRegionReview,renderStrokes:renderCleaningRegionStrokes,
 setStatus:render=>bindText($('clean-region-status'),render),localizedError,translate:(key,values)=>t(key,values),
 scrollToViewport:()=>$('scan-viewport').scrollIntoView({behavior:'smooth',block:'center'}),report,
});
if($('clean-region-rectangle'))$('clean-region-rectangle').onclick=()=>run(()=>startCleaningAreaSelection('rectangle'));
if($('clean-region-lasso'))$('clean-region-lasso').onclick=()=>run(()=>startCleaningAreaSelection('lasso'));
if($('clean-region-stop'))$('clean-region-stop').onclick=()=>cleanRegionHistory.stop();
if($('clean-region-undo'))$('clean-region-undo').onclick=undoCleaningRegionStep;
if($('clean-region-clear'))$('clean-region-clear').onclick=()=>cleanRegionHistory.clear(
 $('asset-list')?.value||'',()=>cleanRegionState.remove.length>0||cleanRegionState.keep.length>0,
 ()=>{cleanRegionState.remove=[];cleanRegionState.keep=[];}
);
if($('clean-clear-exclusions'))$('clean-clear-exclusions').onclick=()=>{clearCleaningExclusions();markCleaningChanged()};
if($('clean-show-before'))$('clean-show-before').onclick=()=>window.scan2cadViewer?.showFixtureComparison('before');
if($('clean-show-after'))$('clean-show-after').onclick=()=>window.scan2cadViewer?.showFixtureComparison('after');
if($('clean-confirm-faces'))$('clean-confirm-faces').onchange=()=>{
 $('clean-confirm').checked=false;$('clean-accept').disabled=true;
};
const uploadFixtureScan=createFixtureScanUpload({
 projectId:()=>state.project?.id,
 file:()=>{const input=$('clean-fixture-file');return input instanceof HTMLInputElement?input.files?.[0]||null:null;},
 revision,partId:()=>requiredStudioValueControl('clean-part').value,selectedAssetId:()=>requiredStudioValueControl('asset-list').value,
 upload:(path,body)=>api(path,'POST',body,true),updateRevision,refreshAssets:async()=>{await refreshAssets();},
 selectFixture:id=>{$('clean-fixture').value=id;},selectPart:id=>{$('clean-part').value=id;},selectAsset:id=>{$('asset-list').value=id;},
 reportSaved:()=>report(()=>t("app.module.stand.scan.saved.in.the.project.confirm.its")),
 missingInputError:()=>localizedError(()=>(t("copy.choose.a.stand.scan.and.project")))
});
if($('clean-fixture-upload'))$('clean-fixture-upload').onclick=()=>run(uploadFixtureScan);
if($('clean-propose'))$('clean-propose').onclick=()=>run(async()=>{
 if(!state.project)throw localizedError(()=>(t("app.module.choose.a.project.first")));
 const cleaningKind=$('cleaning-kind').value;
 if(cleaningKind==='region')resetCleaningRegionsForAsset();
 invalidateCleaningReview();
 const generation=cleanGeneration,projectId=state.project.id;
 if(cleaningKind==='outlier')resetCleaningRegionsForAsset();
 const input: CleaningProposalInput=cleaningKind==='outlier'?{
  projectId,expectedRevision:revision(),kind:'outlier',assetId:$('asset-list').value,
  neighbors:Number($('clean-outlier-neighbors').value),stdRatio:Number($('clean-outlier-ratio').value),protectedRegions:cleanRegionState.keep,
 }:cleaningKind==='manual'?{
  projectId,expectedRevision:revision(),kind:'manual',assetId:$('asset-list').value,
  fields:['px','py','pz','nx','ny','nz'].map(key=>requiredStudioInput('clean-cut-'+key).value.trim()),margin:Number(requiredStudioInput('clean-cut-margin').value),
  removedSide:Number(readStudioControlValue($('clean-cut-side'))),excludedRegions:selectedCleaningExclusions(),
 }:cleaningKind==='region'?{
  projectId,expectedRevision:revision(),kind:'region',assetId:$('asset-list').value,sourceAssetId:state.asset?.asset_id,
  originalRaw:isOriginalRawCleaningAsset(state.asset),sourceSha256:state.asset?.sha256||'',
  removeStrokes:cleanRegionState.remove,keepStrokes:cleanRegionState.keep,
 }:cleaningKind==='fixture'?{
  projectId,expectedRevision:revision(),kind:'fixture',partAssetId:$('clean-part').value,fixtureAssetId:$('clean-fixture').value,
  excludedRegions:selectedCleaningExclusions(),
 }:{
  projectId,expectedRevision:revision(),kind:'symmetry',assetId:$('asset-list').value,
  mode:$('clean-symmetry-mode').value,gizmo:$('clean-axis-gizmo').value,excludedRegions:selectedCleaningExclusions(),
 };
 const request=buildCleaningProposalRequest(input,key=>localizedError(()=>t(({
  'missing-asset':"app.module.choose.the.part.scan.first.959057",
  'outlier-parameters':"app.module.check.the.outlier.parameters",
  'select-boundary':"app.module.select.the.boundary.point.and.direction",
  'manual-cut-parameters':"app.module.check.the.point.direction.and.offset",
  'original-scan-required':"app.openCleaningWorkflow.regions.can.only.be.edited.on.an.original",
  'removal-location-required':"app.module.mark.at.least.one.location.for.removal",
  'two-different-scans':"app.module.choose.two.different.scans",
 })[key])));
 const result=parseCleaningWorkflowResponse(await api(request.path,'POST',request.payload),request.kind);
 if(!result)throw localizedError(()=>(t("app.module.proposal.stopped.the.result.has.not.been.verified")));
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
  const current=state.cleanWorkflow,workflowId=current?.['workflow_id'];
  if(!state.project||typeof workflowId!=='string'||!workflowId)throw localizedError(()=>(t("app.module.preview.the.proposal.first")));
  const generation=cleanGeneration,projectId=state.project.id;
  const common={projectId,workflowId,expectedRevision:revision(),excludedRegions:selectedCleaningExclusions()};
  const fields=['px','py','pz','nx','ny','nz'].map(key=>requiredStudioInput('clean-cut-'+key).value.trim());
  const planeFields=['px','py','pz','nx','ny','nz'].map(key=>String(Number(requiredStudioInput('clean-plane-'+key).value)));
  const rotation: Scan2CADPoint3=[Number(requiredStudioInput('clean-axis-rx').value)||0,Number(requiredStudioInput('clean-axis-ry').value)||0,Number(requiredStudioInput('clean-axis-rz').value)||0];
  const translation: Scan2CADPoint3=[Number(requiredStudioInput('clean-axis-tx').value||0),Number(requiredStudioInput('clean-axis-ty').value||0),Number(requiredStudioInput('clean-axis-tz').value||0)];
 const input: CleaningResumeInput = current.kind==='FIXTURE_REMOVAL'?{...common,kind:'FIXTURE_REMOVAL'}:
  current.kind==='MANUAL_FIXTURE_CUT'?{...common,kind:'MANUAL_FIXTURE_CUT',fields}:
  current.kind==='MANUAL_FIXTURE_REGION'?{...common,kind:'MANUAL_FIXTURE_REGION',removeStrokes:cleanRegionState.remove,keepStrokes:cleanRegionState.keep}:
  current.kind==='MIRROR_PLANE'?{...common,kind:'MIRROR_PLANE',fields:planeFields}:
   current.kind==='MIRROR_CROSS'?{...common,kind:'MIRROR_CROSS',axisOrigin:cleanState.axisOrigin??undefined,normals:cleanState.crossNormals??undefined,translation,rotation}:
   {...common,kind:'ROTATIONAL_AXIS',axisOrigin:cleanState.axisOrigin??undefined,axisDirection:cleanState.axisDirection??undefined,translation,rotation};
 const request=buildCleaningResumeRequest(input,key=>localizedError(()=>t(({
  'select-boundary':"app.module.select.the.boundary.point.and.direction",
  'cut-plane':"app.module.check.the.boundary.point.and.direction",
  'removal-location':"app.module.mark.at.least.one.location.for.removal",
  'plane-point-normal':"app.module.enter.a.plane.point.and.normal",
  'cross-unavailable':"app.module.the.cross.proposal.is.unavailable",
  'axis-unavailable':"app.module.the.axis.proposal.is.unavailable",
 })[key])),rotateVector);
  const result=parseCleaningWorkflowResponse(await api(request.path,'POST',request.payload),current.kind);
  if(!result)throw localizedError(()=>(t("app.module.proposal.stopped.the.result.has.not.been.verified")));
 if(state.project?.id!==projectId)return;
 if(result.revision!==undefined)updateRevision(result.revision);
 if(generation!==cleanGeneration)return;
 result.kind=current.kind;renderCleaningReview(result);
});
if($('clean-confirm'))$('clean-confirm').onchange=()=>{
 const workflow=state.cleanWorkflow;
  $('clean-accept').disabled=!canConfirmCleaning(workflow?{
   kind:workflow.kind,status:workflow.status,meshMaskSha256:typeof workflow.mesh_review?.['mask_sha256']==='string'?workflow.mesh_review['mask_sha256']:null,
 }:null,$('clean-confirm').checked,cleanState.axisDirty,$('clean-confirm-faces').checked);
};
const useCandidateForCleaning=createCleaningDerivedSourceAction({
 projectId:()=>state.project?.id,assetId:()=>state.asset?.asset_id,generation:()=>cleanGeneration,
  revision,api,updateRevision,localizedError,translate:key=>t(key),report,invalidateCleaningReview,
  refreshAssets:async()=>parseProjectAssets(await refreshAssets()),
 setAssetSelection:assetId=>{$('asset-list').value=assetId;},selectAsset,resetCleaningRegions:resetCleaningRegionsForAsset,
 showDerivedAsset:originalName=>{
  bindText($('wizard-stat-name'),()=>t('copy.model')+originalName);
  bindText($('wizard-stat-details'),()=>t('app.module.derived.model.in.mm.this.is.not.a'));
 },
 selectManualCleaning:()=>{$('cleaning-kind').value='manual';cleaningModeChanged();},
 openCleaningWorkflow:()=>{
  setWizardStep(2);$('scan-cleaning-panel').open=true;
  $('scan-cleaning-panel').scrollIntoView({behavior:'smooth',block:'start'});
 },
  setReviewMessage:render=>bindText($('clean-review'),render),
  loadAssetPreview:async(assetId,expectedGeneration)=>{await loadAssetPreview(assetId,{cleaning:true,generation:expectedGeneration});},
});if($('clean-accept'))$('clean-accept').onclick=()=>run(async()=>{
 const current=state.cleanWorkflow;
  const projectId=state.project?.id;
 const request=buildCleaningConfirmationRequest({
   projectId,expectedRevision:revision(),confirmed:$('clean-confirm').checked,axisDirty:cleanState.axisDirty,
  facesConfirmed:$('clean-confirm-faces').checked,
   workflow:current?{
    workflowId:typeof current['workflow_id']==='string'?current['workflow_id']:undefined,kind:current.kind,proposalSha256:typeof current['proposal_sha256']==='string'?current['proposal_sha256']:undefined,
    proposalRevision:typeof current['proposal_revision']==='number'?current['proposal_revision']:undefined,meshMaskSha256:typeof current.mesh_review?.['mask_sha256']==='string'?current.mesh_review['mask_sha256']:null,
  }:null,
 },key=>localizedError(()=>t(({
  'review-again':"app.module.review.and.preview.the.edited.proposal.again.first",
  'proposal-stale':"app.module.the.proposal.is.out.of.date.preview.and",
  'face-confirmation':"app.module.confirm.the.displayed.face.proposal.first",
 })[key])));
  const rawResult=await api(request.path,'POST',request.payload);
  const result=parseCleaningConfirmationResponse(rawResult);
  if(!result)throw localizedError(()=>(t("app.module.proposal.stopped.the.result.has.not.been.verified")));
  if(!current)throw localizedError(()=>(t("app.module.preview.the.proposal.first")));
  if(state.project?.id!==projectId)return;
 if(result.revision!==undefined)updateRevision(result.revision);
 if(current.kind==='STATISTICAL_OUTLIER_REMOVAL'){
  if(result.status!=='DERIVED_SOURCE_CREATED'){
   bindText($('clean-review'),()=>t("app.module.the.cleaned.scan.was.not.created.the.original",{p1:result.reason||result.status}));
   $('clean-confirm').checked=false;$('clean-accept').disabled=true;report(()=>$('clean-review').textContent);return;
  }
   const refreshedAssets=parseProjectAssets(await refreshAssets());
   if(state.project?.id!==projectId)return;
  const cleanedAsset=refreshedAssets.find(asset=>asset.asset_id===result.derived_asset_id);
  state.cleanWorkflow={...current,status:'CONFIRMED'};
  $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;$('clean-download').replaceChildren();
  bindText($('clean-review'),()=>t("app.module.new.cleaned.scan.saved.removed.points.the.original",{p1:cleanedAsset?.original_name||result.derived_asset_id,p2:result.removed_count}));
  report(()=>$('clean-review').textContent);return;
 }
 const outcome=errorCopy.cleaningConfirmationOutcome(result);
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
  if(valid&&step?.id&&projectId){const a=document.createElement('a');a.href=`/api/v1/projects/${projectId}/artifacts/${step.id}`;bindText(a,()=>isOpenSurfaceCandidate(result)?t("app.module.download.step.open.surface"):t("app.module.download.verified.step"));a.className='dl-card';$('clean-download').appendChild(a);await refreshCandidates();
  const candidateId=result.candidate_id;if(candidateId){const button=document.createElement('button');button.type='button';bindText(button,()=>t("app.module.continue.editing.this.model"));button.onclick=()=>run(()=>useCandidateForCleaning(candidateId));$('clean-download').appendChild(button)}
 }
 $('clean-confirm-wrap').hidden=true;$('clean-accept').disabled=true;
 report(()=>valid?t("app.module.new.cad.candidate.created.the.original.scan.and"):t("app.module.proposal.stopped.the.result.has.not.been.verified"));
});
cleaningModeChanged();renderCleaningExclusions();

export { renderCleaningReview, state };
