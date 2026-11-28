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
        [SerializeField] private QuestCaptureBridge bridge;
        [SerializeField] private Transform alignedObject;
        [SerializeField] private Material originalScanMaterial;
        [SerializeField] private Material possibleOpenEdgesMaterial;
        private Mesh mesh;
        private Mesh edgeMesh;
        private GameObject scanNode;
        private GameObject openEdgeNode;
        private int requestGeneration;
        private Vector3[] originalPoints;
        private readonly HashSet<int> erasedIndices = new HashSet<int>();
        private readonly List<int> visibleIndices = new List<int>();

        private void ClearOverlay()
        {
            if (scanNode != null) Destroy(scanNode);
            if (openEdgeNode != null) Destroy(openEdgeNode);
            if (mesh != null) Destroy(mesh);
            if (edgeMesh != null) Destroy(edgeMesh);
            scanNode = null;
            openEdgeNode = null;
            mesh = null;
            edgeMesh = null;
            originalPoints = null;
            erasedIndices.Clear();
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
                    data.units != "mm" || data.xyz_mm == null ||
                    data.xyz_mm.Length != data.point_count * 3)
                {
                    LastStatus = "The source scan needs physical scale calibration";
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
                erasedIndices.Clear();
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
            for (int i = 0; i < originalPoints.Length; i++)
            {
                if ((originalPoints[i] - localCenter).sqrMagnitude <= rSq)
                {
                    if (restore)
                    {
                        if (erasedIndices.Remove(i)) count++;
                    }
                    else
                    {
                        if (erasedIndices.Add(i)) count++;
                    }
                }
            }
            if (count > 0)
            {
                ApplyPointMask();
            }
            return count;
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

        public void SetErasedIndices(IEnumerable<int> indices)
        {
            erasedIndices.Clear();
            if (indices != null)
            {
                foreach (int idx in indices)
                {
                    erasedIndices.Add(idx);
                }
            }
            ApplyPointMask();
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
