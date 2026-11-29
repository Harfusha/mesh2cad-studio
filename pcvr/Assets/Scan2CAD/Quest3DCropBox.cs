using System;
using UnityEngine;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// Interactive 3D Bounding Crop Box for Meta Quest VR.
    /// Allows direct spatial cropping of point clouds and meshes
    /// using grabbable corner and face handles before CAD reconstruction.
    /// </summary>
    public class Quest3DCropBox : MonoBehaviour
    {
        [Header("Box Dimensions")]
        [SerializeField] private Vector3 boxCenter = Vector3.zero;
        [SerializeField] private Vector3 boxExtents = new Vector3(0.15f, 0.15f, 0.15f); // in meters

        [Header("Handles & Visuals")]
        [SerializeField] private LineRenderer wireframeRenderer;
        [SerializeField] private Transform[] cornerHandles = new Transform[8];
        [SerializeField] private Material wireframeMaterial;
        [SerializeField] private Color boxColor = new Color(0.2f, 0.8f, 1.0f, 0.8f);

        [Header("Backend Bridge & Undo")]
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private QuestUndoManager undoManager;

        [Header("Status")]
        [SerializeField] private bool isCroppingActive = true;
        private Vector3 dragStartCenter = Vector3.zero;
        private Vector3 dragStartExtents = Vector3.zero;
        private bool isDraggingHandle = false;
        private readonly Vector3[] cornerPositions = new Vector3[8];
        private readonly Vector3[] wireframePoints = new Vector3[16];

        public Vector3 BoxCenter => boxCenter;
        public Vector3 BoxExtents => boxExtents;
        public bool IsCroppingActive => isCroppingActive;

        private void Start()
        {
            SetupWireframe();
            UpdateHandlePositions();
        }

        private void Update()
        {
            if (isCroppingActive)
            {
                UpdateWireframeLines();
            }
        }

        private void SetupWireframe()
        {
            if (wireframeRenderer == null)
            {
                wireframeRenderer = gameObject.GetComponent<LineRenderer>();
                if (wireframeRenderer == null)
                {
                    wireframeRenderer = gameObject.AddComponent<LineRenderer>();
                }
            }
            wireframeRenderer.positionCount = 16;
            wireframeRenderer.useWorldSpace = false;
            wireframeRenderer.startWidth = 0.003f;
            wireframeRenderer.endWidth = 0.003f;
            if (wireframeMaterial != null)
            {
                wireframeRenderer.material = wireframeMaterial;
            }
        }

        public void SetCropBounds(Vector3 center, Vector3 extents)
        {
            boxCenter = center;
            boxExtents = new Vector3(Mathf.Max(0.01f, extents.x), Mathf.Max(0.01f, extents.y), Mathf.Max(0.01f, extents.z));
            UpdateHandlePositions();
            UpdateWireframeLines();
        }

        public void ResetToMesh(Bounds meshBounds)
        {
            boxCenter = meshBounds.center;
            boxExtents = meshBounds.extents * 1.05f; // slight margin
            UpdateHandlePositions();
            UpdateWireframeLines();
        }

        public void UpdateHandlePositions()
        {
            Vector3 min = boxCenter - boxExtents;
            Vector3 max = boxCenter + boxExtents;

            cornerPositions[0] = new Vector3(min.x, min.y, min.z);
            cornerPositions[1] = new Vector3(max.x, min.y, min.z);
            cornerPositions[2] = new Vector3(max.x, min.y, max.z);
            cornerPositions[3] = new Vector3(min.x, min.y, max.z);
            cornerPositions[4] = new Vector3(min.x, max.y, min.z);
            cornerPositions[5] = new Vector3(max.x, max.y, min.z);
            cornerPositions[6] = new Vector3(max.x, max.y, max.z);
            cornerPositions[7] = new Vector3(min.x, max.y, max.z);

            for (int i = 0; i < 8 && i < cornerHandles.Length; i++)
            {
                if (cornerHandles[i] != null)
                {
                    cornerHandles[i].localPosition = cornerPositions[i];
                }
            }
        }

        private void UpdateWireframeLines()
        {
            if (wireframeRenderer == null) return;

            Vector3 min = boxCenter - boxExtents;
            Vector3 max = boxCenter + boxExtents;

            // 16 points tracing a closed cube path
            wireframePoints[0] = new Vector3(min.x, min.y, min.z);
            wireframePoints[1] = new Vector3(max.x, min.y, min.z);
            wireframePoints[2] = new Vector3(max.x, max.y, min.z);
            wireframePoints[3] = new Vector3(min.x, max.y, min.z);
            wireframePoints[4] = new Vector3(min.x, min.y, min.z);
            wireframePoints[5] = new Vector3(min.x, min.y, max.z);
            wireframePoints[6] = new Vector3(max.x, min.y, max.z);
            wireframePoints[7] = new Vector3(max.x, max.y, max.z);
            wireframePoints[8] = new Vector3(min.x, max.y, max.z);
            wireframePoints[9] = new Vector3(min.x, min.y, max.z);
            wireframePoints[10] = new Vector3(max.x, min.y, max.z);
            wireframePoints[11] = new Vector3(max.x, min.y, min.z);
            wireframePoints[12] = new Vector3(max.x, max.y, min.z);
            wireframePoints[13] = new Vector3(max.x, max.y, max.z);
            wireframePoints[14] = new Vector3(min.x, max.y, max.z);
            wireframePoints[15] = new Vector3(min.x, max.y, min.z);
            wireframeRenderer.SetPositions(wireframePoints);
        }

        /// <summary>
        /// Serializes bounding box into millimeter format expected by backend point cloud crop API.
        /// </summary>
        public string GetCropBoundingBoxJson()
        {
            Vector3 minMm = (boxCenter - boxExtents) * 1000.0f;
            Vector3 maxMm = (boxCenter + boxExtents) * 1000.0f;
            return $"{{\"min\":[{minMm.x:F2},{minMm.y:F2},{minMm.z:F2}],\"max\":[{maxMm.x:F2},{maxMm.y:F2},{maxMm.z:F2}]}}";
        }

        public bool ContainsPoint(Vector3 worldPoint)
        {
            Vector3 localPoint = transform.InverseTransformPoint(worldPoint);
            Vector3 min = boxCenter - boxExtents;
            Vector3 max = boxCenter + boxExtents;
            return localPoint.x >= min.x && localPoint.x <= max.x &&
                   localPoint.y >= min.y && localPoint.y <= max.y &&
                   localPoint.z >= min.z && localPoint.z <= max.z;
        }

        public void SetBounds(Vector3 center, Vector3 extents)
        {
            boxCenter = center;
            boxExtents = extents;
            UpdateHandlePositions();
            UpdateWireframeLines();
        }

        public void OnHandleDragStart()
        {
            dragStartCenter = boxCenter;
            dragStartExtents = boxExtents;
            isDraggingHandle = true;
            OVRInput.SetControllerVibration(0.18f, 0.08f, OVRInput.Controller.RTouch);
        }

        public void OnHandleDragEnd()
        {
            if (!isDraggingHandle) return;
            isDraggingHandle = false;

            if (dragStartCenter != boxCenter || dragStartExtents != boxExtents)
            {
                Vector3 startC = dragStartCenter;
                Vector3 startE = dragStartExtents;
                Vector3 endC = boxCenter;
                Vector3 endE = boxExtents;

                if (undoManager != null)
                {
                    undoManager.RecordAction(
                        "Adjust 3D Crop Box",
                        () => SetBounds(startC, startE),
                        () => SetBounds(endC, endE)
                    );
                }
                OVRInput.SetControllerVibration(0.22f, 0.1f, OVRInput.Controller.RTouch);
            }
        }

        public void OnHandleDragged(int handleIndex, Vector3 newWorldPos)
        {
            if (handleIndex < 0 || handleIndex >= 8) return;
            Vector3 localPos = transform.InverseTransformPoint(newWorldPos);
            Vector3 min = boxCenter - boxExtents;
            Vector3 max = boxCenter + boxExtents;

            // Handle index corner polarity
            // Indices with max.x: 1, 2, 5, 6; min.x: 0, 3, 4, 7
            if (handleIndex == 1 || handleIndex == 2 || handleIndex == 5 || handleIndex == 6)
                max.x = Mathf.Max(localPos.x, min.x + 0.01f);
            else
                min.x = Mathf.Min(localPos.x, max.x - 0.01f);

            // Indices with max.y: 4, 5, 6, 7; min.y: 0, 1, 2, 3
            if (handleIndex >= 4)
                max.y = Mathf.Max(localPos.y, min.y + 0.01f);
            else
                min.y = Mathf.Min(localPos.y, max.y - 0.01f);

            // Indices with max.z: 2, 3, 6, 7; min.z: 0, 1, 4, 5
            if (handleIndex == 2 || handleIndex == 3 || handleIndex == 6 || handleIndex == 7)
                max.z = Mathf.Max(localPos.z, min.z + 0.01f);
            else
                min.z = Mathf.Min(localPos.z, max.z - 0.01f);

            boxCenter = (min + max) * 0.5f;
            boxExtents = (max - min) * 0.5f;

            UpdateHandlePositions();
            UpdateWireframeLines();
        }

        public void SubmitCropToBackend()
        {
            if (captureBridge != null)
            {
                captureBridge.TriggerCrop(GetCropBoundingBoxJson());
                OVRInput.SetControllerVibration(0.2f, 0.15f, OVRInput.Controller.RTouch);
            }
        }

        public void SetCropActive(bool active)
        {
            isCroppingActive = active;
            if (wireframeRenderer != null) wireframeRenderer.enabled = active;
            foreach (Transform handle in cornerHandles)
            {
                if (handle != null) handle.gameObject.SetActive(active);
            }
        }
    }
}
