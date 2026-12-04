#nullable enable
// Fiducial calibration for rotating tabletop targets.
// MarkerAnchor must be manually aligned to a physically attached printed
// AprilTag 36h11 and must not be parented under the moving CAD scan model.
using System;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    public sealed class QuestMarkerConfig : MonoBehaviour
    {
        [SerializeField] private bool enabledForCapture = false;
        [SerializeField] private int aprilTagId = 0;
        [SerializeField, Range(15f, 200f)] private float printedMarkerSideMm = 40f;
        [SerializeField] private Transform? markerAnchor = null;
        [SerializeField] private Transform? scannedObject = null;

        [Serializable]
        public sealed class MarkerSettings
        {
            public int id;
            public float size_mm;
            public float[]? object_to_marker;
        }

        public bool IsConfigured => enabledForCapture && markerAnchor != null &&
            scannedObject != null && printedMarkerSideMm >= 15f &&
            printedMarkerSideMm <= 200f && aprilTagId >= 0 && aprilTagId <= 586;

        internal static MarkerSettings CreateHandheldMarkerSettings() => new MarkerSettings
        {
            id = 0,
            size_mm = 40f,
            object_to_marker = new float[] { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 }
        };

        public MarkerSettings CreateSettings()
        {
            var markerAnchor = this.markerAnchor;
            var scannedObject = this.scannedObject;
            if (!IsConfigured || markerAnchor is null || scannedObject is null)
                throw new InvalidOperationException("Align marker anchor and part in the scene first");
            // object -> marker; each future stereo frame detects marker -> stage.
            var objectToMarker = markerAnchor.worldToLocalMatrix * scannedObject.localToWorldMatrix;
            var output = new float[16];
            for (int r = 0; r < 4; r++)
                for (int c = 0; c < 4; c++)
                    output[r * 4 + c] = objectToMarker[r, c];
            return new MarkerSettings
            {
                id = aprilTagId,
                size_mm = printedMarkerSideMm,
                object_to_marker = output
            };
        }
    }
}
