#nullable enable

using System.Collections.Generic;

namespace Scan2CAD.PCVR
{
    public enum QuestPreviewPhase { Empty, Loading, Ready, Failed }

    /// <summary>Identity-bound preview state; a late result cannot replace a newer selection.</summary>
    public sealed class QuestPreviewState
    {
        private int generation;
        private string project = "", model = "", units = "";
        public QuestPreviewPhase Phase { get; private set; }

        public bool Matches(string projectId, string modelId, string expectedUnits) =>
            project == projectId && model == modelId && units == expectedUnits;

        public int Begin(string projectId, string modelId, string expectedUnits)
        {
            project = projectId; model = modelId; units = expectedUnits;
            Phase = QuestPreviewPhase.Loading;
            return ++generation;
        }

        public bool IsCurrent(int request, string projectId, string modelId, string expectedUnits) =>
            request == generation && Matches(projectId, modelId, expectedUnits);

        public bool Complete(int request, string projectId, string modelId, string expectedUnits, bool success)
        {
            if (Phase != QuestPreviewPhase.Loading || !IsCurrent(request, projectId, modelId, expectedUnits)) return false;
            Phase = success ? QuestPreviewPhase.Ready : QuestPreviewPhase.Failed;
            return true;
        }

        public void Clear()
        { generation++; project = model = units = ""; Phase = QuestPreviewPhase.Empty; }
    }

    public static class QuestWorkspaceRefresh
    {
        public static bool IsBlocking(bool operation, bool projectLoad, bool catalogRunning, bool catalogForeground, bool queuedForeground) =>
            operation || projectLoad || (catalogRunning && catalogForeground) || queuedForeground;

        public static bool CanPoll(bool operation, bool projectLoad, bool pendingReview, bool activeTool, bool capturePending) =>
            !operation && !projectLoad && !pendingReview && !activeTool && !capturePending;

        public static bool CanAcceptCatalog(string requestedProject, string currentProject, int responseRevision,
            int knownRevision, bool contextIsIdle) => contextIsIdle && requestedProject == currentProject &&
            !string.IsNullOrEmpty(currentProject) && responseRevision >= knownRevision;

        public static bool IsNextMutationRevision(int requested, int acknowledged) =>
            requested >= 0 && acknowledged == (long)requested + 1;

        public static int ResolveSelection(IReadOnlyList<string> models, string current, string? preferred, string? captureSource)
        {
            foreach (string? target in new[] { preferred, current, captureSource })
            {
                if (string.IsNullOrEmpty(target)) continue;
                for (int i = 0; i < models.Count; i++) if (models[i] == target) return i;
            }
            return 0;
        }

        public static bool IsCurrentStageRequest(string requestedProject, string currentProject, int requestGeneration, int currentGeneration) =>
            !string.IsNullOrEmpty(requestedProject) && requestedProject == currentProject && requestGeneration == currentGeneration;
    }
}
