using System;
using System.Collections;
using UnityEngine;
using UnityEngine.Networking;
using Scan2CAD.PCVR;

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
        [Header("Heatmap Rendering & Backend")]
        [SerializeField] private Material heatmapMaterial;
        [SerializeField] private MeshFilter targetMeshFilter;
        [SerializeField] private MeshRenderer targetMeshRenderer;
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private QuestVrWorkspace workspace;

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

        private Camera mainCamera;
        private int[] cachedTriangles;
        private float[] cachedDeviations;
        private bool[] cachedDeviationValid;

        public float MeasuredRmsMm => measuredRmsMm;
        public float InToleranceRatio => inToleranceRatio;
        public float ToleranceMm => toleranceMm;

        private void Start()
        {
            mainCamera = Camera.main;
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
            cachedDeviations = new float[mesh.vertexCount];
            cachedDeviationValid = new bool[mesh.vertexCount];

            float sumSq = 0.0f;
            int inTolCount = 0;
            int validCount = 0;

            for (int i = 0; i < mesh.vertexCount; i++)
            {
                bool valid = i < count && !float.IsNaN(deviationsMm[i]) && !float.IsInfinity(deviationsMm[i]);
                float dev = valid ? deviationsMm[i] : 0.0f;
                colors[i] = new Color(dev, valid ? 1f : 0f, 0f, 1f);
                cachedDeviations[i] = valid ? dev : float.NaN;
                cachedDeviationValid[i] = valid;

                if (!valid) continue;
                sumSq += dev * dev;
                validCount++;
                if (Mathf.Abs(dev) <= toleranceMm)
                {
                    inTolCount++;
                }
            }

            mesh.colors = colors;
            cachedTriangles = mesh.triangles;
            measuredRmsMm = validCount > 0 ? Mathf.Sqrt(sumSq / validCount) : float.NaN;
            inToleranceRatio = validCount > 0 ? (float)inTolCount / validCount : 0f;

            if (targetMeshRenderer != null && heatmapMaterial != null)
            {
                heatmapMaterial.SetFloat("_ToleranceMm", toleranceMm);
                heatmapMaterial.SetFloat("_MaxDeviationMm", maxRangeMm);
                targetMeshRenderer.sharedMaterial = heatmapMaterial;
            }

            UpdateLegendLabels();
        }

        public void FetchAndApplyMetrologyReport()
        {
            if (captureBridge == null || string.IsNullOrEmpty(captureBridge.ProjectId)) return;
            StartCoroutine(FetchMetrologyRoutine());
        }

        private IEnumerator FetchMetrologyRoutine()
        {
            string candidateId = workspace != null ? workspace.SelectedCandidateId : "";
            if (string.IsNullOrEmpty(candidateId)) yield break;
            string url = captureBridge.LoopbackBackend.TrimEnd('/') +
                         "/api/v1/projects/" + UnityWebRequest.EscapeURL(captureBridge.ProjectId) +
                         "/metrology/report?candidate_id=" + UnityWebRequest.EscapeURL(candidateId) +
                         "&tolerance_mm=" + toleranceMm.ToString("F3", System.Globalization.CultureInfo.InvariantCulture);

            using (var req = UnityWebRequest.Get(url))
            {
                if (!string.IsNullOrEmpty(captureBridge.BearerToken))
                {
                    req.SetRequestHeader("Authorization", "Bearer " + captureBridge.BearerToken);
                }
                yield return req.SendWebRequest();
                if (req.result == UnityWebRequest.Result.Success)
                {
                    ParseMetrologySummary(req.downloadHandler.text);
                }
            }
        }

        public void ParseMetrologySummary(string json)
        {
            if (string.IsNullOrEmpty(json)) return;

            string status = "UNKNOWN";
            int statusIdx = json.IndexOf("\"overall_status\":\"", StringComparison.Ordinal);
            if (statusIdx >= 0)
            {
                int end = json.IndexOf('"', statusIdx + 18);
                if (end > statusIdx) status = json.Substring(statusIdx + 18, end - (statusIdx + 18));
            }

            int rmsIdx = json.IndexOf("\"rms_mm\":", StringComparison.Ordinal);
            if (rmsIdx >= 0)
            {
                int end = json.IndexOfAny(new[] { ',', '}', '\n' }, rmsIdx + 9);
                if (end > rmsIdx && float.TryParse(json.Substring(rmsIdx + 9, end - (rmsIdx + 9)),
                    System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out float r))
                {
                    measuredRmsMm = r;
                }
            }

            float passRate = 0f;
            int passIdx = json.IndexOf("\"pass_rate_percent\":", StringComparison.Ordinal);
            if (passIdx >= 0)
            {
                int end = json.IndexOfAny(new[] { ',', '}', '\n' }, passIdx + 20);
                if (end > passIdx && float.TryParse(json.Substring(passIdx + 20, end - (passIdx + 20)),
                    System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out float p))
                {
                    passRate = p;
                    inToleranceRatio = p / 100.0f;
                }
            }

            if (statsSummaryText != null)
            {
                statsSummaryText.text = $"GD&T: {status} | RMS: {measuredRmsMm:F3} mm | Pass: {passRate:F1}%";
                statsSummaryText.color = status == "PASS" ? Color.green : Color.yellow;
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
                    Camera cam = mainCamera != null ? mainCamera : Camera.main;
                    if (cam != null)
                    {
                        probeTooltipText.transform.rotation = Quaternion.LookRotation(
                            probeTooltipText.transform.position - cam.transform.position
                        );
                    }

                    // Query mesh deviation near hit point with barycentric interpolation
                    int triIndex = hit.triangleIndex;
                    if (cachedTriangles != null && cachedDeviations != null &&
                        triIndex >= 0 && triIndex * 3 + 2 < cachedTriangles.Length)
                    {
                        int v0 = cachedTriangles[triIndex * 3];
                        int v1 = cachedTriangles[triIndex * 3 + 1];
                        int v2 = cachedTriangles[triIndex * 3 + 2];
                        if (v0 < cachedDeviations.Length && v1 < cachedDeviations.Length && v2 < cachedDeviations.Length &&
                            cachedDeviationValid[v0] && cachedDeviationValid[v1] && cachedDeviationValid[v2])
                        {
                            Vector3 b = hit.barycentricCoordinate;
                            float dev = b.x * cachedDeviations[v0] + b.y * cachedDeviations[v1] + b.z * cachedDeviations[v2];
                            string status = Mathf.Abs(dev) <= toleranceMm ? "PASS" : "OUT";
                            probeTooltipText.text = $"{dev:+0.000;-0.000;0.000} mm [{status}]";
                        }
                        else
                        {
                            probeTooltipText.text = "Surface Hit";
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
