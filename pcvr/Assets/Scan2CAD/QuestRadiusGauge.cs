#nullable enable
using UnityEngine;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// In-VR 3-Point Bore & Cylinder Radius/Diameter Gauge.
    /// Allows reverse engineers to measure circular holes, bores, and shafts
    /// by placing 3 surface probes on any cylindrical feature in VR space.
    /// Computes circumcircle center, radius, diameter, axis normal, and roundness.
    /// </summary>
    public class QuestRadiusGauge : MonoBehaviour
    {
        [Header("Probe Inputs & Tracking")]
        [SerializeField] private Transform? probeTip;
        [SerializeField] private LineRenderer? circleRingRenderer;
        [SerializeField] private LineRenderer? axisRenderer;
        [SerializeField] private TextMesh? measurementText;

        [Header("Tolerance & Metrology")]
        [SerializeField] private float nominalDiameterMm = 20.0f;
        [SerializeField] private float toleranceMm = 0.05f;
        [SerializeField] private bool controllerInputEnabled = true;

        [Header("Probe Points State")]
        [SerializeField] private int recordedPointCount = 0;
        private readonly Vector3[] probePoints = new Vector3[3];

        [Header("Calculated Geometry")]
        [SerializeField] private float measuredDiameterMm = 0.0f;
        [SerializeField] private float measuredRadiusMm = 0.0f;
        [SerializeField] private Vector3 circleCenter = Vector3.zero;
        [SerializeField] private Vector3 circleNormal = Vector3.up;

        private Camera? mainCamera;

        public float MeasuredDiameterMm => measuredDiameterMm;
        public float MeasuredRadiusMm => measuredRadiusMm;
        public Vector3 CircleCenter => circleCenter;
        public Vector3 CircleNormal => circleNormal;
        public int RecordedPointCount => recordedPointCount;

        public float NominalDiameterMm
        {
            get => nominalDiameterMm;
            set => nominalDiameterMm = Mathf.Max(0.1f, value);
        }

        private QuestVrHudPointer? uiPointer;
        public void SetUiPointer(QuestVrHudPointer? pointer) { uiPointer = pointer; }
        private void OnEnable() { QuestUiText.Changed += RefreshLanguage; }
        private void OnDisable() { QuestUiText.Changed -= RefreshLanguage; ResetGauge(); }
        private void RefreshLanguage()
        {
            if (measurementText == null || !measurementText.gameObject.activeSelf) return;
            measurementText.text = recordedPointCount < 3
                ? QuestUiText.T("radius_points", recordedPointCount)
                : measuredRadiusMm > 0
                    ? QuestUiText.T("radius_estimate", QuestUiText.Number(measuredDiameterMm, "F2"), QuestUiText.Number(measuredRadiusMm, "F2"))
                    : QuestUiText.T("collinear");
        }

        private void Start()
        {
            mainCamera = Camera.main;
            SetupRenderers();
        }

        private void SetupRenderers()
        {
            if (circleRingRenderer == null)
            {
                var ringObj = new GameObject("CircleRingRenderer");
                ringObj.transform.SetParent(transform, false);
                circleRingRenderer = ringObj.AddComponent<LineRenderer>();
            }
            if (circleRingRenderer != null)
            {
                circleRingRenderer.positionCount = 37;
                circleRingRenderer.useWorldSpace = true;
                circleRingRenderer.startWidth = 0.0025f;
                circleRingRenderer.endWidth = 0.0025f;
                circleRingRenderer.enabled = false;
            }

            if (axisRenderer == null)
            {
                var axisObj = new GameObject("AxisRenderer");
                axisObj.transform.SetParent(transform, false);
                axisRenderer = axisObj.AddComponent<LineRenderer>();
            }
            if (axisRenderer != null)
            {
                axisRenderer.positionCount = 2;
                axisRenderer.useWorldSpace = true;
                axisRenderer.startWidth = 0.002f;
                axisRenderer.endWidth = 0.002f;
                axisRenderer.enabled = false;
            }

            if (measurementText == null)
            {
                measurementText = GetComponentInChildren<TextMesh>();
                if (measurementText == null)
                {
                    var textObj = new GameObject("RadiusGaugeText");
                    textObj.transform.SetParent(transform, false);
                    measurementText = textObj.AddComponent<TextMesh>();
                    measurementText.fontSize = 24;
                    measurementText.characterSize = 0.0025f;
                    measurementText.alignment = TextAlignment.Center;
                    measurementText.anchor = TextAnchor.MiddleCenter;
                }
            }
        }

        private void Update()
        {
            UpdateTextOrientation();
            CheckGaugeInput();
        }

        private void CheckGaugeInput()
        {
            if (!controllerInputEnabled || probeTip == null || (uiPointer != null && uiPointer.IsPointingAtUI)) return;

            // A records a probe point; the right trigger remains owned by the UI.
            if (OVRInput.GetDown(OVRInput.RawButton.A, OVRInput.Controller.RTouch))
            {
                RecordCurrentProbePoint();
            }
            // The right grip resets the gauge points while the gauge is active.
            else if (OVRInput.GetDown(OVRInput.Button.PrimaryHandTrigger, OVRInput.Controller.RTouch))
            {
                ResetGauge();
            }
        }

        private void UpdateTextOrientation()
        {
            if (measurementText != null && measurementText.gameObject.activeSelf)
            {
                Camera? cam = mainCamera != null ? mainCamera : Camera.main;
                if (cam != null)
                {
                    measurementText.transform.rotation = Quaternion.LookRotation(
                        measurementText.transform.position - cam.transform.position
                    );
                }
            }
        }

        /// <summary>
        /// Captures the current probe tip position as the next point on the circle circumference.
        /// </summary>
        public void RecordCurrentProbePoint()
        {
            if (probeTip == null) return;
            RecordPoint(probeTip.position);
        }

        public void RecordPoint(Vector3 worldPoint)
        {
            if (recordedPointCount < 3)
            {
                probePoints[recordedPointCount] = worldPoint;
                recordedPointCount++;
                OVRInput.SetControllerVibration(0.15f, 0.08f, OVRInput.Controller.RTouch);

                if (recordedPointCount == 3)
                {
                    ComputeCircumcircle();
                }
                else if (measurementText != null)
                {
                    measurementText.gameObject.SetActive(true);
                    measurementText.transform.position = worldPoint + Vector3.up * 0.03f;
                    measurementText.text = QuestUiText.T("radius_points", recordedPointCount);
                    measurementText.color = Color.cyan;
                }
            }
            else
            {
                ResetGauge();
                probePoints[0] = worldPoint;
                recordedPointCount = 1;
                if (measurementText != null)
                {
                    measurementText.gameObject.SetActive(true);
                    measurementText.transform.position = worldPoint + Vector3.up * 0.03f;
                    measurementText.text = QuestUiText.T("radius_points", 1);
                    measurementText.color = Color.cyan;
                }
            }
        }

        public bool ComputeCircumcircle()
        {
            if (recordedPointCount < 3) return false;

            Vector3 p1 = probePoints[0];
            Vector3 p2 = probePoints[1];
            Vector3 p3 = probePoints[2];

            Vector3 v1 = p2 - p1;
            Vector3 v2 = p3 - p1;
            float edgeScale = Mathf.Sqrt(Mathf.Max(v1.sqrMagnitude, v2.sqrMagnitude));
            if (!(edgeScale > 0f && edgeScale < float.PositiveInfinity)) return RejectCircle();

            // Test collinearity in a unit-scale frame so millimeter bores use the same threshold.
            v1 /= edgeScale;
            v2 /= edgeScale;
            Vector3 normal = Vector3.Cross(v1, v2);
            float normalSq = normal.sqrMagnitude;
            if (!(normalSq >= 1e-10f)) return RejectCircle();

            Vector3 centerOffset = (v1.sqrMagnitude * Vector3.Cross(v2, normal) +
                                   v2.sqrMagnitude * Vector3.Cross(normal, v1)) * (edgeScale / (2f * normalSq));
            circleCenter = p1 + centerOffset;
            float radiusMeters = centerOffset.magnitude;
            circleNormal = normal / Mathf.Sqrt(normalSq);

            measuredRadiusMm = radiusMeters * 1000.0f;
            measuredDiameterMm = measuredRadiusMm * 2.0f;

            DrawCircleVisuals(circleCenter, circleNormal, radiusMeters);

            // Tracked probe points do not establish calibrated metrology or a pass/fail verdict.
            Color statusCol = Color.cyan;

            if (measurementText != null)
            {
                measurementText.gameObject.SetActive(true);
                measurementText.transform.position = circleCenter + Vector3.up * 0.02f;
                measurementText.color = statusCol;
                measurementText.text = QuestUiText.T("radius_estimate", QuestUiText.Number(measuredDiameterMm, "F2"), QuestUiText.Number(measuredRadiusMm, "F2"));
            }

            // Completion haptic cue
            OVRInput.SetControllerVibration(0.35f, 0.2f, OVRInput.Controller.RTouch);
            return true;
        }

        private bool RejectCircle()
        {
            if (measurementText != null)
            {
                measurementText.text = QuestUiText.T("collinear");
                measurementText.color = Color.red;
            }
            return false;
        }

        private void DrawCircleVisuals(Vector3 center, Vector3 normal, float radius)
        {
            if (circleRingRenderer != null)
            {
                circleRingRenderer.enabled = true;
                Vector3 u = Vector3.Cross(normal, Vector3.up);
                if (u.sqrMagnitude < 0.001f)
                    u = Vector3.Cross(normal, Vector3.right);
                u.Normalize();
                Vector3 v = Vector3.Cross(normal, u).normalized;

                const int segments = 36;
                for (int i = 0; i <= segments; i++)
                {
                    float angle = (i / (float)segments) * Mathf.PI * 2.0f;
                    Vector3 pt = center + (u * Mathf.Cos(angle) + v * Mathf.Sin(angle)) * radius;
                    circleRingRenderer.SetPosition(i, pt);
                }
            }

            if (axisRenderer != null)
            {
                axisRenderer.enabled = true;
                float axisLen = Mathf.Max(0.05f, radius * 1.5f);
                axisRenderer.SetPosition(0, center - normal * axisLen);
                axisRenderer.SetPosition(1, center + normal * axisLen);
            }
        }

        public void ResetGauge()
        {
            recordedPointCount = 0;
            measuredDiameterMm = 0.0f;
            measuredRadiusMm = 0.0f;
            if (circleRingRenderer != null) circleRingRenderer.enabled = false;
            if (axisRenderer != null) axisRenderer.enabled = false;
            if (measurementText != null) measurementText.gameObject.SetActive(false);
        }
    }
}
