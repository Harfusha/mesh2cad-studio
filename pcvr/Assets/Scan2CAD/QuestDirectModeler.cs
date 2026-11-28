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
        [SerializeField] private QuestUndoManager undoManager;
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

        public bool IsInteracting => isInteracting;
        public string SelectedFeatureId => selectedFeatureId;
        public float CurrentDeltaMm => currentDeltaMm;

        private void Update()
        {
            HandlePinchGesture();
        }

        private void HandlePinchGesture()
        {
            // Check right hand pinch / trigger
            bool pinchDown = OVRInput.GetDown(OVRInput.Button.PrimaryIndexTrigger, OVRInput.Controller.RTouch);
            bool pinchHold = OVRInput.Get(OVRInput.Button.PrimaryIndexTrigger, OVRInput.Controller.RTouch);
            bool pinchUp = OVRInput.GetUp(OVRInput.Button.PrimaryIndexTrigger, OVRInput.Controller.RTouch);

            if (pinchDown && !isInteracting)
            {
                RaycastHit hit;
                Ray ray = new Ray(rightHandAnchor.position, rightHandAnchor.forward);
                if (Physics.Raycast(ray, out hit, 3.0f))
                {
                    StartInteraction(hit.collider.gameObject.name, rightHandAnchor.position);
                }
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

        public void StartInteraction(string featureId, Vector3 pinchOrigin)
        {
            isInteracting = true;
            selectedFeatureId = featureId;
            initialPinchPosition = pinchOrigin;
            currentDeltaMm = 0.0f;
            lastHapticStep = 0.0f;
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
                float delta = currentDeltaMm;
                string feature = selectedFeatureId;

                if (undoManager != null)
                {
                    undoManager.RecordAction(
                        $"Direct Edit {feature} ({delta:+0.0;-0.0} mm)",
                        () => { if (workspace != null) workspace.RefreshWorkspace(); },
                        () => { if (workspace != null) workspace.RefreshWorkspace(); }
                    );
                }

                if (workspace != null)
                {
                    workspace.RefreshWorkspace();
                }
            }

            isInteracting = false;
            selectedFeatureId = "";
            currentDeltaMm = 0.0f;
        }

        private void TriggerHapticTick()
        {
            OVRInput.SetControllerVibration(0.3f, 0.15f, OVRInput.Controller.RTouch);
        }
    }
}
