// Live PCVR: Unity capture -> authenticated loopback WebSocket -> Scan2CAD.
// Feedback is advisory. Point data is an unverified preview, not original scan.
// Requires a PC Unity project running with Meta Horizon Link + MRUK.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using UnityEngine;
using UnityEngine.Rendering;

namespace Scan2CAD.PCVR
{
    public sealed class QuestRealtimeStreamer : MonoBehaviour
    {
        [SerializeField] private QuestCaptureBridge bridge;
        [SerializeField] private QuestMarkerConfig markerConfig;
        [SerializeField] private QuestInHandCapture inHandCapture;
        [SerializeField] private Transform alignedObject;
        [SerializeField] private Transform guidanceMarker;
        [SerializeField] private Material experimentalPointMaterial;
        [SerializeField, Range(0.25f, 3.0f)] private float captureIntervalSeconds = 0.65f;
        // Off by default: continuously capturing a rotating part without a real
        // object tracker would invent incorrect object-to-stage transforms.
        [SerializeField] private bool enableAutomaticCaptureForStaticOrTrackedPart = false;
        [SerializeField, Range(1000, 40000)] private int maxDisplayedPoints = 16000;

        [Serializable] private sealed class Start
        {
            public QuestMarkerConfig.MarkerSettings marker;
            public string type = "start";
            public string scan_asset_id;
            public int expected_revision;
            public string motion_mode = "OBJECT_POSE_PER_FRAME";
            public string timestamp_source = "SENSOR";
        }

        [Serializable] private sealed class Hint
        {
            public string status;
            public float yaw_deg;
            public float pitch_deg;
            public bool coverage_verified;
        }

        [Serializable] private sealed class Preview
        {
            public string status;
            public int point_count;
            public string coordinate_frame;
            public float[] xyz_mm;
            public bool certified;
        }

        [Serializable] private sealed class Tracking
        {
            public string status;
            public string reason;
            public float[] object_to_stage;
            public float reprojection_error_px;
        }

        [Serializable] private sealed class RigQuality
        {
            public string status;
            public float baseline_mm, relative_orientation_deg, timestamp_difference_ms;
            public bool geometry_verified;
        }

        [Serializable] private sealed class Feedback
        {
            public RigQuality rig_quality;
            public Tracking tracking;
            public string type;
            public string status;
            public string code;
            public int revision, pair_count;
            public string committed_workflow_id;
            public Hint next_view;
            public Preview stereo_preview;
        }

        private ClientWebSocket socket;
        private CancellationTokenSource cancellation;
        private Coroutine loop;
        private bool pending;
        private bool connected;
        private bool finishRequested;
        private bool overlaySuspendedByTracker;
        private readonly List<Vector3> points = new List<Vector3>();
        private readonly HashSet<Vector3Int> occupiedCells = new HashSet<Vector3Int>();
        private Mesh cloudMesh;
        private MeshFilter meshFilter;
        public string LastStatus { get; private set; } = "Realtime disconnected";
        public int LivePoints => points.Count;
        public bool IsConnected => connected;
        public bool IsTrackingSuspended => overlaySuspendedByTracker;
        public bool IsSessionActive => connected || socket != null || pending;

        private GameObject cloudNode;

        private void OnEnable()
        {
            if (inHandCapture != null)
                inHandCapture.OnDwellCaptureTriggered += CaptureKeyframe;
        }

        private void OnDisable()
        {
            if (inHandCapture != null)
                inHandCapture.OnDwellCaptureTriggered -= CaptureKeyframe;
        }

        public void ResetPreview()
        {
            if (IsSessionActive)
                throw new InvalidOperationException("Cannot reset points while a capture session is active.");
            points.Clear();
            occupiedCells.Clear();
            if (cloudNode != null) Destroy(cloudNode);
            if (cloudMesh != null) Destroy(cloudMesh);
            cloudNode = null;
            meshFilter = null;
            cloudMesh = null;
        }

        public async void StartRealtime()
        {
            if (connected || socket != null || bridge == null || alignedObject == null)
                return;
            if (bridge.IsOfflineUploading || bridge.FrameCount != 0)
            {
                LastStatus = "Upload pending offline photos before starting realtime capture";
                return;
            }
            if (string.IsNullOrEmpty(bridge.BearerToken) ||
                string.IsNullOrEmpty(bridge.ProjectId) ||
                string.IsNullOrEmpty(bridge.ScanAssetId))
            {
                LastStatus = "Select a calibrated scan before starting realtime capture.";
                return;
            }
            try
            {
                ResetPreview();
                cancellation = new CancellationTokenSource();
                socket = new ClientWebSocket();
                socket.Options.SetRequestHeader("Authorization", "Bearer " + bridge.BearerToken);
                var baseUri = new Uri(bridge.LoopbackBackend);
                if (baseUri.Host != "localhost" && baseUri.Host != "127.0.0.1")
                    throw new InvalidOperationException("PCVR requires a local Scan2CAD server");
                var socketUri = new UriBuilder(baseUri)
                {
                    Scheme = "ws",
                    Path = "/api/v1/projects/" + Uri.EscapeDataString(bridge.ProjectId) + "/quest/live",
                    Query = ""
                }.Uri;
                await socket.ConnectAsync(socketUri, cancellation.Token);
                string motionMode = "MANUAL_KEYFRAME";
                if (inHandCapture != null)
                {
                    if (inHandCapture.Mode == QuestInHandCapture.InHandMode.BareHandKeyframe)
                        motionMode = "BARE_HAND_KEYFRAME";
                    else if (inHandCapture.Mode == QuestInHandCapture.InHandMode.FiducialPuck)
                        motionMode = "FIDUCIAL_PUCK";
                    else if (inHandCapture.Mode == QuestInHandCapture.InHandMode.ControllerAnchor)
                        motionMode = "CONTROLLER_ANCHOR";
                }
                else if (markerConfig != null && markerConfig.IsConfigured)
                {
                    motionMode = "OBJECT_POSE_PER_FRAME";
                }
                else if (enableAutomaticCaptureForStaticOrTrackedPart)
                {
                    motionMode = "STATIC";
                }

                await SendText(JsonUtility.ToJson(new Start
                {
                    scan_asset_id = bridge.ScanAssetId,
                    expected_revision = bridge.CurrentRevision,
                    marker = markerConfig != null && markerConfig.IsConfigured
                        ? markerConfig.CreateSettings() : null,
                    motion_mode = motionMode
                }));
                var reply = JsonUtility.FromJson<Feedback>(await ReadText());
                if (reply == null || reply.type != "ready")
                {
                    LastStatus = "Realtime rejected: " + SafeBackendCode(reply == null ? null : reply.code);
                    await CloseSocket();
                    return;
                }
                connected = true;
                // No marker tracking in stationary/manual mode: explicit
                // alignment is owned by the user, not a stale fiducial pose.
                if ((markerConfig == null || !markerConfig.IsConfigured) &&
                    overlaySuspendedByTracker && alignedObject != null)
                {
                    overlaySuspendedByTracker = false;
                    alignedObject.gameObject.SetActive(true);
                }
                bridge.StereoPairCaptured += OnStereoCaptured;
                LastStatus = "Realtime capture connected";
                // Automatically sample a rotating object only when dual-camera
                // fiducial tracking is configured; otherwise require explicit
                // keyframes unless the user enabled stationary-object mode.
                if (enableAutomaticCaptureForStaticOrTrackedPart ||
                    (markerConfig != null && markerConfig.IsConfigured))
                    loop = StartCoroutine(CaptureLoop());
            }
            catch (Exception exc)
            {
                LastStatus = "Realtime connection failed: " + exc.GetType().Name;
                await CloseSocket();
            }
        }

        public void CaptureKeyframe()
        {
            if (connected && !pending && bridge != null)
                bridge.CaptureStereoPair();
        }

        private IEnumerator CaptureLoop()
        {
            while (connected)
            {
                if (!pending) bridge.CaptureStereoPair();
                yield return new WaitForSecondsRealtime(captureIntervalSeconds);
            }
        }

        private void OnStereoCaptured(
            QuestCaptureBridge.Frame left, byte[] leftImage,
            QuestCaptureBridge.Frame right, byte[] rightImage)
        {
            if (pending || !connected) return;
            pending = true;
            _ = SendStereoPair(left, leftImage, right, rightImage);
        }

        private async Task SendStereoPair(
            QuestCaptureBridge.Frame left, byte[] leftImage,
            QuestCaptureBridge.Frame right, byte[] rightImage)
        {
            try
            {
                string payload = "{\"type\":\"pair\",\"frames\":[" +
                    FrameJson(left, leftImage) + "," + FrameJson(right, rightImage) + "]}";
                if (Encoding.UTF8.GetByteCount(payload) > 4 * 1024 * 1024)
                    throw new InvalidOperationException("Stereo pair too large");
                await SendText(payload);
                var response = JsonUtility.FromJson<Feedback>(await ReadText());
                if (response == null || response.type != "feedback")
                {
                    LastStatus = "Stereo capture rejected: " +
                        SafeBackendCode(response == null ? null : response.code);
                    StopRealtime();
                    return;
                }
                bridge.SetRealtimeRevision(response.revision);
                if (markerConfig != null && markerConfig.IsConfigured)
                {
                    // A previous object pose is not a valid overlay after a
                    // marker has disappeared while the physical part rotates.
                    bool tracked = response.tracking != null &&
                        response.tracking.status == "STEREO_MARKER_TRACKED_REVIEW";
                    if (tracked)
                    {
                        ApplyObservedMarkerPose(response.tracking);
                        if (overlaySuspendedByTracker && alignedObject != null)
                            alignedObject.gameObject.SetActive(true);
                        overlaySuspendedByTracker = false;
                    }
                    else
                    {
                        overlaySuspendedByTracker = true;
                        if (alignedObject != null)
                            alignedObject.gameObject.SetActive(false);
                        if (guidanceMarker != null)
                            guidanceMarker.gameObject.SetActive(false);
                    }
                }
                LastStatus = "Realtime: " + response.pair_count + " pairs; " + response.status +
                    (response.tracking == null ? "" : " / " + response.tracking.status) +
                    (response.rig_quality == null ? "" :
                        " / stereo " + response.rig_quality.baseline_mm.ToString("0.#") +
                        "mm; sync " + response.rig_quality.timestamp_difference_ms.ToString("0.#") +
                        "ms; " + response.rig_quality.status);
                DisplayAdvisoryPreview(response.stereo_preview);
                DisplayNextView(response.next_view);
            }
            catch (Exception exc)
            {
                LastStatus = "Realtime transport stopped: " + exc.GetType().Name;
                StopRealtime();
            }
            finally
            {
                pending = false;
                if (finishRequested && connected)
                {
                    finishRequested = false;
                    FinishRealtime();
                }
            }
        }

        private static string SafeBackendCode(string code)
        {
            if (string.IsNullOrEmpty(code) || code.Length > 72)
                return "UNKNOWN_BACKEND_FAILURE";
            foreach (char c in code)
                if (!(c == '_' || (c >= 'A' && c <= 'Z') ||
                      (c >= '0' && c <= '9')))
                    return "UNKNOWN_BACKEND_FAILURE";
            return code;
        }

        private static string FrameJson(QuestCaptureBridge.Frame frame, byte[] jpeg)
        {
            string encoded = Convert.ToBase64String(jpeg);
            string raw = JsonUtility.ToJson(frame);
            return raw.Substring(0, raw.Length - 1) +
                ",\"image_base64\":\"" + encoded + "\"}";
        }

        private async Task SendText(string message)
        {
            byte[] bytes = Encoding.UTF8.GetBytes(message);
            await socket.SendAsync(new ArraySegment<byte>(bytes), WebSocketMessageType.Text, true,
                cancellation.Token);
        }

        private async Task<string> ReadText()
        {
            using (var stream = new MemoryStream())
            {
                byte[] chunk = new byte[8192];
                while (true)
                {
                    var result = await socket.ReceiveAsync(new ArraySegment<byte>(chunk), cancellation.Token);
                    if (result.MessageType == WebSocketMessageType.Close)
                        throw new IOException("Server closed the capture stream");
                    if (result.MessageType != WebSocketMessageType.Text)
                        throw new IOException("Unexpected binary reply");
                    stream.Write(chunk, 0, result.Count);
                    if (stream.Length > 3 * 1024 * 1024)
                        throw new IOException("Capture reply too large");
                    if (result.EndOfMessage)
                        return Encoding.UTF8.GetString(stream.ToArray());
                }
            }
        }

        private void ApplyObservedMarkerPose(Tracking tracking)
        {
            var raw = tracking.object_to_stage;
            if (raw == null || raw.Length != 16 || alignedObject == null) return;
            var matrix = new Matrix4x4();
            for (int r = 0; r < 4; r++)
                for (int c = 0; c < 4; c++)
                    matrix[r, c] = raw[r * 4 + c];
            alignedObject.SetPositionAndRotation(
                matrix.GetColumn(3), Quaternion.LookRotation(matrix.GetColumn(2), matrix.GetColumn(1)));
        }

        private void DisplayNextView(Hint hint)
        {
            if (hint == null || hint.status != "VIEW_DIVERSITY_SUGGESTION" ||
                guidanceMarker == null) return;
            var ray = Quaternion.Euler(-hint.pitch_deg, hint.yaw_deg, 0) * Vector3.forward;
            guidanceMarker.position = alignedObject.TransformPoint(ray * 0.45f);
            guidanceMarker.LookAt(alignedObject.position);
            guidanceMarker.gameObject.SetActive(true);
        }

        private void DisplayAdvisoryPreview(Preview preview)
        {
            if (preview == null || preview.status != "EXPERIMENTAL_STEREO_POINTS" ||
                preview.certified || preview.coordinate_frame != "UNITY_OBJECT_LOCAL_MM" ||
                preview.xyz_mm == null || preview.xyz_mm.Length % 3 != 0) return;
            var values = preview.xyz_mm;
            if (values.Length / 3 != preview.point_count || values.Length > 3 * 2000) return;
            // Match server-side floor-based 2 mm voxels. Stop recording
            // occupied cells when the display budget is full: the old code
            // kept growing the HashSet even after points were capped, causing
            // session-long memory growth for moving textured objects.
            for (int i = 0; i < values.Length && points.Count < maxDisplayedPoints; i += 3)
            {
                var p = new Vector3(values[i], values[i + 1], values[i + 2]) * 0.001f;
                if (float.IsNaN(p.x) || float.IsNaN(p.y) || float.IsNaN(p.z) ||
                    float.IsInfinity(p.x) || float.IsInfinity(p.y) || float.IsInfinity(p.z))
                    continue;
                if (Mathf.Abs(p.x) > .4f || Mathf.Abs(p.y) > .4f || Mathf.Abs(p.z) > .4f)
                    continue;
                var cell = new Vector3Int(
                    Mathf.FloorToInt(p.x / 0.002f),
                    Mathf.FloorToInt(p.y / 0.002f),
                    Mathf.FloorToInt(p.z / 0.002f));
                if (occupiedCells.Add(cell))
                    points.Add(p);
            }
            if (points.Count == 0) return;
            if (meshFilter == null)
            {
                var node = new GameObject("Quest unverified stereo preview");
                cloudNode = node;
                node.transform.SetParent(alignedObject, false);
                meshFilter = node.AddComponent<MeshFilter>();
                var renderer = node.AddComponent<MeshRenderer>();
                if (experimentalPointMaterial != null)
                    renderer.sharedMaterial = experimentalPointMaterial;
                cloudMesh = new Mesh { indexFormat = IndexFormat.UInt32, name = "Quest realtime preview" };
                meshFilter.sharedMesh = cloudMesh;
            }
            cloudMesh.Clear();
            cloudMesh.SetVertices(points);
            var indices = new int[points.Count];
            for (int i = 0; i < indices.Length; i++) indices[i] = i;
            cloudMesh.SetIndices(indices, MeshTopology.Points, 0);
        }

        public async void FinishRealtime()
        {
            if (!connected) return;
            if (pending)
            {
                finishRequested = true;
                LastStatus = "Finishing after current stereo pair...";
                return;
            }
            pending = true;
            try
            {
                if (loop != null) StopCoroutine(loop);
                await SendText("{\"type\":\"finish\"}");
                var reply = JsonUtility.FromJson<Feedback>(await ReadText());
                if (reply.type == "finished")
                {
                    bridge.SetRealtimeRevision(reply.revision);
                    LastStatus = "Live frames persisted for review";
                }
                else LastStatus = "Unable to finalize capture";
            }
            catch (Exception exc) { LastStatus = "Capture finish failed: " + exc.GetType().Name; }
            finally
            {
                pending = false;
                StopRealtime();
            }
        }

        public void StopRealtime()
        {
            connected = false;
            finishRequested = false;
            if (bridge != null) bridge.StereoPairCaptured -= OnStereoCaptured;
            if (loop != null) { StopCoroutine(loop); loop = null; }
            if (cancellation != null) cancellation.Cancel();
            _ = CloseSocket();
        }

        private async Task CloseSocket()
        {
            try { if (socket != null) socket.Dispose(); }
            catch (ObjectDisposedException) { }
            socket = null;
            if (cancellation != null) cancellation.Dispose();
            cancellation = null;
            await Task.CompletedTask;
        }

        private void OnDestroy()
        {
            StopRealtime();
            if (cloudNode != null) Destroy(cloudNode);
            if (cloudMesh != null) Destroy(cloudMesh);
        }
    }
}
