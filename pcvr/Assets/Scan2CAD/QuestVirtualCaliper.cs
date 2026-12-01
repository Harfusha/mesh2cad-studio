using System;
using UnityEngine;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// Pick two points on an uncalibrated source mesh and bind their source-space distance
    /// to a known physical span. This sets scan scale; it is not certified metrology.
    /// </summary>
    public class QuestVirtualCaliper : MonoBehaviour
    {
        [Header("Probe Anchors")]
        [SerializeField] private Transform probeA;
        [SerializeField] private LineRenderer dimensionLine;
        [SerializeField] private TextMesh measurementText;

        [Header("Measurement State")]
        [SerializeField] private float nominalReferenceMm = 100.0f;

        [Header("Integration")]
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private QuestVrWorkspace workspace;

        private Camera mainCamera;
        private bool hasFirstSourcePoint;
        private string firstAssetId;
        private int firstRevision;
        private bool firstCalibrated;
        private Vector3 firstSourcePoint;
        private Vector3 firstWorldPoint;
        private int lastDisplayState = -1;
        private float lastDisplayNominalReferenceMm;
        private string lastDisplayLanguage;
        private QuestVrHudPointer uiPointer;
        public void SetUiPointer(QuestVrHudPointer pointer) { uiPointer = pointer; }
        private void OnEnable()
        {
            if (measurementText != null) measurementText.gameObject.SetActive(true);
            if (dimensionLine != null) dimensionLine.enabled = true;
        }
        private void OnDisable()
        {
            hasFirstSourcePoint = false;
            if (measurementText != null) measurementText.gameObject.SetActive(false);
            if (dimensionLine != null) dimensionLine.enabled = false;
        }

        public float NominalReferenceMm
        {
            get => nominalReferenceMm;
            set => nominalReferenceMm = Mathf.Max(0.1f, value);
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
            // A is the documented measurement shortcut; the trigger belongs to UI/model tools.
            if ((uiPointer == null || !uiPointer.IsPointingAtUI) &&
                OVRInput.GetDown(OVRInput.RawButton.A, OVRInput.Controller.RTouch))
            {
                SubmitCalibrationMeasurement();
            }
        }

        public void UpdateMeasurement()
        {
            if (probeA == null) return;
            if (measurementText != null)
            {
                int displayState = hasFirstSourcePoint
                    ? firstCalibrated ? 0 : 1
                    : workspace != null && workspace.SelectedSourceIsCalibrated ? 2 : 3;
                bool displayChanged = lastDisplayLanguage != QuestUiText.Language || displayState != lastDisplayState ||
                    ((displayState == 1 || displayState == 3) &&
                     nominalReferenceMm != lastDisplayNominalReferenceMm);
                if (displayChanged)
                {
                    measurementText.text = displayState switch
                    {
                        0 => QuestUiText.T("caliper_readonly_second"),
                        1 => QuestUiText.T("caliper_second", QuestUiText.Number(nominalReferenceMm, "F2")),
                        2 => QuestUiText.T("caliper_readonly_first"),
                        _ => QuestUiText.T("caliper_first", QuestUiText.Number(nominalReferenceMm, "F2"))
                    };
                    lastDisplayState = displayState;
                    lastDisplayLanguage = QuestUiText.Language;
                    lastDisplayNominalReferenceMm = nominalReferenceMm;
                }
                measurementText.color = new Color(1.0f, 0.8f, 0.1f);
                measurementText.transform.position = probeA.position + probeA.forward * 0.15f;
                Camera cam = mainCamera != null ? mainCamera : Camera.main;
                if (cam != null)
                    measurementText.transform.rotation = Quaternion.LookRotation(
                        measurementText.transform.position - cam.transform.position);
            }
        }

        /// <summary>
        /// Confirms two source-space points against the configured physical reference length.
        /// </summary>
        public void SubmitCalibrationMeasurement()
        {
            if (workspace == null || captureBridge == null || probeA == null ||
                !workspace.TryPickSelectedScanPoint(
                    new Ray(probeA.position, probeA.forward), out string assetId,
                    out int revision, out bool calibrated, out Vector3 sourcePoint,
                    out Vector3 worldPoint))
            {
                hasFirstSourcePoint = false;
                captureBridge?.ReportStatus(
                    "Select a PLY/OBJ/STL source with a visible triangle mesh in inspection mode.");
                return;
            }

            if (!hasFirstSourcePoint)
            {
                firstAssetId = assetId;
                firstRevision = revision;
                firstCalibrated = calibrated;
                firstSourcePoint = sourcePoint;
                firstWorldPoint = worldPoint;
                hasFirstSourcePoint = true;
                if (dimensionLine != null)
                {
                    dimensionLine.positionCount = 2;
                    dimensionLine.SetPosition(0, worldPoint);
                    dimensionLine.SetPosition(1, worldPoint);
                }
                captureBridge.ReportStatus("First source-space endpoint selected; select the matching known physical span's second endpoint.");
            }
            else
            {
                if (assetId != firstAssetId || revision != firstRevision || calibrated != firstCalibrated)
                {
                    hasFirstSourcePoint = false;
                    captureBridge.ReportStatus("Source or project changed; select both calibration endpoints again.");
                    return;
                }
                float sourceDistance = Vector3.Distance(firstSourcePoint, sourcePoint);
                if (sourceDistance <= 0.000001f || nominalReferenceMm <= 0.001f ||
                    float.IsNaN(sourceDistance) || float.IsInfinity(sourceDistance))
                {
                    hasFirstSourcePoint = false;
                    captureBridge.ReportStatus("Calibration endpoints or known physical length are invalid.");
                    return;
                }
                if (dimensionLine != null)
                {
                    dimensionLine.SetPosition(0, firstWorldPoint);
                    dimensionLine.SetPosition(1, worldPoint);
                }
                hasFirstSourcePoint = false;
                if (calibrated)
                {
                    captureBridge.ReportStatus(
                        "Read-only measurement: " + sourceDistance.ToString("F3") +
                        " mm. Existing confirmed calibration was not changed.");
                }
                else
                {
                    captureBridge.TriggerInitialCalibration(assetId, revision,
                        nominalReferenceMm / sourceDistance,
                        sameProject => { if (sameProject) workspace.RefreshCatalog(); });
                }
                OVRInput.SetControllerVibration(0.3f, 0.2f, OVRInput.Controller.RTouch);
            }
        }

        public void SetNominalFromSelection(float nominalMm)
        {
            NominalReferenceMm = nominalMm;
            UpdateMeasurement();
        }
    }
}
