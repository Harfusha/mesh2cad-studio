using System;
using UnityEngine;

namespace Scan2CAD
{
    /// <summary>
    /// In-VR 3D Deviation Heatmap & Metrology Inspector.
    /// Visualizes surface deviation against CAD ground truth with +/- mm signed color ramp,
    /// a 3D floating colorbar legend, statistical pass/fail metrics (<= 0.05 mm),
    /// and controller raycast point inspection.
    /// </summary>
    public class QuestHeatmapViewer : MonoBehaviour
    {
        [Header("Heatmap Rendering")]
        [SerializeField] private Material heatmapMaterial;
        [SerializeField] private MeshFilter targetMeshFilter;
        [SerializeField] private MeshRenderer targetMeshRenderer;

        [Header("Tolerance Bands")]
        [SerializeField] private float toleranceMm = 0.05f;
        [SerializeField] private float maxRangeMm = 1.0f;

        [Header("Floating 3D Colorbar Legend")]
        [SerializeField] private GameObject colorbarRoot;
        [SerializeField] private TextMesh colorbarTopText;
        [SerializeField] private TextMesh colorbarNominalText;
        [SerializeField] private TextMesh colorbarBottomText;
        [SerializeField] private TextMesh statsSummaryText;

        [Header("Raycast Surface Inspector")]
        [SerializeField] private Transform controllerRayOrigin;
        [SerializeField] private LineRenderer inspectorRay;
        [SerializeField] private TextMesh probeTooltipText;
        [SerializeField] private bool inspectorActive = true;

        [Header("Metrics")]
        [SerializeField] private float measuredRmsMm = 0.0f;
        [SerializeField] private float inToleranceRatio = 1.0f;

        public float MeasuredRmsMm => measuredRmsMm;
        public float InToleranceRatio => inToleranceRatio;
        public float ToleranceMm => toleranceMm;

        private void Start()
        {
            UpdateLegendLabels();
            if (inspectorRay != null)
            {
                inspectorRay.positionCount = 2;
            }
        }

        private void Update()
        {
            if (inspectorActive && controllerRayOrigin != null)
            {
                UpdateSurfaceProbe();
            }
        }

        public void ApplyHeatmap(float[] deviationsMm, Mesh mesh = null)
        {
            if (mesh == null && targetMeshFilter != null)
            {
                mesh = targetMeshFilter.sharedMesh;
            }
            if (mesh == null || deviationsMm == null || deviationsMm.Length == 0) return;

            int count = Mathf.Min(mesh.vertexCount, deviationsMm.Length);
            Color[] colors = new Color[mesh.vertexCount];

            float sumSq = 0.0f;
            int inTolCount = 0;

            for (int i = 0; i < mesh.vertexCount; i++)
            {
                float dev = i < count ? deviationsMm[i] : 0.0f;
                // Store signed deviation directly in red channel for shader
                colors[i] = new Color(dev, 0f, 0f, 1f);

                sumSq += dev * dev;
                if (Mathf.Abs(dev) <= toleranceMm)
                {
                    inTolCount++;
                }
            }

            mesh.colors = colors;
            measuredRmsMm = Mathf.Sqrt(sumSq / Mathf.Max(1, count));
            inToleranceRatio = (float)inTolCount / Mathf.Max(1, count);

            if (targetMeshRenderer != null && heatmapMaterial != null)
            {
                heatmapMaterial.SetFloat("_ToleranceMm", toleranceMm);
                heatmapMaterial.SetFloat("_MaxDeviationMm", maxRangeMm);
                targetMeshRenderer.sharedMaterial = heatmapMaterial;
            }

            UpdateLegendLabels();
        }

        public void UpdateLegendLabels()
        {
            if (colorbarTopText != null)
                colorbarTopText.text = $"+{maxRangeMm:F2} mm (Excess)";
            if (colorbarNominalText != null)
                colorbarNominalText.text = $"±{toleranceMm:F3} mm (Nominal)";
            if (colorbarBottomText != null)
                colorbarBottomText.text = $"-{maxRangeMm:F2} mm (Undercut)";

            if (statsSummaryText != null)
            {
                statsSummaryText.text = $"RMS: {measuredRmsMm:F3} mm | In-Tol: {inToleranceRatio * 100f:F1}%";
            }
        }

        private void UpdateSurfaceProbe()
        {
            Ray ray = new Ray(controllerRayOrigin.position, controllerRayOrigin.forward);
            RaycastHit hit;

            bool hasHit = Physics.Raycast(ray, out hit, 5.0f);
            if (inspectorRay != null)
            {
                inspectorRay.SetPosition(0, controllerRayOrigin.position);
                inspectorRay.SetPosition(1, hasHit ? hit.point : controllerRayOrigin.position + controllerRayOrigin.forward * 2.0f);
            }

            if (probeTooltipText != null)
            {
                if (hasHit)
                {
                    probeTooltipText.gameObject.SetActive(true);
                    probeTooltipText.transform.position = hit.point + Vector3.up * 0.02f;
                    if (Camera.main != null)
                    {
                        probeTooltipText.transform.rotation = Quaternion.LookRotation(
                            probeTooltipText.transform.position - Camera.main.transform.position
                        );
                    }

                    // Query mesh vertex color near hit point
                    MeshFilter mf = hit.collider.GetComponent<MeshFilter>();
                    if (mf != null && mf.sharedMesh != null && mf.sharedMesh.colors != null && mf.sharedMesh.colors.Length > 0)
                    {
                        int triIndex = hit.triangleIndex;
                        if (triIndex >= 0 && triIndex * 3 + 2 < mf.sharedMesh.triangles.Length)
                        {
                            int v0 = mf.sharedMesh.triangles[triIndex * 3];
                            float dev = mf.sharedMesh.colors[v0].r;
                            string status = Mathf.Abs(dev) <= toleranceMm ? "PASS" : "OUT";
                            probeTooltipText.text = $"{dev:+0.000;-0.000;0.000} mm [{status}]";
                        }
                    }
                    else
                    {
                        probeTooltipText.text = "Surface Hit";
                    }
                }
                else
                {
                    probeTooltipText.gameObject.SetActive(false);
                }
            }
        }

        public void SetTolerance(float tolMm, float maxMm)
        {
            toleranceMm = tolMm;
            maxRangeMm = maxMm;
            if (heatmapMaterial != null)
            {
                heatmapMaterial.SetFloat("_ToleranceMm", toleranceMm);
                heatmapMaterial.SetFloat("_MaxDeviationMm", maxRangeMm);
            }
            UpdateLegendLabels();
        }

        public void ToggleLegend(bool show)
        {
            if (colorbarRoot != null)
            {
                colorbarRoot.SetActive(show);
            }
        }
    }
}
