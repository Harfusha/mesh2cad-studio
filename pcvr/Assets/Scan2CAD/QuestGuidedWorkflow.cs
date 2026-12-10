#nullable enable

using System;

namespace Scan2CAD.PCVR
{
    /// <summary>Presentation readiness; backend validation remains authoritative.</summary>
    public readonly struct QuestWorkflowReadiness
    {
        public readonly bool HasProject, HasSource, HasCandidate, ScaleConfirmed;
        public readonly bool Busy, CapturePending, ReviewPending, InspectionMode;
        public QuestWorkflowReadiness(bool hasProject, bool hasSource, bool hasCandidate,
            bool scaleConfirmed, bool busy, bool capturePending, bool reviewPending, bool inspectionMode)
        {
            HasProject = hasProject; HasSource = hasSource; HasCandidate = hasCandidate;
            ScaleConfirmed = scaleConfirmed; Busy = busy; CapturePending = capturePending;
            ReviewPending = reviewPending; InspectionMode = inspectionMode;
        }
    }

    public static class QuestGuidedWorkflow
    {
        public static int Previous(int stage) => stage > 0 ? stage - 1 : 0;
        public static int Next(int stage) => stage < 3 ? stage + 1 : 3;
        public static string StageKey(int stage) => stage switch
        {
            0 => "add_scans", 1 => "prepare", 2 => "build", 3 => "review", _ => "add_scans"
        };

        public static string? StageApiName(int stage) => stage switch
        {
            0 => "scan",
            1 => "clean",
            2 => "cad",
            3 => "inspect_export",
            _ => null
        };

        public static bool IsSavedApiStage(string? name, int stage, string? source) =>
            source != "initial" && name != null && name == StageApiName(stage);

        public static string? BlockedReason(
            int requestedStage, int currentStage, QuestWorkflowReadiness state, bool stageWritePending = false)
        {
            if (requestedStage < 0 || requestedStage > 3) return "first_step";
            if (requestedStage == currentStage) return null;
            if (state.Busy || stageWritePending) return "busy";
            if (state.CapturePending) return "capture_pending";
            if (state.ReviewPending) return "review_pending";
            if (requestedStage == 0) return null;
            if (!state.HasProject) return "project_first";
            if (!state.InspectionMode) return "inspection_first";
            if (requestedStage == 3) return state.HasCandidate ? null : "candidate_first";
            if (requestedStage == 2 && state.HasCandidate) return null;
            if (!state.HasSource) return "select_source";
            if (requestedStage == 2 && !state.ScaleConfirmed) return "scale_first";
            return null;
        }

        public static string? ModeBlockedReason(QuestWorkflowReadiness state)
        {
            if (state.Busy) return "busy";
            if (state.ReviewPending) return "review_pending";
            if (state.CapturePending) return "capture_pending";
            if (!state.HasProject) return "project_first";
            if (state.InspectionMode && !state.HasSource) return "capture_source";
            if (state.InspectionMode && !state.ScaleConfirmed) return "scale_first";
            return null;
        }

        // Mirrors the local workflow API; backend validation remains authoritative.
        public static bool CanControlJob(string type, string? status, string action, bool adaptive = false)
        {
            if (string.IsNullOrEmpty(status)) return false;
            if (adaptive || type == "ADAPTIVE_RECONSTRUCTION")
            {
                if (action == "pause") return status == "RUNNING";
                if (action == "resume") return status is "PAUSED" or "INTERRUPTED";
                return action == "cancel" && (status is "QUEUED" or "RUNNING" or
                    "PAUSE_REQUESTED" or "PAUSED" or "INTERRUPTED" or "WAITING_FOR_INPUT" or "REVIEW_REQUIRED");
            }
            if (action == "pause") return status == "RUNNING";
            if (action == "resume") return status == "PAUSED" ||
                (type == "SMART_GPU_RECONSTRUCTION" && status == "INTERRUPTED");
            if (action != "cancel") return false;
            if (type == "SMART_GPU_RECONSTRUCTION")
                return status == "QUEUED" || status == "RUNNING" || status == "PAUSE_REQUESTED" || status == "PAUSED" || status == "INTERRUPTED";
            return status != "COMPLETED" && status != "FAILED_TERMINAL" && status != "CANCELLED";
        }

        public static string WorkflowActionPath(
            string projectId, string workflowId, string type, string action, bool adaptive = false)
        {
            bool isAdaptive = adaptive || type == "ADAPTIVE_RECONSTRUCTION";
            if (isAdaptive)
            {
                if (action != "pause" && action != "resume" && action != "cancel")
                    throw new ArgumentException("Adaptive workflow action is unsupported.", nameof(action));
                return "/api/v1/projects/" + Uri.EscapeDataString(projectId) +
                    "/workflows/" + Uri.EscapeDataString(workflowId) + "/" + action;
            }
            if (action != "pause" && action != "resume" && action != "cancel")
                throw new ArgumentException("Workflow action is unsupported.", nameof(action));
            return "/api/v1/workflows/" + Uri.EscapeDataString(workflowId) + "/" + action;
        }

        public static string DesktopStudioPath(string projectId, string assetId = "", string candidateId = "")
        {
            if (string.IsNullOrEmpty(projectId)) return "/studio/";
            string path = "/studio/?project_id=" + Uri.EscapeDataString(projectId);
            if (!string.IsNullOrEmpty(candidateId)) return path + "&candidate_id=" + Uri.EscapeDataString(candidateId);
            return string.IsNullOrEmpty(assetId) ? path : path + "&asset_id=" + Uri.EscapeDataString(assetId);
        }

        public static string JobStatusKey(string? status) => status switch
        {
            "RUNNING" => "job_running", "PAUSED" => "job_paused", "PAUSE_REQUESTED" => "job_pausing",
            "CANCEL_REQUESTED" => "job_cancelling", "COMPLETED" => "job_complete", "CANCELLED" => "job_cancelled",
            "WAITING_FOR_INPUT" => "job_input", "REVIEW_REQUIRED" => "job_review", "INTERRUPTED" => "job_interrupted",
            "FAILED" => "job_failed", "FAILED_TERMINAL" => "job_failed", "FAILED_RETRYABLE" => "job_failed",
            "PENDING" => "job_queued", "QUEUED" => "job_queued", _ => "job_unknown"
        };

        public static string JobIdentityLabel(string type, string? status, string? assetLabel, string workflowId)
        {
            string identity = string.IsNullOrEmpty(assetLabel) ? workflowId : assetLabel + " · " + workflowId;
            return QuestUiText.T("job_identity", type,
                QuestUiText.T(JobStatusKey(status)), identity);
        }
    }
}
