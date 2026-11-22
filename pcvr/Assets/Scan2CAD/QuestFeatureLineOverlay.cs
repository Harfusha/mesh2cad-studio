using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Networking;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// In-VR CAD Feature Line & Crease Edge Overlay for Meta Quest.
    /// Fetches sharp crease edges and boundary loops from the backend feature extractor
    /// and renders crisp CAD-grade wireframe outlines over the physical/digital part in VR space.
    /// </summary>
    public class QuestFeatureLineOverlay : MonoBehaviour
    {
        [Header("Backend & Transforms")]
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private Transform alignedObject;
        [SerializeField] private Material featureLineMaterial;
        [SerializeField] private float lineWidthMeters = 0.002f;
        [SerializeField] private Color lineColor = new Color(0.0f, 0.9f, 1.0f, 0.95f);

        [Header("State")]
        [SerializeField] private bool overlayVisible = true;
        [SerializeField] private int polylineCount = 0;
        private readonly List<LineRenderer> lineRenderers = new List<LineRenderer>();
        private GameObject linesContainer;

        public bool OverlayVisible => overlayVisible;
        public int PolylineCount => polylineCount;

        [Serializable]
        private class PolylineData
        {
            public float[] points;
        }

        [Serializable]
        private class FeatureResponse
        {
            public string status;
            public int crease_segments_count;
            public int boundary_segments_count;
        }

        private void Start()
        {
            if (linesContainer == null)
            {
                linesContainer = new GameObject("CAD Feature Wireframe Lines");
                linesContainer.transform.SetParent(alignedObject != null ? alignedObject : transform, false);
            }
        }

        public void LoadFeatureLines()
        {
            if (captureBridge == null || string.IsNullOrEmpty(captureBridge.ProjectId)) return;
            StartCoroutine(FetchFeatureLinesRoutine());
        }

        private IEnumerator FetchFeatureLinesRoutine()
        {
            string url = captureBridge.LoopbackBackend.TrimEnd('/') +
                         "/api/v1/projects/" + UnityWebRequest.EscapeURL(captureBridge.ProjectId) +
                         "/features/edges?threshold_deg=35.0";

            using (var req = UnityWebRequest.Get(url))
            {
                if (!string.IsNullOrEmpty(captureBridge.BearerToken))
                {
                    req.SetRequestHeader("Authorization", "Bearer " + captureBridge.BearerToken);
                }
                yield return req.SendWebRequest();

                if (req.result == UnityWebRequest.Result.Success)
                {
                    ParseAndRenderLines(req.downloadHandler.text);
                }
            }
        }

        public void ParseAndRenderLines(string jsonText)
        {
            ClearLines();
            if (string.IsNullOrEmpty(jsonText) || linesContainer == null) return;

            var polylines = ExtractPolylinesFromJson(jsonText);
            for (int i = 0; i < polylines.Count; i++)
            {
                RenderPolyline(polylines[i]);
            }
            polylineCount = lineRenderers.Count;
            overlayVisible = true;
        }

        private List<Vector3[]> ExtractPolylinesFromJson(string json)
        {
            var result = new List<Vector3[]>();
            int creaseIdx = json.IndexOf("\"crease_polylines\"", StringComparison.Ordinal);
            if (creaseIdx >= 0)
            {
                ParsePolylineSection(json, creaseIdx, result);
            }
            int boundIdx = json.IndexOf("\"boundary_loops\"", StringComparison.Ordinal);
            if (boundIdx >= 0)
            {
                ParsePolylineSection(json, boundIdx, result);
            }
            return result;
        }

        private void ParsePolylineSection(string json, int sectionStart, List<Vector3[]> outList)
        {
            int arrayStart = json.IndexOf('[', sectionStart);
            if (arrayStart < 0) return;

            int depth = 0;
            int polyStart = -1;
            for (int i = arrayStart; i < json.Length; i++)
            {
                char c = json[i];
                if (c == '[')
                {
                    depth++;
                    if (depth == 2)
                    {
                        polyStart = i;
                    }
                }
                else if (c == ']')
                {
                    if (depth == 2 && polyStart >= 0)
                    {
                        string polyStr = json.Substring(polyStart, i - polyStart + 1);
                        var pts = ParseSinglePolyline(polyStr);
                        if (pts != null && pts.Length >= 2)
                        {
                            outList.Add(pts);
                        }
                        polyStart = -1;
                    }
                    depth--;
                    if (depth == 0) break;
                }
            }
        }

        private Vector3[] ParseSinglePolyline(string polyStr)
        {
            var pts = new List<Vector3>();
            int depth = 0;
            int pointStart = -1;
            for (int i = 0; i < polyStr.Length; i++)
            {
                char c = polyStr[i];
                if (c == '[')
                {
                    depth++;
                    if (depth == 2) pointStart = i + 1;
                }
                else if (c == ']')
                {
                    if (depth == 2 && pointStart >= 0)
                    {
                        string ptStr = polyStr.Substring(pointStart, i - pointStart);
                        string[] coords = ptStr.Split(',');
                        if (coords.Length == 3)
                        {
                            if (float.TryParse(coords[0], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out float x) &&
                                float.TryParse(coords[1], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out float y) &&
                                float.TryParse(coords[2], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out float z))
                            {
                                pts.Add(new Vector3(x * 0.001f, y * 0.001f, z * 0.001f));
                            }
                        }
                        pointStart = -1;
                    }
                    depth--;
                }
            }
            return pts.ToArray();
        }

        public void RenderPolyline(Vector3[] worldPoints)
        {
            if (worldPoints == null || worldPoints.Length < 2 || linesContainer == null) return;

            var lineObj = new GameObject($"CreaseLine_{lineRenderers.Count}");
            lineObj.transform.SetParent(linesContainer.transform, false);

            var lr = lineObj.AddComponent<LineRenderer>();
            lr.useWorldSpace = false;
            lr.startWidth = lineWidthMeters;
            lr.endWidth = lineWidthMeters;
            lr.positionCount = worldPoints.Length;
            lr.SetPositions(worldPoints);

            if (featureLineMaterial != null)
            {
                lr.material = featureLineMaterial;
            }
            lineRenderers.Add(lr);
            polylineCount = lineRenderers.Count;
        }

        public void SetOverlayVisible(bool visible)
        {
            overlayVisible = visible;
            if (linesContainer != null)
            {
                linesContainer.SetActive(visible);
            }
        }

        public void ClearLines()
        {
            foreach (var lr in lineRenderers)
            {
                if (lr != null) Destroy(lr.gameObject);
            }
            lineRenderers.Clear();
            polylineCount = 0;
        }
    }
}
