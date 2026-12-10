#nullable enable
using System;
using System.Collections;
using System.Globalization;
using UnityEngine;
using UnityEngine.Networking;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    public sealed class QuestHeatmapViewer : MonoBehaviour
    {
        [SerializeField] private Material? heatmapMaterial;
        [SerializeField] private QuestCaptureBridge? captureBridge;
        [SerializeField] private QuestVrWorkspace? workspace;
        [SerializeField] private GameObject? colorbarRoot;
        [SerializeField] private TextMesh? colorbarTopText;
        [SerializeField] private TextMesh? colorbarNominalText;
        [SerializeField] private TextMesh? colorbarBottomText;
        [SerializeField] private TextMesh? statsSummaryText;
        [SerializeField] private TextMesh? probeTooltipText;
        [SerializeField] private Transform? controllerRayOrigin;
        [SerializeField] private float toleranceMm = 0.05f;

        [Serializable]
        private sealed class HeatmapSummary
        {
            public string? status, result_kind, distance_kind, candidate_id, candidate_sha256;
            public bool calibrated, certified;
            public int point_count;
            public float max_deviation_mm, rms_deviation_mm;
            public float in_tolerance_percentage;
        }

        private Coroutine? fetchRoutine;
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
            fetchRoutine = null;
            if (workspace != null && workspace.Viewport != null)
                workspace.Viewport.ClearHeatmapPoints();
            SetStatus("heatmap_empty");
            if (captureBridge == null || workspace == null ||
                string.IsNullOrEmpty(captureBridge.ProjectId) ||
                string.IsNullOrEmpty(workspace.SelectedCandidateId)) return;
            fetchRoutine = StartCoroutine(FetchHeatmapRoutine(captureBridge, workspace.SelectedCandidateId));
        }

        public void ProbeCurrentPoint()
        {
            string candidateId = workspace == null ? "" : workspace.SelectedCandidateId;
            var viewport = workspace == null ? null : workspace.Viewport;
            if (string.IsNullOrEmpty(candidateId) || controllerRayOrigin == null ||
                viewport == null || !viewport.IsShowingCandidate(candidateId) ||
                !viewport.TryPickHeatmapSample(
                    new Ray(controllerRayOrigin.position, controllerRayOrigin.forward),
                    0.01f, out Color sampleColor))
            {
                SetProbe("heatmap_no_sample");
                return;
            }

            probeComparisonKey = sampleColor.r < 0.5f ? "within_tolerance" : "outside_tolerance";
            SetProbe("heatmap_sample");
        }

        private IEnumerator FetchHeatmapRoutine(QuestCaptureBridge bridge, string candidateId)
        {
            string projectId = bridge.ProjectId;
            string root = bridge.LoopbackBackend.TrimEnd('/');
            string project = UnityWebRequest.EscapeURL(projectId);
            string candidate = UnityWebRequest.EscapeURL(candidateId);
            string plyUrl = root + "/api/v1/projects/" + project +
                "/metrology/heatmap.ply?candidate_id=" + candidate + "&tolerance_mm=" +
                toleranceMm.ToString("R", CultureInfo.InvariantCulture);
            HeatmapSummary? summary = null;
            string? plyText = null;
            using (var request = UnityWebRequest.Get(plyUrl))
            {
                request.timeout = 120;
                if (!string.IsNullOrEmpty(bridge.BearerToken))
                    request.SetRequestHeader("Authorization", "Bearer " + bridge.BearerToken);
                yield return request.SendWebRequest();
                string? summaryJson = request.GetResponseHeader("X-Heatmap-Summary");
                var body = request.downloadHandler;
                if (request.result == UnityWebRequest.Result.Success && body != null &&
                    !string.IsNullOrEmpty(summaryJson))
                {
                    try { summary = JsonUtility.FromJson<HeatmapSummary>(summaryJson); }
                    catch (ArgumentException) { }
                    if (summary != null && string.Equals(request.GetResponseHeader("X-Candidate-SHA256"),
                        summary.candidate_sha256, StringComparison.OrdinalIgnoreCase) &&
                        body.data is { Length: <= 100000000 })
                        plyText = body.text;
                }
            }

            if (workspace == null || captureBridge == null || captureBridge.ProjectId != projectId ||
                workspace.SelectedCandidateId != candidateId || workspace.ProjectLabel == "No project" ||
                summary == null || summary.status != "HEATMAP_GENERATED" ||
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

            var viewport = workspace.Viewport;
            var material = heatmapMaterial;
            bool applied = false;
            if (plyText != null && viewport != null && material != null && viewport.IsShowingCandidate(candidateId))
            {
                try
                {
                    var (points, colors) = QuestHeatmapPly.Parse(plyText, summary.point_count);
                    applied = viewport.ApplyHeatmapPoints(candidateId, points, colors, material);
                }
                catch (FormatException) { }
                catch (OverflowException) { }
            }

            if (applied)
                SetStatus("heatmap_summary", summary.point_count, summary.max_deviation_mm,
                    summary.rms_deviation_mm, summary.in_tolerance_percentage);
            else
                SetStatus("heatmap_changed");
            fetchRoutine = null;
        }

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
