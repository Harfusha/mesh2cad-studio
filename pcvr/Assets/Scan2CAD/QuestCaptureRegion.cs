using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    internal sealed class QuestCaptureRegion
    {
        internal const float DefaultBorderOpacity = .68f, DefaultFillOpacity = .075f;
        private const string BorderOpacityKey = "scan2cad.vr.capture_region.border_opacity";
        private const string FillOpacityKey = "scan2cad.vr.capture_region.fill_opacity";
        private const string AnchorKeyPrefix = "scan2cad.vr.capture_region.anchor.";
        [Serializable] private sealed class Payload
        {
            public string mode = "box";
            public float[] box_to_stage, half_size_m;
        }
        [Serializable] private sealed class SavedBox
        {
            public Vector3 position, size;
            public Quaternion rotation;
        }
        private string projectId;
        private string ProjectKey => "scan2cad.vr.capture_region.project." + projectId;

        private Pose pose, acceptedPose;
        private Vector3 size, acceptedSize;
        private bool dragging;
        private bool anchorReady;
        private int anchorRequest;
        private readonly Dictionary<string, int> projectAnchorVersions = new Dictionary<string, int>();
        private string persistenceState = "empty";
        private OVRSpatialAnchor spatialAnchor;
        private GameObject anchorObject;
        private GameObject overlay;
        private Mesh mesh;
        private Material fill, border;
        private float saveOpacityAt = float.PositiveInfinity;
        public float BorderOpacity => ReadOpacity(BorderOpacityKey, DefaultBorderOpacity);
        public float FillOpacity => ReadOpacity(FillOpacityKey, DefaultFillOpacity);
        private string json;
        public string Json
        {
            get
            {
                UpdateAnchorPose();
                return json;
            }
            private set => json = value;
        }
        public bool Editing { get; private set; }
        public string PersistenceState => persistenceState;
        public bool HasSavedRegion => !string.IsNullOrEmpty(projectId) && PlayerPrefs.HasKey(ProjectKey);
        public void SelectProject(string id)
        {
            if (projectId == id) return;
            anchorRequest++;
            DropAnchorObject();
            projectId = id;
            Json = null;
            Editing = dragging = false;
            anchorReady = false;
            persistenceState = "empty";
            SetVisible(false);
            if (string.IsNullOrEmpty(id)) return;
            var stored = PlayerPrefs.GetString(ProjectKey, "");
            if (string.IsNullOrEmpty(stored)) return;
            try
            {
                var box = JsonUtility.FromJson<SavedBox>(stored);
                if (box == null) return;
                float rotationLength = box.rotation.x * box.rotation.x + box.rotation.y * box.rotation.y +
                    box.rotation.z * box.rotation.z + box.rotation.w * box.rotation.w;
                if (!Finite(box.position) || !Finite(box.size) ||
                    float.IsNaN(box.rotation.x) || float.IsNaN(box.rotation.y) ||
                    float.IsNaN(box.rotation.z) || float.IsNaN(box.rotation.w) ||
                    float.IsInfinity(rotationLength) || rotationLength < .9f || rotationLength > 1.1f ||
                    box.size.x < .04f || box.size.y < .04f || box.size.z < .08f ||
                    box.size.x > 3f || box.size.y > 3f || box.size.z > 3f) return;
                pose = new Pose(box.position, Quaternion.Normalize(box.rotation));
                size = box.size;
                acceptedPose = pose;
                acceptedSize = size;
                var anchorId = PlayerPrefs.GetString(AnchorKeyPrefix + id, "");
                if (Guid.TryParse(anchorId, out var uuid))
                {
                    persistenceState = "loading";
                    LoadAnchorAsync(id, uuid, box, anchorRequest);
                }
                else
                {
                    persistenceState = "legacy";
                }
            }
            catch (ArgumentException) { persistenceState = "failed"; }
        }
        private static bool Finite(Vector3 v) =>
            !float.IsNaN(v.x) && !float.IsInfinity(v.x) && !float.IsNaN(v.y) &&
            !float.IsInfinity(v.y) && !float.IsNaN(v.z) && !float.IsInfinity(v.z);
        public void Begin(Transform head)
        {
            if (head == null || Editing) return;
            UpdateAnchorPose();
            Editing = true;
            dragging = false;
            if (Json == null)
            {
                var forward = Vector3.ProjectOnPlane(head.forward, Vector3.up);
                if (forward.sqrMagnitude < .01f) forward = Vector3.Cross(head.right, Vector3.up);
                pose = new Pose(head.position + head.forward * .55f, Quaternion.LookRotation(forward, Vector3.up));
                size = new Vector3(.35f, .25f, .28f);
            }
            else
            {
                pose = acceptedPose;
                size = acceptedSize;
            }
            Draw();
        }

        public void AlignInFront(Transform head, bool resetSize)
        {
            if (head == null || string.IsNullOrEmpty(projectId)) return;
            var forward = Vector3.ProjectOnPlane(head.forward, Vector3.up);
            if (forward.sqrMagnitude < .01f) forward = Vector3.Cross(head.right, Vector3.up);
            if (Json != null && !resetSize) size = acceptedSize;
            else if (resetSize || !HasSavedRegion) size = new Vector3(.35f, .25f, .28f);
            pose = new Pose(head.position + head.forward * .55f, Quaternion.LookRotation(forward, Vector3.up));
            Editing = true;
            dragging = false;
            Draw();
        }

        public void UpdateGesture(Transform trackingSpace)
        {
            var left = QuestVrModelViewport.ReadGripPose(OVRInput.Controller.LTouch, dragging, trackingSpace);
            var right = QuestVrModelViewport.ReadGripPose(OVRInput.Controller.RTouch, dragging, trackingSpace);
            if (left.HasValue && right.HasValue)
            {
                Resize(left.Value.position, right.Value.position);
                dragging = true;
            }
            else if (dragging && OVRInput.GetControllerPositionTracked(OVRInput.Controller.LTouch) &&
                OVRInput.GetControllerPositionTracked(OVRInput.Controller.RTouch))
            {
                dragging = false;
                if (OVRInput.Get(OVRInput.Axis1D.PrimaryHandTrigger, OVRInput.Controller.LTouch) < .45f ||
                    OVRInput.Get(OVRInput.Axis1D.PrimaryHandTrigger, OVRInput.Controller.RTouch) < .45f) Accept();
            }
        }

        internal void Resize(Vector3 first, Vector3 second)
        {
            var diagonal = Quaternion.Inverse(pose.rotation) * (second - first);
            var center = (first + second) * .5f;
            size = new Vector3(Mathf.Clamp(Mathf.Abs(diagonal.x), .04f, 3f),
                Mathf.Clamp(Mathf.Abs(diagonal.y), .04f, 3f),
                Mathf.Clamp(Mathf.Abs(diagonal.z), .08f, 3f));
            pose.position = center;
            Draw();
        }

        public void Accept(bool save = true)
        {
            if (!Editing) return;
            UpdateAnchorPose();
            Json = Serialize(pose, size);
            acceptedPose = pose;
            acceptedSize = size;
            Editing = dragging = false;
            if (save && !string.IsNullOrEmpty(projectId))
            {
                PlayerPrefs.SetString(ProjectKey, JsonUtility.ToJson(new SavedBox { position = pose.position, rotation = pose.rotation, size = size }));
                PlayerPrefs.Save();
                PersistAnchorAsync(projectId, pose, PlayerPrefs.GetString(AnchorKeyPrefix + projectId, ""));
            }
        }

        public void Cancel()
        {
            if (!Editing) return;
            Editing = dragging = false;
            if (Json == null) { SetVisible(false); return; }
            pose = acceptedPose;
            size = acceptedSize;
            Draw();
        }

        public void Clear()
        {
            var oldAnchorId = string.IsNullOrEmpty(projectId) ? "" : PlayerPrefs.GetString(AnchorKeyPrefix + projectId, "");
            if (!string.IsNullOrEmpty(projectId)) BumpAnchorVersion(projectId);
            var oldAnchor = spatialAnchor;
            var oldObject = anchorObject;
            anchorRequest++;
            spatialAnchor = null;
            anchorObject = null;
            anchorReady = false;
            if (oldAnchor != null) _ = EraseAnchorAsync(oldAnchor, oldObject);
            else if (!string.IsNullOrEmpty(oldAnchorId)) _ = EraseStoredAnchorAsync(oldAnchorId);
            if (!string.IsNullOrEmpty(projectId))
            {
                PlayerPrefs.DeleteKey(ProjectKey);
                PlayerPrefs.DeleteKey(AnchorKeyPrefix + projectId);
                PlayerPrefs.Save();
            }
            Json = null;
            Editing = dragging = false;
            persistenceState = "empty";
            SetVisible(false);
        }

        public void Tick() => UpdateAnchorPose();

        private void UpdateAnchorPose()
        {
            if (!anchorReady || spatialAnchor == null || Editing || !spatialAnchor.isActiveAndEnabled) return;
            pose = new Pose(spatialAnchor.transform.position, spatialAnchor.transform.rotation);
            if (overlay != null) overlay.transform.SetPositionAndRotation(pose.position, pose.rotation);
            if (!string.IsNullOrEmpty(projectId)) Json = Serialize(pose, size);
        }

        private static string Serialize(Pose boxPose, Vector3 boxSize)
        {
            var matrix = Matrix4x4.TRS(boxPose.position, boxPose.rotation, Vector3.one);
            var values = new float[16];
            for (int row = 0; row < 4; row++)
                for (int column = 0; column < 4; column++) values[row * 4 + column] = matrix[row, column];
            return JsonUtility.ToJson(new Payload { box_to_stage = values,
                half_size_m = new[] { boxSize.x * .5f, boxSize.y * .5f, boxSize.z * .5f } });
        }

        private async void LoadAnchorAsync(string id, Guid uuid, SavedBox saved, int request)
        {
            try
            {
                var unbound = new List<OVRSpatialAnchor.UnboundAnchor>();
                var load = await OVRSpatialAnchor.LoadUnboundAnchorsAsync(new[] { uuid }, unbound);
                if (request != anchorRequest || projectId != id) return;
                if (!load.Success || unbound.Count == 0 || !await unbound[0].LocalizeAsync(8.0))
                {
                    if (request == anchorRequest) persistenceState = "failed";
                    return;
                }
                if (!unbound[0].TryGetPose(out var restoredPose))
                {
                    persistenceState = "failed";
                    return;
                }
                var host = new GameObject("Scan area spatial anchor");
                host.transform.SetPositionAndRotation(restoredPose.position, restoredPose.rotation);
                var anchor = host.AddComponent<OVRSpatialAnchor>();
                unbound[0].BindTo(anchor);
                if (request != anchorRequest || projectId != id)
                {
                    UnityEngine.Object.Destroy(host);
                    return;
                }
                anchorObject = host;
                spatialAnchor = anchor;
                anchorReady = true;
                pose = restoredPose;
                size = saved.size;
                acceptedPose = pose;
                acceptedSize = size;
                Json = Serialize(pose, size);
                persistenceState = "ready";
                Draw();
                SetVisible(false);
            }
            catch (Exception exception)
            {
                if (request == anchorRequest && projectId == id) persistenceState = "failed";
                Debug.LogWarning($"Could not restore scan area anchor: {exception.Message}");
            }
        }

        private async void PersistAnchorAsync(string id, Pose targetPose, string previousId)
        {
            int request = ++anchorRequest;
            int projectVersion = BumpAnchorVersion(id);
            persistenceState = "saving";
            anchorReady = false;
            var oldAnchor = spatialAnchor;
            var oldObject = anchorObject;
            spatialAnchor = null;
            anchorObject = null;
            if (oldAnchor != null) await EraseAnchorAsync(oldAnchor, oldObject);
            else if (!string.IsNullOrEmpty(previousId)) await EraseStoredAnchorAsync(previousId);
            GameObject host = null;
            try
            {
                host = new GameObject("Scan area spatial anchor");
                host.transform.SetPositionAndRotation(targetPose.position, targetPose.rotation);
                var anchor = host.AddComponent<OVRSpatialAnchor>();
                if (!await anchor.WhenCreatedAsync())
                {
                    UnityEngine.Object.Destroy(host);
                    if (request == anchorRequest && projectId == id) persistenceState = "failed";
                    return;
                }
                var saved = await anchor.SaveAnchorAsync();
                if (!saved.Success)
                {
                    UnityEngine.Object.Destroy(host);
                    if (request == anchorRequest && projectId == id) persistenceState = "failed";
                    return;
                }
                if (GetAnchorVersion(id) != projectVersion)
                {
                    await EraseAnchorAsync(anchor, host);
                    return;
                }
                PlayerPrefs.SetString(AnchorKeyPrefix + id, anchor.Uuid.ToString());
                PlayerPrefs.Save();
                if (projectId != id)
                {
                    UnityEngine.Object.Destroy(host);
                    return;
                }
                anchorObject = host;
                spatialAnchor = anchor;
                anchorReady = true;
                persistenceState = "ready";
                UpdateAnchorPose();
            }
            catch (Exception exception)
            {
                if (host != null) UnityEngine.Object.Destroy(host);
                if (request == anchorRequest && projectId == id) persistenceState = "failed";
                Debug.LogWarning($"Could not save scan area anchor: {exception.Message}");
            }
        }

        private async Task EraseStoredAnchorAsync(string id)
        {
            try
            {
                if (!Guid.TryParse(id, out var uuid)) return;
                var unbound = new List<OVRSpatialAnchor.UnboundAnchor>();
                var load = await OVRSpatialAnchor.LoadUnboundAnchorsAsync(new[] { uuid }, unbound);
                if (!load.Success || unbound.Count == 0 || !await unbound[0].LocalizeAsync(8.0)) return;
                var host = new GameObject("Removed scan area anchor");
                unbound[0].BindTo(host.AddComponent<OVRSpatialAnchor>());
                await EraseAnchorAsync(host.GetComponent<OVRSpatialAnchor>(), host);
            }
            catch (Exception exception)
            {
                Debug.LogWarning($"Could not erase scan area anchor: {exception.Message}");
            }
        }

        private async Task EraseAnchorAsync(OVRSpatialAnchor anchor, GameObject host)
        {
            try
            {
                if (anchor != null && anchor.Created)
                {
                    var result = await anchor.EraseAnchorAsync();
                    if (!result.Success) Debug.LogWarning($"Could not erase scan area anchor: {result.Status}");
                }
            }
            catch (Exception exception)
            {
                Debug.LogWarning($"Could not erase scan area anchor: {exception.Message}");
            }
            finally
            {
                if (host != null) UnityEngine.Object.Destroy(host);
            }
        }

        private void DropAnchorObject()
        {
            anchorReady = false;
            spatialAnchor = null;
            if (anchorObject != null) UnityEngine.Object.Destroy(anchorObject);
            anchorObject = null;
        }

        private int GetAnchorVersion(string id) => projectAnchorVersions.TryGetValue(id, out var version) ? version : 0;

        private int BumpAnchorVersion(string id)
        {
            int next = GetAnchorVersion(id) + 1;
            projectAnchorVersions[id] = next;
            return next;
        }

        public void SetVisible(bool visible)
        {
            if (overlay != null) overlay.SetActive(visible && (Editing || Json != null));
        }

        private static float ReadOpacity(string key, float fallback)
        {
            float opacity = PlayerPrefs.GetFloat(key, fallback);
            return float.IsNaN(opacity) ? fallback : Mathf.Clamp01(opacity);
        }

        public void SetBorderOpacity(float opacity) => SetOpacity(BorderOpacityKey, opacity, border);
        public void SetFillOpacity(float opacity) => SetOpacity(FillOpacityKey, opacity, fill);

        private void SetOpacity(string key, float opacity, Material material)
        {
            if (float.IsNaN(opacity)) return;
            opacity = Mathf.Clamp01(opacity);
            PlayerPrefs.SetFloat(key, opacity);
            saveOpacityAt = Time.unscaledTime + .3f;
            if (material == null) return;
            var color = material.color;
            color.a = opacity;
            material.color = color;
        }

        public void SaveOpacity(bool force = false)
        {
            if (float.IsPositiveInfinity(saveOpacityAt) || (!force && Time.unscaledTime < saveOpacityAt)) return;
            PlayerPrefs.Save();
            saveOpacityAt = float.PositiveInfinity;
        }

        private void Draw()
        {
            if (overlay == null)
            {
                var shader = Shader.Find("Sprites/Default");
                if (shader == null) return;
                overlay = new GameObject("Live capture region");
                mesh = new Mesh { name = "Capture region faces and borders" };
                overlay.AddComponent<MeshFilter>().sharedMesh = mesh;
                fill = new Material(shader) { color = new Color(.29f, .83f, 1f, FillOpacity), renderQueue = 3090 };
                border = new Material(shader) { color = new Color(.40f, .89f, 1f, BorderOpacity), renderQueue = 3091 };
                overlay.AddComponent<MeshRenderer>().sharedMaterials = new[] { fill, border };
                BuildMesh();
            }
            overlay.transform.SetPositionAndRotation(pose.position, pose.rotation);
            overlay.transform.localScale = size;
            overlay.SetActive(true);
        }

        private void BuildMesh()
        {
            var vertices = new List<Vector3>();
            var faces = new List<int>();
            var edges = new List<int>();
            void Quad(List<int> triangles, Vector3 center, Vector3 u, Vector3 v)
            {
                int first = vertices.Count;
                vertices.Add(center - u - v);
                vertices.Add(center - u + v);
                vertices.Add(center + u + v);
                vertices.Add(center + u - v);
                triangles.AddRange(new[] { first, first + 1, first + 2, first, first + 2, first + 3 });
            }
            void Face(Vector3 center, Vector3 u, Vector3 v)
            {
                Quad(faces, center, u * .486f, v * .486f);
                foreach (float side in new[] { -1f, 1f })
                {
                    Quad(edges, center + u * (.493f * side), u * .007f, v * .5f);
                    Quad(edges, center + v * (.493f * side), u * .486f, v * .007f);
                }
            }
            foreach (float side in new[] { -.5f, .5f })
            {
                Face(Vector3.forward * side, Vector3.right, Vector3.up);
                Face(Vector3.up * side, Vector3.forward, Vector3.right);
                Face(Vector3.right * side, Vector3.up, Vector3.forward);
            }
            mesh.Clear();
            mesh.SetVertices(vertices);
            mesh.subMeshCount = 2;
            mesh.SetTriangles(faces, 0);
            mesh.SetTriangles(edges, 1);
            var colors = new Color32[vertices.Count];
            Array.Fill(colors, new Color32(255, 255, 255, 255));
            mesh.colors32 = colors;
        }

        public void Dispose()
        {
            UnityEngine.Object.Destroy(overlay);
            UnityEngine.Object.Destroy(mesh);
            UnityEngine.Object.Destroy(fill);
            UnityEngine.Object.Destroy(border);
        }
    }
}
