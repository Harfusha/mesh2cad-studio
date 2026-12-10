namespace Scan2CAD.PCVR;

internal sealed class QuestVrWorkspace
{
    internal QuestWorkflowReadiness Readiness => new(true, true, false, true, false, false, false, true);
    internal bool IsInspectionMode => true;
}

public sealed class QuestVrHudPointer
{
    internal bool IsPointingAtUI => false;
}

internal sealed class QuestSourceScanOverlay
{
    private HashSet<int> erased = new();
    private HashSet<int> selected = new();

    internal int PreviewGeneration { get; private set; }

    internal void Reload()
    {
        PreviewGeneration++;
        erased.Clear();
        selected.Clear();
    }

    internal HashSet<int> GetErasedIndices() => new(erased);
    internal HashSet<int> GetSelectedIndices() => new(selected);
    internal void SetErasedIndices(IEnumerable<int> indices) => erased = new(indices);
    internal void SetSelectedIndices(IEnumerable<int> indices) => selected = new(indices);
    internal void RestoreAllErasedPoints() => erased.Clear();
    internal int ErasePointsInSphere(UnityEngine.Vector3 center, float radius, bool restore) =>
        (restore ? erased.Remove(1) : erased.Add(1)) ? 1 : 0;
    internal int SelectPointsInSphere(UnityEngine.Vector3 center, float radius) =>
        selected.Add(1) ? 1 : 0;
}
