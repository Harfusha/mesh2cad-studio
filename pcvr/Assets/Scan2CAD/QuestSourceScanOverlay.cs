// Draw the original calibrated Scan2CAD asset as a static point reference.
// This is a visualization aid; no camera-pose registration is certified.
using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.Rendering;

namespace Scan2CAD.PCVR
{
    public sealed class QuestSourceScanOverlay : MonoBehaviour
    {
        private const float PointCloudSpatialCellSizeMm = 25f;
        [Serializable] public sealed class BrushStroke
        {
            public float[] center;
            public float radius;
        }
        [SerializeField] private QuestCaptureBridge bridge;
        [SerializeField] private Transform alignedObject;
        [SerializeField] private Material originalScanMaterial;
        [SerializeField] private Material possibleOpenEdgesMaterial;
        [SerializeField] private Material selectedPointsMaterial;
        private Mesh mesh;
        private Mesh edgeMesh;
        private GameObject scanNode;
        private GameObject openEdgeNode;
        private bool showOpenEdges = true;
        private GameObject selectedNode;
        private GameObject cleanupReviewNode;
        private Mesh cleanupReviewMesh;
        private int requestGeneration;
        private Vector3[] originalPoints;
        private PointCloudSpatialIndex pointSpatialIndex;
        private readonly HashSet<int> erasedIndices = new HashSet<int>();
        private readonly HashSet<int> selectedIndices = new HashSet<int>();
        private readonly List<int> visibleIndices = new List<int>();
        private readonly List<int> brushCandidates = new List<int>(1024);
        public string SourceFrameId { get; private set; }
        public string LoadedProjectId { get; private set; }
        public string LoadedAssetId { get; private set; }
        public string LoadedSourceSha256 { get; private set; }
        internal int PreviewGeneration => requestGeneration;

        internal void ShowRawOpenEdges(bool show)
        {
            showOpenEdges = show;
            if (openEdgeNode != null) openEdgeNode.SetActive(show);
        }

        private void ClearOverlay()
        {
            if (scanNode != null) Destroy(scanNode);
            if (openEdgeNode != null) Destroy(openEdgeNode);
            if (selectedNode != null) Destroy(selectedNode);
            ClearCleanupReview();
            if (mesh != null) Destroy(mesh);
            if (edgeMesh != null) Destroy(edgeMesh);
            scanNode = null;
            openEdgeNode = null;
            selectedNode = null;
            mesh = null;
            edgeMesh = null;
            originalPoints = null;
            pointSpatialIndex = null;
            brushCandidates.Clear();
            SourceFrameId = null;
            LoadedProjectId = LoadedAssetId = LoadedSourceSha256 = null;
            erasedIndices.Clear();
            selectedIndices.Clear();
        }

        [Serializable] private sealed class Preview
        {
            public string status;
            public string frame_id;
            public string units;
            public string source_sha256;
            public float[] xyz_mm;
            public float[] open_boundary_xyz_mm;
            public int point_count;
        }

        public string LastStatus { get; private set; } = "Overlay not loaded";

        public void ShowCleanupReview(float[] xyzMm)
        {
            ClearCleanupReview();
            if (xyzMm == null || xyzMm.Length == 0 || xyzMm.Length % 3 != 0 || alignedObject == null)
                return;
            var points = new Vector3[xyzMm.Length / 3];
            var indices = new int[points.Length];
            for (int i = 0; i < points.Length; i++)
            {
                points[i] = new Vector3(xyzMm[i * 3] * .001f,
                    xyzMm[i * 3 + 1] * .001f, -xyzMm[i * 3 + 2] * .001f);
                indices[i] = i;
            }
            cleanupReviewNode = new GameObject("Manual cleanup after preview (sampled)");
            cleanupReviewNode.transform.SetParent(alignedObject, false);
            cleanupReviewMesh = new Mesh { name = "Manual cleanup after preview", indexFormat = IndexFormat.UInt32 };
            cleanupReviewMesh.vertices = points;
            cleanupReviewMesh.SetIndices(indices, MeshTopology.Points, 0);
            cleanupReviewMesh.RecalculateBounds();
            cleanupReviewNode.AddComponent<MeshFilter>().sharedMesh = cleanupReviewMesh;
            cleanupReviewNode.AddComponent<MeshRenderer>().sharedMaterial =
                selectedPointsMaterial != null ? selectedPointsMaterial : originalScanMaterial;
        }

        public void ClearCleanupReview()
        {
            if (cleanupReviewNode != null) Destroy(cleanupReviewNode);
            if (cleanupReviewMesh != null) Destroy(cleanupReviewMesh);
            cleanupReviewNode = null;
            cleanupReviewMesh = null;
        }

        public void LoadOriginalScan()
        {
            requestGeneration++;
            ClearOverlay();
            if (bridge == null || alignedObject == null ||
                string.IsNullOrEmpty(bridge.ProjectId) ||
                string.IsNullOrEmpty(bridge.ScanAssetId))
            {
                LastStatus = "Choose a calibrated project source before overlay";
                return;
            }
            string requestedProject = bridge.ProjectId;
            string requestedAsset = bridge.ScanAssetId;
            StartCoroutine(Load(requestGeneration, requestedProject, requestedAsset));
        }

        private IEnumerator Load(int generation, string project, string asset)
        {
            string url = bridge.LoopbackBackend.TrimEnd('/') +
                "/api/v1/projects/" + Uri.EscapeDataString(project) +
                "/quest/source-preview?asset_id=" + Uri.EscapeDataString(asset) +
                "&max_points=50000";
            using (var req = UnityWebRequest.Get(url))
            {
                req.timeout = 50;
                req.SetRequestHeader("Authorization", "Bearer " + bridge.BearerToken);
                yield return req.SendWebRequest();
                // Another model/project may have been chosen while the worker
                // was generating this preview. Never draw a stale scan.
                if (generation != requestGeneration || bridge == null ||
                    project != bridge.ProjectId || asset != bridge.ScanAssetId)
                    yield break;
                if (req.result != UnityWebRequest.Result.Success)
                {
                    LastStatus = "Scan preview HTTP " + req.responseCode;
                    yield break;
                }
                var data = JsonUtility.FromJson<Preview>(req.downloadHandler.text);
                if (data == null || data.status != "PREVIEW_ONLY" ||
                    data.units != "mm" || data.frame_id != "SCAN_CALIBRATED" || data.xyz_mm == null ||
                    data.xyz_mm.Length != data.point_count * 3 || string.IsNullOrEmpty(data.source_sha256))
                {
                    LastStatus = "The calibrated source preview is incomplete or lacks a source identity.";
                    yield break;
                }
                var points = new Vector3[data.point_count];
                for (int i = 0; i < data.point_count; i++)
                {
                    // Scan2CAD is right-handed; Unity is left-handed.
                    points[i] = new Vector3(
                        data.xyz_mm[i * 3] * 0.001f,
                        data.xyz_mm[i * 3 + 1] * 0.001f,
                        -data.xyz_mm[i * 3 + 2] * 0.001f);
                }
                var node = new GameObject("Scan2CAD immutable source preview");
                scanNode = node;
                node.transform.SetParent(alignedObject, false);
                var filter = node.AddComponent<MeshFilter>();
                var renderer = node.AddComponent<MeshRenderer>();
                if (originalScanMaterial != null)
                    renderer.sharedMaterial = originalScanMaterial;
                mesh = new Mesh { name = "Scan2CAD reference", indexFormat = IndexFormat.UInt32 };
                mesh.vertices = points;
                originalPoints = points;
                pointSpatialIndex = PointCloudSpatialIndex.TryCreate(
                    data.xyz_mm, PointCloudSpatialCellSizeMm);
                SourceFrameId = data.frame_id;
                LoadedProjectId = project;
                LoadedAssetId = asset;
                LoadedSourceSha256 = data.source_sha256;
                erasedIndices.Clear();
                selectedIndices.Clear();
                var indices = new int[points.Length];
                for (int i = 0; i < indices.Length; i++) indices[i] = i;
                mesh.SetIndices(indices, MeshTopology.Points, 0);
                mesh.RecalculateBounds();
                filter.sharedMesh = mesh;
                if (data.open_boundary_xyz_mm != null &&
                    data.open_boundary_xyz_mm.Length % 3 == 0 &&
                    data.open_boundary_xyz_mm.Length > 0)
                {
                    var markers = data.open_boundary_xyz_mm;
                    var boundaryPoints = new Vector3[markers.Length / 3];
                    for (int i = 0; i < boundaryPoints.Length; i++)
                        boundaryPoints[i] = new Vector3(
                            markers[i * 3] * .001f,
                            markers[i * 3 + 1] * .001f,
                            -markers[i * 3 + 2] * .001f);
                    var edges = new GameObject("Potential missing scan edges (unverified)");
                    openEdgeNode = edges;
                    edges.SetActive(showOpenEdges);
                    edges.transform.SetParent(alignedObject, false);
                    var edgeFilter = edges.AddComponent<MeshFilter>();
                    var edgeRenderer = edges.AddComponent<MeshRenderer>();
                    if (possibleOpenEdgesMaterial != null)
                        edgeRenderer.sharedMaterial = possibleOpenEdgesMaterial;
                    edgeMesh = new Mesh {
                        name = "Scan2CAD possible open boundaries",
                        indexFormat = IndexFormat.UInt32
                    };
                    edgeMesh.vertices = boundaryPoints;
                    var edgeIndices = new int[boundaryPoints.Length];
                    for (int i = 0; i < boundaryPoints.Length; i++) edgeIndices[i] = i;
                    edgeMesh.SetIndices(edgeIndices, MeshTopology.Points, 0);
                    edgeFilter.sharedMesh = edgeMesh;
                }
                LastStatus = "Original scan preview loaded: " + data.point_count + " points";
            }
        }

        public int ErasePointsInSphere(Vector3 center, float radiusMeters, bool restore = false)
        {
            if (mesh == null || originalPoints == null || scanNode == null) return 0;
            Vector3 localCenter = scanNode.transform.InverseTransformPoint(center);

            // Bounding box pre-check to eliminate unnecessary O(N) scans when brush is distant
            Bounds b = mesh.bounds;
            b.Expand(radiusMeters * 2.0f);
            if (!b.Contains(localCenter)) return 0;

            float rSq = radiusMeters * radiusMeters;
            int count = 0;
            bool indexed = TryCollectBrushCandidates(localCenter, radiusMeters);
            int workCount = indexed ? brushCandidates.Count : originalPoints.Length;
            for (int position = 0; position < workCount; position++)
            {
                int i = indexed ? brushCandidates[position] : position;
                if ((originalPoints[i] - localCenter).sqrMagnitude <= rSq)
                {
                    if (restore)
                    {
                        if (erasedIndices.Remove(i)) count++;
                    }
                    else
                    {
                        if (erasedIndices.Add(i))
                        {
                            selectedIndices.Remove(i);
                            count++;
                        }
                    }
                }
            }
            if (count > 0)
            {
                ApplyPointMask();
                ApplySelection();
            }
            return count;
        }

        public int SelectPointsInSphere(Vector3 center, float radiusMeters)
        {
            if (mesh == null || originalPoints == null || scanNode == null) return 0;
            Vector3 localCenter = scanNode.transform.InverseTransformPoint(center);
            float radiusSquared = radiusMeters * radiusMeters;
            int added = 0;
            bool indexed = TryCollectBrushCandidates(localCenter, radiusMeters);
            int workCount = indexed ? brushCandidates.Count : originalPoints.Length;
            for (int position = 0; position < workCount; position++)
            {
                int i = indexed ? brushCandidates[position] : position;
                if (!erasedIndices.Contains(i) &&
                    (originalPoints[i] - localCenter).sqrMagnitude <= radiusSquared &&
                    selectedIndices.Add(i)) added++;
            }
            if (added > 0) ApplySelection();
            return added;
        }

        private bool TryCollectBrushCandidates(Vector3 localCenter, float radiusMeters)
        {
            brushCandidates.Clear();
            if (pointSpatialIndex == null || originalPoints == null ||
                !pointSpatialIndex.TryGetCellRange(
                    localCenter.x * 1000f,
                    localCenter.y * 1000f,
                    -localCenter.z * 1000f,
                    radiusMeters * 1000f,
                    out PointCloudCellRange range))
                return false;

            int maximumCandidates = Mathf.Max(1, originalPoints.Length / 8);
            for (int x = range.MinX; x <= range.MaxX; x++)
            for (int y = range.MinY; y <= range.MaxY; y++)
            for (int z = range.MinZ; z <= range.MaxZ; z++)
            {
                int point = pointSpatialIndex.GetCellHead(x, y, z);
                while (point >= 0)
                {
                    if (brushCandidates.Count == maximumCandidates)
                    {
                        brushCandidates.Clear();
                        return false;
                    }
                    brushCandidates.Add(point);
                    point = pointSpatialIndex.GetNextPoint(point);
                }
            }
            return true;
        }

        public HashSet<int> GetSelectedIndices() => new HashSet<int>(selectedIndices);

        public void SetSelectedIndices(IEnumerable<int> indices)
        {
            selectedIndices.Clear();
            if (indices != null)
                foreach (int index in indices)
                    if (index >= 0 && originalPoints != null && index < originalPoints.Length &&
                        !erasedIndices.Contains(index))
                        selectedIndices.Add(index);
            ApplySelection();
        }

        private void ApplySelection()
        {
            if (originalPoints == null) return;
            if (selectedIndices.Count == 0)
            {
                if (selectedNode != null) Destroy(selectedNode);
                selectedNode = null;
                return;
            }
            if (selectedNode == null)
            {
                selectedNode = new GameObject("Selected source preview points");
                selectedNode.transform.SetParent(scanNode.transform, false);
                selectedNode.AddComponent<MeshFilter>();
                selectedNode.AddComponent<MeshRenderer>();
            }
            var selectionMesh = selectedNode.GetComponent<MeshFilter>().mesh;
            selectionMesh.Clear();
            selectionMesh.indexFormat = IndexFormat.UInt32;
            var points = new Vector3[selectedIndices.Count];
            var indices = new int[points.Length];
            int cursor = 0;
            foreach (int index in selectedIndices)
            {
                points[cursor] = originalPoints[index];
                indices[cursor] = cursor++;
            }
            selectionMesh.vertices = points;
            selectionMesh.SetIndices(indices, MeshTopology.Points, 0);
            selectionMesh.RecalculateBounds();
            selectedNode.GetComponent<MeshRenderer>().sharedMaterial =
                selectedPointsMaterial != null ? selectedPointsMaterial : originalScanMaterial;
        }

        public void RestoreAllErasedPoints()
        {
            if (erasedIndices.Count == 0) return;
            erasedIndices.Clear();
            ApplyPointMask();
        }

        public HashSet<int> GetErasedIndices()
        {
            return new HashSet<int>(erasedIndices);
        }

        public BrushStroke[] GetBrushStrokes(bool erased, float radiusMm)
        {
            var source = erased ? erasedIndices : selectedIndices;
            if (originalPoints == null || source.Count == 0) return Array.Empty<BrushStroke>();
            var ordered = new List<int>(source);
            ordered.Sort();
            // shortcut: 128 sampled spheres; use a curve brush contract if dense paths are needed.
            int count = Math.Min(128, ordered.Count);
            var strokes = new BrushStroke[count];
            for (int i = 0; i < count; i++)
            {
                int index = ordered[(int)((long)i * ordered.Count / count)];
                Vector3 p = originalPoints[index];
                strokes[i] = new BrushStroke
                {
                    center = new[] { p.x * 1000f, p.y * 1000f, -p.z * 1000f },
                    radius = radiusMm
                };
            }
            return strokes;
        }

        public void SetErasedIndices(IEnumerable<int> indices)
        {
            if (originalPoints == null) return;
            erasedIndices.Clear();
            if (indices != null)
            {
                foreach (int index in indices)
                {
                    if (index >= 0 && index < originalPoints.Length)
                    {
                        erasedIndices.Add(index);
                        selectedIndices.Remove(index);
                    }
                }
            }
            ApplyPointMask();
            ApplySelection();
        }

        private void ApplyPointMask()
        {
            if (mesh == null || originalPoints == null) return;
            visibleIndices.Clear();
            for (int i = 0; i < originalPoints.Length; i++)
            {
                if (!erasedIndices.Contains(i))
                {
                    visibleIndices.Add(i);
                }
            }
            mesh.SetIndices(visibleIndices, MeshTopology.Points, 0);
        }

        private void OnDestroy()
        {
            requestGeneration++;
            ClearOverlay();
        }
    }
}
