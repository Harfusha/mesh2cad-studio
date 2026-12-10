// Project browser and selected Scan2CAD workflow controls inside Quest PCVR.
// Uses existing authenticated local API; geometry is rendered exclusively in
// the independent inspection viewport, never in the camera/marker registration.
#nullable enable annotations

using System;
using System.Collections;
using System.Collections.Generic;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

namespace Scan2CAD.PCVR
{
    public sealed class QuestVrWorkspace : MonoBehaviour
    {
        [SerializeField] private QuestCaptureBridge bridge;
        [SerializeField] private QuestVrModelViewport viewport;
        [SerializeField] private QuestRealtimeStreamer realtime;
        [SerializeField] private QuestAlignmentControls physicalAlignment;
        [SerializeField] private QuestSourceScanOverlay physicalSource;
        [SerializeField] private Transform physicalCaptureRoot;
        [SerializeField] private bool startInInspectionMode = true;
        [SerializeField, Range(3f, 60f)] private float catalogRefreshSeconds = 12f;

        private static readonly int[] LodPresets = new int[] { 25000, 50000, 100000, 250000, 500000 };
        private int lodPresetIndex = 1;

        public int LodMaxPoints => LodPresets[lodPresetIndex];
        public string LodLabel => QuestUiText.T("point_budget", LodMaxPoints / 1000);

        public void CycleLod()
        {
            lodPresetIndex = (lodPresetIndex + 1) % LodPresets.Length;
            status = "LOD changed to " + LodLabel + ". Reloading model...";
            if (IsInspectionMode && ModelCount > 0 && !busy)
            {
                StartCoroutine(LoadSelectedModel());
            }
        }

        [Serializable] private sealed class ProjectItem
        {
            public string id, name, reconstruction_status;
            public int revision;
        }
        [Serializable] private sealed class ProjectCreateRequest { public string name; }
        private sealed class ProjectVisit
        {
            public string modelId, workflowId, reconstructionId, reconstructionAssetId, reconstructionStatus;
        }
        [Serializable] private sealed class ProjectChooser
        {
            public string schema, next_cursor;
            public ProjectItem[] projects;
            public bool truncated;
        }
        [Serializable] private sealed class SourceItem
        {
            public string asset_id, label, kind, sha256;
            public bool calibrated, quest_supplement;
        }
        [Serializable] private sealed class CandidateItem
        {
            public string candidate_id;
            public bool has_preview;
        }
        [Serializable] private sealed class ProposalItem
        {
            public string proposal_id, asset_id, sha256;
        }
        [Serializable] private sealed class ObservationItem
        {
            public string workflow_id, artifact_id, sha256;
            public int point_count;
            public bool accepted, adaptive_supplement;
        }
        [Serializable] private sealed class ObservationAcceptRequest
        {
            public const string ModelTypeQuestObservation = "QUEST_OBSERVATION";
            public int expected_revision;
            public string artifact_sha256;
            public bool user_confirmed = true;
            public bool risk_acknowledged = true;
        }
        [Serializable] private sealed class WorkflowItem
        {
            public string workflow_id, type, status, step, asset_id, result_candidate_id;
            public bool adaptive;
        }
        [Serializable] private sealed class Catalog
        {
            public string schema, project_id, project_name;
            public int revision, pending_questions;
            public SourceItem[] assets;
            public CandidateItem[] candidates;
            public ProposalItem[] proposals;
            public ObservationItem[] observations;
            public WorkflowItem[] workflows;
        }
        [Serializable] private sealed class AnalysisRequest
        {
            public int expected_revision;
            public string asset_id;
            public string family = "GENERAL_ARBITRARY";
        }

        [Serializable] private sealed class Preview
        {
            public string schema, status, model_type, model_id, frame_id, units;
            public float[] xyz_vertices, xyz_points;
            public int[] triangle_indices;
            public QuestVrModelViewport.FeatureFaceBinding[] display_face_bindings;
            public QuestCoverageData coverage_overlay;
            public int vertex_count, triangle_count, point_count, supplement_base_points;
            public bool geometry_changed, metrology_certified;
        }

        private Catalog catalog;
        private ProjectItem[] projects;
        private int selectedProjectIndex = -1;
        private bool loadingProjects, switchingProject;
        private readonly Dictionary<string, ProjectVisit> projectVisits = new Dictionary<string, ProjectVisit>();
        private int selectedModelIndex;
        private int selectedWorkflowIndex;
        private bool busy, runningCatalog;
        private bool foregroundCatalog, catalogRefreshQueued, modelReloadQueued;
        private UnityWebRequest catalogRequest;
        private Func<bool> localInteractionActive;
        private readonly QuestPreviewState previewState = new QuestPreviewState();
        private float nextRefresh;
        private string currentPreviewId = "";
        private string status = "Connecting to local Scan2CAD...";
        private float cancelArmedUntil;
        private string cancelArmedWorkflow;
        private string acceptArmedContext;
        private string selectCandidateAfterRefresh;
        private string selectAdaptiveAfterRefresh;
        private string selectWorkflowAfterRefresh;
        private QuestVrHudPointer uiPointer;
        private bool controllerModeSwitchEnabled;
        [Serializable] private sealed class SymmetryReply
        {
            public string model_id;
            public QuestVrModelViewport.SymmetryAxis[] axes;
        }
        [Serializable] private sealed class SymmetryEdit
        {
            public QuestVrModelViewport.SymmetryAxis axis;
            public bool save = true;
        }
        private QuestVrModelViewport.SymmetryAxis[] symmetryAxes;
        private QuestVrModelViewport.SymmetryAxis symmetryDraft;
        private int symmetryIndex, symmetryGeneration;
        private string symmetryStatus = "symmetry_loading";

        public void SetUiContext(QuestVrHudPointer pointer, bool allowCaptureSwitch)
        { uiPointer = pointer; controllerModeSwitchEnabled = allowCaptureSwitch; }
        public void BindInteractionState(Func<bool> active)
        {
            localInteractionActive = active;
            viewport?.BindToolInteraction(active);
        }

        public bool IsInspectionMode { get; private set; }
        internal Transform CaptureHead => physicalAlignment != null ? physicalAlignment.Head : null;
        public bool CanInspectSymmetry => IsInspectionMode && !IsBusy && HasSelectedPreview &&
            (HasSelectedSource || !string.IsNullOrEmpty(SelectedCandidateId));
        public bool SymmetryPending { get; private set; }
        public bool IsEditingSymmetry => symmetryDraft != null;
        public int SymmetryCount => symmetryAxes?.Length ?? 0;
        public string SymmetryLabel
        {
            get
            {
                if (SymmetryPending || SymmetryCount == 0 || symmetryStatus == "symmetry_failed")
                    return QuestUiText.T(symmetryStatus);
                if (IsEditingSymmetry) return QuestUiText.T("symmetry_edit_hint");
                var axis = symmetryAxes[symmetryIndex];
                return QuestUiText.T("symmetry_result", symmetryIndex + 1, SymmetryCount,
                    QuestUiText.T(axis.kind == "mirror" ? "symmetry_mirror" : "symmetry_rotation", axis.order),
                    Mathf.RoundToInt(axis.agreement * 100));
            }
        }

        public void CloseSymmetry()
        {
            symmetryGeneration++;
            symmetryAxes = null;
            symmetryDraft = null;
            symmetryIndex = 0;
            SymmetryPending = false;
            viewport?.ClearSymmetry();
        }

        public void DetectSymmetry()
        {
            if (!CanInspectSymmetry || SymmetryPending) return;
            CloseSymmetry();
            StartCoroutine(RequestSymmetry(null));
        }

        public void NextSymmetry()
        {
            if (SymmetryCount < 2 || IsEditingSymmetry || SymmetryPending) return;
            symmetryIndex = (symmetryIndex + 1) % SymmetryCount;
            viewport.ShowSymmetry(symmetryAxes[symmetryIndex]);
        }

        public void ToggleSymmetryEdit()
        {
            if (SymmetryCount == 0 || SymmetryPending) return;
            symmetryDraft = IsEditingSymmetry ? null : JsonUtility.FromJson<QuestVrModelViewport.SymmetryAxis>(
                JsonUtility.ToJson(symmetryAxes[symmetryIndex]));
            symmetryStatus = "symmetry_ready";
            viewport.ShowSymmetry(symmetryDraft ?? symmetryAxes[symmetryIndex]);
        }

        public void MoveSymmetry(Vector2 move, Vector2 tilt)
        {
            if (IsEditingSymmetry && !SymmetryPending && CanInspectSymmetry)
                viewport.MoveSymmetry(symmetryDraft, move, tilt, Time.unscaledDeltaTime);
        }

        public void SaveSymmetry()
        {
            if (CanInspectSymmetry && !SymmetryPending && IsEditingSymmetry)
                StartCoroutine(RequestSymmetry(new SymmetryEdit { axis = symmetryDraft }));
        }

        private IEnumerator RequestSymmetry(SymmetryEdit edit)
        {
            string project = bridge.ProjectId, model = SelectedIdentifier(), units = SelectedPreviewUnits;
            int generation = ++symmetryGeneration;
            string kind = HasSelectedSource ? "source" : "cad";
            string path = "/api/v1/projects/" + Uri.EscapeDataString(project) + "/quest/workspace/models/" +
                kind + "/" + Uri.EscapeDataString(model) + "/symmetry";
            SymmetryPending = true;
            symmetryStatus = edit == null ? "symmetry_loading" : "symmetry_saving";
            using var request = new UnityWebRequest(UriRoot() + path, UnityWebRequest.kHttpVerbPOST);
            request.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(edit == null ? "{}" : JsonUtility.ToJson(edit)));
            request.downloadHandler = new DownloadHandlerBuffer();
            request.SetRequestHeader("Content-Type", "application/json");
            Authorize(request);
            request.timeout = 20;
            yield return request.SendWebRequest();
            if (generation != symmetryGeneration) yield break;
            SymmetryPending = false;
            if (!IsInspectionMode || project != bridge.ProjectId || model != SelectedIdentifier() ||
                units != SelectedPreviewUnits || !HasSelectedPreview)
            {
                CloseSymmetry();
                yield break;
            }
            SymmetryReply response = null;
            if (request.result == UnityWebRequest.Result.Success)
            {
                try { response = JsonUtility.FromJson<SymmetryReply>(request.downloadHandler.text); }
                catch (ArgumentException) { }
            }
            if (response?.model_id != model || response.axes == null || (edit != null && response.axes.Length != 1))
            {
                symmetryStatus = "symmetry_failed";
                yield break;
            }
            if (edit == null) symmetryAxes = response.axes;
            else symmetryAxes[symmetryIndex] = response.axes[0];
            symmetryDraft = null;
            symmetryStatus = SymmetryCount == 0 ? "symmetry_empty" : "symmetry_ready";
            if (SymmetryCount != 0) viewport.ShowSymmetry(symmetryAxes[symmetryIndex]);
        }
        public event Action<bool> ModelSelectionChanging;
        public string Status => status;
        public string ProjectPickerStatus { get; private set; } = "";
        public bool OpensAtCompletedCandidate { get; private set; }
        public int ProjectCount => projects?.Length ?? 0;
        public int ActiveProjectIndex => selectedProjectIndex;
        public string ProjectIdAt(int index) => index >= 0 && index < ProjectCount ? projects[index].id : "";
        public string ProjectNameAt(int index) => index >= 0 && index < ProjectCount ? projects[index].name : "";
        public string ProjectStatusAt(int index)
        {
            if (index < 0 || index >= ProjectCount) return "";
            var item = projects[index];
            string state = item.reconstruction_status;
            if (catalog != null && catalog.project_id == item.id)
                state = Array.Find(catalog.workflows ?? Array.Empty<WorkflowItem>(),
                    x => x.type == "SMART_GPU_RECONSTRUCTION")?.status ?? state;
            if (string.IsNullOrEmpty(state)) return "";
            return state == "QUEUED" ? QuestUiText.T("reconstruction_background_queued") :
                QuestUiText.T(QuestGuidedWorkflow.JobStatusKey(state));
        }
        public string ProjectChoiceLabel
        {
            get
            {
                if (projects == null || projects.Length == 0)
                    return "No projects available";
                int at = selectedProjectIndex;
                if (at < 0 || at >= projects.Length) return QuestUiText.T("no_project");
                return (at + 1) + "/" + projects.Length + ": " + projects[at].name;
            }
        }
        public string DisplayProjectName => catalog == null ? QuestUiText.T("no_project") : catalog.project_name;
        public string ModelPositionLabel => ModelCount == 0 ? QuestUiText.T("no_model") :
            QuestUiText.T("model_position", selectedModelIndex + 1, ModelCount, QuestHudText.ShortLabel(SelectedModelLabel));
        public string SelectedModelDetails => SelectedModelLabel + "\n" + SelectedIdentifier() + "\n" + SelectedModelStatus;
        public int AvailableModelCount => ModelCount;
        public string ProjectLabel => catalog == null ? "No project" :
            catalog.project_name + " | revision " + catalog.revision;
        public string SelectedModelLabel
        {
            get
            {
                if (catalog == null || ModelCount == 0) return QuestUiText.T("no_model");
                int sourceCount = catalog.assets?.Length ?? 0;
                int candidateCount = catalog.candidates?.Length ?? 0;
                if (selectedModelIndex < sourceCount) return catalog.assets[selectedModelIndex].label;
                return selectedModelIndex < sourceCount + candidateCount
                    ? QuestUiText.T("model_version", selectedModelIndex - sourceCount + 1)
                    : QuestUiText.T(IsAdaptiveObservation ? "adaptive_proposal" : "unverified_observations");
            }
        }
        public string SelectedCandidateId
        {
            get
            {
                int sourceCount = catalog?.assets?.Length ?? 0;
                int index = selectedModelIndex - sourceCount;
                return catalog?.candidates != null && index >= 0 && index < catalog.candidates.Length
                    ? catalog.candidates[index].candidate_id : "";
            }
        }
        public string SelectedModelStatus => viewport == null ? "" :
            viewport.EvidenceStatus + " | " + viewport.DisplayBounds +
            " | visual zoom " + viewport.VisualZoom.ToString("0.##") + "×";
        public string SelectedWorkflowLabel
        {
            get
            {
                var workflows = catalog?.workflows;
                return workflows == null || workflows.Length == 0
                    ? "No workflows"
                    : workflows[Mathf.Clamp(selectedWorkflowIndex, 0, workflows.Length - 1)].type +
                      " / " + workflows[Mathf.Clamp(selectedWorkflowIndex, 0, workflows.Length - 1)].status;
            }
        }
        private WorkflowItem SelectedWorkflow => catalog?.workflows != null && catalog.workflows.Length > 0
            ? catalog.workflows[Mathf.Clamp(selectedWorkflowIndex, 0, catalog.workflows.Length - 1)] : null;
        public bool HasWorkflows => SelectedWorkflow != null;
        public bool HasMultipleWorkflows => (catalog?.workflows?.Length ?? 0) > 1;
        public string SelectedJobLabel
        {
            get
            {
                WorkflowItem? workflow = SelectedWorkflow;
                if (workflow == null) return QuestUiText.T("no_jobs");
                string? sourceName = Array.Find(catalog.assets ?? Array.Empty<SourceItem>(),
                    item => item.asset_id == workflow.asset_id)?.label;
                return QuestGuidedWorkflow.JobIdentityLabel(
                    workflow.type, workflow.status, sourceName, workflow.workflow_id);
            }
        }
        public bool IsJobCancellationArmed => SelectedWorkflow != null &&
            cancelArmedWorkflow == SelectedWorkflow.workflow_id && Time.unscaledTime <= cancelArmedUntil;
        public bool CanControlSelectedJob(string action) => IsInspectionMode && !IsBusy &&
            bridge != null && !bridge.IsGuidedOperationRunning && !Readiness.ReviewPending &&
            SelectedWorkflow != null && QuestGuidedWorkflow.CanControlJob(
                SelectedWorkflow.type, SelectedWorkflow.status, action, SelectedWorkflow.adaptive);
        public string? ModeChangeBlockedReason => QuestGuidedWorkflow.ModeBlockedReason(Readiness);
        public bool CanChangeMode => ModeChangeBlockedReason == null;
        private static bool IsUnfinishedReconstruction(string state) =>
            state is "QUEUED" or "RUNNING" or "PAUSE_REQUESTED" or "CANCEL_REQUESTED" or "PAUSED" or "INTERRUPTED";

        private string SelectedReconstructionStatus
        {
            get
            {
                if (!HasSelectedSource) return "";
                string asset = SelectedSourceId;
                var workflow = Array.Find(catalog.workflows ?? Array.Empty<WorkflowItem>(),
                    x => x.type == "SMART_GPU_RECONSTRUCTION" && x.asset_id == asset && IsUnfinishedReconstruction(x.status));
                if (workflow != null) return workflow.status;
                return projectVisits.TryGetValue(catalog.project_id, out var visit) && visit.reconstructionAssetId == asset
                    ? visit.reconstructionStatus : "";
            }
        }
        public bool IsSelectedScanReconstructing => IsUnfinishedReconstruction(SelectedReconstructionStatus);
        public string SelectedReconstructionLabel
        {
            get
            {
                string state = SelectedReconstructionStatus;
                if (!IsUnfinishedReconstruction(state)) return "";
                return state == "QUEUED" ? QuestUiText.T("reconstruction_background_queued") :
                    state == "RUNNING" ? QuestUiText.T("reconstruction_background_running") :
                    QuestUiText.T(QuestGuidedWorkflow.JobStatusKey(state));
            }
        }
        private ObservationItem SelectedObservation
        {
            get
            {
                int index = selectedModelIndex - (catalog?.assets?.Length ?? 0) - (catalog?.candidates?.Length ?? 0);
                return catalog?.observations != null && index >= 0 && index < catalog.observations.Length
                    ? catalog.observations[index] : null;
            }
        }
        private string ObservationReviewContext => SelectedObservation == null || catalog == null ? null :
            catalog.project_id + "|" + catalog.revision + "|" + SelectedObservation.workflow_id + "|" + SelectedObservation.sha256;
        public bool ObservationReviewPending => !string.IsNullOrEmpty(acceptArmedContext) &&
            acceptArmedContext == ObservationReviewContext && SelectedObservation != null && !SelectedObservation.accepted;
        public bool CanReviewObservation => IsInspectionMode && !IsBusy && bridge != null &&
            !bridge.IsGuidedOperationRunning && !bridge.HasPendingAnalysis && !bridge.HasPendingReview &&
            SelectedObservation != null && !SelectedObservation.accepted && SelectedObservation.point_count >= 10 &&
            !string.IsNullOrEmpty(SelectedObservation.sha256) && (!IsAdaptiveObservation || HasSelectedPreview);
        public bool IsAdaptiveObservation => SelectedObservation?.adaptive_supplement == true;
        public bool SelectedSourceIsSupplement => HasSelectedSource && catalog.assets[selectedModelIndex].quest_supplement;
        public void CancelObservationReview() { acceptArmedContext = null; }
        public int PendingQuestions => catalog?.pending_questions ?? 0;
        public int AnalysisProposalCount => catalog?.proposals?.Length ?? 0;
        public bool IsBusy => switchingProject || QuestWorkspaceRefresh.IsBlocking(busy, loadingProjects, runningCatalog, foregroundCatalog, catalogRefreshQueued);
        private bool HasActiveInteraction => (localInteractionActive != null && localInteractionActive()) ||
            (viewport != null && viewport.IsManipulating);
        private bool CanPollCatalog => IsInspectionMode && bridge != null && QuestWorkspaceRefresh.CanPoll(
            busy || bridge.IsGuidedOperationRunning, loadingProjects,
            bridge.HasPendingReview || bridge.HasPendingAnalysis || ObservationReviewPending, HasActiveInteraction,
            (realtime != null && realtime.IsSessionActive) || bridge.IsOfflineUploading || bridge.FrameCount > 0);
        private string SelectedPreviewUnits => HasSelectedSource && !SelectedSourceIsCalibrated ? "source_units" : "mm";
        private bool PreviewMatchesSelection => bridge != null &&
            previewState.Matches(bridge.ProjectId, SelectedIdentifier(), SelectedPreviewUnits);
        public bool IsPreviewLoading => PreviewMatchesSelection && previewState.Phase == QuestPreviewPhase.Loading;
        public bool HasPreviewFailure => PreviewMatchesSelection && previewState.Phase == QuestPreviewPhase.Failed;
        public bool HasSelectedPreview => PreviewMatchesSelection && previewState.Phase == QuestPreviewPhase.Ready;
        public bool HasProject => catalog != null && bridge != null && catalog.project_id == bridge.ProjectId;
        public bool HasModels => ModelCount > 0;
        public bool HasSelectedSource => catalog?.assets != null && selectedModelIndex >= 0 &&
            selectedModelIndex < catalog.assets.Length;
        public string SelectedSourceId => HasSelectedSource ? catalog.assets[selectedModelIndex].asset_id : "";
        public QuestWorkflowReadiness Readiness => new QuestWorkflowReadiness(
            HasProject, HasSelectedSource, !string.IsNullOrEmpty(SelectedCandidateId), SelectedSourceIsCalibrated,
            IsBusy || (bridge != null && bridge.IsGuidedOperationRunning),
            (realtime != null && realtime.IsSessionActive) ||
                (bridge != null && (bridge.IsOfflineUploading || bridge.FrameCount > 0)),
            ObservationReviewPending || (bridge != null && (bridge.HasPendingReview || bridge.HasPendingAnalysis)), IsInspectionMode);
        public QuestVrModelViewport Viewport => viewport;
        public bool SelectedSourceIsCalibrated =>
            catalog?.assets != null && selectedModelIndex >= 0 &&
            selectedModelIndex < catalog.assets.Length &&
            catalog.assets[selectedModelIndex].calibrated;

        public bool TryPickSelectedScanPoint(Ray ray, out string assetId,
            out int revision, out bool calibrated, out Vector3 scanPoint, out Vector3 worldPoint)
        {
            assetId = null;
            revision = -1;
            calibrated = false;
            scanPoint = Vector3.zero;
            worldPoint = Vector3.zero;
            int sourceCount = catalog?.assets?.Length ?? 0;
            if (!IsInspectionMode || busy || bridge == null || catalog == null ||
                catalog.project_id != bridge.ProjectId || catalog.revision != bridge.CurrentRevision ||
                selectedModelIndex < 0 || selectedModelIndex >= sourceCount ||
                (realtime != null && realtime.IsSessionActive) || bridge.IsOfflineUploading ||
                bridge.FrameCount != 0 || bridge.HasPendingReview) return false;

            SourceItem selected = catalog.assets[selectedModelIndex];
            string kind = (selected.kind ?? "").ToLowerInvariant();
            string expectedUnits = selected.calibrated ? "mm" : "source_units";
            if ((kind != "ply" && kind != "obj" && kind != "stl") ||
                currentPreviewId != selected.asset_id || viewport == null ||
                viewport.Units != expectedUnits ||
                !viewport.TryRaycastScanPoint(ray, out scanPoint, out worldPoint)) return false;

            assetId = selected.asset_id;
            revision = catalog.revision;
            calibrated = selected.calibrated;
            return true;
        }

        private IEnumerator Start()
        {
            IsInspectionMode = startInInspectionMode;
            ApplyMode();
            // The only mandatory local setting is the backend bearer secret.
            // The headset fetches a project picker, no manual IDs required.
            float started = Time.realtimeSinceStartup;
            while (bridge != null && string.IsNullOrEmpty(bridge.BearerToken) &&
                   Time.realtimeSinceStartup - started < 20f)
                yield return null;
            if (bridge == null || string.IsNullOrEmpty(bridge.BearerToken))
            {
                status = "Pair with your local Scan2CAD backend first.";
                yield break;
            }
            yield return FetchProjects(true);
            nextRefresh = Time.unscaledTime + catalogRefreshSeconds;
        }

        private void Update()
        {
            if (physicalAlignment != null)
                physicalAlignment.ToolOwnsInput = realtime != null && realtime.IsEditingCaptureRegion;
            bool pointingAtUi = uiPointer != null && uiPointer.IsPointingAtUI;
            if (!pointingAtUi && controllerModeSwitchEnabled && !IsInspectionMode && !HasActiveInteraction &&
                OVRInput.GetDown(OVRInput.Button.PrimaryThumbstick, OVRInput.Controller.RTouch))
                ToggleInspectionMode();
            if (IsInspectionMode && !pointingAtUi && !HasActiveInteraction)
            {
                if (OVRInput.GetDown(OVRInput.Button.DpadLeft))
                    PreviousModel();
                if (OVRInput.GetDown(OVRInput.Button.DpadRight))
                    NextModel();
                if (OVRInput.GetDown(OVRInput.Button.PrimaryThumbstick, OVRInput.Controller.LTouch))
                    ResetView();
            }
            if (catalog != null && !runningCatalog && CanPollCatalog && Time.unscaledTime > nextRefresh)
            {
                nextRefresh = Time.unscaledTime + catalogRefreshSeconds;
                StartCoroutine(FetchCatalog(false, false));
            }
        }

        private void ApplyMode()
        {
            if (physicalAlignment != null)
                physicalAlignment.enabled = !IsInspectionMode;
            if (physicalCaptureRoot != null)
                physicalCaptureRoot.gameObject.SetActive(
                    !IsInspectionMode &&
                    (realtime == null || !realtime.IsTrackingSuspended));
            if (viewport != null)
                viewport.SetInspectMode(IsInspectionMode);
        }

        public bool PhysicalPlacementReady => !IsInspectionMode && physicalAlignment != null && bridge != null &&
            physicalSource != null && !string.IsNullOrEmpty(physicalSource.LoadedSourceSha256) &&
            physicalSource.LoadedProjectId == bridge.ProjectId && physicalSource.LoadedAssetId == bridge.ScanAssetId;

        public bool PhysicalPlacementLocked => physicalAlignment != null && physicalAlignment.IsLocked;
        public bool PhysicalPlacementNeedsRefit => realtime != null && realtime.IsTrackingSuspended && !realtime.IsSessionActive;

        public bool LockPhysicalPlacement()
        {
            if (!PhysicalPlacementReady || PhysicalPlacementNeedsRefit) return false;
            physicalAlignment.LockPlacement();
            return true;
        }

        public void AdjustPhysicalPlacement()
        {
            if ((!PhysicalPlacementLocked && !PhysicalPlacementNeedsRefit) || !PhysicalPlacementReady || IsBusy ||
                bridge.FrameCount != 0 || bridge.IsOfflineUploading || (realtime != null && realtime.IsSessionActive)) return;
            realtime?.ResetPreview();
            realtime?.ReleaseTrackedPose();
            physicalAlignment.ReleasePlacement();
            ApplyMode();
        }

        public void ToggleInspectionMode()
        {
            string? blocked = ModeChangeBlockedReason;
            if (blocked != null) { status = QuestUiText.T(blocked); return; }
            if (!IsInspectionMode && realtime != null && realtime.IsSessionActive)
            {
                status = "Finish live capture before entering model inspection.";
                return;
            }
            if (!IsInspectionMode && bridge != null &&
                (bridge.IsOfflineUploading || bridge.FrameCount > 0))
            {
                status = "Upload the pending offline stereopairs before changing mode.";
                return;
            }
            if (IsInspectionMode)
            {
                var selected = SelectedSourceForCapture();
                if (selected == null)
                {
                    status = "Select a physically calibrated source scan before capture.";
                    return;
                }
                if (realtime != null && realtime.IsSessionActive)
                {
                    status = "Finish live capture before changing the source.";
                    return;
                }
                if (realtime != null) realtime.ResetPreview();
                bridge.SelectCaptureSource(selected.asset_id, catalog.revision);
                physicalAlignment?.ReleasePlacement();
                physicalSource?.LoadOriginalScan();
            }
            IsInspectionMode = !IsInspectionMode;
            ApplyMode();
            status = IsInspectionMode
                ? QuestUiText.T("model_grip_hint")
                : QuestUiText.T("capture_alignment_hint");
        }

        private SourceItem SelectedSourceForCapture()
        {
            if (catalog?.assets == null || catalog.assets.Length == 0) return null;
            if (selectedModelIndex < catalog.assets.Length)
            {
                var selected = catalog.assets[selectedModelIndex];
                if (selected.calibrated) return selected;
            }
            // Do not silently switch capture to a different object.
            return null;
        }

        private int ModelCount => (catalog?.assets?.Length ?? 0) +
            (catalog?.candidates?.Length ?? 0) +
            (catalog?.observations?.Length ?? 0);

        public void PreviousModel() => NavigateModel(-1);
        public void NextModel() => NavigateModel(1);

        private void NavigateModel(int delta)
        {
            if (!IsInspectionMode || IsBusy || ModelCount == 0 || ObservationReviewPending ||
                (bridge != null && (bridge.IsGuidedOperationRunning || bridge.HasPendingReview || bridge.HasPendingAnalysis))) return;
            ModelSelectionChanging?.Invoke(false);
            OpensAtCompletedCandidate = false;
            selectedModelIndex = (selectedModelIndex + delta + ModelCount) % ModelCount;
            StartCoroutine(LoadSelectedModel());
        }

        public void RefreshCatalog()
        {
            if (!busy && !switchingProject && !loadingProjects) StartCoroutine(FetchCatalog(true));
        }

        public void RetrySelectedPreview()
        {
            if (!IsBusy && IsInspectionMode && HasModels && !Readiness.ReviewPending && !Readiness.CapturePending)
                StartCoroutine(LoadSelectedModel());
        }

        private void ClearSelectedPreview()
        {
            currentPreviewId = "";
            previewState.Clear();
            viewport?.ClearPreview();
        }

        public void RefreshWorkspace() => RefreshCatalog();

        public void RefreshAndSelectCandidate(string candidateId)
        {
            if (string.IsNullOrEmpty(candidateId)) return;
            selectCandidateAfterRefresh = candidateId;
            if (!busy) StartCoroutine(FetchCatalog(true));
        }

        public bool CanChangeProject => !IsBusy && CanLeaveProject;

        internal void OpenAdaptiveReview(string project, string workflowId)
        {
            if (bridge == null || bridge.ProjectId != project || IsBusy || string.IsNullOrEmpty(workflowId)) return;
            if (!IsInspectionMode) ToggleInspectionMode();
            if (!IsInspectionMode) return;
            selectAdaptiveAfterRefresh = workflowId;
            StartCoroutine(FetchCatalog(false));
        }

        private bool CanLeaveProject => IsInspectionMode &&
            (realtime == null || !realtime.IsSessionActive) && bridge != null &&
            !string.IsNullOrEmpty(bridge.BearerToken) && !bridge.IsOfflineUploading && bridge.FrameCount == 0 &&
            !bridge.HasPendingReview && !bridge.HasPendingAnalysis && !bridge.IsGuidedOperationRunning && !ObservationReviewPending;

        public void RefreshProjects()
        {
            if (!CanChangeProject)
            {
                SetProjectNotice("project_switch_blocked");
                return;
            }
            StartCoroutine(FetchProjects(string.IsNullOrEmpty(bridge.ProjectId) || catalog == null));
        }

        public bool OpenProjectAt(int index)
        {
            if (!CanChangeProject || index < 0 || index >= ProjectCount)
            {
                SetProjectNotice("project_switch_blocked");
                return false;
            }
            if (catalog != null && catalog.project_id == projects[index].id) return true;
            StartCoroutine(OpenProject(projects[index]));
            return true;
        }

        private IEnumerator OpenProject(ProjectItem selected)
        {
            switchingProject = true;
            SetProjectNotice("project_loading", selected.name);
            try
            {
                if (runningCatalog)
                {
                    catalogRequest?.Abort();
                    while (runningCatalog) yield return null;
                }
                yield return FetchCatalog(true, true, selected);
            }
            finally { switchingProject = false; }
        }

        private bool CommitProject(ProjectItem selected, Catalog parsed)
        {
            if (!CanLeaveProject) { SetProjectNotice("project_switch_blocked"); return false; }
            if (catalog != null && catalog.project_id == bridge.ProjectId)
            {
                var previous = Visit(catalog.project_id);
                previous.modelId = SelectedIdentifier();
                previous.workflowId = SelectedWorkflow?.workflow_id;
            }
            try { bridge.SelectProject(selected.id, parsed.revision); }
            catch (Exception exception) when (exception is InvalidOperationException || exception is ArgumentException)
            {
                SetProjectNotice("project_open_error", selected.name);
                return false;
            }
            ModelSelectionChanging?.Invoke(false);
            selectCandidateAfterRefresh = null;
            selectAdaptiveAfterRefresh = null;
            selectWorkflowAfterRefresh = null;
            cancelArmedWorkflow = null;
            acceptArmedContext = null;
            selectedProjectIndex = Array.FindIndex(projects, p => p.id == selected.id);
            OpensAtCompletedCandidate = false;
            ProjectPickerStatus = "";
            if (realtime != null) realtime.ResetPreview();
            physicalSource?.LoadOriginalScan();
            catalog = null;
            selectedModelIndex = 0;
            selectedWorkflowIndex = 0;
            ClearSelectedPreview();
            return true;
        }

        private ProjectVisit Visit(string projectId)
        {
            if (!projectVisits.TryGetValue(projectId, out var visit)) projectVisits[projectId] = visit = new ProjectVisit();
            return visit;
        }

        public void TrackReconstruction(string requestedProject, string assetId, string jobId, string jobStatus)
        {
            var visit = Visit(requestedProject);
            visit.workflowId = visit.reconstructionId = jobId;
            visit.reconstructionAssetId = assetId;
            visit.reconstructionStatus = jobStatus;
            if (bridge.ProjectId == requestedProject)
            {
                selectWorkflowAfterRefresh = jobId;
                StartCoroutine(FetchCatalog(false));
            }
        }

        private static string CompletedReconstruction(Catalog current, ProjectVisit visit, string rememberedModel)
        {
            var tracked = string.IsNullOrEmpty(visit.reconstructionId) ? null :
                Array.Find(current.workflows, x => x.type == "SMART_GPU_RECONSTRUCTION" && x.workflow_id == visit.reconstructionId);
            if (tracked != null)
            {
                visit.reconstructionStatus = tracked.status;
                if (tracked.status != "COMPLETED") return null;
                if (!string.IsNullOrEmpty(rememberedModel) && rememberedModel != visit.reconstructionAssetId) return null;
            }
            else if (string.IsNullOrEmpty(rememberedModel))
            {
                tracked = Array.Find(current.workflows, x => x.type == "SMART_GPU_RECONSTRUCTION");
            }
            string candidate = tracked?.status == "COMPLETED" ? tracked.result_candidate_id : null;
            return !string.IsNullOrEmpty(candidate) && Array.Exists(current.candidates, x => x.candidate_id == candidate)
                ? candidate : null;
        }

        public bool CreateProject()
        {
            if (!CanChangeProject) { SetProjectNotice("project_switch_blocked"); return false; }
            StartCoroutine(CreateProjectRoutine());
            return true;
        }

        private IEnumerator CreateProjectRoutine()
        {
            ProjectItem created = null;
            loadingProjects = true;
            try
            {
                if (runningCatalog)
                {
                    catalogRequest?.Abort();
                    while (runningCatalog) yield return null;
                }
                var used = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var item in projects ?? Array.Empty<ProjectItem>()) used.Add(item.name);
                int number = 1;
                string name;
                do { name = QuestUiText.T("project_default_name", number++); } while (used.Contains(name));
                SetProjectNotice("project_loading", name);
                using (var request = new UnityWebRequest(UriRoot() + "/api/v1/projects", UnityWebRequest.kHttpVerbPOST))
                {
                    request.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(new ProjectCreateRequest { name = name })));
                    request.downloadHandler = new DownloadHandlerBuffer();
                    request.SetRequestHeader("Content-Type", "application/json");
                    request.timeout = 20;
                    Authorize(request);
                    yield return request.SendWebRequest();
                    if (request.result == UnityWebRequest.Result.Success)
                    {
                        try { created = JsonUtility.FromJson<ProjectItem>(request.downloadHandler.text); }
                        catch (ArgumentException) { }
                    }
                }
            }
            finally { loadingProjects = false; }

            if (created == null || string.IsNullOrEmpty(created.id) || created.revision < 0)
            {
                yield return FetchProjects(false);
                SetProjectNotice("project_creator_error");
                yield break;
            }
            var list = new List<ProjectItem>(projects ?? Array.Empty<ProjectItem>());
            list.RemoveAll(item => item.id == created.id);
            list.Insert(0, created);
            projects = list.ToArray();
            selectedProjectIndex = Array.FindIndex(projects, p => p.id == bridge.ProjectId);
            yield return OpenProject(created);
        }

        private void SetProjectNotice(string key, params object[] values) =>
            status = ProjectPickerStatus = QuestUiText.T(key, values);

        private IEnumerator FetchProjects(bool selectProject)
        {
            if (bridge == null || string.IsNullOrEmpty(bridge.BearerToken) ||
                loadingProjects || busy || foregroundCatalog)
                yield break;
            loadingProjects = true;
            try
            {
                // A user request takes priority over a read-only background poll.
                if (runningCatalog)
                {
                    catalogRequest?.Abort();
                    while (runningCatalog) yield return null;
                }

                var list = new List<ProjectItem>();
                var seenCursors = new HashSet<string>();
                var root = UriRoot() + "/api/v1/quest/projects";
                string cursor = null;
                bool truncated;
                do
                {
                    var url = cursor == null ? root : root + "?cursor=" + UnityWebRequest.EscapeURL(cursor);
                    using var request = UnityWebRequest.Get(url);
                    request.timeout = 30;
                    Authorize(request);
                    yield return request.SendWebRequest();
                    ProjectChooser response = null;
                    if (request.result == UnityWebRequest.Result.Success)
                    {
                        try { response = JsonUtility.FromJson<ProjectChooser>(request.downloadHandler.text); }
                        catch (ArgumentException) { }
                    }
                    if (response == null || response.schema != "scan2cad.vr.projects.v1" ||
                        response.projects == null || Array.Exists(response.projects, p => p == null || string.IsNullOrEmpty(p.id)))
                    {
                        SetProjectNotice("projects_load_error");
                        yield break;
                    }
                    cursor = response.next_cursor;
                    if (!string.IsNullOrEmpty(cursor) && !seenCursors.Add(cursor))
                    {
                        SetProjectNotice("projects_load_error");
                        yield break;
                    }
                    list.AddRange(response.projects);
                    truncated = response.truncated;
                } while (!string.IsNullOrEmpty(cursor));

                projects = list.ToArray();
                selectedProjectIndex = Array.FindIndex(projects, p => p.id == bridge.ProjectId);
                if (projects.Length == 0)
                {
                    SetProjectNotice("projects_empty");
                    yield break;
                }
                ProjectPickerStatus = "";
                if (selectProject)
                {
                    if (selectedProjectIndex < 0) yield return OpenProject(projects[0]);
                    else yield return FetchCatalog(true);
                }
                if (truncated)
                    ProjectPickerStatus = QuestUiText.T("project_list_truncated");
            }
            finally { loadingProjects = false; }
        }

        private IEnumerator FetchCatalog(bool loadModel, bool foreground = true, ProjectItem opening = null)
        {
            if (bridge == null || (opening == null && string.IsNullOrEmpty(bridge.ProjectId))) yield break;
            if (runningCatalog)
            {
                if (foreground)
                {
                    catalogRefreshQueued = true;
                    modelReloadQueued |= loadModel;
                    if (!foregroundCatalog) catalogRequest?.Abort();
                }
                yield break;
            }
            runningCatalog = true;
            foregroundCatalog = foreground;
            string originalProject = bridge.ProjectId;
            string requestedProject = opening != null ? opening.id : originalProject;
            string url = UriRoot() + "/api/v1/projects/" + Uri.EscapeDataString(requestedProject)
                + "/quest/workspace/catalog";
            string? desktopCandidate = opening == null ? bridge.DesktopCandidateId : null;
            string? modelHint = null;
            string? sourceHint = null;
            if (opening == null)
            {
                modelHint = desktopCandidate ?? selectCandidateAfterRefresh ?? SelectedCandidateId;
                sourceHint = HasSelectedSource ? SelectedSourceId : bridge.ScanAssetId;
            }
            else if (projectVisits.TryGetValue(requestedProject, out var previousVisit))
            {
                modelHint = sourceHint = previousVisit.modelId;
            }
            if (modelHint is { } model && QuestSessionBootstrap.IsPcvrIdentifier(model, "cad-"))
                url += "?candidate_id=" + UnityWebRequest.EscapeURL(model);
            if (sourceHint is { } source && QuestSessionBootstrap.IsPcvrIdentifier(source, "asset-"))
                url += (url.Contains('?') ? "&" : "?") + "asset_id=" + UnityWebRequest.EscapeURL(source);
            bool deferred = false;
            try
            {
                using (var request = UnityWebRequest.Get(url))
                {
                    catalogRequest = request;
                    request.timeout = 35;
                    Authorize(request);
                    yield return request.SendWebRequest();
                    // UI activity may begin while a quiet request is in flight. Do
                    // not mutate its selection/revision or interrupt its proposal.
                    if (originalProject != bridge.ProjectId || (!foreground && (!CanPollCatalog || catalogRefreshQueued)))
                    { deferred = true; yield break; }
                    if (request.result != UnityWebRequest.Result.Success)
                    {
                        if (opening != null) SetProjectNotice("project_open_error", opening.name);
                        else status = "Workspace catalog failed (HTTP " + request.responseCode + ")";
                        yield break;
                    }
                    Catalog parsed = null;
                    try { parsed = JsonUtility.FromJson<Catalog>(request.downloadHandler.text); }
                    catch (ArgumentException) { }
                    if (parsed != null && parsed.schema == "scan2cad.vr.catalog.v1" &&
                        parsed.project_id == requestedProject && parsed.revision >= (opening?.revision ?? 0) &&
                        parsed.assets != null && parsed.candidates != null &&
                        parsed.observations != null && parsed.workflows != null &&
                        parsed.proposals != null)
                    {
                        if (opening != null && !CommitProject(opening, parsed)) yield break;
                        int knownRevision = Math.Max(bridge.CurrentRevision, catalog?.revision ?? 0);
                        if (!QuestWorkspaceRefresh.CanAcceptCatalog(requestedProject, bridge.ProjectId,
                            parsed.revision, knownRevision, !busy && (foreground || CanPollCatalog)))
                        { deferred = true; yield break; }

                        string previouslySelected = SelectedIdentifier();
                        string previousWorkflow = selectWorkflowAfterRefresh ?? SelectedWorkflow?.workflow_id;
                        var visit = Visit(requestedProject);
                        string rememberedModel = opening != null ? visit.modelId : previouslySelected;
                        if (string.IsNullOrEmpty(rememberedModel))
                        {
                            var recent = Array.Find(parsed.workflows, x => x.type == "SMART_GPU_RECONSTRUCTION");
                            if (IsUnfinishedReconstruction(recent?.status)) rememberedModel = recent.asset_id;
                        }
                        if (opening != null || string.IsNullOrEmpty(previousWorkflow)) previousWorkflow = visit.workflowId;
                        var identifiers = new List<string>();
                        foreach (var item in parsed.assets) identifiers.Add(item.asset_id);
                        foreach (var item in parsed.candidates) identifiers.Add(item.candidate_id);
                        foreach (var item in parsed.observations) identifiers.Add(item.workflow_id);
                        string completedCandidate = CompletedReconstruction(parsed, visit, rememberedModel);
                        bool desktopCandidateMissing = desktopCandidate != null &&
                            !Array.Exists(parsed.candidates, item => item.candidate_id == desktopCandidate);
                        if (desktopCandidate != null) bridge.DesktopCandidateId = null;
                        var preferredCandidate = selectAdaptiveAfterRefresh ?? selectCandidateAfterRefresh ??
                            (desktopCandidateMissing ? null : desktopCandidate) ?? completedCandidate;
                        int nextModelIndex = QuestWorkspaceRefresh.ResolveSelection(identifiers,
                            rememberedModel, preferredCandidate, bridge.ScanAssetId);
                        string nextModelId = identifiers.Count == 0 ? "" : identifiers[nextModelIndex];
                        bool selectionChanged = nextModelId != previouslySelected;
                        bool preferredSelected = !string.IsNullOrEmpty(selectCandidateAfterRefresh) && nextModelId == selectCandidateAfterRefresh;
                        if (selectionChanged)
                        {
                            // CAD commit/undo/redo selects a known version in the
                            // same project; keep its reversible version history.
                            ModelSelectionChanging?.Invoke(preferredSelected);
                            ClearSelectedPreview();
                        }
                        catalog = parsed;
                        selectedModelIndex = nextModelIndex;
                        if (!string.IsNullOrEmpty(completedCandidate) && nextModelId == completedCandidate)
                            OpensAtCompletedCandidate = true;
                        int workflowIndex = Array.FindIndex(parsed.workflows, item => item.workflow_id == previousWorkflow);
                        selectedWorkflowIndex = Math.Max(0, workflowIndex);
                        if (workflowIndex >= 0 && previousWorkflow == selectWorkflowAfterRefresh)
                            selectWorkflowAfterRefresh = null;
                        visit.workflowId = SelectedWorkflow?.workflow_id;
                        visit.modelId = nextModelId;
                        selectAdaptiveAfterRefresh = null;
                        if (nextModelId == selectCandidateAfterRefresh) selectCandidateAfterRefresh = null;
                        // An interrupted WS session may have been flushed by
                        // the backend after the connection disappeared.
                        // When NO session or offline photos are in flight,
                        // refresh the client's monotonic revision from the
                        // authoritative project snapshot before next capture.
                        if (bridge != null && parsed.project_id == bridge.ProjectId &&
                            (realtime == null || !realtime.IsSessionActive) &&
                            !bridge.IsOfflineUploading && bridge.FrameCount == 0 &&
                            parsed.revision > bridge.CurrentRevision)
                            bridge.SetRealtimeRevision(parsed.revision);
                        status = "Loaded Scan2CAD project: " + ProjectLabel;
                        if (ModelCount == 0) ClearSelectedPreview();
                        else if (loadModel || selectionChanged || !PreviewMatchesSelection || previewState.Phase == QuestPreviewPhase.Empty)
                        {
                            // Geometry and identity move together, even when the
                            // selection changes during an automatic catalog refresh.
                            if (!selectionChanged) ModelSelectionChanging?.Invoke(PreviewMatchesSelection);
                            ClearSelectedPreview();
                            yield return LoadSelectedModel();
                        }
                        if (desktopCandidateMissing) SetProjectNotice("desktop_model_missing");
                    }
                    else if (opening != null) SetProjectNotice("project_open_error", opening.name);
                    else status = "Unexpected workspace catalog version";
                }
            }
            finally
            {
                catalogRequest = null;
                runningCatalog = false;
                foregroundCatalog = false;
                nextRefresh = Time.unscaledTime + (deferred ? 1f : catalogRefreshSeconds);
                if (catalogRefreshQueued)
                {
                    bool reloadModel = modelReloadQueued;
                    catalogRefreshQueued = modelReloadQueued = false;
                    StartCoroutine(FetchCatalog(reloadModel));
                }
            }
        }

        private string SelectedIdentifier()
        {
            if (catalog == null) return "";
            int sourceCount = catalog.assets?.Length ?? 0;
            if (selectedModelIndex < sourceCount)
                return catalog.assets[selectedModelIndex].asset_id;
            int candidateCount = catalog.candidates?.Length ?? 0;
            int candidateIndex = selectedModelIndex - sourceCount;
            if (catalog.candidates != null && candidateIndex >= 0 &&
                candidateIndex < candidateCount)
                return catalog.candidates[candidateIndex].candidate_id;
            int questIndex = selectedModelIndex - sourceCount - candidateCount;
            if (catalog.observations != null && questIndex >= 0 &&
                questIndex < catalog.observations.Length)
                return catalog.observations[questIndex].workflow_id;
            return "";
        }

        private IEnumerator LoadSelectedModel()
        {
            if (busy || ModelCount == 0 || viewport == null || bridge == null || catalog == null) yield break;
            busy = true;
            string requestedProject = bridge.ProjectId;
            string id = SelectedIdentifier();
            string expectedUnits = SelectedPreviewUnits;
            int previewGeneration = previewState.Begin(requestedProject, id, expectedUnits);
            // Never leave the previous mesh visible under a newly selected
            // model label while its download is pending or has failed.
            currentPreviewId = "";
            viewport.ClearPreview();
            int sourceCount = catalog.assets?.Length ?? 0;
            int cadCount = catalog.candidates?.Length ?? 0;
            bool source = selectedModelIndex < sourceCount;
            bool cad = !source && selectedModelIndex < sourceCount + cadCount;
            string expectedModelType = source ? "SOURCE_SCAN" :
                cad ? "CAD_CANDIDATE" : "QUEST_OBSERVATION";
            string modelPath = source
                ? "/models/source/" + Uri.EscapeDataString(id)
                : cad
                    ? "/models/cad/" + Uri.EscapeDataString(id)
                    : "/models/quest/" + Uri.EscapeDataString(id);
            string label = source
                ? catalog.assets[selectedModelIndex].label
                : cad ? "CAD " + id : "Quest observations (UNVERIFIED) " + id;
            string url = UriRoot() + "/api/v1/projects/" +
                Uri.EscapeDataString(requestedProject) + "/quest/workspace" + modelPath +
                "?max_points=" + LodMaxPoints;
            status = "Loading VR model: " + label;
            try
            {
                using (var request = UnityWebRequest.Get(url))
                {
                    request.timeout = 60;
                    Authorize(request);
                    yield return request.SendWebRequest();
                    if (!previewState.IsCurrent(previewGeneration, bridge.ProjectId, SelectedIdentifier(), SelectedPreviewUnits))
                        yield break;
                    if (request.result != UnityWebRequest.Result.Success)
                    {
                        status = "Preview failed (HTTP " + request.responseCode + ") for " + label;
                        yield break;
                    }
                    Preview preview = null;
                    try
                    {
                        preview = JsonUtility.FromJson<Preview>(request.downloadHandler.text);
                    }
                    catch (ArgumentException)
                    {
                        // A malformed or outdated server payload must never
                        // trigger an unhandled NullReferenceException in VR.
                    }
                    bool valid = preview != null &&
                        preview.schema == "scan2cad.vr.model.v1" &&
                        preview.status == "PREVIEW_ONLY" &&
                        preview.model_id == id &&
                        preview.model_type == expectedModelType &&
                        preview.units == expectedUnits &&
                        !preview.geometry_changed && !preview.metrology_certified &&
                        preview.xyz_vertices != null && preview.xyz_points != null &&
                        preview.triangle_indices != null &&
                        preview.vertex_count >= 0 && preview.point_count >= 0 &&
                        preview.triangle_count >= 0 &&
                        preview.vertex_count <= 1000000 &&
                        preview.point_count <= 500000 &&
                        preview.triangle_count <= 500000 &&
                        preview.vertex_count * 3 == preview.xyz_vertices.Length &&
                        preview.point_count * 3 == preview.xyz_points.Length &&
                        preview.supplement_base_points >= 0 && preview.supplement_base_points <= preview.point_count &&
                        preview.triangle_count * 3 == preview.triangle_indices.Length &&
                        preview.display_face_bindings != null;
                    if (!valid)
                    {
                        currentPreviewId = "";
                        status = "VR model preview invalid or inconsistent with selection";
                    }
                    else
                    {
                        try
                        {
                            bool ok = viewport.Display(
                                label, id, preview.units, preview.model_type,
                                preview.xyz_vertices, preview.triangle_indices, preview.xyz_points,
                                preview.display_face_bindings, preview.supplement_base_points);
                            if (ok && IsAdaptiveObservation) viewport.ShowCoverageOverlay(preview.coverage_overlay);
                            currentPreviewId = ok ? id : "";
                            previewState.Complete(previewGeneration, bridge.ProjectId, SelectedIdentifier(), SelectedPreviewUnits, ok);
                            status = ok ? "Inspecting " + label + " | " + preview.units :
                                "VR geometry could not be displayed";
                        }
                        catch (Exception exc)
                        {
                            currentPreviewId = "";
                            viewport.ClearPreview();
                            status = "VR geometry invalid: " + exc.GetType().Name;
                        }
                    }
                }
            }
            finally
            {
                if (previewState.Phase == QuestPreviewPhase.Loading)
                    previewState.Complete(previewGeneration, bridge.ProjectId, SelectedIdentifier(), SelectedPreviewUnits, false);
                busy = false;
            }
        }

        // Full desktop Studio remains available through Meta Horizon Link's
        // Desktop view while native VR workflows are expanded incrementally.
        // Opens ONLY the known local application route; never an arbitrary URL.
        public void OpenFullStudioOnDesktop()
        {
            if (bridge == null) return;
            string root = UriRoot();
            if (!Uri.TryCreate(root, UriKind.Absolute, out var uri) ||
                uri.Scheme != "http" ||
                (uri.Host != "localhost" && uri.Host != "127.0.0.1"))
            {
                status = "Only the local Scan2CAD server is allowed.";
                return;
            }
            bool matchingProject = catalog?.project_id == bridge.ProjectId;
            Application.OpenURL(root + QuestGuidedWorkflow.DesktopStudioPath(
                bridge.ProjectId, matchingProject ? SelectedSourceId : "", matchingProject ? SelectedCandidateId : ""));
            status = "Full desktop Studio opened on PC. View it using Meta Link Desktop.";
        }

        public void ResetView() => viewport?.ResetView();
        public void ZoomIn() => viewport?.Zoom(1.2f);
        public void ZoomOut() => viewport?.Zoom(1f / 1.2f);

        public void NextWorkflow()
        {
            if (IsBusy || Readiness.ReviewPending || catalog?.workflows == null || catalog.workflows.Length == 0) return;
            selectedWorkflowIndex = (selectedWorkflowIndex + 1) % catalog.workflows.Length;
            cancelArmedWorkflow = null;
            cancelArmedUntil = 0;
        }

        public void AcceptReviewedObservations()
        {
            if (!IsInspectionMode || IsBusy || catalog == null || bridge == null ||
                bridge.IsGuidedOperationRunning || bridge.HasPendingReview || bridge.HasPendingAnalysis ||
                (realtime != null && realtime.IsSessionActive))
            {
                status = "Finish capturing before reviewing stereo observations.";
                return;
            }
            int sourceCount = catalog.assets?.Length ?? 0;
            int cadCount = catalog.candidates?.Length ?? 0;
            int reviewIndex = selectedModelIndex - sourceCount - cadCount;
            if (catalog.observations == null || reviewIndex < 0 ||
                reviewIndex >= catalog.observations.Length)
            {
                status = "Select an UNVERIFIED Quest observation cloud first.";
                return;
            }
            var observed = catalog.observations[reviewIndex];
            if (observed.accepted)
            {
                status = "This observation has already been imported as a separate scan.";
                return;
            }
            if (observed.point_count < 10 || string.IsNullOrEmpty(observed.sha256) ||
                (observed.adaptive_supplement && !HasSelectedPreview))
            {
                status = "Observation not ready for explicit review import.";
                return;
            }
            if (!ObservationReviewPending)
            {
                acceptArmedContext = ObservationReviewContext;
                status = QuestUiText.T(observed.adaptive_supplement ? "adaptive_review_terms" : "observation_review");
                return;
            }
            acceptArmedContext = null;
            var body = new ObservationAcceptRequest
            {
                expected_revision = catalog.revision,
                artifact_sha256 = observed.sha256,
            };
            StartCoroutine(Post(
                "/api/v1/projects/" + Uri.EscapeDataString(bridge.ProjectId) +
                "/quest/captures/" + Uri.EscapeDataString(observed.workflow_id) +
                (observed.adaptive_supplement ? "/supplement" : "/observations/accept"),
                JsonUtility.ToJson(body), observed.adaptive_supplement));
        }

        public void AnalyzeSelectedScan()
        {
            if (!IsInspectionMode || busy || bridge == null || catalog == null ||
                (realtime != null && realtime.IsSessionActive))
            {
                status = "Finish live scanning before starting analysis.";
                return;
            }
            var source = SelectedSourceForCapture();
            if (source == null)
            {
                status = "Select a physically calibrated source scan for CAD analysis.";
                return;
            }
            string body = JsonUtility.ToJson(new AnalysisRequest
            {
                expected_revision = catalog.revision,
                asset_id = source.asset_id,
            });
            status = "Analyzing selected source; output remains a review-only proposal.";
            StartCoroutine(Post(
                "/api/v1/projects/" + Uri.EscapeDataString(bridge.ProjectId) + "/analyze",
                body));
        }

        public void AnalyzeAndBuildSelectedScan(string family)
        {
            if (!IsInspectionMode || IsBusy || bridge == null || catalog == null || IsSelectedScanReconstructing ||
                (realtime != null && realtime.IsSessionActive))
            {
                status = "Finish live scanning before starting reconstruction.";
                return;
            }
            var source = SelectedSourceForCapture();
            if (source == null)
            {
                status = "Select a physically calibrated source scan first.";
                return;
            }
            try
            {
                if (bridge.ScanAssetId != source.asset_id)
                    bridge.SelectCaptureSource(source.asset_id, catalog.revision);
                bridge.TriggerAnalysisAndReconstruct(family);
                status = "Analysis started; candidate will require review.";
            }
            catch (Exception exception)
            {
                status = "Could not select reconstruction source: " + exception.Message;
            }
        }

        public void StartReverseEngineeringWorkflow()
        {
            if (!IsInspectionMode || busy || bridge == null || catalog == null ||
                (realtime != null && realtime.IsSessionActive))
            {
                status = "Finish live scanning before launching a workflow.";
                return;
            }
            const string payload = "{\"workflow_type\":\"REVERSE_ENGINEERING\",\"parameters\":{}}";
            StartCoroutine(Post(
                "/api/v1/projects/" + Uri.EscapeDataString(bridge.ProjectId) + "/workflows",
                payload));
        }

        public void PauseSelectedWorkflow() => ChangeWorkflow("pause");
        public void ResumeSelectedWorkflow() => ChangeWorkflow("resume");
        public void CancelSelectedWorkflow()
        {
            if (!CanControlSelectedJob("cancel")) return;
            string id = catalog.workflows[Mathf.Clamp(
                selectedWorkflowIndex, 0, catalog.workflows.Length - 1)].workflow_id;
            if (cancelArmedWorkflow != id || cancelArmedUntil <= 0 ||
                Time.unscaledTime > cancelArmedUntil)
            {
                cancelArmedWorkflow = id;
                cancelArmedUntil = Time.unscaledTime + 8f;
                status = QuestUiText.T("cancel_job_hint");
                return;
            }
            cancelArmedWorkflow = null;
            cancelArmedUntil = 0;
            ChangeWorkflow("cancel");
        }

        private void ChangeWorkflow(string action)
        {
            if (!CanControlSelectedJob(action)) return;
            WorkflowItem selected = SelectedWorkflow;
            string path = QuestGuidedWorkflow.WorkflowActionPath(
                bridge.ProjectId, selected.workflow_id, selected.type, action, selected.adaptive);
            StartCoroutine(Post(path, "{}"));
        }

        [Serializable] private sealed class SupplementResult { public string asset_id, status; }

        private IEnumerator Post(string path, string json, bool selectPreparedSource = false)
        {
            busy = true;
            using (var request = new UnityWebRequest(
                UriRoot() + path, UnityWebRequest.kHttpVerbPOST))
            {
                request.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
                request.downloadHandler = new DownloadHandlerBuffer();
                request.SetRequestHeader("Content-Type", "application/json");
                Authorize(request);
                request.timeout = 180;
                yield return request.SendWebRequest();
                if (selectPreparedSource && request.result == UnityWebRequest.Result.Success)
                {
                    SupplementResult prepared = null;
                    try { prepared = JsonUtility.FromJson<SupplementResult>(request.downloadHandler.text); }
                    catch (ArgumentException) { }
                    if (prepared?.status == "CAD_INPUT_REVIEW_REQUIRED" && !string.IsNullOrEmpty(prepared.asset_id))
                        selectAdaptiveAfterRefresh = prepared.asset_id;
                }
                status = request.result == UnityWebRequest.Result.Success
                    ? "Scan2CAD accepted the requested operation; refresh to inspect results."
                    : "Scan2CAD operation rejected (HTTP " + request.responseCode + ")";
            }
            string operationResult = status;
            busy = false;
            yield return FetchCatalog(false);
            // An ordinary refresh must not immediately erase a meaningful
            // acceptance/rejection message before the user can read it.
            // Actual refresh errors still win over the previous status.
            if (status.StartsWith("Loaded Scan2CAD project:"))
                status = operationResult;
        }

        private string UriRoot() => bridge.LoopbackBackend.TrimEnd('/');
        private void Authorize(UnityWebRequest request)
        {
            request.SetRequestHeader("Authorization", "Bearer " + bridge.BearerToken);
        }
    }
}
