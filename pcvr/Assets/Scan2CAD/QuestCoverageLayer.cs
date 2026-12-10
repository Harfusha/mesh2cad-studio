#nullable enable
using System;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    [Serializable]
    internal sealed class QuestCoverageData
    {
        public int version;
        public float[]? single_view_xyz_mm, open_edge_xyz_mm;
    }

    internal sealed class QuestCoverageLayer
    {
        private GameObject? node;
        private Mesh? mesh;
        public bool HasData => node != null;
        public bool Visible { get; private set; } = true;

        public void Toggle()
        {
            if (node == null) return;
            Visible = !Visible;
            node.SetActive(Visible);
        }

        public void Show(QuestCoverageData? data, Transform? parent, Material? material, bool rightHanded)
        {
            Clear();
            if (data == null || parent == null || material == null) return;
            var oneAngle = data.single_view_xyz_mm ?? Array.Empty<float>();
            var openEdges = data.open_edge_xyz_mm ?? Array.Empty<float>();
            if (!Valid(oneAngle, 400) || !Valid(openEdges, 240) || oneAngle.Length + openEdges.Length == 0) return;

            var positions = new Vector3[(oneAngle.Length + openEdges.Length) / 3];
            var colors = new Color32[positions.Length];
            var indices = new int[positions.Length];
            int oneAngleCount = oneAngle.Length / 3;
            var amber = new Color32(255, 164, 52, 255);
            var red = new Color32(255, 80, 95, 255);
            float zSign = rightHanded ? -.001f : .001f;
            for (int i = 0; i < positions.Length; i++)
            {
                bool singleView = i < oneAngleCount;
                var layer = singleView ? oneAngle : openEdges;
                int offset = 3 * (singleView ? i : i - oneAngleCount);
                positions[i] = new Vector3(layer[offset] * .001f, layer[offset + 1] * .001f, layer[offset + 2] * zSign);
                colors[i] = singleView ? amber : red;
                indices[i] = i;
            }
            mesh = new Mesh { name = "Scan coverage evidence", vertices = positions, colors32 = colors };
            mesh.SetIndices(indices, MeshTopology.Points, 0);
            mesh.RecalculateBounds();
            node = new GameObject("Scan coverage", typeof(MeshFilter), typeof(MeshRenderer));
            node.transform.SetParent(parent, false);
            node.GetComponent<MeshFilter>().sharedMesh = mesh;
            node.GetComponent<MeshRenderer>().sharedMaterial = material;
            node.SetActive(Visible);
        }

        public void Clear()
        {
            if (node != null)
            {
                node.SetActive(false);
                UnityEngine.Object.Destroy(node);
            }
            if (mesh != null) UnityEngine.Object.Destroy(mesh);
            node = null;
            mesh = null;
        }

        private static bool Valid(float[] points, int limit) =>
            points.Length % 3 == 0 && points.Length <= limit * 3 &&
            !Array.Exists(points, value => float.IsNaN(value) || float.IsInfinity(value));
    }
}
