using System;
using UnityEngine;

namespace Scan2CAD
{
    /// <summary>
    /// Tagless spatial anchoring for free-space scanning on Meta Quest.
    /// Locks CAD models to real-world plane/table surfaces when fiducial AprilTags are absent.
    /// </summary>
    public class QuestTaglessAnchor : MonoBehaviour
    {
        [Header("Anchor Configuration")]
        [SerializeField] private Transform targetModelTransform;
        [SerializeField] private bool autoSnapToFloorOrTable = true;
        [SerializeField] private float minimumAnchorDistanceMeters = 0.3f;

        [Header("Runtime State")]
        [SerializeField] private bool isAnchorLocked = false;
        [SerializeField] private Vector3 anchorWorldPosition;
        [SerializeField] private Quaternion anchorWorldRotation;

        public bool IsAnchorLocked => isAnchorLocked;
        public Vector3 AnchorPosition => anchorWorldPosition;

        public void LockCurrentPoseAsAnchor()
        {
            if (targetModelTransform == null) return;

            anchorWorldPosition = targetModelTransform.position;
            anchorWorldRotation = targetModelTransform.rotation;
            isAnchorLocked = true;
        }

        public void ReleaseAnchor()
        {
            isAnchorLocked = false;
        }

        public void SnapToSurfaceRay(Ray ray)
        {
            RaycastHit hit;
            if (Physics.Raycast(ray, out hit, 5.0f))
            {
                if (targetModelTransform != null)
                {
                    targetModelTransform.position = hit.point;
                    targetModelTransform.rotation = Quaternion.FromToRotation(Vector3.up, hit.normal);
                    LockCurrentPoseAsAnchor();
                }
            }
        }
    }
}
