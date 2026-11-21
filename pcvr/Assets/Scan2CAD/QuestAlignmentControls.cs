// Optional thumbstick-driven alignment of an existing Scan2CAD preview.
// Align the digital mesh to a STATIC physical part before capturing frames.
// This is manual registration, not marker tracking or metrology.
using UnityEngine;

namespace Scan2CAD.PCVR
{
    public sealed class QuestAlignmentControls : MonoBehaviour
    {
        [SerializeField] private Transform alignedObject;
        [SerializeField] private Transform head;
        [SerializeField, Range(0.005f, 0.4f)] private float movementMetersPerSecond = 0.06f;
        [SerializeField, Range(2f, 120f)] private float rotationDegreesPerSecond = 25f;
        [SerializeField] private bool controlsEnabled = true;

        private void Update()
        {
            if (!controlsEnabled || alignedObject == null || head == null) return;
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

        public void SnapRotationToNearest(float stepDegrees = 15f)
        {
            if (alignedObject == null || stepDegrees <= 0.1f) return;
            Vector3 euler = alignedObject.eulerAngles;
            euler.x = Mathf.Round(euler.x / stepDegrees) * stepDegrees;
            euler.y = Mathf.Round(euler.y / stepDegrees) * stepDegrees;
            euler.z = Mathf.Round(euler.z / stepDegrees) * stepDegrees;
            alignedObject.eulerAngles = euler;
        }

        public void DropToTablePlane(float tablePlaneY = 0f)
        {
            if (alignedObject == null) return;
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
            if (alignedObject == null) return;
            Vector3 pos = transformMatrix.GetColumn(3);
            Quaternion rot = Quaternion.LookRotation(transformMatrix.GetColumn(2), transformMatrix.GetColumn(1));
            alignedObject.position = pos;
            alignedObject.rotation = rot;
        }
    }
}
