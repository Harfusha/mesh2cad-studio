#nullable enable
// Configurable Quest optical lens distortion, depth bounds and table plane clipping.
using System;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    [Serializable]
    public sealed class QuestCalibrationSettings : MonoBehaviour
    {
        [Header("Optical Lens & Distortion")]
        public float focalLength = 600f;
        public float stereoBaselineMm = 63.5f;
        public float k1 = 0f;
        public float k2 = 0f;
        public float p1 = 0f;
        public float p2 = 0f;
        public bool isOpticallyCalibrated = false;

        [Header("Distance & Background Tuning")]
        [Range(0.05f, 0.5f)] public float minDepthMeters = 0.15f;
        [Range(0.5f, 3.0f)] public float maxDepthMeters = 1.20f;
        [Range(0.1f, 1.0f)] public float envelopeRadiusMeters = 0.35f;

        [Header("Table & Environment Clipping")]
        public bool clipTablePlane = true;
        public float tablePlaneHeightMeters = 0.0f;

        [Header("Metrology Tolerancing")]
        [Range(0.05f, 1.0f)] public float greenToleranceMm = 0.20f;
        [Range(0.1f, 2.0f)] public float yellowToleranceMm = 0.50f;

        public void ApplyPresetDeskScanning()
        {
            minDepthMeters = 0.15f;
            maxDepthMeters = 0.85f;
            envelopeRadiusMeters = 0.30f;
            clipTablePlane = true;
            tablePlaneHeightMeters = 0.0f;
            isLargePreset = false;
        }

        public void ApplyPresetLargeObject()
        {
            minDepthMeters = 0.25f;
            maxDepthMeters = 1.80f;
            envelopeRadiusMeters = 0.65f;
            clipTablePlane = false;
            isLargePreset = true;
        }

        private bool isLargePreset = false;
        public string CurrentPresetName => isLargePreset ? "Large Object" : "Desk Scanning";

        public void TogglePreset()
        {
            if (isLargePreset) ApplyPresetDeskScanning();
            else ApplyPresetLargeObject();
        }
    }
}
