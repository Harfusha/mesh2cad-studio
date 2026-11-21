// In-Hand 3D Scanning & Rotation Manager for Quest PCVR.
// Supports bare-hand capture with auto-snap, multi-marker AprilTag pucks,
// and controller-anchored parts.
using System;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    public sealed class QuestInHandCapture : MonoBehaviour
    {
        public enum InHandMode
        {
            Static,
            BareHandKeyframe,
            FiducialPuck,
            ControllerAnchor
        }

        [Header("Mode & Controls")]
        [SerializeField] private InHandMode mode = InHandMode.Static;
        [SerializeField] private Transform controllerTransform;
        [SerializeField] private Transform targetObject;

        [Header("Auto-Trigger Stillness Dwell")]
        [SerializeField, Range(0.2f, 2.0f)] private float dwellTimeThresholdSeconds = 0.4f;
        [SerializeField, Range(0.5f, 10.0f)] private float maxMovementDeltaMm = 2.0f;
        [SerializeField] private bool autoTriggerOnDwell = true;

        private Vector3 lastPosition;
        private Quaternion lastRotation;
        private float dwellTimer = 0f;
        private bool isStill = false;
        private bool triggeredForCurrentDwell = false;

        public event Action OnDwellCaptureTriggered;

        public InHandMode Mode
        {
            get => mode;
            set
            {
                mode = value;
                dwellTimer = 0f;
                triggeredForCurrentDwell = false;
            }
        }

        public string GetMotionModeString()
        {
            switch (mode)
            {
                case InHandMode.BareHandKeyframe:
                    return "BARE_HAND_KEYFRAME";
                case InHandMode.FiducialPuck:
                    return "FIDUCIAL_PUCK";
                case InHandMode.ControllerAnchor:
                    return "CONTROLLER_ANCHOR";
                case InHandMode.Static:
                default:
                    return "STATIC";
            }
        }

        public bool IsStill => isStill;
        public bool IsStillEnoughForCapture => isStill;
        public bool IsStillEnoughForCapture => isStill;

        private void Start()
        {
            if (targetObject != null)
            {
                lastPosition = targetObject.position;
                lastRotation = targetObject.rotation;
            }
        }

        private void Update()
        {
            if (mode == InHandMode.ControllerAnchor && controllerTransform != null && targetObject != null)
            {
                // Anchor target object to controller tracking pose
                targetObject.position = controllerTransform.position;
                targetObject.rotation = controllerTransform.rotation;
            }

            if (targetObject == null) return;

            float deltaMm = Vector3.Distance(targetObject.position, lastPosition) * 1000f;
            float deltaAngle = Quaternion.Angle(targetObject.rotation, lastRotation);

            if (deltaMm <= maxMovementDeltaMm && deltaAngle <= 1.5f)
            {
                dwellTimer += Time.deltaTime;
                if (dwellTimer >= dwellTimeThresholdSeconds)
                {
                    isStill = true;
                    if (autoTriggerOnDwell && !triggeredForCurrentDwell)
                    {
                        triggeredForCurrentDwell = true;
                        OnDwellCaptureTriggered?.Invoke();
                    }
                }
            }
            else
            {
                dwellTimer = 0f;
                isStill = false;
                triggeredForCurrentDwell = false;
                lastPosition = targetObject.position;
                lastRotation = targetObject.rotation;
            }
        }
    }
}
