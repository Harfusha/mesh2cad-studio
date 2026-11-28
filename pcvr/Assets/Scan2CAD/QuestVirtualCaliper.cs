using System;
using UnityEngine;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// In-VR Virtual 3D Caliper for millimeter-precision metrology and reference calibration.
    /// Features two draggable/grabbable jaw probes, live distance measurement,
    /// dynamic 3D dimension line, and 1-click submission to the optical calibration backend.
    /// </summary>
    public class QuestVirtualCaliper : MonoBehaviour
    {
        [Header("Probe Anchors")]
        [SerializeField] private Transform probeA;
        [SerializeField] private Transform probeB;
        [SerializeField] private LineRenderer dimensionLine;
        [SerializeField] private TextMesh measurementText;

        [Header("Measurement State")]
        [SerializeField] private float measuredDistanceMm = 0.0f;
        [SerializeField] private float nominalReferenceMm = 50.0f;
        [SerializeField] private float toleranceBandMm = 0.05f;
        [SerializeField] private bool snapToVertices = true;
        [SerializeField] private float snapRadiusMm = 5.0f;

        [Header("Integration")]
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private LayerMask pointCloudLayer;

        private Camera mainCamera;

        public float MeasuredDistanceMm => measuredDistanceMm;
        public float NominalReferenceMm
        {
            get => nominalReferenceMm;
            set => nominalReferenceMm = Mathf.Max(0.1f, value);
        }
        public float ToleranceBandMm
        {
            get => toleranceBandMm;
            set => toleranceBandMm = Mathf.Max(0.001f, value);
        }

        private void Start()
        {
            mainCamera = Camera.main;
            if (dimensionLine == null)
            {
                dimensionLine = GetComponent<LineRenderer>();
                if (dimensionLine == null)
                {
                    dimensionLine = gameObject.AddComponent<LineRenderer>();
                    dimensionLine.startWidth = 0.002f;
                    dimensionLine.endWidth = 0.002f;
                }
            }
            if (dimensionLine != null)
            {
                dimensionLine.positionCount = 2;
                dimensionLine.useWorldSpace = true;
            }
            if (measurementText == null)
            {
                measurementText = GetComponentInChildren<TextMesh>();
                if (measurementText == null)
                {
                    var textObj = new GameObject("CaliperMeasurementText");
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
            UpdateMeasurement();
            CheckCaliperInput();
        }

        private void CheckCaliperInput()
        {
            // When caliper is active, pressing Primary A or Secondary Index Trigger triggers calibration submission
            if (OVRInput.GetDown(OVRInput.Button.One) || OVRInput.GetDown(OVRInput.Button.SecondaryIndexTrigger))
            {
                SubmitCalibrationMeasurement();
            }
        }

        public void UpdateMeasurement()
        {
            if (probeA == null || probeB == null) return;

            Vector3 posA = probeA.position;
            Vector3 posB = probeB.position;

            if (snapToVertices)
            {
                posA = TrySnapToNearestPoint(posA);
                posB = TrySnapToNearestPoint(posB);
            }

            // World units are meters in Unity; multiply by 1000 for mm
            measuredDistanceMm = Vector3.Distance(posA, posB) * 1000.0f;

            if (dimensionLine != null)
            {
                dimensionLine.SetPosition(0, posA);
                dimensionLine.SetPosition(1, posB);
            }

            if (measurementText != null)
            {
                Vector3 midPoint = (posA + posB) * 0.5f;
                measurementText.transform.position = midPoint + Vector3.up * 0.015f;
                // Face the camera
                Camera cam = mainCamera != null ? mainCamera : Camera.main;
                if (cam != null)
                {
                    measurementText.transform.rotation = Quaternion.LookRotation(
                        measurementText.transform.position - cam.transform.position
                    );
                }

                float delta = measuredDistanceMm - nominalReferenceMm;
                bool inTol = Mathf.Abs(delta) <= toleranceBandMm;
                Color statusCol = inTol ? new Color(0.1f, 0.9f, 0.2f) : (Mathf.Abs(delta) <= toleranceBandMm * 4.0f ? new Color(1.0f, 0.8f, 0.1f) : new Color(0.95f, 0.2f, 0.1f));

                measurementText.color = statusCol;
                measurementText.text = $"{measuredDistanceMm:F2} mm (Δ {delta:+0.00;-0.00;0.00}) [{(inTol ? "PASS" : "FAIL")}]";

                if (dimensionLine != null)
                {
                    dimensionLine.startColor = statusCol;
                    dimensionLine.endColor = statusCol;
                }
            }
        }

        private Vector3 TrySnapToNearestPoint(Vector3 probePos)
        {
            float radiusMeters = snapRadiusMm / 1000.0f;
            Collider[] colliders = Physics.OverlapSphere(probePos, radiusMeters, pointCloudLayer);
            if (colliders != null && colliders.Length > 0)
            {
                Vector3 closest = probePos;
                float closestDistSq = radiusMeters * radiusMeters;
                foreach (Collider col in colliders)
                {
                    Vector3 pt = col.ClosestPoint(probePos);
                    float dSq = (pt - probePos).sqrMagnitude;
                    if (dSq < closestDistSq)
                    {
                        closestDistSq = dSq;
                        closest = pt;
                    }
                }
                return closest;
            }
            return probePos;
        }

        /// <summary>
        /// Sends the measured distance to the backend calibration engine
        /// to rectify the optical scale and focal length.
        /// </summary>
        public void SubmitCalibrationMeasurement()
        {
            if (measuredDistanceMm <= 0.001f) return;

            if (captureBridge != null)
            {
                captureBridge.TriggerCalibration(measuredDistanceMm, nominalReferenceMm);
            }
            OVRInput.SetControllerVibration(0.3f, 0.2f, OVRInput.Controller.RTouch);
        }

        public void SetNominalFromSelection(float nominalMm)
        {
            nominalReferenceMm = nominalMm;
            UpdateMeasurement();
        }
    }
}
