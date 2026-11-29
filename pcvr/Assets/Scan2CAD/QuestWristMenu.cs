using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// Wrist-mounted holographic palette for Meta Quest.
    /// Turns on automatically when the user looks at their left wrist,
    /// providing complete in-VR Scan-to-CAD workflow controls.
    /// </summary>
    public class QuestWristMenu : MonoBehaviour
    {
        public enum StudioMode
        {
            Capture,
            Calibrate,
            Crop,
            Reconstruct,
            Inspect,
            Export
        }

        [Header("Anchors & Transforms")]
        [SerializeField] private Transform leftWristAnchor;
        [SerializeField] private Transform centerEyeAnchor;
        [SerializeField] private GameObject menuRoot;

        [Header("Gaze Activation")]
        [Range(-1.0f, 0.0f)]
        [SerializeField] private float gazeActivationThreshold = -0.55f;
        [SerializeField] private bool manualToggleEnabled = true;

        [Header("Subsystems")]
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private QuestVirtualCaliper caliper;
        [SerializeField] private QuestRadiusGauge radiusGauge;
        [SerializeField] private Quest3DCropBox cropBox;
        [SerializeField] private QuestPointBrush pointBrush;
        [SerializeField] private QuestHeatmapViewer heatmapViewer;
        [SerializeField] private QuestFeatureLineOverlay featureLines;
        [SerializeField] private QuestJigCalibrationGuide jigGuide;
        [SerializeField] private QuestUndoManager undoManager;
        [SerializeField] private QuestStudioOrchestrator orchestrator;

        [Header("State")]
        [SerializeField] private StudioMode currentMode = StudioMode.Capture;
        [SerializeField] private string selectedFamily = "PLATE_FOUR_HOLES";
        [SerializeField] private bool isMenuVisible = false;

        public StudioMode CurrentMode => currentMode;
        public string SelectedFamily => selectedFamily;
        public bool IsMenuVisible => isMenuVisible;

        private void Start()
        {
            if (menuRoot != null)
            {
                menuRoot.SetActive(false);
            }
        }

        private void Update()
        {
            CheckWristGaze();
        }

        private void CheckWristGaze()
        {
            if (leftWristAnchor == null || centerEyeAnchor == null || menuRoot == null)
                return;

            // When user looks at their left palm/inner wrist, palm normal points towards eyes
            Vector3 wristToEye = (centerEyeAnchor.position - leftWristAnchor.position).normalized;
            float alignment = Vector3.Dot(leftWristAnchor.up, wristToEye);

            bool shouldShow = alignment > -gazeActivationThreshold;
            if (shouldShow != isMenuVisible)
            {
                isMenuVisible = shouldShow;
                menuRoot.SetActive(isMenuVisible);
                if (isMenuVisible)
                {
                    OVRInput.SetControllerVibration(0.15f, 0.1f, OVRInput.Controller.LTouch);
                }
            }
        }

        public void SetStudioMode(StudioMode mode)
        {
            currentMode = mode;
            if (caliper != null) caliper.enabled = mode == StudioMode.Calibrate;
            if (radiusGauge != null) radiusGauge.enabled = mode == StudioMode.Calibrate || mode == StudioMode.Inspect;
            if (jigGuide != null) jigGuide.enabled = mode == StudioMode.Calibrate;
            if (cropBox != null) cropBox.enabled = mode == StudioMode.Crop;
            if (pointBrush != null) pointBrush.enabled = mode == StudioMode.Crop;
            if (heatmapViewer != null)
            {
                heatmapViewer.enabled = mode == StudioMode.Inspect;
                if (mode == StudioMode.Inspect) heatmapViewer.FetchAndApplyMetrologyReport();
            }
            if (featureLines != null) featureLines.enabled = mode == StudioMode.Inspect || mode == StudioMode.Reconstruct;
        }

        public void TriggerUndo()
        {
            if (undoManager != null) undoManager.Undo();
        }

        public void TriggerRedo()
        {
            if (undoManager != null) undoManager.Redo();
        }

        public void SelectFamily(string familyName)
        {
            selectedFamily = familyName;
        }

        public void TriggerReconstructInVr()
        {
            SetStudioMode(StudioMode.Reconstruct);
            if (workspace != null) workspace.AnalyzeAndBuildSelectedScan(selectedFamily);
            else if (captureBridge != null)
                captureBridge.ReportStatus("Select a calibrated source in the project workspace first.");
        }

        public void TriggerExportInVr(string format)
        {
            SetStudioMode(StudioMode.Export);
            if (captureBridge != null)
            {
                captureBridge.TriggerExport(format, workspace != null ? workspace.SelectedCandidateId : "");
            }
        }

        private static readonly string[] AvailableFamilies = new string[]
        {
            "PLATE_FOUR_HOLES", "COAXIAL_THROUGH_BORE_SLEEVE", "ANGLE_BRACKET_L",
            "STEPPED_ROTARY_SHAFT", "CIRCULAR_FLANGE_BOLT_CIRCLE", "SWEPT_PIPE_ELBOW"
        };
        private int familyIndex = 0;

        public void CycleFamily()
        {
            familyIndex = (familyIndex + 1) % AvailableFamilies.Length;
            selectedFamily = AvailableFamilies[familyIndex];
        }

        public void ExportStep() => TriggerExportInVr("STEP");
        public void ExportStl() => TriggerExportInVr("STL");
        public void ExportDxf() => TriggerExportInVr("DXF");
        public void Export3mf() => TriggerExportInVr("3MF");

        public void ToggleMenuManual()
        {
            if (!manualToggleEnabled || menuRoot == null) return;
            isMenuVisible = !isMenuVisible;
            menuRoot.SetActive(isMenuVisible);
        }
    }
}
