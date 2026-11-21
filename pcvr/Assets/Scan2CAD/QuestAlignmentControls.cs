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
        [SerializeField] private QuestCaptureBridge capture;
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

            if (capture != null && OVRInput.GetDown(OVRInput.Button.One))
                capture.CaptureStereoPair();
            if (capture != null && OVRInput.GetDown(OVRInput.Button.Two))
                capture.UploadCapturedSession();
        }
    }
}
