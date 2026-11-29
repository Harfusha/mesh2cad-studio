// Project browser and selected Scan2CAD workflow controls inside Quest PCVR.
// Uses existing authenticated local API; geometry is rendered exclusively in
// the independent inspection viewport, never in the camera/marker registration.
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
            public string id, name;
            public int revision;
        }
        [Serializable] private sealed class ProjectChooser
        {
            public string schema;
            public ProjectItem[] projects;
            public bool truncated;
        }
        [Serializable] private sealed class SourceItem
        {
            public string asset_id, label, kind, sha256;
            public bool calibrated;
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
            public bool accepted;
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
            public string workflow_id, type, status, step;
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
            public int vertex_count, triangle_count, point_count;
            public bool geometry_changed, metrology_certified;
        }

        private Catalog catalog;
        private ProjectItem[] projects;
        private int selectedProjectIndex;
        private bool loadingProjects;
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
        private QuestVrHudPointer uiPointer;
        private bool controllerModeSwitchEnabled;

        public void SetUiContext(QuestVrHudPointer pointer, bool allowCaptureSwitch)
        { uiPointer = pointer; controllerModeSwitchEnabled = allowCaptureSwitch; }
        public void BindInteractionState(Func<bool> active) { localInteractionActive = active; }

        public bool IsInspectionMode { get; private set; }
        public event Action<bool> ModelSelectionChanging;
        public string Status => status;
        public string ProjectChoiceLabel
        {
            get
            {
                if (projects == null || projects.Length == 0)
                    return "No projects available";
                int at = Mathf.Clamp(selectedProjectIndex, 0, projects.Length - 1);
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
                    : QuestUiText.T("unverified_observations");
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
        public string SelectedJobLabel => SelectedWorkflow == null ? QuestUiText.T("no_jobs") :
            QuestUiText.T("job_identity", selectedWorkflowIndex + 1, catalog.workflows.Length,
                QuestUiText.T(QuestGuidedWorkflow.JobStatusKey(SelectedWorkflow.status)));
        public bool IsJobCancellationArmed => SelectedWorkflow != null &&
            cancelArmedWorkflow == SelectedWorkflow.workflow_id && Time.unscaledTime <= cancelArmedUntil;
        public bool CanControlSelectedJob(string action) => IsInspectionMode && !IsBusy &&
            bridge != null && !bridge.IsGuidedOperationRunning && !Readiness.ReviewPending &&
            SelectedWorkflow != null && QuestGuidedWorkflow.CanControlJob(SelectedWorkflow.type, SelectedWorkflow.status, action);
        public string ModeChangeBlockedReason => QuestGuidedWorkflow.ModeBlockedReason(Readiness);
        public bool CanChangeMode => ModeChangeBlockedReason == null;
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
            !string.IsNullOrEmpty(SelectedObservation.sha256);
        public void CancelObservationReview() { acceptArmedContext = null; }
        public int PendingQuestions => catalog?.pending_questions ?? 0;
        public int AnalysisProposalCount => catalog?.proposals?.Length ?? 0;
        public bool IsBusy => QuestWorkspaceRefresh.IsBlocking(busy, loadingProjects, runningCatalog, foregroundCatalog, catalogRefreshQueued);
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
            bool pointingAtUi = uiPointer != null && uiPointer.IsPointingAtUI;
            if (!pointingAtUi && controllerModeSwitchEnabled && OVRInput.GetDown(OVRInput.Button.SecondaryThumbstick))
                ToggleInspectionMode();
            if (IsInspectionMode && !pointingAtUi)
            {
                if (OVRInput.GetDown(OVRInput.Button.DpadLeft))
                    PreviousModel();
                if (OVRInput.GetDown(OVRInput.Button.DpadRight))
                    NextModel();
                if (OVRInput.GetDown(OVRInput.Button.PrimaryThumbstick))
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

        public void ToggleInspectionMode()
        {
            string blocked = ModeChangeBlockedReason;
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
                physicalSource?.LoadOriginalScan();
            }
            IsInspectionMode = !IsInspectionMode;
            ApplyMode();
            status = IsInspectionMode
                ? "Inspect freely: one/two grips drag, twist and resize. No scan pose changes."
                : "Physical capture: model stays 1:1 aligned with the real object.";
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
            selectedModelIndex = (selectedModelIndex + delta + ModelCount) % ModelCount;
            StartCoroutine(LoadSelectedModel());
        }

        public void RefreshCatalog()
        {
            if (!busy) StartCoroutine(FetchCatalog(true));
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

        public void PreviousProject() => NavigateProject(-1);
        public void NextProject() => NavigateProject(1);

        private bool CanChangeProject()
        {
            return IsInspectionMode && !IsBusy &&
                (realtime == null || !realtime.IsSessionActive) &&
                bridge != null && !bridge.IsOfflineUploading && bridge.FrameCount == 0 &&
                !bridge.HasPendingReview && !bridge.HasPendingAnalysis && !bridge.IsGuidedOperationRunning && !ObservationReviewPending;
        }

        public void RefreshProjects()
        {
            if (!CanChangeProject())
            {
                status = "Finish live or queued offline capture before changing projects.";
                return;
            }
            StartCoroutine(FetchProjects(true));
        }

        private void NavigateProject(int delta)
        {
            if (!CanChangeProject() || projects == null || projects.Length == 0)
            {
                status = "Finish live or queued offline capture before changing projects.";
                return;
            }
            int next = (selectedProjectIndex + delta + projects.Length) % projects.Length;
            StartCoroutine(SelectProject(next));
        }

        private IEnumerator SelectProject(int index)
        {
            if (bridge == null || projects == null || index < 0 || index >= projects.Length)
                yield break;
            if (!CanChangeProject())
            {
                status = "Cannot switch project while capture data is still pending.";
                yield break;
            }
            var selected = projects[index];
            // Update the selected UI index only after the capture bridge
            // has accepted switching; otherwise project and model diverge.
            bridge.SelectProject(selected.id, selected.revision);
            selectCandidateAfterRefresh = null;
            selectedProjectIndex = index;
            if (realtime != null) realtime.ResetPreview();
            physicalSource?.LoadOriginalScan();
            catalog = null;
            selectedModelIndex = 0;
            selectedWorkflowIndex = 0;
            ClearSelectedPreview();
            status = "Loading project " + selected.name;
            yield return FetchCatalog(true);
        }

        private IEnumerator FetchProjects(bool selectProject)
        {
            if (bridge == null || string.IsNullOrEmpty(bridge.BearerToken) ||
                loadingProjects || busy || foregroundCatalog)
                yield break;
            loadingProjects = true;
            // A user request takes priority over a read-only background poll.
            if (runningCatalog)
            {
                catalogRequest?.Abort();
                while (runningCatalog) yield return null;
            }
            var url = UriRoot() + "/api/v1/quest/projects";
            using (var request = UnityWebRequest.Get(url))
            {
                request.timeout = 30;
                Authorize(request);
                yield return request.SendWebRequest();
                if (request.result != UnityWebRequest.Result.Success)
                {
                    status = "Could not load local projects (HTTP " + request.responseCode + ")";
                }
                else
                {
                    ProjectChooser response = null;
                    try { response = JsonUtility.FromJson<ProjectChooser>(request.downloadHandler.text); }
                    catch (ArgumentException) { }
                    if (response == null || response.schema != "scan2cad.vr.projects.v1" ||
                        response.projects == null)
                    {
                        status = "Unsupported Scan2CAD project picker response.";
                    }
                    else
                    {
                        projects = response.projects;
                        if (projects.Length == 0)
                        {
                            catalog = null;
                            ClearSelectedPreview();
                            status = "Create a Scan2CAD project using Studio on your PC.";
                        }
                        else
                        {
                            int current = Array.FindIndex(projects, p => p.id == bridge.ProjectId);
                            selectedProjectIndex = current >= 0 ? current : 0;
                            if (selectProject)
                            {
                                var selected = projects[selectedProjectIndex];
                                if (current < 0)
                                {
                                    if (realtime != null) realtime.ResetPreview();
                                    bridge.SelectProject(selected.id, selected.revision);
                                    catalog = null;
                                    selectedModelIndex = 0;
                                    selectedWorkflowIndex = 0;
                                    ClearSelectedPreview();
                                }
                                // Fetch even on the same project to pick up
                                // new CAD candidates and workflow revisions.
                                yield return FetchCatalog(true);
                            }
                            if (response.truncated)
                                status += " (first 128 projects only)";
                        }
                    }
                }
            }
            loadingProjects = false;
        }

        private IEnumerator FetchCatalog(bool loadModel, bool foreground = true)
        {
            if (bridge == null || string.IsNullOrEmpty(bridge.ProjectId)) yield break;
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
            string requestedProject = bridge.ProjectId;
            string url = UriRoot() + "/api/v1/projects/" + Uri.EscapeDataString(requestedProject)
                + "/quest/workspace/catalog";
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
                    if (requestedProject != bridge.ProjectId || (!foreground && (!CanPollCatalog || catalogRefreshQueued)))
                    { deferred = true; yield break; }
                    if (request.result != UnityWebRequest.Result.Success)
                    {
                        status = "Workspace catalog failed (HTTP " + request.responseCode + ")";
                        yield break;
                    }
                    Catalog parsed = null;
                    try { parsed = JsonUtility.FromJson<Catalog>(request.downloadHandler.text); }
                    catch (ArgumentException) { }
                    if (parsed != null && parsed.schema == "scan2cad.vr.catalog.v1" &&
                        parsed.project_id == bridge.ProjectId && parsed.revision >= 0 &&
                        parsed.assets != null && parsed.candidates != null &&
                        parsed.observations != null && parsed.workflows != null &&
                        parsed.proposals != null)
                    {
                        int knownRevision = Math.Max(bridge.CurrentRevision, catalog?.revision ?? 0);
                        if (!QuestWorkspaceRefresh.CanAcceptCatalog(requestedProject, bridge.ProjectId,
                            parsed.revision, knownRevision, !busy && (foreground || CanPollCatalog)))
                        { deferred = true; yield break; }

                        string previouslySelected = SelectedIdentifier();
                        string previousWorkflow = SelectedWorkflow?.workflow_id;
                        var identifiers = new List<string>();
                        foreach (var item in parsed.assets) identifiers.Add(item.asset_id);
                        foreach (var item in parsed.candidates) identifiers.Add(item.candidate_id);
                        foreach (var item in parsed.observations) identifiers.Add(item.workflow_id);
                        int nextModelIndex = QuestWorkspaceRefresh.ResolveSelection(identifiers,
                            previouslySelected, selectCandidateAfterRefresh, bridge.ScanAssetId);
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
                        int workflowIndex = Array.FindIndex(parsed.workflows, item => item.workflow_id == previousWorkflow);
                        selectedWorkflowIndex = Math.Max(0, workflowIndex);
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
                    }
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
                                preview.display_face_bindings);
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
            Application.OpenURL(root + "/studio/");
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
            if (observed.point_count < 10 || string.IsNullOrEmpty(observed.sha256))
            {
                status = "Observation not ready for explicit review import.";
                return;
            }
            if (!ObservationReviewPending)
            {
                acceptArmedContext = ObservationReviewContext;
                status = QuestUiText.T("observation_review");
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
                "/observations/accept",
                JsonUtility.ToJson(body)));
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
            if (!IsInspectionMode || busy || bridge == null || catalog == null ||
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
            string id = catalog.workflows[Mathf.Clamp(
                selectedWorkflowIndex, 0, catalog.workflows.Length - 1)].workflow_id;
            StartCoroutine(Post(
                "/api/v1/workflows/" + Uri.EscapeDataString(id) + "/" + action, "{}"));
        }

        private IEnumerator Post(string path, string json)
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
