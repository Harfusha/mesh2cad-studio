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
        public static string BlockedReason(int requestedStage, int currentStage, QuestWorkflowReadiness state)
        {
            if (requestedStage < 0 || requestedStage > 3) return "first_step";
            if (requestedStage == currentStage) return null;
            if (state.Busy) return "busy";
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
    }
}
