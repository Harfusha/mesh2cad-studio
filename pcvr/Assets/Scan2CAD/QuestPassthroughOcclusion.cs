using System;
using UnityEngine;

namespace Scan2CAD
{
    /// <summary>
    /// Manages Meta Quest 3 Depth Passthrough Occlusion so physical hands,
    /// tools, and objects realistically occlude virtual CAD models.
    /// </summary>
    public class QuestPassthroughOcclusion : MonoBehaviour
    {
        [Header("Occlusion Configuration")]
        [SerializeField] private bool enableOcclusion = true;
        [SerializeField] private OVRPassthroughLayer passthroughLayer;

        [Header("Visual Tuning")]
        [Range(0.0f, 1.0f)]
        [SerializeField] private float occlusionStrength = 1.0f;

        public bool IsOcclusionActive { get; private set; }

        private void Start()
        {
            ApplyOcclusionSettings();
        }

        public void SetOcclusionEnabled(bool enabled)
        {
            enableOcclusion = enabled;
            ApplyOcclusionSettings();
        }

        private void ApplyOcclusionSettings()
        {
            if (passthroughLayer == null)
            {
                passthroughLayer = FindAnyObjectByType<OVRPassthroughLayer>();
            }

            if (passthroughLayer != null && enableOcclusion)
            {
                passthroughLayer.textureOpacity = occlusionStrength;
                passthroughLayer.hidden = false;
                IsOcclusionActive = true;
            }
            else
            {
                IsOcclusionActive = false;
            }
        }
    }
}
