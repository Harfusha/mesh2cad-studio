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
            public string type = "start";
            public string scan_asset_id;
            public int expected_revision;
            public string motion_mode = "OBJECT_POSE_PER_FRAME";
            public string timestamp_source = "SENSOR";
            public bool fit_marker_to_initial_pose;
            public bool track_object_features;
            public bool pose_updates;
            public bool adaptive_supplement;
            public float min_laplacian_variance;
        }

        [Serializable] private sealed class Hint
        {
            public string status;
            public float yaw_deg;
            public float pitch_deg;
            public float[] center_mm;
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
            public bool fits_marker_to_initial_pose;
            public bool tracks_object_features;
            public bool pose_updates;
            public bool supports_capture_region;
            public bool adaptive_supplement;
            public string workflow_id;
            public CaptureProgress adaptive;
            public QuestCoverageData coverage_overlay;
            public Hint next_view;
            public Preview stereo_preview;
        }

        [Serializable] private sealed class CaptureProgress
        {
            public int useful_views, skipped_views, supported_points;
        }

        private ClientWebSocket socket;
        private CancellationTokenSource cancellation;
        private Coroutine loop;
        private bool pending;
        private bool connected;
        private bool finishRequested;
        private bool trackingObject;
        private bool poseUpdates;
        private bool supportsCaptureRegion;
        private readonly QuestCaptureRegion captureRegion = new QuestCaptureRegion();
        public bool CanEditCaptureRegion => !IsSessionActive || (connected && supportsCaptureRegion);
        public bool IsEditingCaptureRegion => captureRegion.Editing;
        public bool HasCaptureRegion { get { SyncCaptureRegion(); return captureRegion.Json != null; } }
        public bool HasSavedCaptureRegion { get { SyncCaptureRegion(); return captureRegion.HasSavedRegion; } }
        public string CaptureRegionPersistenceState { get { SyncCaptureRegion(); return captureRegion.PersistenceState; } }
        internal QuestCaptureRegion CaptureRegion => captureRegion;
        public bool CaptureRegionNeedsView { get; private set; }
        private void SyncCaptureRegion() => captureRegion.SelectProject(bridge != null ? bridge.ProjectId : null);
        public void BeginCaptureRegion(Transform head)
        {
            SyncCaptureRegion();
            if (CanEditCaptureRegion) captureRegion.Begin(head);
        }
        public void AlignCaptureRegion(Transform head, bool resetSize = false)
        {
            SyncCaptureRegion();
            if (!CanEditCaptureRegion) return;
            captureRegion.AlignInFront(head, resetSize);
            captureRegion.Accept();
        }
        public void UpdateCaptureRegion(Transform trackingSpace) => captureRegion.UpdateGesture(trackingSpace);
        public void AcceptCaptureRegion() { captureRegion.Accept(); CaptureRegionNeedsView = false; }
        public void CancelCaptureRegion() => captureRegion.Cancel();
        public void ClearCaptureRegion() { captureRegion.Clear(); CaptureRegionNeedsView = false; }
        public void ShowCaptureRegion(bool visible) => captureRegion.SetVisible(visible);
        private bool trackingOnlyRequest;
        private bool receivedPose;
        private Vector3 targetPosition;
        private Quaternion targetRotation;
        private CaptureProgress progress;
        private readonly QuestCoverageLayer coverage = new QuestCoverageLayer();
        private int coverageVersion = -1;
        private bool overlaySuspendedByTracker;
        private float lastTrackedAt;
        private readonly List<Vector3> points = new List<Vector3>();
        private readonly HashSet<Vector3Int> occupiedCells = new HashSet<Vector3Int>();
        private Mesh cloudMesh;
        private MeshFilter meshFilter;
        public string LastStatus { get; private set; } = "Realtime disconnected";
        public int LivePoints => points.Count;
        public bool IsConnected => connected;
        public bool IsTrackingSuspended => overlaySuspendedByTracker;
        public bool IsSessionActive => connected || socket != null || pending;
        public bool HandheldTrackingSelected { get; private set; }
        public bool UsingHandheldMarker { get; private set; }
        public bool IsAdaptiveCapture { get; private set; }
        public int UsefulViews => progress?.useful_views ?? 0;
        public int SupportedPoints => progress?.supported_points ?? 0;
        public string AdaptiveDecision { get; private set; }
        public bool HasCoverageOverlay => coverage.HasData;
        public bool CoverageOverlayVisible => coverage.HasData && coverage.Visible;
        public void ToggleCoverageOverlay() => coverage.Toggle();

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
            captureRegion.SaveOpacity(force: true);
        }

        private void OnApplicationPause(bool paused)
        {
            if (paused) captureRegion.SaveOpacity(force: true);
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
            coverage.Clear();
            coverageVersion = -1;
            if (guidanceMarker != null) guidanceMarker.gameObject.SetActive(false);
        }

        public void ToggleHandheldTracking(bool withMarker = false)
        {
            if (!IsSessionActive && bridge != null && !bridge.IsOfflineUploading && bridge.FrameCount == 0)
            {
                HandheldTrackingSelected = !HandheldTrackingSelected || UsingHandheldMarker != withMarker;
                UsingHandheldMarker = HandheldTrackingSelected && withMarker;
            }
        }

        public void ReleaseTrackedPose()
        {
            if (!IsSessionActive) overlaySuspendedByTracker = false;
        }

        private void Update()
        {
            SyncCaptureRegion();
            captureRegion.Tick();
            captureRegion.SaveOpacity();
            if (trackingObject && !overlaySuspendedByTracker &&
                Time.unscaledTime - lastTrackedAt > TrackingTimeout)
                SuspendObjectOverlay();
            if (!trackingObject || !receivedPose || overlaySuspendedByTracker) return;
            AdvanceTrackedPose(Time.unscaledDeltaTime);
        }

        private void AdvanceTrackedPose(float dt)
        {
            Vector3 position = alignedObject.position;
            Quaternion rotation = alignedObject.rotation;
            float positionBlend = 1f - Mathf.Exp(-dt * (10f + 150f * Vector3.Distance(position, targetPosition)));
            float rotationBlend = 1f - Mathf.Exp(-dt * (10f + .8f * Quaternion.Angle(rotation, targetRotation)));
            alignedObject.SetPositionAndRotation(
                Vector3.Lerp(position, targetPosition, positionBlend),
                Quaternion.Slerp(rotation, targetRotation, rotationBlend));
        }

        private float TrackingTimeout => poseUpdates ? Mathf.Max(.65f, 1.5f * captureIntervalSeconds) : 2f * captureIntervalSeconds + .5f;

        public async void StartRealtime()
        {
            if (IsSessionActive || IsEditingCaptureRegion || bridge == null || alignedObject == null)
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
            if (!bridge.LockPhysicalPlacement())
            {
                LastStatus = bridge.LastStatus;
                return;
            }
            try
            {
                ResetPreview();
                progress = null;
                AdaptiveDecision = "";
                bool fitMarker = HandheldTrackingSelected && UsingHandheldMarker;
                bool trackFeatures = HandheldTrackingSelected && !UsingHandheldMarker;
                var marker = fitMarker ? QuestMarkerConfig.CreateHandheldMarkerSettings() :
                    !trackFeatures && markerConfig != null && markerConfig.IsConfigured ? markerConfig.CreateSettings() : null;
                cancellation = new CancellationTokenSource();
                socket = new ClientWebSocket();
                trackingObject = marker != null || trackFeatures;
                if (trackingObject) SuspendObjectOverlay();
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
                bool adaptive = bridge.SupportsAdaptiveCapture;
                if (trackFeatures)
                {
                    motionMode = "BARE_HAND_KEYFRAME";
                }
                else if (marker != null)
                {
                    motionMode = "OBJECT_POSE_PER_FRAME";
                }
                else if (adaptive)
                {
                    motionMode = "STATIC";
                }
                else if (inHandCapture != null)
                {
                    if (inHandCapture.Mode == QuestInHandCapture.InHandMode.BareHandKeyframe)
                        motionMode = "BARE_HAND_KEYFRAME";
                    else if (inHandCapture.Mode == QuestInHandCapture.InHandMode.FiducialPuck)
                        motionMode = "FIDUCIAL_PUCK";
                    else if (inHandCapture.Mode == QuestInHandCapture.InHandMode.ControllerAnchor)
                        motionMode = "CONTROLLER_ANCHOR";
                }
                else if (enableAutomaticCaptureForStaticOrTrackedPart)
                {
                    motionMode = "STATIC";
                }

                string handshake = JsonUtility.ToJson(new Start
                {
                    scan_asset_id = bridge.ScanAssetId,
                    expected_revision = bridge.CurrentRevision,
                    motion_mode = motionMode,
                    fit_marker_to_initial_pose = fitMarker,
                    track_object_features = trackFeatures,
                    pose_updates = trackingObject,
                    adaptive_supplement = adaptive,
                    min_laplacian_variance = adaptive ? 8f : 0f
                });
                // JsonUtility emits a default nested object for null references.
                if (marker != null)
                    handshake = handshake.Insert(handshake.Length - 1, ",\"marker\":" + JsonUtility.ToJson(marker));
                await SendText(handshake);
                var reply = JsonUtility.FromJson<Feedback>(await ReadText());
                if (reply?.type == "ready" && HasCaptureRegion && !reply.supports_capture_region)
                {
                    LastStatus = QuestUiText.T("capture_region_backend_required");
                    StopRealtime();
                    return;
                }
                if (reply == null || reply.type != "ready" || (fitMarker && !reply.fits_marker_to_initial_pose) ||
                    (trackFeatures && !reply.tracks_object_features) || (adaptive && !reply.adaptive_supplement))
                {
                    LastStatus = reply?.type == "ready" ? QuestUiText.T("capture_marker_backend_required") :
                        "Realtime rejected: " + SafeBackendCode(reply?.code);
                    StopRealtime();
                    return;
                }
                connected = true;
                supportsCaptureRegion = reply.supports_capture_region;
                poseUpdates = reply.pose_updates;
                IsAdaptiveCapture = reply.adaptive_supplement;
                bridge.StereoPairCaptured += OnStereoCaptured;
                LastStatus = "Realtime capture connected";
                if (enableAutomaticCaptureForStaticOrTrackedPart || trackingObject || IsAdaptiveCapture)
                    loop = StartCoroutine(CaptureLoop());
            }
            catch (Exception exc)
            {
                LastStatus = "Realtime connection failed: " + exc.GetType().Name;
                StopRealtime();
            }
        }

        public void CaptureKeyframe()
        {
            if (connected && !pending && !IsEditingCaptureRegion && bridge != null)
                bridge.CaptureStereoPair();
        }

        private IEnumerator CaptureLoop()
        {
            float nextScan = 0f;
            while (connected)
            {
                if (!pending && !IsEditingCaptureRegion)
                {
                    trackingOnlyRequest = poseUpdates && Time.unscaledTime < nextScan;
                    bridge.CaptureStereoPair(trackingOnlyRequest);
                    if (!trackingOnlyRequest && pending) nextScan = Time.unscaledTime + captureIntervalSeconds;
                    trackingOnlyRequest = false;
                }
                yield return new WaitForSecondsRealtime(poseUpdates ? .16f : captureIntervalSeconds);
            }
        }

        private void OnStereoCaptured(
            QuestCaptureBridge.Frame left, byte[] leftImage,
            QuestCaptureBridge.Frame right, byte[] rightImage)
        {
            if (pending || !connected) return;
            pending = true;
            _ = SendStereoPair(left, leftImage, right, rightImage, trackingOnlyRequest);
        }

        private async Task SendStereoPair(
            QuestCaptureBridge.Frame left, byte[] leftImage,
            QuestCaptureBridge.Frame right, byte[] rightImage, bool poseOnly)
        {
            float sentAt = Time.unscaledTime;
            try
            {
                string payload = "{\"type\":\"pair\"," + (poseOnly ? "\"pose_only\":true," : "") +
                    (HasCaptureRegion ? "\"capture_region\":" + captureRegion.Json + "," : "") + "\"frames\":[" +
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
                if (!poseOnly || response.tracking?.reason == "CAPTURE_REGION_OUT_OF_VIEW")
                    CaptureRegionNeedsView = HasCaptureRegion && (response.status == "CAPTURE_REGION_NO_SURFACE" ||
                        response.tracking?.reason == "CAPTURE_REGION_OUT_OF_VIEW");
                if (IsAdaptiveCapture && response.status != "POSE_UPDATE")
                {
                    if (response.adaptive != null) progress = response.adaptive;
                    AdaptiveDecision = response.status;
                }
                if (trackingObject)
                {
                    bool tracked = response.tracking?.status is "STEREO_MARKER_TRACKED_REVIEW" or
                        "STEREO_FEATURES_TRACKED_REVIEW" or "STEREO_FEATURES_PREVIEW_ONLY";
                    if (tracked && Time.unscaledTime - sentAt <= TrackingTimeout &&
                        ApplyObservedObjectPose(response.tracking))
                    {
                        lastTrackedAt = sentAt;
                        if (overlaySuspendedByTracker && alignedObject != null)
                            alignedObject.gameObject.SetActive(true);
                        overlaySuspendedByTracker = false;
                    }
                    else if (!receivedPose || Time.unscaledTime - lastTrackedAt > TrackingTimeout)
                        SuspendObjectOverlay();
                }
                LastStatus = "Realtime: " + response.pair_count + " pairs; " + response.status +
                    (response.tracking == null ? "" : " / " + response.tracking.status) +
                    (response.rig_quality == null ? "" :
                        " / stereo " + response.rig_quality.baseline_mm.ToString("0.#") +
                        "mm; sync " + response.rig_quality.timestamp_difference_ms.ToString("0.#") +
                        "ms; " + response.rig_quality.status);
                DisplayAdvisoryPreview(response.stereo_preview);
                if (IsAdaptiveCapture && response.coverage_overlay != null &&
                    coverageVersion != response.coverage_overlay.version)
                {
                    coverageVersion = response.coverage_overlay.version;
                    bridge.ShowRawOpenEdges(false);
                    coverage.Show(response.coverage_overlay, alignedObject, experimentalPointMaterial, false);
                }
                if (!overlaySuspendedByTracker) DisplayNextView(response.next_view);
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

        private void SuspendObjectOverlay()
        {
            overlaySuspendedByTracker = true;
            receivedPose = false;
            if (alignedObject != null) alignedObject.gameObject.SetActive(false);
            if (guidanceMarker != null) guidanceMarker.gameObject.SetActive(false);
        }

        private bool ApplyObservedObjectPose(Tracking tracking)
        {
            var raw = tracking.object_to_stage;
            if (raw == null || raw.Length != 16 || alignedObject == null ||
                Array.Exists(raw, v => float.IsNaN(v) || float.IsInfinity(v))) return false;
            var matrix = new Matrix4x4();
            for (int r = 0; r < 4; r++)
                for (int c = 0; c < 4; c++)
                    matrix[r, c] = raw[r * 4 + c];
            Vector3 forward = matrix.GetColumn(2), up = matrix.GetColumn(1);
            if (forward.sqrMagnitude < .9f || up.sqrMagnitude < .9f ||
                Mathf.Abs(Vector3.Dot(forward.normalized, up.normalized)) > .01f) return false;
            targetPosition = matrix.GetColumn(3);
            targetRotation = Quaternion.LookRotation(forward, up);
            if (tracking.status != "STEREO_FEATURES_PREVIEW_ONLY" && bridge != null)
                bridge.MeasuredObjectPose = Matrix4x4.TRS(targetPosition, targetRotation, Vector3.one);
            if (!receivedPose) alignedObject.SetPositionAndRotation(targetPosition, targetRotation);
            receivedPose = true;
            return true;
        }

        private void DisplayNextView(Hint hint)
        {
            if (hint == null || (hint.status != "VIEW_DIVERSITY_SUGGESTION" && hint.status != "ADAPTIVE_VIEW_SUGGESTION") ||
                guidanceMarker == null) return;
            var ray = Quaternion.Euler(-hint.pitch_deg, hint.yaw_deg, 0) * Vector3.forward;
            var center = hint.center_mm != null && hint.center_mm.Length == 3
                ? new Vector3(hint.center_mm[0], hint.center_mm[1], hint.center_mm[2]) * .001f : Vector3.zero;
            guidanceMarker.position = alignedObject.TransformPoint(center + ray * 0.45f);
            guidanceMarker.LookAt(alignedObject.TransformPoint(center));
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
            string reviewWorkflow = null;
            string project = bridge.ProjectId;
            try
            {
                if (loop != null) StopCoroutine(loop);
                await SendText("{\"type\":\"finish\"}");
                var reply = JsonUtility.FromJson<Feedback>(await ReadText());
                if (reply.type == "finished")
                {
                    bridge.SetRealtimeRevision(reply.revision);
                    if (IsAdaptiveCapture)
                    {
                        progress = reply.adaptive;
                        if (SupportedPoints >= 10) reviewWorkflow = reply.workflow_id;
                        AdaptiveDecision = string.IsNullOrEmpty(reviewWorkflow) ? "NO_ADDITIONS" : "";
                        LastStatus = QuestUiText.T(string.IsNullOrEmpty(reviewWorkflow)
                            ? "adaptive_no_additions" : "adaptive_review_ready");
                    }
                    else
                        LastStatus = HandheldTrackingSelected && !UsingHandheldMarker && reply.pair_count == 0
                            ? QuestUiText.T("capture_features_no_views") : "Live frames persisted for review";
                }
                else LastStatus = "Unable to finalize capture";
            }
            catch (Exception exc) { LastStatus = "Capture finish failed: " + exc.GetType().Name; }
            finally
            {
                pending = false;
                StopRealtime();
            }
            if (!string.IsNullOrEmpty(reviewWorkflow)) bridge.OpenAdaptiveReview(project, reviewWorkflow);
        }

        public void StopRealtime()
        {
            connected = false;
            if (IsAdaptiveCapture) bridge?.ShowRawOpenEdges(true);
            IsAdaptiveCapture = false;
            coverage.Clear();
            if (guidanceMarker != null) guidanceMarker.gameObject.SetActive(false);
            finishRequested = false;
            if (trackingObject) SuspendObjectOverlay();
            trackingObject = false;
            poseUpdates = false;
            supportsCaptureRegion = false;
            CaptureRegionNeedsView = false;
            if (bridge != null)
            {
                bridge.MeasuredObjectPose = null;
                bridge.StereoPairCaptured -= OnStereoCaptured;
            }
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
            captureRegion.Dispose();
            if (cloudNode != null) Destroy(cloudNode);
            if (cloudMesh != null) Destroy(cloudMesh);
        }
    }
}
