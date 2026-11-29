using System;
using System.Collections;
using UnityEngine;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// Interactive in-VR direct parametric CAD modeler for Meta Quest.
    /// Allows pinching or ray-dragging CAD features (holes, faces, cylinders)
    /// to adjust dimensions with real-time ISO snap and haptic feedback.
    /// </summary>
    public class QuestDirectModeler : MonoBehaviour
    {
        [Header("Interaction Targets & Undo")]
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private QuestCaptureBridge bridge;
        [SerializeField] private Transform rightHandAnchor;
        [SerializeField] private Transform leftHandAnchor;

        [Header("Snapping & Precision")]
        [SerializeField] private float snapStepMm = 1.0f;
        [SerializeField] private float maxAdjustmentMm = 50.0f;
        [SerializeField] private bool enableHapticTick = true;

        [Header("State")]
        [SerializeField] private bool isInteracting = false;
        [SerializeField] private string selectedFeatureId = "";
        [SerializeField] private float currentDeltaMm = 0.0f;

        private Vector3 initialPinchPosition;
        private float lastHapticStep = 0.0f;
        private QuestDirectFeatureTarget selectedTarget;
        private bool editArmed;
        private QuestVrHudPointer uiPointer;
        public void SetUiPointer(QuestVrHudPointer pointer) { uiPointer = pointer; }
        private void CancelInteraction()
        {
            isInteracting = false; selectedTarget = null; selectedFeatureId = ""; currentDeltaMm = 0;
        }
        public void CancelEdit()
        {
            editArmed = false; CancelInteraction();
            OVRInput.SetControllerVibration(0, 0, OVRInput.Controller.RTouch);
        }
        private void OnDisable() => CancelEdit();
        private void OnApplicationFocus(bool focused) { if (!focused) CancelEdit(); }

        public bool IsInteracting => isInteracting;
        public string SelectedFeatureId => selectedFeatureId;
        public bool IsEditArmedOrActive => editArmed || isInteracting;
        public float CurrentDeltaMm => currentDeltaMm;
        public string LastStatus => bridge != null && bridge.HasPendingParameterChange
            ? bridge.LastStatus : lastStatus;
        private string lastStatus = "No direct edit committed.";

        public void ReportStatus(string message) { lastStatus = message; }

        private void Update()
        {
            HandlePinchGesture();
        }

        private void HandlePinchGesture()
        {
            if (rightHandAnchor == null || workspace == null || workspace.Readiness.Busy || workspace.Readiness.ReviewPending ||
                (uiPointer != null && uiPointer.IsPointingAtUI))
            {
                if (isInteracting) CancelInteraction();
                return;
            }
            // Check right hand pinch / trigger
            bool pinchDown = OVRInput.GetDown(OVRInput.Button.PrimaryIndexTrigger, OVRInput.Controller.RTouch);
            bool pinchHold = OVRInput.Get(OVRInput.Button.PrimaryIndexTrigger, OVRInput.Controller.RTouch);
            bool pinchUp = OVRInput.GetUp(OVRInput.Button.PrimaryIndexTrigger, OVRInput.Controller.RTouch);

            if (pinchDown && !isInteracting && editArmed)
            {
                RaycastHit hit;
                Ray ray = new Ray(rightHandAnchor.position, rightHandAnchor.forward);
                if (Physics.Raycast(ray, out hit, 3.0f) &&
                    hit.collider.GetComponent<QuestDirectFeatureTarget>() is QuestDirectFeatureTarget target &&
                    workspace != null && target.CandidateId == workspace.SelectedCandidateId)
                {
                    selectedTarget = target;
                    StartInteraction(target, rightHandAnchor.position);
                    editArmed = false;
                }
                else lastStatus = "Aim at a feature face linked to a canonical CAD parameter.";
            }
            else if (pinchHold && isInteracting)
            {
                UpdateInteraction(rightHandAnchor.position);
            }
            else if (pinchUp && isInteracting)
            {
                CommitInteraction();
            }
        }

        private void StartInteraction(QuestDirectFeatureTarget target, Vector3 pinchOrigin)
        {
            isInteracting = true;
            selectedFeatureId = target.FeatureId + " / " + target.ParameterKey;
            initialPinchPosition = pinchOrigin;
            currentDeltaMm = 0.0f;
            lastHapticStep = 0.0f;
        }

        public void ArmParameterEdit()
        {
            if (workspace == null || bridge == null || !workspace.IsInspectionMode || workspace.Readiness.Busy || workspace.Readiness.ReviewPending ||
                string.IsNullOrEmpty(workspace.SelectedCandidateId))
            {
                lastStatus = "Open inspection and select a CAD candidate before editing.";
                return;
            }
            editArmed = true;
            lastStatus = "Aim at a parameter-linked CAD face, then pinch and drag.";
        }

        public void UpdateInteraction(Vector3 currentPosition)
        {
            if (!isInteracting) return;

            float rawDistMeters = Vector3.Dot(currentPosition - initialPinchPosition, rightHandAnchor.forward);
            float rawDeltaMm = rawDistMeters * 1000.0f;

            // Apply snap to step
            float steppedDelta = Mathf.Round(rawDeltaMm / snapStepMm) * snapStepMm;
            steppedDelta = Mathf.Clamp(steppedDelta, -maxAdjustmentMm, maxAdjustmentMm);
            currentDeltaMm = steppedDelta;

            if (enableHapticTick && Mathf.Abs(steppedDelta - lastHapticStep) >= snapStepMm)
            {
                TriggerHapticTick();
                lastHapticStep = steppedDelta;
            }
        }

        public void CommitInteraction()
        {
            if (!isInteracting) return;
            if (Mathf.Abs(currentDeltaMm) > 0.01f)
            {
                if (selectedTarget == null || bridge == null)
                    lastStatus = "No parameter-linked CAD face selected.";
                else
                {
                    bridge.ProposeDirectParameterChange(selectedTarget.CandidateId,
                        selectedTarget.FeatureId, selectedTarget.ParameterKey, currentDeltaMm);
                    lastStatus = "Parameter proposal submitted for review.";
                }
            }
            else lastStatus = "No edit applied.";

            isInteracting = false;
            selectedTarget = null;
            selectedFeatureId = "";
            currentDeltaMm = 0.0f;
        }

        private void TriggerHapticTick()
        {
            OVRInput.SetControllerVibration(0.3f, 0.15f, OVRInput.Controller.RTouch);
        }
    }
}
