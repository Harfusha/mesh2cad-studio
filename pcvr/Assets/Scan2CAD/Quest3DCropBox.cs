using System;
using UnityEngine;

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

        [Header("Status")]
        [SerializeField] private bool isCroppingActive = true;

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

            Vector3[] corners = new Vector3[8]
            {
                new Vector3(min.x, min.y, min.z),
                new Vector3(max.x, min.y, min.z),
                new Vector3(max.x, min.y, max.z),
                new Vector3(min.x, min.y, max.z),
                new Vector3(min.x, max.y, min.z),
                new Vector3(max.x, max.y, min.z),
                new Vector3(max.x, max.y, max.z),
                new Vector3(min.x, max.y, max.z)
            };

            for (int i = 0; i < 8 && i < cornerHandles.Length; i++)
            {
                if (cornerHandles[i] != null)
                {
                    cornerHandles[i].localPosition = corners[i];
                }
            }
        }

        private void UpdateWireframeLines()
        {
            if (wireframeRenderer == null) return;

            Vector3 min = boxCenter - boxExtents;
            Vector3 max = boxCenter + boxExtents;

            // 16 points tracing a closed cube path
            Vector3[] p = new Vector3[16]
            {
                new Vector3(min.x, min.y, min.z),
                new Vector3(max.x, min.y, min.z),
                new Vector3(max.x, max.y, min.z),
                new Vector3(min.x, max.y, min.z),
                new Vector3(min.x, min.y, min.z),
                new Vector3(min.x, min.y, max.z),
                new Vector3(max.x, min.y, max.z),
                new Vector3(max.x, max.y, max.z),
                new Vector3(min.x, max.y, max.z),
                new Vector3(min.x, min.y, max.z),
                new Vector3(max.x, min.y, max.z),
                new Vector3(max.x, min.y, min.z),
                new Vector3(max.x, max.y, min.z),
                new Vector3(max.x, max.y, max.z),
                new Vector3(min.x, max.y, max.z),
                new Vector3(min.x, max.y, min.z)
            };

            for (int i = 0; i < 16; i++)
            {
                wireframeRenderer.SetPosition(i, p[i]);
            }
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
