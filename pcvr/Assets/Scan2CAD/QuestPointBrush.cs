#nullable enable

using System;
using System.Collections.Generic;
using UnityEngine;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// In-VR Laser & Spray Point Brush for cleaning noise, table artifacts,
    /// and outlier points directly from point clouds prior to surface segmentation.
    /// </summary>
    public class QuestPointBrush : MonoBehaviour
    {
        public enum BrushMode
        {
            Erase,
            Select,
            Restore
        }

        [Header("Brush Tip & Spatial Anchor")]
        [SerializeField] private Transform? brushTipTransform = null;
        [SerializeField] private Transform? brushVisualSphere = null;
        [SerializeField] private float brushRadiusMm = 25.0f;
        [SerializeField] private BrushMode currentMode = BrushMode.Erase;

        [Header("Haptics & Feedback")]
        [SerializeField] private bool hapticsEnabled = true;
        [SerializeField] private float hapticIntensity = 0.2f;

        [Header("Point Cloud Target & Undo")]
        [SerializeField] private QuestSourceScanOverlay? scanOverlay = null;
        [SerializeField] private QuestUndoManager? undoManager = null;

        [Header("State")]
        [SerializeField] private int erasedPointsCount = 0;
        [SerializeField] private bool isBrushing = false;
        private float nextHapticTime = 0.0f;
        private bool wasBrushing = false;
        private QuestVrHudPointer? uiPointer;
        public void SetUiPointer(QuestVrHudPointer? pointer) { uiPointer = pointer; }
        private void OnEnable() { if (brushVisualSphere != null) brushVisualSphere.gameObject.SetActive(true); }
        private void OnDisable()
        {
            CheckBrushInput(false);
            if (brushVisualSphere != null) brushVisualSphere.gameObject.SetActive(false);
            OVRInput.SetControllerVibration(0, 0, OVRInput.Controller.RTouch);
        }
        private QuestSourceScanOverlay? strokeOverlay;
        private int strokePreviewGeneration;
        private HashSet<int>? strokeStartIndices;
        private HashSet<int>? strokeStartSelection;

        public BrushMode CurrentMode => currentMode;
        public float BrushRadiusMm
        {
            get => brushRadiusMm;
            set
            {
                brushRadiusMm = Mathf.Clamp(value, 5.0f, 200.0f);
                UpdateVisualSphere();
            }
        }
        public int ErasedPointsCount => erasedPointsCount;
        public bool IsBrushing => isBrushing;
        public string LastStatus { get; private set; } = "Brush changes are local to the source preview.";

        private void Start()
        {
            UpdateVisualSphere();
        }

        private void Update()
        {
            CheckBrushInput();
        }

        private void UpdateVisualSphere()
        {
            if (brushVisualSphere != null)
            {
                float diameterMeters = (brushRadiusMm * 2.0f) / 1000.0f;
                brushVisualSphere.localScale = new Vector3(diameterMeters, diameterMeters, diameterMeters);
            }
        }

        private void CheckBrushInput(bool allowInput = true)
        {
            // Either index trigger can mark points at the tracked brush tip.
            bool triggerHeld = allowInput && (uiPointer == null || !uiPointer.IsPointingAtUI) &&
                (OVRInput.Get(OVRInput.Button.PrimaryIndexTrigger, OVRInput.Controller.RTouch) ||
                 OVRInput.Get(OVRInput.Button.PrimaryIndexTrigger, OVRInput.Controller.LTouch));

            if (triggerHeld)
            {
                var overlay = scanOverlay;
                if (!wasBrushing && overlay != null)
                {
                    strokeOverlay = overlay;
                    strokePreviewGeneration = overlay.PreviewGeneration;
                    if (currentMode == BrushMode.Select)
                        strokeStartSelection = overlay.GetSelectedIndices();
                    else
                        strokeStartIndices = overlay.GetErasedIndices();
                }
                isBrushing = true;
                if (strokeOverlay != null && strokeOverlay == scanOverlay &&
                    strokeOverlay.PreviewGeneration == strokePreviewGeneration)
                    ExecuteBrushAction();
            }
            else if (wasBrushing)
            {
                FinishStroke();
                isBrushing = false;
            }
            wasBrushing = isBrushing;
        }

        private void FinishStroke()
        {
            var overlay = strokeOverlay;
            var startIndices = strokeStartIndices;
            var startSelection = strokeStartSelection;
            strokeOverlay = null;
            strokeStartIndices = null;
            strokeStartSelection = null;
            int generation = strokePreviewGeneration;
            if (overlay == null || overlay != scanOverlay || overlay.PreviewGeneration != generation ||
                undoManager == null)
                return;

            bool PreviewIsCurrent() => overlay != null && overlay.PreviewGeneration == generation;
            if (startIndices != null)
            {
                var finalIndices = overlay.GetErasedIndices();
                if (!startIndices.SetEquals(finalIndices))
                    undoManager.RecordAction(
                        "Brush " + (currentMode == BrushMode.Restore ? "Restore" : "Erase"),
                        () => overlay.SetErasedIndices(startIndices),
                        () => overlay.SetErasedIndices(finalIndices), PreviewIsCurrent);
            }
            if (startSelection != null)
            {
                var finalSelection = overlay.GetSelectedIndices();
                if (!startSelection.SetEquals(finalSelection))
                    undoManager.RecordAction("Brush Select",
                        () => overlay.SetSelectedIndices(startSelection),
                        () => overlay.SetSelectedIndices(finalSelection), PreviewIsCurrent);
            }
        }

        public void ExecuteBrushAction()
        {
            if (brushTipTransform == null) return;

            Vector3 center = brushTipTransform.position;
            float radiusMeters = brushRadiusMm / 1000.0f;

            // In an active point cloud mesh or particle system, find and mark points
            if (scanOverlay != null)
            {
                int modified = currentMode == BrushMode.Select
                    ? scanOverlay.SelectPointsInSphere(center, radiusMeters)
                    : scanOverlay.ErasePointsInSphere(center, radiusMeters, currentMode == BrushMode.Restore);
                if (modified > 0)
                {
                    if (currentMode == BrushMode.Erase) erasedPointsCount += modified;
                    LastStatus = currentMode == BrushMode.Select
                        ? modified + " preview points selected."
                        : currentMode == BrushMode.Restore
                            ? modified + " preview points restored."
                            : modified + " preview points hidden; source data is unchanged.";
                    if (hapticsEnabled && Time.time >= nextHapticTime)
                    {
                        OVRInput.SetControllerVibration(hapticIntensity, 0.05f, OVRInput.Controller.RTouch);
                        nextHapticTime = Time.time + 0.05f;
                    }
                }
            }
        }

        public void SetMode(BrushMode mode)
        {
            currentMode = mode;
        }

        public void ResetErasedPoints()
        {
            erasedPointsCount = 0;
            if (scanOverlay != null)
            {
                scanOverlay.RestoreAllErasedPoints();
            }
        }
    }
}
