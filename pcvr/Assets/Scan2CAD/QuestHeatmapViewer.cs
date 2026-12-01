using System;
using System.Collections;
using System.Globalization;
using System.IO;
using UnityEngine;
using UnityEngine.Networking;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    public sealed class QuestHeatmapViewer : MonoBehaviour
    {
        [SerializeField] private Material heatmapMaterial;
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private GameObject colorbarRoot;
        [SerializeField] private TextMesh colorbarTopText;
        [SerializeField] private TextMesh colorbarNominalText;
        [SerializeField] private TextMesh colorbarBottomText;
        [SerializeField] private TextMesh statsSummaryText;
        [SerializeField] private TextMesh probeTooltipText;
        [SerializeField] private Transform controllerRayOrigin;
        [SerializeField] private float toleranceMm = 0.05f;

        [Serializable]
        private sealed class HeatmapSummary
        {
            public string status, result_kind, distance_kind, candidate_id, candidate_sha256, ply_url;
            public bool calibrated, certified;
            public int point_count;
            public float min_deviation_mm, max_deviation_mm, rms_deviation_mm;
            public float in_tolerance_percentage, tolerance_band_mm;
        }

        private Coroutine fetchRoutine;
        private string statusKey = "heatmap_empty", probeKey = "heatmap_probe", probeComparisonKey = "within_tolerance";
        private object[] statusArgs = Array.Empty<object>(), probeArgs = Array.Empty<object>();
        private void RefreshLanguage()
        {
            if (statsSummaryText != null) statsSummaryText.text = QuestUiText.T(statusKey, statusArgs);
            if (probeTooltipText != null) probeTooltipText.text = probeKey == "heatmap_sample"
                ? QuestUiText.T(probeKey, QuestUiText.T(probeComparisonKey)) : QuestUiText.T(probeKey, probeArgs);
            UpdateLegendLabels();
        }
        private void SetProbe(string key, params object[] args)
        { probeKey = key; probeArgs = args; RefreshLanguage(); }

        private void OnEnable()
        {
            if (colorbarRoot != null) colorbarRoot.SetActive(true);
            QuestUiText.Changed += RefreshLanguage;
            SetProbe("heatmap_probe");
        }

        private void OnDisable()
        {
            QuestUiText.Changed -= RefreshLanguage;
            if (fetchRoutine != null) StopCoroutine(fetchRoutine);
            fetchRoutine = null;
            if (workspace != null && workspace.Viewport != null)
                workspace.Viewport.ClearHeatmapPoints();
            if (colorbarRoot != null) colorbarRoot.SetActive(false);
        }

        public void FetchAndApplyMetrologyReport()
        {
            if (fetchRoutine != null) StopCoroutine(fetchRoutine);
            if (workspace != null && workspace.Viewport != null)
                workspace.Viewport.ClearHeatmapPoints();
            SetStatus("heatmap_empty");
            if (captureBridge == null || workspace == null ||
                string.IsNullOrEmpty(captureBridge.ProjectId) ||
                string.IsNullOrEmpty(workspace.SelectedCandidateId)) return;
            fetchRoutine = StartCoroutine(FetchHeatmapRoutine(workspace.SelectedCandidateId));
        }

        public void ProbeCurrentPoint()
        {
            string candidateId = workspace != null ? workspace.SelectedCandidateId : "";
            if (string.IsNullOrEmpty(candidateId) || controllerRayOrigin == null ||
                workspace.Viewport == null || !workspace.Viewport.IsShowingCandidate(candidateId) ||
                !workspace.Viewport.TryPickHeatmapSample(
                    new Ray(controllerRayOrigin.position, controllerRayOrigin.forward),
                    0.01f, out Color sampleColor))
            {
                SetProbe("heatmap_no_sample");
                return;
            }

            probeComparisonKey = sampleColor.r < 0.5f ? "within_tolerance" : "outside_tolerance";
            SetProbe("heatmap_sample");
        }

        private IEnumerator FetchHeatmapRoutine(string candidateId)
        {
            string root = captureBridge.LoopbackBackend.TrimEnd('/');
            string project = UnityWebRequest.EscapeURL(captureBridge.ProjectId);
            string candidate = UnityWebRequest.EscapeURL(candidateId);
            string plyUrl = root + "/api/v1/projects/" + project +
                "/metrology/heatmap.ply?candidate_id=" + candidate + "&tolerance_mm=" +
                toleranceMm.ToString("R", CultureInfo.InvariantCulture);
            HeatmapSummary summary = null;
            Vector3[] points = null;
            Color[] colors = null;
            using (var request = UnityWebRequest.Get(plyUrl))
            {
                request.timeout = 120;
                Authorize(request);
                yield return request.SendWebRequest();
                string summaryJson = request.GetResponseHeader("X-Heatmap-Summary");
                if (request.result == UnityWebRequest.Result.Success &&
                    request.downloadHandler.data != null && request.downloadHandler.data.Length <= 100000000 &&
                    !string.IsNullOrEmpty(summaryJson))
                {
                    try { summary = JsonUtility.FromJson<HeatmapSummary>(summaryJson); }
                    catch (ArgumentException) { }
                    if (string.Equals(request.GetResponseHeader("X-Candidate-SHA256"),
                        summary != null ? summary.candidate_sha256 : null, StringComparison.OrdinalIgnoreCase) &&
                        summary != null)
                    {
                        try { ParsePly(request.downloadHandler.text, summary.point_count, out points, out colors); }
                        catch (FormatException) { }
                        catch (OverflowException) { }
                    }
                }
            }

            if (!IsCurrentCandidate(candidateId) || summary == null ||
                summary.status != "HEATMAP_GENERATED" ||
                summary.result_kind != "GEOMETRIC_DISTANCE_ESTIMATE" ||
                summary.calibrated || summary.certified ||
                summary.candidate_id != candidateId || string.IsNullOrEmpty(summary.candidate_sha256) ||
                summary.point_count <= 0 || summary.point_count > 500000 ||
                (summary.distance_kind != "EXACT_POINT_TO_TRIANGLE_UNSIGNED" &&
                 summary.distance_kind != "NEAREST_REFERENCE_POINT_UNSIGNED"))
            {
                SetStatus("heatmap_unavailable");
                fetchRoutine = null;
                yield break;
            }

            if (!IsCurrentCandidate(candidateId) || points == null || colors == null ||
                workspace.Viewport == null || !workspace.Viewport.IsShowingCandidate(candidateId) ||
                !workspace.Viewport.ApplyHeatmapPoints(candidateId, Flatten(points), colors, heatmapMaterial))
            {
                SetStatus("heatmap_changed");
                fetchRoutine = null;
                yield break;
            }

            SetStatus("heatmap_summary", summary.point_count, summary.max_deviation_mm,
                summary.rms_deviation_mm, summary.in_tolerance_percentage);
            fetchRoutine = null;
        }

        private bool IsCurrentCandidate(string candidateId) =>
            workspace != null && captureBridge != null &&
            workspace.SelectedCandidateId == candidateId &&
            workspace.ProjectLabel != "No project";

        private void Authorize(UnityWebRequest request)
        {
            if (!string.IsNullOrEmpty(captureBridge.BearerToken))
                request.SetRequestHeader("Authorization", "Bearer " + captureBridge.BearerToken);
        }

        private static float[] Flatten(Vector3[] points)
        {
            var flat = new float[points.Length * 3];
            for (int i = 0; i < points.Length; ++i)
            {
                flat[3 * i] = points[i].x;
                flat[3 * i + 1] = points[i].y;
                flat[3 * i + 2] = points[i].z;
            }
            return flat;
        }

        private static void ParsePly(string text, int expectedCount, out Vector3[] points, out Color[] colors)
        {
            points = null;
            colors = null;
            using (var reader = new StringReader(text ?? ""))
            {
                if (reader.ReadLine() != "ply" || reader.ReadLine() != "format ascii 1.0")
                    throw new FormatException("Unsupported heatmap PLY format");
                string line;
                int vertexCount = -1;
                int property = 0;
                string[] expected = { "property float x", "property float y", "property float z",
                    "property uchar red", "property uchar green", "property uchar blue" };
                bool endHeader = false;
                while ((line = reader.ReadLine()) != null)
                {
                    if (line.StartsWith("element vertex ", StringComparison.Ordinal))
                        vertexCount = int.Parse(line.Substring(15), CultureInfo.InvariantCulture);
                    else if (property < expected.Length && line.StartsWith("property ", StringComparison.Ordinal))
                    {
                        if (line != expected[property++]) throw new FormatException("Unexpected heatmap PLY property");
                    }
                    else if (line == "end_header") { endHeader = true; break; }
                }
                if (!endHeader || vertexCount != expectedCount || vertexCount <= 0 || vertexCount > 500000 || property != 6)
                    throw new FormatException("Invalid heatmap PLY header");

                points = new Vector3[vertexCount];
                colors = new Color[vertexCount];
                Span<int> positions = stackalloc int[12];
                for (int i = 0; i < vertexCount; ++i)
                {
                    string row = reader.ReadLine() ?? "";
                    int count = 0, pos = 0;
                    while (pos < row.Length)
                    {
                        while (pos < row.Length && char.IsWhiteSpace(row[pos])) ++pos;
                        if (pos == row.Length) break;
                        if (count == 6) throw new FormatException("Invalid heatmap PLY vertex");
                        positions[count * 2] = pos;
                        while (pos < row.Length && !char.IsWhiteSpace(row[pos])) ++pos;
                        positions[count * 2 + 1] = pos - positions[count * 2];
                        ++count;
                    }
                    if (count != 6) throw new FormatException("Invalid heatmap PLY vertex");
                    float x = float.Parse(row.AsSpan(positions[0], positions[1]), NumberStyles.Float | NumberStyles.AllowThousands, CultureInfo.InvariantCulture);
                    float y = float.Parse(row.AsSpan(positions[2], positions[3]), NumberStyles.Float | NumberStyles.AllowThousands, CultureInfo.InvariantCulture);
                    float z = float.Parse(row.AsSpan(positions[4], positions[5]), NumberStyles.Float | NumberStyles.AllowThousands, CultureInfo.InvariantCulture);
                    int r = int.Parse(row.AsSpan(positions[6], positions[7]), NumberStyles.Integer, CultureInfo.InvariantCulture);
                    int g = int.Parse(row.AsSpan(positions[8], positions[9]), NumberStyles.Integer, CultureInfo.InvariantCulture);
                    int b = int.Parse(row.AsSpan(positions[10], positions[11]), NumberStyles.Integer, CultureInfo.InvariantCulture);
                    if (!Finite(x) || !Finite(y) || !Finite(z) || Mathf.Abs(x) > 1e9f ||
                        Mathf.Abs(y) > 1e9f || Mathf.Abs(z) > 1e9f ||
                        r < 0 || r > 255 || g < 0 || g > 255 || b < 0 || b > 255)
                        throw new FormatException("Out-of-range heatmap PLY vertex");
                    points[i] = new Vector3(x, y, z);
                    colors[i] = new Color(r / 255f, g / 255f, b / 255f, 1f);
                }
            }
        }

        private static bool Finite(float value) => !float.IsNaN(value) && !float.IsInfinity(value);

        private void SetStatus(string key, params object[] args)
        { statusKey = key; statusArgs = args; RefreshLanguage(); }

        private void UpdateLegendLabels()
        {
            if (colorbarTopText != null) colorbarTopText.text = QuestUiText.T("distance_max");
            if (colorbarNominalText != null) colorbarNominalText.text = QuestUiText.T("tolerance", QuestUiText.Number(toleranceMm, "0.###"));
            if (colorbarBottomText != null) colorbarBottomText.text = QuestUiText.T("distance_nominal");
        }

        public void ToggleLegend(bool show)
        {
            if (colorbarRoot != null) colorbarRoot.SetActive(show);
        }
    }
}
