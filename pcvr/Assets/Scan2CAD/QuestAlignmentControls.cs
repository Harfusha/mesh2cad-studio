#nullable enable

// Rigid placement of the calibrated overlay over a stationary physical part.
using UnityEngine;

namespace Scan2CAD.PCVR
{
    public sealed class QuestAlignmentControls : MonoBehaviour
    {
        [SerializeField] private Transform? alignedObject = null;
        [SerializeField] private Transform? head = null;
        [SerializeField, Range(0.005f, 0.4f)] private float movementMetersPerSecond = 0.06f;
        [SerializeField, Range(2f, 120f)] private float rotationDegreesPerSecond = 25f;
        [SerializeField] private bool controlsEnabled = true;
        private OVRInput.Controller heldHand;
        private Vector3 gripOffset;
        private Quaternion gripRotation;
        private bool waitForGripRelease;
        public bool IsLocked { get; private set; }
        internal Transform? Head => head;
        internal bool ToolOwnsInput { get; set; }

        public void LockPlacement()
        {
            IsLocked = true;
            heldHand = OVRInput.Controller.None;
        }

        public void ReleasePlacement()
        {
            IsLocked = false;
            heldHand = OVRInput.Controller.None;
        }

        private void OnDisable() => heldHand = OVRInput.Controller.None;

        private void Update()
        {
            if (ToolOwnsInput) waitForGripRelease = true;
            if (IsLocked || ToolOwnsInput || !controlsEnabled || alignedObject == null || head == null || !OVRManager.hasInputFocus)
            {
                heldHand = OVRInput.Controller.None;
                return;
            }
            if (waitForGripRelease)
            {
                waitForGripRelease = OVRInput.Get(OVRInput.Axis1D.PrimaryHandTrigger, OVRInput.Controller.LTouch) >= .45f ||
                    OVRInput.Get(OVRInput.Axis1D.PrimaryHandTrigger, OVRInput.Controller.RTouch) >= .45f;
                return;
            }
            var leftGrip = QuestVrModelViewport.ReadGripPose(
                OVRInput.Controller.LTouch, heldHand == OVRInput.Controller.LTouch, head.parent);
            var rightGrip = QuestVrModelViewport.ReadGripPose(
                OVRInput.Controller.RTouch, heldHand == OVRInput.Controller.RTouch, head.parent);
            bool useLeft = !rightGrip.HasValue || (leftGrip.HasValue && heldHand == OVRInput.Controller.LTouch);
            if (ApplyGripPose(useLeft ? leftGrip : rightGrip, useLeft ? OVRInput.Controller.LTouch : OVRInput.Controller.RTouch))
                return;

            Vector2 translation = OVRInput.Get(OVRInput.Axis2D.PrimaryThumbstick);
            Vector2 rotation = OVRInput.Get(OVRInput.Axis2D.SecondaryThumbstick);
            // Translate along headset-relative horizontal plane, without moving the real part.
            var forward = Vector3.ProjectOnPlane(head.forward, Vector3.up).normalized;
            var right = Vector3.ProjectOnPlane(head.right, Vector3.up).normalized;
            alignedObject.position += (forward * translation.y + right * translation.x)
                * movementMetersPerSecond * Time.deltaTime;
            alignedObject.position += Vector3.up * rotation.y
                * movementMetersPerSecond * Time.deltaTime;
            alignedObject.Rotate(Vector3.up, rotation.x * rotationDegreesPerSecond * Time.deltaTime, Space.World);
        }

        private bool ApplyGripPose(Pose? grip, OVRInput.Controller hand)
        {
            if (IsLocked || alignedObject == null || !grip.HasValue)
            {
                heldHand = OVRInput.Controller.None;
                return false;
            }
            var pose = grip.Value;
            if (heldHand != hand)
            {
                heldHand = hand;
                var inverse = Quaternion.Inverse(pose.rotation);
                gripOffset = inverse * (alignedObject.position - pose.position);
                gripRotation = inverse * alignedObject.rotation;
            }
            alignedObject.SetPositionAndRotation(pose.position + pose.rotation * gripOffset, pose.rotation * gripRotation);
            return true;
        }

        public void SnapRotationToNearest(float stepDegrees = 15f)
        {
            if (IsLocked || alignedObject == null || stepDegrees <= 0.1f) return;
            Vector3 euler = alignedObject.eulerAngles;
            euler.x = Mathf.Round(euler.x / stepDegrees) * stepDegrees;
            euler.y = Mathf.Round(euler.y / stepDegrees) * stepDegrees;
            euler.z = Mathf.Round(euler.z / stepDegrees) * stepDegrees;
            alignedObject.eulerAngles = euler;
        }

        public void DropToTablePlane(float tablePlaneY = 0f)
        {
            if (IsLocked || alignedObject == null) return;
            // Calculate lowest world point of renderer bounds if available
            var renderers = alignedObject.GetComponentsInChildren<Renderer>();
            if (renderers.Length > 0)
            {
                float minY = float.MaxValue;
                foreach (var r in renderers)
                {
                    minY = Mathf.Min(minY, r.bounds.min.y);
                }
                float deltaY = tablePlaneY - minY;
                alignedObject.position += new Vector3(0f, deltaY, 0f);
            }
            else
            {
                alignedObject.position = new Vector3(alignedObject.position.x, tablePlaneY, alignedObject.position.z);
            }
        }

        public void ApplyRigidTransform(Matrix4x4 transformMatrix)
        {
            if (IsLocked || alignedObject == null) return;
            Vector3 pos = transformMatrix.GetColumn(3);
            Quaternion rot = Quaternion.LookRotation(transformMatrix.GetColumn(2), transformMatrix.GetColumn(1));
            alignedObject.position = pos;
            alignedObject.rotation = rot;
        }
    }
}
