// Manipulable Unity-native 3D preview of real Scan2CAD model geometry.
// NEVER reuse this transform for capture tracking, scan registration or CAD units.
using System;
using UnityEngine;
using UnityEngine.Rendering;

namespace Scan2CAD.PCVR
{
    public sealed class QuestDirectFeatureTarget : MonoBehaviour
    {
        public string CandidateId { get; set; }
        public string FeatureId { get; set; }
        public string ParameterKey { get; set; }
    }

    public sealed class QuestVrModelViewport : MonoBehaviour
    {
        [SerializeField] private Transform head;
        [SerializeField] private Transform trackingSpace;
        [SerializeField] private QuestVrHudPointer hudPointer;
        [SerializeField] private QuestDirectModeler directModeler;
        [SerializeField] private Material sourceSurface;
        [SerializeField] private Material cadSurface;
        [SerializeField] private Material sourcePoints;
        [SerializeField] private bool controlsEnabled;
        [SerializeField, Range(0.02f, 1.0f)] private float minimumInspectSize = 0.04f;
        [SerializeField, Range(0.5f, 2f)] private float maximumInspectSize = 1.2f;

        private Transform pivot;
        private GameObject geometryRoot;
        private Mesh mesh;
        private Mesh pointsMesh;
        private readonly QuestCoverageLayer coverage = new QuestCoverageLayer();
        private Mesh heatmapMesh;
        private GameObject heatmapNode;
        private Vector3[] heatmapVertices;
        private Color[] heatmapColors;
        private MeshCollider calibrationCollider;
        private readonly System.Collections.Generic.List<Mesh> featureMeshes =
            new System.Collections.Generic.List<Mesh>();
        private string currentModelId;
        private float defaultScale = 1;
        private Vector3 initialPosition;
        private Quaternion initialRotation;
        private float modelBaseDiameter;
        [Serializable] public sealed class SymmetryAxis
        {
            public string id, kind;
            public float[] origin, axis;
            public int order;
            public float agreement;
            public float median_error;
        }
        private LineRenderer symmetryLine;
        private Material symmetryMaterial;
        private readonly Vector3[] symmetryLinePoints = new Vector3[8];
        [Serializable] public sealed class FeatureFaceBinding
        {
            public int triangle_index;
            public string feature_id, parameter_key, surface_type;
        }
        private int activeHands;
        private Vector3 startPosition;
        private Quaternion startRotation;
        private Vector3 handStart;
        private Quaternion handStartRotation;
        private Vector3 startHandSpan;
        private Vector3 lastHandSpan;
        private Quaternion twoHandRotation;
        private float startUniformScale;
        private Vector3 startPivotOffset;
        private Func<bool> toolInteractionActive;
        private const float MinimumGripSpan = .025f;

        public bool IsInspecting => controlsEnabled;
        public bool IsManipulating => activeHands > 0;
        public string ModelLabel { get; private set; } = "No model loaded";
        public string Units { get; private set; } = "unknown";
        public bool IsCad { get; private set; }
        public string DisplayBounds { get; private set; } = "Not loaded";
        public string EvidenceStatus { get; private set; } = "No model";
        public float VisualZoom => pivot == null ? 1 : pivot.localScale.x / Mathf.Max(0.00001f, defaultScale);

        public bool IsShowingCandidate(string candidateId) => IsCad && currentModelId == candidateId;

        internal void BindToolInteraction(Func<bool> active) => toolInteractionActive = active;

        private void Awake()
        {
            var root = new GameObject("Independent VR inspection model (NOT scanning pose)");
            pivot = root.transform;
            pivot.SetParent(transform, false);
            pivot.gameObject.SetActive(false);
        }

        public void ClearPreview()
        {
            ClearSymmetry();
            coverage.Clear();
            if (geometryRoot != null) Destroy(geometryRoot);
            if (mesh != null) Destroy(mesh);
            if (pointsMesh != null) Destroy(pointsMesh);
            if (heatmapMesh != null) Destroy(heatmapMesh);
            if (heatmapNode != null) Destroy(heatmapNode);
            foreach (var featureMesh in featureMeshes) if (featureMesh != null) Destroy(featureMesh);
            featureMeshes.Clear();
            geometryRoot = null;
            mesh = null;
            pointsMesh = null;
            heatmapMesh = null;
            heatmapNode = null;
            heatmapVertices = null;
            heatmapColors = null;
            calibrationCollider = null;
            currentModelId = null;
            activeHands = 0;
            ModelLabel = "No model loaded";
            Units = "unknown";
            IsCad = false;
            DisplayBounds = "Not loaded";
            EvidenceStatus = "No model";
            if (pivot != null) pivot.gameObject.SetActive(false);
        }

        public void SetInspectMode(bool enabled)
        {
            controlsEnabled = enabled;
            activeHands = 0;
            if (pivot != null) pivot.gameObject.SetActive(enabled && geometryRoot != null);
        }

        public bool Display(
            string label, string modelId, string unit, string modelType,
            float[] flatVertices, int[] indices, float[] flatPoints,
            FeatureFaceBinding[] faceBindings = null, int supplementBasePoints = 0)
        {
            // High-fidelity PCVR geometry budget (rendered on host GPU, e.g. RTX 5070 Ti / 16GB VRAM):
            // Allows up to 1,000,000 vertices (3M floats), 1,000,000 triangle indices, and 500,000 point floats (1.5M floats).
            if (flatVertices == null || indices == null || flatPoints == null ||
                flatVertices.Length % 3 != 0 || indices.Length % 3 != 0 ||
                flatPoints.Length % 3 != 0 || flatVertices.Length > 3000000 ||
                indices.Length > 3000000 || flatPoints.Length > 1500000 ||
                (flatVertices.Length == 0 && flatPoints.Length == 0) ||
                supplementBasePoints < 0 || supplementBasePoints > flatPoints.Length / 3)
                return false;

            for (int i = 0; i < indices.Length; ++i)
                if (indices[i] < 0 || indices[i] >= flatVertices.Length / 3)
                    return false;
            if (unit != "mm" && unit != "source_units") return false;
            if (modelType != "SOURCE_SCAN" && modelType != "CAD_CANDIDATE" &&
                modelType != "QUEST_OBSERVATION") return false;
            if (faceBindings == null) faceBindings = Array.Empty<FeatureFaceBinding>();
            foreach (var binding in faceBindings)
                if (binding == null || binding.triangle_index < 0 ||
                    binding.triangle_index >= indices.Length / 3 ||
                    string.IsNullOrEmpty(binding.feature_id) ||
                    string.IsNullOrEmpty(binding.parameter_key) ||
                    string.IsNullOrEmpty(binding.surface_type)) return false;

            float factor = unit == "mm" ? 0.001f : 1.0f;
            ClearSymmetry();
            coverage.Clear();
            if (geometryRoot != null) Destroy(geometryRoot);
            if (mesh != null) Destroy(mesh);
            if (pointsMesh != null) Destroy(pointsMesh);
            if (heatmapMesh != null) Destroy(heatmapMesh);
            if (heatmapNode != null) Destroy(heatmapNode);
            foreach (var featureMesh in featureMeshes) if (featureMesh != null) Destroy(featureMesh);
            mesh = null;
            pointsMesh = null;
            heatmapMesh = null;
            heatmapNode = null;
            heatmapVertices = null;
            heatmapColors = null;
            featureMeshes.Clear();
            geometryRoot = new GameObject("Scan2CAD inspected surface");
            geometryRoot.transform.SetParent(pivot, false);
            Units = unit;
            IsCad = modelType == "CAD_CANDIDATE";
            currentModelId = modelId;
            ModelLabel = label;
            EvidenceStatus = modelType == "QUEST_OBSERVATION"
                ? "UNVERIFIED camera points — not measured CAD"
                : modelType == "CAD_CANDIDATE"
                    ? "Existing CAD candidate mesh — review still required"
                    : "Original scan geometry (preview LOD)";

            Bounds bounds = new Bounds();
            bool initialized = false;
            if (flatVertices.Length > 0)
            {
                var vertices = ConvertPositions(flatVertices, factor, ref bounds, ref initialized);
                if (indices.Length > 0)
                {
                    var winding = new int[indices.Length];
                    for (int j = 0; j < indices.Length; j += 3)
                    {
                        // Convert from Scan2CAD right-handed to Unity left-handed.
                        winding[j] = indices[j];
                        winding[j + 1] = indices[j + 2];
                        winding[j + 2] = indices[j + 1];
                    }
                    mesh = new Mesh { name = label + " (read-only CAD/scan)",
                        indexFormat = IndexFormat.UInt32 };
                    mesh.vertices = vertices;
                    mesh.triangles = winding;
                    mesh.RecalculateNormals();
                    mesh.RecalculateBounds();
                    AddMesh("Scan2CAD real triangles", mesh, IsCad ? cadSurface : sourceSurface,
                        modelType == "SOURCE_SCAN");
                    if (IsCad) AddDirectFeatureTargets(vertices, winding, faceBindings, modelType, label);
                }
            }
            if (flatPoints.Length > 0)
            {
                var cloud = ConvertPositions(flatPoints, factor, ref bounds, ref initialized);
                // Only draw sample points when mesh faces are not present, or
                // the model is a measured source (as a separate evidence layer).
                if (mesh == null)
                {
                    pointsMesh = new Mesh { name = label + " points",
                        indexFormat = IndexFormat.UInt32 };
                    pointsMesh.vertices = cloud;
                    if (supplementBasePoints > 0)
                    {
                        var colors = new Color32[cloud.Length];
                        var original = new Color32(65, 156, 207, 220);
                        var added = new Color32(91, 255, 164, 255);
                        for (int j = 0; j < colors.Length; j++) colors[j] = j < supplementBasePoints ? original : added;
                        pointsMesh.colors32 = colors;
                    }
                    var pointIndices = new int[cloud.Length];
                    for (int j = 0; j < pointIndices.Length; ++j) pointIndices[j] = j;
                    pointsMesh.SetIndices(pointIndices, MeshTopology.Points, 0);
                    pointsMesh.RecalculateBounds();
                    AddMesh("Source point cloud", pointsMesh, sourcePoints);
                }
            }
            if (!initialized) return false;

            Vector3 dims = bounds.size;
            string unitSymbol = unit == "mm" ? "mm" : "source units";
            // These are bounds of the displayed, downsampled preview only.
            // They must not be advertised as complete metrology dimensions.
            DisplayBounds = string.Format(
                System.Globalization.CultureInfo.InvariantCulture,
                "Displayed bounds (approx.): {0:0.##} × {1:0.##} × {2:0.##} {3}",
                dims.x / factor, dims.y / factor, dims.z / factor, unitSymbol);

            // Center the virtual preview around its actual bounding box. Source
            // coordinates and scanned-object alignment transform are untouched.
            geometryRoot.transform.localPosition = -bounds.center;
            modelBaseDiameter = Mathf.Max(bounds.size.x, bounds.size.y, bounds.size.z);
            defaultScale = Mathf.Clamp(0.35f / Mathf.Max(0.000001f, modelBaseDiameter),
                0.001f, 100000f);
            ResetView();
            pivot.gameObject.SetActive(controlsEnabled);
            return true;
        }

        public bool HasCoverageOverlay => coverage.HasData;

        private static Vector3 SymmetryVector(float[] point) => new Vector3(point[0], point[1], -point[2]);

        public void ClearSymmetry()
        {
            if (symmetryLine != null) Destroy(symmetryLine.gameObject);
            symmetryLine = null;
        }

        public void ShowSymmetry(SymmetryAxis axis)
        {
            if (axis?.axis?.Length != 3 || axis.origin?.Length != 3 || geometryRoot == null)
            {
                ClearSymmetry();
                return;
            }
            if (symmetryLine == null)
            {
                if (symmetryMaterial == null)
                {
                    var shader = Shader.Find("Sprites/Default");
                    if (shader == null) return;
                    symmetryMaterial = new Material(shader);
                    symmetryMaterial.renderQueue = 3100;
                }
                var layer = new GameObject("Model symmetry");
                layer.transform.SetParent(geometryRoot.transform, false);
                symmetryLine = layer.AddComponent<LineRenderer>();
                symmetryLine.useWorldSpace = false;
                symmetryLine.sharedMaterial = symmetryMaterial;
                symmetryLine.widthMultiplier = modelBaseDiameter * .009f;
            }
            var origin = SymmetryVector(axis.origin) * (Units == "mm" ? .001f : 1f);
            var normal = SymmetryVector(axis.axis).normalized;
            float radius = modelBaseDiameter * .66f;
            if (axis.kind == "mirror")
            {
                Vector3 side = Vector3.Cross(normal, Mathf.Abs(normal.y) > .85f ? Vector3.right : Vector3.up).normalized;
                Vector3 a = side * radius, b = Vector3.Cross(normal, side) * radius;
                symmetryLine.positionCount = 8;
                symmetryLinePoints[0] = origin - a - b;
                symmetryLinePoints[1] = origin + a - b;
                symmetryLinePoints[2] = origin + a + b;
                symmetryLinePoints[3] = origin - a + b;
                symmetryLinePoints[4] = symmetryLinePoints[0];
                symmetryLinePoints[5] = origin;
                symmetryLinePoints[6] = origin + normal * radius;
                symmetryLinePoints[7] = origin - normal * radius;
                symmetryLine.SetPositions(symmetryLinePoints);
            }
            else
            {
                symmetryLine.positionCount = 2;
                symmetryLine.SetPosition(0, origin - normal * radius);
                symmetryLine.SetPosition(1, origin + normal * radius);
            }
            symmetryLine.startColor = symmetryLine.endColor = axis.kind == "mirror"
                ? new Color(.3f, .9f, 1f) : new Color(1f, .73f, .26f);
        }

        public void MoveSymmetry(SymmetryAxis axis, Vector2 move, Vector2 tilt, float dt)
        {
            if (geometryRoot == null || head == null || axis == null) return;
            var local = geometryRoot.transform;
            var normal = SymmetryVector(axis.axis).normalized;
            var right = local.InverseTransformDirection(head.right);
            var up = local.InverseTransformDirection(head.up);
            var displacement = (right * move.x + up * move.y) * modelBaseDiameter * .3f * dt;
            float units = Units == "mm" ? 1000f : 1f;
            // Mirrors only translate along their normal. Rotation axes move across their normal.
            var projected = Vector3.Project(displacement, normal);
            if (axis.kind == "mirror" && Mathf.Abs(Vector3.Dot(head.forward, local.TransformDirection(normal))) > .8f)
                projected = normal * (move.y * modelBaseDiameter * .3f * dt);
            var origin = SymmetryVector(axis.origin) + (axis.kind == "mirror" ? projected : displacement - projected) * units;
            normal = (Quaternion.AngleAxis(tilt.x * 60f * dt, up) *
                Quaternion.AngleAxis(-tilt.y * 60f * dt, right) * normal).normalized;
            axis.origin[0] = origin.x; axis.origin[1] = origin.y; axis.origin[2] = -origin.z;
            axis.axis[0] = normal.x; axis.axis[1] = normal.y; axis.axis[2] = -normal.z;
            ShowSymmetry(axis);
        }
        public bool CoverageOverlayVisible => coverage.HasData && coverage.Visible;
        public void ToggleCoverageOverlay() => coverage.Toggle();
        internal void ShowCoverageOverlay(QuestCoverageData data) =>
            coverage.Show(data, geometryRoot != null ? geometryRoot.transform : null, sourcePoints, true);

        public bool ApplyHeatmapPoints(string candidateId, float[] flatPointsMm,
            Color[] colors, Material material)
        {
            if (!IsCad || currentModelId != candidateId || geometryRoot == null ||
                flatPointsMm == null || flatPointsMm.Length == 0 ||
                flatPointsMm.Length % 3 != 0 || colors == null ||
                colors.Length != flatPointsMm.Length / 3 || colors.Length > 500000 ||
                material == null) return false;

            if (heatmapMesh != null) Destroy(heatmapMesh);
            if (heatmapNode != null) Destroy(heatmapNode);
            Bounds ignored = new Bounds();
            bool initialized = false;
            Vector3[] vertices = ConvertPositions(flatPointsMm, 0.001f, ref ignored, ref initialized);
            heatmapVertices = vertices;
            heatmapColors = colors;
            heatmapMesh = new Mesh { name = "Unsigned scan-to-CAD distance samples", indexFormat = IndexFormat.UInt32 };
            heatmapMesh.vertices = vertices;
            heatmapMesh.colors = colors;
            var indices = new int[vertices.Length];
            for (int i = 0; i < indices.Length; ++i) indices[i] = i;
            heatmapMesh.SetIndices(indices, MeshTopology.Points, 0);
            heatmapMesh.RecalculateBounds();
            heatmapNode = new GameObject("Unsigned geometric distance estimate", typeof(MeshFilter), typeof(MeshRenderer));
            heatmapNode.transform.SetParent(geometryRoot.transform, false);
            heatmapNode.GetComponent<MeshFilter>().sharedMesh = heatmapMesh;
            heatmapNode.GetComponent<MeshRenderer>().sharedMaterial = material;
            return true;
        }

        public bool TryPickHeatmapSample(Ray ray, float maxDistanceMeters, out Color sampleColor)
        {
            sampleColor = default;
            if (heatmapNode == null || heatmapVertices == null || heatmapColors == null ||
                heatmapVertices.Length != heatmapColors.Length || maxDistanceMeters <= 0f)
                return false;

            Vector3 direction = ray.direction.normalized;
            float bestDistanceSq = maxDistanceMeters * maxDistanceMeters;
            int bestIndex = -1;
            Transform heatmapTransform = heatmapNode.transform;
            for (int i = 0; i < heatmapVertices.Length; ++i)
            {
                Vector3 offset = heatmapTransform.TransformPoint(heatmapVertices[i]) - ray.origin;
                float alongRay = Vector3.Dot(offset, direction);
                if (alongRay < 0f) continue;
                float distanceSq = (offset - direction * alongRay).sqrMagnitude;
                if (distanceSq < bestDistanceSq)
                {
                    bestDistanceSq = distanceSq;
                    bestIndex = i;
                }
            }

            if (bestIndex < 0) return false;
            sampleColor = heatmapColors[bestIndex];
            return true;
        }

        public void ClearHeatmapPoints()
        {
            if (heatmapMesh != null) Destroy(heatmapMesh);
            if (heatmapNode != null) Destroy(heatmapNode);
            heatmapMesh = null;
            heatmapNode = null;
            heatmapVertices = null;
            heatmapColors = null;
        }

        private static Vector3[] ConvertPositions(float[] packed, float factor,
            ref Bounds bounds, ref bool initialized)
        {
            var result = new Vector3[packed.Length / 3];
            for (int i = 0; i < result.Length; ++i)
            {
                float x = packed[3 * i] * factor;
                float y = packed[3 * i + 1] * factor;
                float z = -packed[3 * i + 2] * factor;
                if (float.IsNaN(x) || float.IsNaN(y) || float.IsNaN(z) ||
                    float.IsInfinity(x) || float.IsInfinity(y) || float.IsInfinity(z) ||
                    Mathf.Abs(x) > 1e9f || Mathf.Abs(y) > 1e9f || Mathf.Abs(z) > 1e9f)
                    throw new ArgumentException("Invalid preview vertex data");
                var vertex = new Vector3(x, y, z);
                result[i] = vertex;
                if (!initialized)
                {
                    bounds = new Bounds(vertex, Vector3.zero);
                    initialized = true;
                }
                else bounds.Encapsulate(vertex);
            }
            return result;
        }

        private void AddMesh(string name, Mesh meshValue, Material material,
            bool calibrationTarget = false)
        {
            var node = new GameObject(name, typeof(MeshFilter), typeof(MeshRenderer));
            node.transform.SetParent(geometryRoot.transform, false);
            node.GetComponent<MeshFilter>().sharedMesh = meshValue;
            if (material != null) node.GetComponent<MeshRenderer>().sharedMaterial = material;
            if (calibrationTarget)
            {
                calibrationCollider = node.AddComponent<MeshCollider>();
                calibrationCollider.sharedMesh = meshValue;
            }
        }

        public bool TryRaycastScanPoint(Ray ray, out Vector3 scanPoint, out Vector3 worldPoint)
        {
            scanPoint = Vector3.zero;
            worldPoint = Vector3.zero;
            if ((Units != "mm" && Units != "source_units") || calibrationCollider == null ||
                !calibrationCollider.Raycast(ray, out RaycastHit hit, 5f)) return false;

            Vector3 local = geometryRoot.transform.InverseTransformPoint(hit.point);
            float scale = Units == "mm" ? 1000f : 1f;
            scanPoint = new Vector3(local.x * scale, local.y * scale, -local.z * scale);
            worldPoint = hit.point;
            return IsFinite(scanPoint.x) && IsFinite(scanPoint.y) && IsFinite(scanPoint.z);
        }

        private static bool IsFinite(float value) => !float.IsNaN(value) && !float.IsInfinity(value);

        private void AddDirectFeatureTargets(Vector3[] vertices, int[] triangles,
            FeatureFaceBinding[] bindings, string modelType, string label)
        {
            if (modelType != "CAD_CANDIDATE" || bindings.Length == 0) return;
            var targets = new System.Collections.Generic.Dictionary<string,
                System.Collections.Generic.List<int>>();
            var seenFaces = new System.Collections.Generic.HashSet<int>();
            foreach (var binding in bindings)
            {
                if (!seenFaces.Add(binding.triangle_index))
                    throw new ArgumentException("Duplicate CAD face binding");
                if (binding.parameter_key != "hole_diameter") continue;
                if (!targets.TryGetValue(binding.feature_id, out var indices))
                {
                    indices = new System.Collections.Generic.List<int>();
                    targets.Add(binding.feature_id, indices);
                }
                int start = binding.triangle_index * 3;
                indices.Add(triangles[start]);
                indices.Add(triangles[start + 1]);
                indices.Add(triangles[start + 2]);
            }
            foreach (var target in targets)
            {
                var featureNode = new GameObject("Feature " + target.Key + " | hole_diameter",
                    typeof(MeshFilter), typeof(MeshCollider), typeof(QuestDirectFeatureTarget));
                featureNode.transform.SetParent(geometryRoot.transform, false);
                var targetMesh = new Mesh
                {
                    name = label + " feature " + target.Key,
                    indexFormat = IndexFormat.UInt32
                };
                targetMesh.vertices = vertices;
                targetMesh.triangles = target.Value.ToArray();
                targetMesh.RecalculateBounds();
                featureMeshes.Add(targetMesh);
                featureNode.GetComponent<MeshFilter>().sharedMesh = targetMesh;
                featureNode.GetComponent<MeshCollider>().sharedMesh = targetMesh;
                var identity = featureNode.GetComponent<QuestDirectFeatureTarget>();
                identity.CandidateId = currentModelId;
                identity.FeatureId = target.Key;
                identity.ParameterKey = "hole_diameter";
            }
        }

        public void ResetView()
        {
            if (head == null || pivot == null) return;
            Vector3 forward = head.forward;
            Vector3 projected = Vector3.ProjectOnPlane(forward, Vector3.up);
            if (projected.sqrMagnitude < .01f) projected = head.parent != null ? head.parent.forward : Vector3.forward;
            initialPosition = head.position + projected.normalized * .70f + Vector3.down * .08f;
            initialRotation = Quaternion.LookRotation(projected.normalized, Vector3.up);
            pivot.SetPositionAndRotation(initialPosition, initialRotation);
            pivot.localScale = Vector3.one * defaultScale;
            activeHands = 0;
        }

        internal static Pose? ReadGripPose(OVRInput.Controller controller, bool alreadyHeld, Transform trackingSpace)
        {
            if (OVRInput.Get(OVRInput.Axis1D.PrimaryHandTrigger, controller) < (alreadyHeld ? .45f : .65f) ||
                !OVRInput.GetControllerPositionTracked(controller) || !OVRInput.GetControllerOrientationTracked(controller))
                return null;

            Vector3 position = OVRInput.GetLocalControllerPosition(controller);
            Quaternion rotation = OVRInput.GetLocalControllerRotation(controller);
            return trackingSpace != null
                ? new Pose(trackingSpace.TransformPoint(position), trackingSpace.rotation * rotation)
                : new Pose(position, rotation);
        }

        private void Update()
        {
            if (!controlsEnabled || pivot == null || geometryRoot == null || head == null ||
                (directModeler != null && directModeler.IsEditArmedOrActive) || toolInteractionActive?.Invoke() == true)
            {
                activeHands = 0;
                return;
            }
            var left = ReadGripPose(OVRInput.Controller.LTouch, (activeHands & 1) != 0, trackingSpace);
            var right = ReadGripPose(OVRInput.Controller.RTouch, (activeHands & 2) != 0, trackingSpace);
            if (ApplyGripPoses(left, right) || (hudPointer != null && hudPointer.IsPointingAtUI)) return;

            var leftStick = OVRInput.Get(OVRInput.Axis2D.PrimaryThumbstick, OVRInput.Controller.LTouch);
            var rightStick = OVRInput.Get(OVRInput.Axis2D.PrimaryThumbstick, OVRInput.Controller.RTouch);
            var motion = (head.right * leftStick.x +
                          Vector3.ProjectOnPlane(head.forward, Vector3.up).normalized * leftStick.y);
            pivot.position += motion * (.36f * Time.unscaledDeltaTime);
            pivot.Rotate(Vector3.up, rightStick.x * 110f * Time.unscaledDeltaTime, Space.World);
            pivot.Rotate(head.right, -rightStick.y * 75f * Time.unscaledDeltaTime, Space.World);
            float plus = OVRInput.Get(OVRInput.Axis1D.PrimaryIndexTrigger, OVRInput.Controller.RTouch);
            float minus = OVRInput.Get(OVRInput.Axis1D.PrimaryIndexTrigger, OVRInput.Controller.LTouch);
            if (Mathf.Abs(plus - minus) > .07f)
                Zoom(Mathf.Exp((plus - minus) * 1.2f * Time.unscaledDeltaTime));
        }

        internal bool ApplyGripPoses(Pose? left, Pose? right)
        {
            int hands = (left.HasValue ? 1 : 0) | (right.HasValue ? 2 : 0);
            if (hands == 0)
            {
                activeHands = 0;
                return false;
            }

            var rightPose = right.GetValueOrDefault();
            var hand = left ?? rightPose;
            Vector3 span = hands == 3 ? rightPose.position - hand.position : Vector3.zero;
            bool usableSpan = span.sqrMagnitude >= MinimumGripSpan * MinimumGripSpan;
            if (hands != activeHands || (hands == 3 && startHandSpan == Vector3.zero && usableSpan))
            {
                activeHands = hands;
                startPosition = pivot.position;
                startRotation = pivot.rotation;
                startUniformScale = pivot.localScale.x;
                handStart = hand.position;
                handStartRotation = hand.rotation;
                startHandSpan = lastHandSpan = usableSpan ? span : Vector3.zero;
                twoHandRotation = Quaternion.identity;
                startPivotOffset = startPosition - (hand.position + span * .5f);
                return true;
            }

            if (hands == 3)
            {
                // Crossing the controllers leaves the span direction undefined. Rebase once they separate.
                if (!usableSpan)
                {
                    startHandSpan = Vector3.zero;
                    return true;
                }
                Vector3 midpoint = hand.position + span * .5f;
                float scaleFactor = Mathf.Clamp(span.magnitude / startHandSpan.magnitude, .1f, 10f);
                float newScale = ConstrainSize(startUniformScale * scaleFactor);
                // Use the previous direction to keep the turning axis continuous across half a turn.
                twoHandRotation = Quaternion.FromToRotation(lastHandSpan, span) * twoHandRotation;
                lastHandSpan = span;
                pivot.localScale = Vector3.one * newScale;
                pivot.SetPositionAndRotation(midpoint + twoHandRotation * startPivotOffset * (newScale / startUniformScale),
                    twoHandRotation * startRotation);
                return true;
            }

            Quaternion delta = hand.rotation * Quaternion.Inverse(handStartRotation);
            pivot.SetPositionAndRotation(hand.position + delta * (startPosition - handStart), delta * startRotation);
            return true;
        }

        private float ConstrainSize(float scale)
        {
            return Mathf.Clamp(scale,
                minimumInspectSize / Mathf.Max(0.000001f, modelBaseDiameter),
                maximumInspectSize / Mathf.Max(0.000001f, modelBaseDiameter));
        }

        public void Zoom(float factor)
        {
            if (pivot == null || !controlsEnabled || (float.IsNaN(factor) || float.IsInfinity(factor))) return;
            pivot.localScale = Vector3.one * ConstrainSize(pivot.localScale.x * factor);
        }

        private void OnDestroy()
        {
            ClearSymmetry();
            if (symmetryMaterial != null) Destroy(symmetryMaterial);
            coverage.Clear();
            if (mesh != null) Destroy(mesh);
            if (pointsMesh != null) Destroy(pointsMesh);
            foreach (var featureMesh in featureMeshes) if (featureMesh != null) Destroy(featureMesh);
            featureMeshes.Clear();
        }
    }
}
