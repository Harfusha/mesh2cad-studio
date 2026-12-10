#nullable enable
// Scan2CAD Quest PCVR capture prototype. Requires Meta XR MRUK and Quest Link.
// This component does NOT estimate object motion or reconstruct mesh geometry.
// Object transform is manually aligned; all poses are REVIEW_REQUIRED on import.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using Meta.XR;
using Scan2CAD;
using UnityEngine;
using UnityEngine.Networking;

namespace Scan2CAD.PCVR
{
    public sealed class QuestCaptureBridge : MonoBehaviour
    {
        [SerializeField] private PassthroughCameraAccess? left;
        [SerializeField] private PassthroughCameraAccess? right;
        [SerializeField] private Transform? alignedObject;
        [SerializeField] private Transform? nextViewMarker;
        [SerializeField] private string backend = "http://127.0.0.1:8765";
        [SerializeField] private QuestVrWorkspace? workspace;
        [SerializeField] private QuestUndoManager? undoManager;
        [SerializeField] private QuestSourceScanOverlay? sourceOverlay;
        [SerializeField] private QuestDirectModeler? directModeler;

        [Serializable] public sealed class Intrinsics
        {
            public float fx, fy, cx, cy;
            public int width, height;
        }

        [Serializable] public sealed class Frame
        {
            public string file = "", eye = "", sha256 = "";
            public long timestamp_us;
            public float[] camera_to_stage = Array.Empty<float>(), object_to_stage = Array.Empty<float>();
            public Intrinsics? intrinsics;
        }

        [Serializable] public sealed class Manifest
        {
            public string schema = "scan2cad.quest.capture.v1";
            public string stage_frame = "UNITY_WORLD_METERS";
            public string motion_mode = "MANUAL_KEYFRAME";
            public string timestamp_source = "SENSOR";
            public string scan_asset_id = "";
            public Frame[] frames = Array.Empty<Frame>();
        }

        [Serializable] private sealed class View
        {
            public string? status;
            public float yaw_deg, pitch_deg;
            public bool coverage_verified;
        }

        [Serializable] private sealed class UploadResponse
        {
            public string? workflow_id, status;
            public int revision, frame_count;
            public View? next_view;
        }

        [Serializable] private sealed class AnalysisRequest
        {
            public int expected_revision;
            public string asset_id = "", family = "";
        }
        [Serializable] private sealed class ProposalParameters
        {
            public float length, width, thickness, hole_diameter, pitch_x, pitch_y;
            public float bbox_x, bbox_y, bbox_z;
            public int point_count;
            public float outer_radius, bore_radius, height, arm_length_x, arm_length_z;
        }
        [Serializable] private sealed class AnalysisResponse
        {
            public string? proposal_id, family, source_asset_id;
            public string? source_sha256, source_frame_id;
            public int revision;
            public float confidence;
            public ProposalParameters? parameters;
        }
        [Serializable] private sealed class PlateBuildRequest
        {
            public int expected_revision;
            public string asset_id = "", proposal_id = "";
            public bool user_confirmed;
            public float length, width, thickness, hole_diameter, pitch_x, pitch_y;
        }
        [Serializable] private sealed class SleeveBuildRequest
        {
            public int expected_revision;
            public string asset_id = "", proposal_id = "";
            public bool user_confirmed;
            public float outer_radius, bore_radius, height;
        }
        [Serializable] private sealed class BracketBuildRequest
        {
            public int expected_revision;
            public string asset_id = "", proposal_id = "";
            public bool user_confirmed;
            public float arm_length_x, arm_length_z, width, thickness, hole_diameter;
        }
        [Serializable] private sealed class SmartBuildRequest
        {
            public int expected_revision;
            public string asset_id = "";
            public bool user_confirmed = true;
            public bool enable_design_intent = true;
        }
        [Serializable] private sealed class BuildResponse
        {
            public string? candidate_id, status;
            public int revision;
        }
        [Serializable] private sealed class ReconstructionJobResponse
        {
            public string? id, project_id, status;
        }
        [Serializable] private sealed class CalibrationRequest
        {
            public int expected_revision;
            public string asset_id = "", reference_id = "";
            public float scale_mm_per_source_unit;
            public bool user_confirmed;
            public string source_coordinate_unit = "unknown";
        }
        [Serializable] private sealed class RevisionResponse
        {
            public string? status;
            public int revision;
        }
        [Serializable] private sealed class ParameterChangeRequest
        {
            public int expected_revision;
            public string feature_id = "", parameter = "";
            public float value;
        }
        [Serializable] private sealed class ParameterChangeProposal
        {
            public string? status, proposal_id, proposal_sha256, candidate_id;
            public int revision;
        }
        [Serializable] private sealed class ParameterChangeConfirmation
        {
            public string candidate_id = "", proposal_sha256 = "";
            public int expected_revision;
            public bool confirmed = true;
        }
        [Serializable] private sealed class ParameterChangePreview
        {
            public string? status, proposal_id, proposal_sha256, candidate_id;
            public int expected_revision;
            public ParameterDiffs? diff;
        }
        [Serializable] private sealed class ParameterDiff
        {
            public float before, after;
        }
        [Serializable] private sealed class ParameterDiffs
        {
            public ParameterDiff? length, width, thickness, hole_diameter, pitch_x, pitch_y;
            public ParameterDiff? outer_radius, bore_radius, height, arm_length_x, arm_length_z;
            public ParameterDiff? Get(string name)
            {
                return name == "length" ? length : name == "width" ? width :
                    name == "thickness" ? thickness : name == "hole_diameter" ? hole_diameter :
                    name == "pitch_x" ? pitch_x : name == "pitch_y" ? pitch_y :
                    name == "outer_radius" ? outer_radius : name == "bore_radius" ? bore_radius :
                    name == "height" ? height : name == "arm_length_x" ? arm_length_x :
                    name == "arm_length_z" ? arm_length_z : null;
            }
        }
        [Serializable] private sealed class ManualRegionRequest
        {
            public int expected_revision;
            public string asset_id = "", coordinate_frame_id = "", source_sha256 = "";
            public QuestSourceScanOverlay.BrushStroke[] remove_strokes = Array.Empty<QuestSourceScanOverlay.BrushStroke>(), keep_strokes = Array.Empty<QuestSourceScanOverlay.BrushStroke>();
        }
        [Serializable] private sealed class ManualRegionReview
        {
            public string? status, workflow_id, proposal_sha256, mask_sha256, candidate_id;
            public int revision, removed_face_count, uncertain_face_count, protected_face_count;
            public float[]? after_preview_xyz_mm;
            public ManualRegionMeshReview? mesh_review;
        }
        [Serializable] private sealed class ManualRegionMeshReview
        {
            public string? mask_sha256, status;
            public int removed_face_count, uncertain_face_count, protected_face_count;
        }
        [Serializable] private sealed class ManualRegionConfirmation
        {
            public int expected_revision;
            public bool confirmed = true;
            public string mesh_mask_sha256 = "", proposal_sha256 = "";
        }
        [Serializable] private sealed class ManualRegionRejection
        {
            public int expected_revision;
            public string proposal_sha256 = "";
        }

        private readonly List<Frame> frames = new List<Frame>();
        private readonly Dictionary<string, byte[]> images = new Dictionary<string, byte[]>();
        private string projectId = "";
        private string scanAssetId = "";
        private string bearerToken = "";
        private int expectedRevision;
        private bool uploading;
        private bool guidedOperationRunning;
        private string pendingChangeId = "";
        private string pendingChangeFeature = "", pendingChangeParameter = "";
        private float pendingChangeBefore, pendingChangeAfter;
        private int cleaningRemoved, cleaningUncertain, cleaningProtected;
        private AnalysisResponse? pendingAnalysis;
        private string pendingAnalysisProject = "", pendingAnalysisAsset = "";
        private int pendingAnalysisRevision, selectionGeneration, pendingAnalysisSelectionGeneration;
        private string pendingChangeSha = "";
        private string pendingChangeCandidate = "";
        private string pendingChangeProject = "";
        private int pendingChangeRevision;
        private bool changeRequestRunning;
        private string pendingCleaningWorkflow = "", pendingCleaningSha = "", pendingCleaningMask = "";
        private int pendingCleaningRevision;
        private bool pendingCleaningReviewable;
        private long lastCapturedLeftTimestampUs;
        private long lastCapturedRightTimestampUs;
        public string LastStatus { get; private set; } = "Not configured";
        public void ReportStatus(string message) { LastStatus = message; }
        private void ReportDirectStatus(string message)
        {
            LastStatus = message;
            directModeler?.ReportStatus(message);
        }
        public int FrameCount => frames.Count;
        public bool IsOfflineUploading => uploading;
        public bool IsGuidedOperationRunning => guidedOperationRunning || changeRequestRunning;
        public bool HasPendingAnalysis => pendingAnalysis != null;
        public string PendingAnalysisSummary => pendingAnalysis is { parameters: { } parameters } proposal
            ? proposal.family == "GENERAL_ARBITRARY"
                ? QuestUiText.T("proposal_general", QuestUiText.Number(parameters.bbox_x),
                    QuestUiText.Number(parameters.bbox_y), parameters.point_count.ToString("N0", QuestUiText.Culture))
                : FormatAnalysisProposal(proposal, parameters)
            : "";
        public void RejectAnalysisProposal() { ClearPendingAnalysis(); ReportStatus("Analysis proposal discarded; source retained."); }
        public string ProjectId => projectId;
        public string ScanAssetId => scanAssetId;
        internal string? DesktopCandidateId { get; set; }
        public int CurrentRevision => expectedRevision;
        public string BearerToken => bearerToken;
        public string LoopbackBackend => backend;
        public bool HasPendingParameterChange => !string.IsNullOrEmpty(pendingChangeId);
        public bool HasPendingCleaningReview => !string.IsNullOrEmpty(pendingCleaningWorkflow);
        public bool CanConfirmPendingReview => HasPendingParameterChange || (HasPendingCleaningReview && pendingCleaningReviewable);
        public string PendingChangeSummary => HasPendingParameterChange
            ? QuestUiText.T("parameter_review", pendingChangeFeature, pendingChangeParameter,
                QuestUiText.Number(pendingChangeBefore), QuestUiText.Number(pendingChangeAfter))
            : pendingCleaningReviewable
                ? QuestUiText.T("cleanup_review", cleaningRemoved, cleaningUncertain, cleaningProtected)
                : QuestUiText.T("cleanup_not_reviewable");
        public bool HasPendingReview => changeRequestRunning || HasPendingParameterChange || HasPendingCleaningReview;
        public string CameraStatus
        {
            get
            {
                if (left == null || right == null)
                    return "Stereo cameras not configured";
                if (!left.IsPlaying || !right.IsPlaying)
                    return "Quest camera access unavailable: verify Link permissions";
                long lt = TimestampMicroseconds(left.Timestamp);
                long rt = TimestampMicroseconds(right.Timestamp);
                if (lt <= 0 || rt <= 0)
                    return "Waiting for camera sensor timestamps";
                float deltaMs = (float)(Math.Abs(lt - rt) / 1000.0);
                return "Stereo " + left.CurrentResolution.x + "x" +
                    left.CurrentResolution.y + " / " +
                    right.CurrentResolution.x + "x" + right.CurrentResolution.y +
                    " | sync " + deltaMs.ToString("0.#") + " ms" +
                    (deltaMs > 40f ? " (not synchronized)" : "");
            }
        }
        public event Action<Frame, byte[], Frame, byte[]>? StereoPairCaptured;

        public void SetRealtimeRevision(int revision)
        {
            if (revision < expectedRevision) throw new ArgumentException("Revision rollback");
            if (revision != expectedRevision)
            {
                selectionGeneration++;
                ClearPendingAnalysis();
            }
            expectedRevision = revision;
        }


        // Do not store a bearer token in a scene, prefab or PlayerPrefs.
        // Call after starting the existing loopback Scan2CAD server.
        public void ConfigureConnection(string? token = null)
        {
            string? nextToken = token ?? Environment.GetEnvironmentVariable("SCAN2CAD_SESSION_TOKEN");
            if (nextToken == null || nextToken.Length < 32)
                throw new InvalidOperationException("SCAN2CAD_SESSION_TOKEN must contain 32+ characters");
            string nextBackend = backend;
            string? server = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_SERVER");
            if (!string.IsNullOrWhiteSpace(server))
            {
                if (!Uri.TryCreate(server, UriKind.Absolute, out var uri) ||
                    uri.Scheme != "http" ||
                    (uri.Host != "127.0.0.1" && uri.Host != "localhost") ||
                    uri.AbsolutePath != "/" || !string.IsNullOrEmpty(uri.Query) ||
                    !string.IsNullOrEmpty(uri.Fragment) ||
                    !string.IsNullOrEmpty(uri.UserInfo))
                    throw new InvalidOperationException(
                        "SCAN2CAD_PCVR_SERVER must be http://127.0.0.1:PORT");
                nextBackend = uri.GetLeftPart(UriPartial.Authority);
            }
            bearerToken = nextToken;
            backend = nextBackend;
            LastStatus = "Connected to local Scan2CAD server configuration";
        }

        public void SelectProject(string project, int revision)
        {
            if (uploading || frames.Count > 0 || HasPendingReview)
                throw new InvalidOperationException("Finish active or offline capture before changing project");
            if ((project == null || !Regex.IsMatch(project, @"^project-[0-9a-f]{24}$")) || revision < 0)
                throw new ArgumentException("Invalid project selection or revision");
            if (string.IsNullOrEmpty(bearerToken))
                throw new InvalidOperationException("Configure connection before selecting a project");
            selectionGeneration++;
            ClearPendingAnalysis();
            projectId = project;
            DesktopCandidateId = null;
            ClearPendingParameterChange();
            ClearPendingCleaningReview();
            scanAssetId = "";
            expectedRevision = revision;
            lastCapturedLeftTimestampUs = 0;
            lastCapturedRightTimestampUs = 0;
            frames.Clear();
            images.Clear();
            LastStatus = "Project selected; choose a calibrated source to scan";
        }

        public void SelectCaptureSource(string asset, int revision)
        {
            if (string.IsNullOrEmpty(projectId) ||
                (asset == null || !Regex.IsMatch(asset, @"^asset-[0-9a-f]{24}$")) ||
                revision < 0)
                throw new ArgumentException("Invalid capture source or project");
            if (uploading || frames.Count > 0 || HasPendingReview)
                throw new InvalidOperationException(
                    "Upload or explicitly clear pending offline stereopairs before changing source");
            selectionGeneration++;
            ClearPendingAnalysis();
            scanAssetId = asset;
            DesktopCandidateId = null;
            ClearPendingCleaningReview();
            expectedRevision = revision;
            frames.Clear();
            images.Clear();
            lastCapturedLeftTimestampUs = 0;
            lastCapturedRightTimestampUs = 0;
            LastStatus = "Capture source selected";
        }

        public void Configure(string project, string asset, int revision, string? token = null)
        {
            ConfigureConnection(token);
            SelectProject(project, revision);
            SelectCaptureSource(asset, revision);
        }

        internal bool SupportsAdaptiveCapture => workspace != null;
        internal void ShowRawOpenEdges(bool show) => sourceOverlay?.ShowRawOpenEdges(show);

        internal void OpenAdaptiveReview(string project, string workflowId) =>
            workspace?.OpenAdaptiveReview(project, workflowId);

        internal bool LockPhysicalPlacement()
        {
            if (workspace == null || workspace.LockPhysicalPlacement()) return true;
            LastStatus = QuestUiText.T(workspace.PhysicalPlacementNeedsRefit ? "capture_refit_hint" : "capture_overlay_required");
            return false;
        }

        // Bind this action to a VR button or hand interaction in Unity.
        internal Matrix4x4? MeasuredObjectPose { get; set; }

        public void CaptureStereoPair() => CaptureStereoPair(false);

        internal void CaptureStereoPair(bool trackingOnly)
        {
            if (uploading || frames.Count > 22)
                return;
            if (string.IsNullOrEmpty(projectId) || string.IsNullOrEmpty(scanAssetId) ||
                string.IsNullOrEmpty(bearerToken))
            {
                LastStatus = "Choose a project and calibrated source before capturing";
                return;
            }
            if (left == null || right == null || alignedObject == null ||
                !left.IsPlaying || !right.IsPlaying)
            {
                LastStatus = "Both cameras and an aligned object are required";
                return;
            }
            // Cameras need not update in exactly the same Unity rendering frame.
            // Match by sensor timestamp and never reuse a stale stereo pair.
            long leftTs = TimestampMicroseconds(left.Timestamp);
            long rightTs = TimestampMicroseconds(right.Timestamp);
            if (leftTs <= 0 || rightTs <= 0 || Math.Abs(leftTs - rightTs) > 40000 ||
                leftTs <= lastCapturedLeftTimestampUs ||
                rightTs <= lastCapturedRightTimestampUs)
            {
                LastStatus = "Waiting for a fresh synchronized stereo pair";
                return;
            }

            // Snapshot both camera buffers BEFORE either JPEG is encoded.
            // MRUK GetColors() performs a blocking GPU readback; reading and
            // encoding left before reading right could mix different frames.
            if (!LockPhysicalPlacement()) return;
            Matrix4x4 objectMatrix = MeasuredObjectPose ?? alignedObject.localToWorldMatrix;
            int beforePairCount = frames.Count;
            try
            {
                var leftPose = left.GetCameraPose();
                var leftSize = left.CurrentResolution;
                var leftPixels = left.GetColors();
                if (!leftPixels.IsCreated || leftPixels.Length == 0)
                    throw new InvalidOperationException("PASSTHROUGH_LEFT_FRAME_EMPTY");
                if (leftPixels.Length != leftSize.x * leftSize.y)
                    throw new InvalidOperationException("PASSTHROUGH_LEFT_FRAME_SIZE_MISMATCH");
                var leftSnapshot = leftPixels.ToArray();
                if (IsBlackFrame(leftSnapshot))
                    throw new InvalidOperationException("PASSTHROUGH_LEFT_FRAME_BLACK");
                long leftReadTs = TimestampMicroseconds(left.Timestamp);

                var rightPose = right.GetCameraPose();
                var rightSize = right.CurrentResolution;
                var rightPixels = right.GetColors();
                if (!rightPixels.IsCreated || rightPixels.Length == 0)
                    throw new InvalidOperationException("PASSTHROUGH_RIGHT_FRAME_EMPTY");
                if (rightPixels.Length != rightSize.x * rightSize.y)
                    throw new InvalidOperationException("PASSTHROUGH_RIGHT_FRAME_SIZE_MISMATCH");
                var rightSnapshot = rightPixels.ToArray();
                if (IsBlackFrame(rightSnapshot))
                    throw new InvalidOperationException("PASSTHROUGH_RIGHT_FRAME_BLACK");
                long rightReadTs = TimestampMicroseconds(right.Timestamp);

                if (leftReadTs != leftTs || rightReadTs != rightTs ||
                    Math.Abs(leftReadTs - rightReadTs) > 40000 ||
                    leftReadTs <= lastCapturedLeftTimestampUs ||
                    rightReadTs <= lastCapturedRightTimestampUs)
                    throw new InvalidOperationException("Camera frame changed during stereo readback");

                var first = CaptureEye(left, "left", objectMatrix,
                    leftPose, leftSize, leftTs, leftSnapshot, trackingOnly);
                var second = CaptureEye(right, "right", objectMatrix,
                    rightPose, rightSize, rightTs, rightSnapshot, trackingOnly);
                // Mark timestamps consumed only after both images are copied
                // and encoded, preserving the latest complete pair.
                lastCapturedLeftTimestampUs = leftTs;
                lastCapturedRightTimestampUs = rightTs;
                if (StereoPairCaptured != null)
                {
                    StereoPairCaptured.Invoke(first, images[first.file], second, images[second.file]);
                    frames.Clear();
                    images.Clear();
                    LastStatus = "Live stereopair queued";
                }
                else
                {
                    LastStatus = "Captured " + frames.Count + " images";
                }
            }
            catch (Exception exc)
            {
                // Roll back ONLY this incomplete stereo pair. Previously
                // accepted offline keyframes must never disappear on one
                // camera read/encoding failure.
                while (frames.Count > beforePairCount)
                {
                    var last = frames[frames.Count - 1];
                    images.Remove(last.file);
                    frames.RemoveAt(frames.Count - 1);
                }
                LastStatus = "Stereo capture failed: " + exc.Message;
            }
        }

        private static bool IsBlackFrame(Color32[] pixels)
        {
            if (pixels == null || pixels.Length == 0)
                return true;

            // Allow sensor noise up to 8/255; any brighter channel indicates
            // that the frame contains image data rather than a black placeholder.
            for (int i = 0; i < pixels.Length; i++)
            {
                Color32 pixel = pixels[i];
                if (pixel.r > 8 || pixel.g > 8 || pixel.b > 8)
                    return false;
            }
            return true;
        }

        private Frame CaptureEye(PassthroughCameraAccess camera, string eye,
            Matrix4x4 objectMatrix, Pose cameraPose, Vector2Int size,
            long timestamp, Color32[] pixelSnapshot, bool trackingOnly)
        {
            if (timestamp < 1000000000000L)
                throw new InvalidOperationException("Camera timestamp unavailable");
            var intrinsics = camera.Intrinsics;
            var sensor = intrinsics.SensorResolution;
            if (sensor.x <= 0 || sensor.y <= 0 || size.x <= 0 || size.y <= 0)
                throw new InvalidOperationException("Camera intrinsics unavailable");
            var outputSize = size;
            float scale = 512f / Mathf.Max(size.x, size.y);
            if (trackingOnly && scale < 1f)
            {
                outputSize = new Vector2Int(Mathf.RoundToInt(size.x * scale), Mathf.RoundToInt(size.y * scale));
                var resized = new Color32[outputSize.x * outputSize.y];
                for (int y = 0; y < outputSize.y; y++)
                {
                    int row = Mathf.FloorToInt((y + .5f) * size.y / outputSize.y) * size.x;
                    for (int x = 0; x < outputSize.x; x++)
                        resized[y * outputSize.x + x] = pixelSnapshot[row + Mathf.FloorToInt((x + .5f) * size.x / outputSize.x)];
                }
                pixelSnapshot = resized;
            }
            var texture = new Texture2D(outputSize.x, outputSize.y, TextureFormat.RGBA32, false);
            byte[]? jpeg;
            try
            {
                // SetPixels32 uses an owned, immutable snapshot, not MRUK's
                // mutable native camera readback buffer.
                texture.SetPixels32(pixelSnapshot);
                texture.Apply(false);
                // Keep live pairs below the protocol's strict 1 MiB limit
                // without silently discarding textured parts or noisy images.
                // High quality is attempted first; fallback is bounded.
                jpeg = null;
                foreach (int quality in new[] { 78, 58, 38, 24 })
                {
                    jpeg = texture.EncodeToJPG(quality);
                    if (jpeg.Length <= 1024 * 1024) break;
                }
                if (jpeg == null || jpeg.Length > 1024 * 1024)
                    throw new InvalidOperationException("Camera JPEG exceeds the live frame limit");
            }
            finally { Destroy(texture); }

            string filename = "frames/" + timestamp + "_" + eye + "_" + frames.Count + ".jpg";
            // MRUK crops the sensor to match CurrentResolution's aspect
            // ratio *before* scaling. Naive output/sensor scaling shifts cx/cy
            // on aspect-ratio mismatches, corrupting stereo triangulation.
            // Derived from MRUK PassthroughCameraAccess.CalcSensorCropRegion.
            float scaleX = (float)size.x / sensor.x;
            float scaleY = (float)size.y / sensor.y;
            float norm = Mathf.Max(scaleX, scaleY);
            float cropW = sensor.x * (scaleX / norm);
            float cropH = sensor.y * (scaleY / norm);
            float cropX = (sensor.x - cropW) * .5f;
            float cropY = (sensor.y - cropH) * .5f;
            var intr = new Intrinsics
            {
                fx = intrinsics.FocalLength.x * outputSize.x / cropW,
                fy = intrinsics.FocalLength.y * outputSize.y / cropH,
                cx = (intrinsics.PrincipalPoint.x - cropX + .5f * cropW / size.x) * outputSize.x / cropW - .5f,
                cy = (intrinsics.PrincipalPoint.y - cropY + .5f * cropH / size.y) * outputSize.y / cropH - .5f,
                width = outputSize.x, height = outputSize.y
            };
            // MRUK's viewport API uses a Y-flipped principal point for
            // bottom-left Unity viewports; our encoded JPEG/OpenCV path uses
            // top-left coordinates. This assumption must still be confirmed
            // on hardware with a known planar calibration grid.
            if (!(intr.fx > 0f && intr.fy > 0f &&
                  intr.cx >= -size.x && intr.cx <= size.x * 2 &&
                  intr.cy >= -size.y && intr.cy <= size.y * 2))
                throw new InvalidOperationException("Camera crop/intrinsics invalid");
            var frame = new Frame
            {
                file = filename, eye = eye, timestamp_us = timestamp,
                sha256 = Hash(jpeg),
                camera_to_stage = Flatten(Matrix4x4.TRS(cameraPose.position, cameraPose.rotation, Vector3.one)),
                object_to_stage = Flatten(objectMatrix),
                intrinsics = intr
            };
            frames.Add(frame);
            images.Add(filename, jpeg);
            return frame;
        }

        private static long TimestampMicroseconds(DateTime timestamp)
        {
            if (timestamp == default(DateTime)) return 0;
            var value = timestamp.ToUniversalTime();
            // DateTime.UnixEpoch is not available on every Unity .NET
            // compatibility profile; use the universal UTC tick origin.
            const long unixEpochTicks = 621355968000000000L;
            return (value.Ticks - unixEpochTicks) / 10L;
        }

        private static float[] Flatten(Matrix4x4 m)
        {
            var flat = new float[16];
            for (int r = 0; r < 4; ++r)
                for (int c = 0; c < 4; ++c)
                    flat[r * 4 + c] = m[r, c];
            return flat;
        }

        private static string Hash(byte[] content)
        {
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(content)).Replace("-", "").ToLowerInvariant();
        }

        public void UploadCapturedSession()
        {
            if (uploading || frames.Count < 2 || string.IsNullOrEmpty(bearerToken)) return;
            StartCoroutine(Upload());
        }

        private IEnumerator Upload()
        {
            uploading = true;
            try
            {
                byte[] body;
                using (var data = new MemoryStream())
                {
                    using (var archive = new ZipArchive(data, ZipArchiveMode.Create, true))
                    {
                        var manifest = new Manifest { scan_asset_id = scanAssetId, frames = frames.ToArray() };
                        WriteEntry(archive, "manifest.json", Encoding.UTF8.GetBytes(JsonUtility.ToJson(manifest)));
                        foreach (var frame in frames)
                            WriteEntry(archive, frame.file, images[frame.file]);
                    }
                    body = data.ToArray();
                }

                string url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId)
                           + "/quest/captures?expected_revision=" + expectedRevision;
                using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
                {
                    req.uploadHandler = new UploadHandlerRaw(body);
                    req.downloadHandler = new DownloadHandlerBuffer();
                    req.SetRequestHeader("Content-Type", "application/zip");
                    req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                    yield return req.SendWebRequest();
                    if (req.result != UnityWebRequest.Result.Success)
                    {
                        LastStatus = "Import failed: HTTP " + req.responseCode;
                        Debug.LogError("Scan2CAD Quest capture: " + LastStatus);
                    }
                    else
                    {
                        var response = ReadResponse<UploadResponse>(req);
                        // Do NOT discard local evidence if HTTP 2xx returned
                        // an unexpected body, stale revision, or wrong frame
                        // count. The archive may already exist server-side,
                        // so the user must review/reconcile instead of
                        // implicitly retrying or overwriting provenance.
                        if (response == null ||
                            response.status != "REVIEW_REQUIRED" ||
                            string.IsNullOrEmpty(response.workflow_id) ||
                            !Regex.IsMatch(response.workflow_id, @"^workflow-[0-9a-f]{24}$") ||
                            response.revision != expectedRevision + 1 ||
                            response.frame_count != frames.Count)
                        {
                            LastStatus = "Server response inconsistent: retain offline images for manual review";
                            Debug.LogError("Scan2CAD Quest capture: " + LastStatus);
                        }
                        else
                        {
                            expectedRevision = response.revision;
                            LastStatus = "Imported " + response.frame_count +
                                " photos; review required";
                            if (response.next_view != null) SetNextView(response.next_view);
                            frames.Clear();
                            images.Clear();
                        }
                    }
                }
            }
            finally { uploading = false; }
        }

        private static void WriteEntry(ZipArchive archive, string name, byte[] content)
        {
            var entry = archive.CreateEntry(
                name, System.IO.Compression.CompressionLevel.Fastest);
            using (var output = entry.Open())
                output.Write(content, 0, content.Length);
        }

        private void SetNextView(View suggestion)
        {
            // Display only a *view diversity* hint, never claim missing mesh faces fixed.
            if (nextViewMarker == null || alignedObject == null || suggestion.status != "VIEW_DIVERSITY_SUGGESTION")
                return;
            var direction = Quaternion.Euler(-suggestion.pitch_deg, suggestion.yaw_deg, 0) * Vector3.forward;
            nextViewMarker.position = alignedObject.TransformPoint(direction * 0.45f);
            nextViewMarker.LookAt(alignedObject);
            nextViewMarker.gameObject.SetActive(true);
        }

        public void TriggerAnalysisAndReconstruct(string family)
        {
            if (guidedOperationRunning || uploading || frames.Count > 0 || HasPendingReview) return;
            if (string.IsNullOrEmpty(projectId) || string.IsNullOrEmpty(scanAssetId))
            {
                LastStatus = "Select a source scan before analysis.";
                return;
            }
            if (pendingAnalysis != null)
            {
                if (pendingAnalysisProject != projectId || pendingAnalysisAsset != scanAssetId ||
                    pendingAnalysisRevision != expectedRevision ||
                    pendingAnalysisSelectionGeneration != selectionGeneration)
                {
                    ClearPendingAnalysis();
                    LastStatus = "The reviewed proposal expired after the source, project, or revision changed. Analyze again.";
                    return;
                }
                var approvedProposal = pendingAnalysis;
                ClearPendingAnalysis();
                LastStatus = "Building the proposal you just reviewed.";
                StartCoroutine(RunGuidedOperation(ReconstructRoutine(approvedProposal)));
                return;
            }
            StartCoroutine(RunGuidedOperation(AnalysisRoutine(family)));
        }

        private IEnumerator RunGuidedOperation(IEnumerator operation)
        {
            guidedOperationRunning = true;
            try { yield return operation; }
            finally { guidedOperationRunning = false; }
        }

        private IEnumerator AnalysisRoutine(string family)
        {
            string requestedProject = projectId;
            string requestedAsset = scanAssetId;
            int requestedRevision = expectedRevision;
            int requestedGeneration = selectionGeneration;
            LastStatus = "Analyzing scan for family " + family + "...";
            string url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(requestedProject) + "/analyze";
            string payload = JsonUtility.ToJson(new AnalysisRequest
            {
                expected_revision = requestedRevision,
                asset_id = requestedAsset,
                family = family
            });
            using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(payload));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                if (!string.IsNullOrEmpty(bearerToken))
                    req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                if (selectionGeneration != requestedGeneration ||
                    projectId != requestedProject || scanAssetId != requestedAsset ||
                    expectedRevision != requestedRevision)
                {
                    LastStatus = "Analysis result discarded because the project, source, or revision changed.";
                    yield break;
                }
                if (req.result == UnityWebRequest.Result.Success)
                {
                    var proposal = ReadResponse<AnalysisResponse>(req);
                    if (proposal == null || string.IsNullOrEmpty(proposal.proposal_id) || proposal.parameters == null)
                    {
                        LastStatus = "Analysis response did not contain a reviewable proposal.";
                        yield break;
                    }
                    if (proposal.source_asset_id != requestedAsset || proposal.family != family)
                    {
                        LastStatus = "Analysis proposal does not match the selected source and family.";
                        yield break;
                    }
                    if (!QuestWorkspaceRefresh.IsNextMutationRevision(requestedRevision, proposal.revision))
                    {
                        LastStatus = "Analysis response has an invalid project revision.";
                        yield break;
                    }
                    expectedRevision = proposal.revision;
                    pendingAnalysis = proposal;
                    pendingAnalysisProject = requestedProject;
                    pendingAnalysisAsset = requestedAsset;
                    pendingAnalysisRevision = expectedRevision;
                    pendingAnalysisSelectionGeneration = selectionGeneration;
                    LastStatus = FormatAnalysisProposal(proposal, proposal.parameters) +
                        " Press Analyze/Reconstruct again to confirm these dimensions and build.";
                }
                else
                {
                    LastStatus = "Analysis failed: HTTP " + req.responseCode;
                }
            }
        }

        private static string FormatAnalysisProposal(AnalysisResponse proposal, ProposalParameters p)
        {
            string provenance = "Source " + proposal.source_asset_id + " (" + proposal.source_frame_id + "), confidence " +
                proposal.confidence.ToString("P0") + "; uncertainty not reported. ";
            if (proposal.family == "PLATE_FOUR_HOLES")
                return provenance + "Review proposal: " + p.length.ToString("F2") + " × " + p.width.ToString("F2") +
                    " × " + p.thickness.ToString("F2") + " mm; holes Ø" + p.hole_diameter.ToString("F2") +
                    ", pitch " + p.pitch_x.ToString("F2") + " × " + p.pitch_y.ToString("F2") + " mm.";
            if (proposal.family == "COAXIAL_THROUGH_BORE_SLEEVE")
                return provenance + "Review proposal: sleeve OD " + (2 * p.outer_radius).ToString("F2") +
                    " mm, bore Ø" + (2 * p.bore_radius).ToString("F2") + " mm, length " + p.height.ToString("F2") + " mm.";
            if (proposal.family == "ANGLE_BRACKET_L")
                return provenance + "Review proposal: bracket arms " + p.arm_length_x.ToString("F2") + " × " +
                    p.arm_length_z.ToString("F2") + " mm, width " + p.width.ToString("F2") +
                    " mm, thickness " + p.thickness.ToString("F2") + " mm, hole Ø" +
                    p.hole_diameter.ToString("F2") + " mm.";
            return provenance + "Review proposal for " + proposal.family + ".";
        }

        private IEnumerator ReconstructRoutine(AnalysisResponse proposal)
        {
            var parameters = proposal.parameters;
            string? proposalId = proposal.proposal_id;
            if (parameters == null || string.IsNullOrEmpty(proposalId)) yield break;
            string requestedProject = projectId;
            string requestedAsset = scanAssetId;
            string root = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(requestedProject);
            string url;
            string payload;
            bool background = false;
            if (proposal.family == "PLATE_FOUR_HOLES")
            {
                url = root + "/cad/build";
                payload = JsonUtility.ToJson(new PlateBuildRequest
                {
                    expected_revision = expectedRevision, asset_id = scanAssetId,
                    proposal_id = proposalId, user_confirmed = true,
                    length = parameters.length, width = parameters.width,
                    thickness = parameters.thickness, hole_diameter = parameters.hole_diameter,
                    pitch_x = parameters.pitch_x, pitch_y = parameters.pitch_y
                });
            }
            else if (proposal.family == "COAXIAL_THROUGH_BORE_SLEEVE")
            {
                url = root + "/cad/build/sleeve";
                payload = JsonUtility.ToJson(new SleeveBuildRequest
                {
                    expected_revision = expectedRevision, asset_id = scanAssetId,
                    proposal_id = proposalId, user_confirmed = true,
                    outer_radius = parameters.outer_radius, bore_radius = parameters.bore_radius,
                    height = parameters.height
                });
            }
            else if (proposal.family == "ANGLE_BRACKET_L")
            {
                url = root + "/cad/build/bracket";
                payload = JsonUtility.ToJson(new BracketBuildRequest
                {
                    expected_revision = expectedRevision, asset_id = scanAssetId,
                    proposal_id = proposalId, user_confirmed = true,
                    arm_length_x = parameters.arm_length_x, arm_length_z = parameters.arm_length_z,
                    width = parameters.width, thickness = parameters.thickness,
                    hole_diameter = parameters.hole_diameter
                });
            }
            else
            {
                background = true;
                url = root + "/smart-gpu/reconstruction-jobs?queue_if_busy=true";
                payload = JsonUtility.ToJson(new SmartBuildRequest
                {
                    expected_revision = expectedRevision, asset_id = requestedAsset, user_confirmed = true
                });
            }
            using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(payload));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                if (!string.IsNullOrEmpty(bearerToken))
                    req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                if (background) req.timeout = 45;
                yield return req.SendWebRequest();
                if (projectId != requestedProject || scanAssetId != requestedAsset) yield break;
                if (background)
                {
                    var job = ReadResponse<ReconstructionJobResponse>(req);
                    if (job != null && job.project_id == requestedProject && !string.IsNullOrEmpty(job.id) &&
                        (job.status == "QUEUED" || job.status == "RUNNING"))
                    {
                        LastStatus = QuestUiText.T(job.status == "QUEUED" ? "reconstruction_background_queued" : "reconstruction_background_running");
                        workspace?.TrackReconstruction(requestedProject, requestedAsset, job.id, job.status);
                    }
                    else
                    {
                        LastStatus = QuestUiText.T("reconstruction_background_failed", req.responseCode);
                        workspace?.RefreshCatalog();
                    }
                    yield break;
                }
                if (req.result == UnityWebRequest.Result.Success)
                {
                    var result = ReadResponse<BuildResponse>(req);
                    if (result == null || string.IsNullOrEmpty(result.candidate_id))
                    {
                        LastStatus = "Build returned no candidate ID; refresh the project catalog.";
                        yield break;
                    }
                    expectedRevision = Math.Max(expectedRevision, result.revision);
                    LastStatus = "Candidate " + result.candidate_id + " created; refresh the catalog to inspect it.";
                    workspace?.RefreshAndSelectCandidate(result.candidate_id);
                }
                else
                {
                    LastStatus = "Reconstruction failed: HTTP " + req.responseCode;
                }
            }
        }

        public void TriggerExport(string format, string candidateId)
        {
            if (guidedOperationRunning) return;
            if (string.IsNullOrEmpty(projectId) ||
                !QuestSessionBootstrap.IsPcvrIdentifier(candidateId, "cad-"))
            {
                LastStatus = "Select a CAD candidate before export.";
                return;
            }
            StartCoroutine(RunGuidedOperation(ExportRoutine(format, candidateId)));
        }

        private IEnumerator ExportRoutine(string format, string candidateId)
        {
            string root = backend.TrimEnd('/') + "/api/v1/projects/" +
                UnityWebRequest.EscapeURL(projectId) + "/cad/candidates/" +
                UnityWebRequest.EscapeURL(candidateId);
            string kind;
            string extension;
            if (format.Equals("dxf", StringComparison.OrdinalIgnoreCase))
            {
                kind = "dxf";
                extension = "dxf";
            }
            else if (format.Equals("step", StringComparison.OrdinalIgnoreCase) ||
                     format.Equals("stl", StringComparison.OrdinalIgnoreCase) ||
                     format.Equals("3mf", StringComparison.OrdinalIgnoreCase))
            {
                kind = "model." + format.ToLowerInvariant();
                extension = format.ToLowerInvariant();
            }
            else
            {
                LastStatus = "Unsupported export format: " + format;
                yield break;
            }
            string url = kind == "dxf" ? root + "/dxf" : root + "/artifacts/" + kind;
            string directory = Path.Combine(Application.persistentDataPath, "exports");
            try
            {
                Directory.CreateDirectory(directory);
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                LastStatus = "Cannot open the local export folder: " + error.Message;
                yield break;
            }

            string path = Path.Combine(directory, candidateId + "." + extension);
            string stagingPath = path + "." + Guid.NewGuid().ToString("N") + ".partial";
            try
            {
                string? expected;
                using (var req = UnityWebRequest.Get(url))
                {
                    req.downloadHandler = new DownloadHandlerFile(stagingPath) { removeFileOnAbort = true };
                    if (!string.IsNullOrEmpty(bearerToken))
                        req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                    yield return req.SendWebRequest();
                    if (req.result != UnityWebRequest.Result.Success)
                    {
                        LastStatus = "Export failed: HTTP " + req.responseCode;
                        yield break;
                    }
                    expected = req.GetResponseHeader("X-Content-SHA256");
                }

                try
                {
                    string actual;
                    using (var stream = File.OpenRead(stagingPath))
                    using (var sha = SHA256.Create())
                        actual = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
                    if (!string.Equals(expected, actual, StringComparison.OrdinalIgnoreCase))
                    {
                        LastStatus = "Export integrity check failed for " + candidateId + ".";
                        yield break;
                    }
                    if (File.Exists(path)) File.Replace(stagingPath, path, null);
                    else File.Move(stagingPath, path);
                    LastStatus = format.ToUpperInvariant() + " for " + candidateId + " saved to " + path;
                }
                catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
                {
                    LastStatus = "Cannot save the verified export: " + error.Message;
                }
            }
            finally
            {
                try { File.Delete(stagingPath); }
                catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
                {
                    Debug.LogWarning("Cannot remove the incomplete PCVR export: " + error.Message);
                }
            }
        }

        public void TriggerInitialCalibration(string assetId, int revision,
            float scaleMmPerSourceUnit, Action<bool>? completed = null)
        {
            if (guidedOperationRunning || uploading || frames.Count > 0 || HasPendingReview)
            { completed?.Invoke(false); return; }
            if (string.IsNullOrEmpty(projectId) ||
                assetId == null || !Regex.IsMatch(assetId, @"^asset-[0-9a-f]{24}$") || revision < 0 ||
                scaleMmPerSourceUnit <= 0 || float.IsNaN(scaleMmPerSourceUnit) ||
                float.IsInfinity(scaleMmPerSourceUnit))
            {
                LastStatus = "Initial calibration needs a valid uncalibrated scan and source-space measurement.";
                completed?.Invoke(false);
                return;
            }
            StartCoroutine(RunGuidedOperation(CalibrationRoutine(projectId, assetId, revision,
                scaleMmPerSourceUnit, completed)));
        }

        public void TriggerCrop(string cropBoundingBoxJson)
        {
            if (string.IsNullOrEmpty(projectId)) return;
            StartCoroutine(CropRoutine(cropBoundingBoxJson));
        }

        public void ProposeDirectParameterChange(string candidateId, string featureId,
            string parameter, float deltaMm)
        {
            if (HasPendingReview ||
                string.IsNullOrEmpty(projectId) || string.IsNullOrEmpty(bearerToken) ||
                string.IsNullOrEmpty(candidateId) || string.IsNullOrEmpty(featureId) ||
                string.IsNullOrEmpty(parameter) ||
                float.IsNaN(deltaMm) || float.IsInfinity(deltaMm) ||
                Mathf.Abs(deltaMm) < 0.01f || Mathf.Abs(deltaMm) > 50f)
            {
                ReportDirectStatus("Select a CAD candidate and make one bounded parameter edit.");
                return;
            }
            StartCoroutine(RunChangeRequest(ProposeParameterChange(candidateId, featureId, parameter, deltaMm)));
        }

        public void ConfirmDirectParameterChange()
        {
            if (HasPendingCleaningReview && !changeRequestRunning)
            {
                if (!pendingCleaningReviewable)
                {
                    LastStatus = "This brush proposal needs clarification and cannot be confirmed.";
                    return;
                }
                if (pendingCleaningRevision != expectedRevision)
                {
                    ClearPendingCleaningReview();
                    LastStatus = "Brush proposal became stale; paint and review it again.";
                    return;
                }
                StartCoroutine(RunChangeRequest(ConfirmManualRegion()));
                return;
            }
            if (!HasPendingParameterChange || changeRequestRunning) return;
            if (pendingChangeProject != projectId || pendingChangeRevision != expectedRevision)
            {
                ClearPendingParameterChange();
                ReportDirectStatus("Parameter proposal became stale; refresh and propose again.");
                return;
            }
            StartCoroutine(RunChangeRequest(ConfirmParameterChange()));
        }

        public void RejectDirectParameterChange()
        {
            if (HasPendingCleaningReview)
            {
                if (!changeRequestRunning) StartCoroutine(RunChangeRequest(RejectManualRegion()));
                return;
            }
            if (!HasPendingParameterChange || changeRequestRunning) return;
            string path = "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) +
                "/candidate-changes/" + UnityWebRequest.EscapeURL(pendingChangeId) + "/reject";
            StartCoroutine(RunChangeRequest(RejectParameterChange(path)));
        }

        public void ProposeBrushCleaning(QuestSourceScanOverlay overlay, float radiusMm)
        {
            if (overlay == null || string.IsNullOrEmpty(projectId) || string.IsNullOrEmpty(scanAssetId) ||
                HasPendingReview ||
                string.IsNullOrEmpty(bearerToken))
            {
                LastStatus = "Select a calibrated STL/OBJ source and paint an erase region first.";
                return;
            }
            if (overlay.LoadedProjectId != projectId || overlay.LoadedAssetId != scanAssetId ||
                overlay.SourceFrameId != "SCAN_CALIBRATED" || string.IsNullOrEmpty(overlay.LoadedSourceSha256))
            {
                LastStatus = "Reload the selected calibrated source before proposing a brush region.";
                return;
            }
            var remove = overlay.GetBrushStrokes(true, radiusMm);
            if (remove.Length == 0)
            {
                LastStatus = "Erase a source region before requesting its review.";
                return;
            }
            StartCoroutine(RunChangeRequest(ProposeManualRegion(overlay, remove, radiusMm)));
        }

        private IEnumerator RunChangeRequest(IEnumerator operation)
        {
            changeRequestRunning = true;
            try
            {
                while (operation.MoveNext()) yield return operation.Current;
            }
            finally
            {
                changeRequestRunning = false;
                (operation as IDisposable)?.Dispose();
            }
        }

        private static T? ReadResponse<T>(UnityWebRequest request) where T : class
        {
            if (request.result != UnityWebRequest.Result.Success || request.downloadHandler == null) return null;
            try { return JsonUtility.FromJson<T>(request.downloadHandler.text); }
            catch (ArgumentException) { return null; }
        }

        private IEnumerator ProposeManualRegion(QuestSourceScanOverlay overlay,
            QuestSourceScanOverlay.BrushStroke[] remove, float radiusMm)
        {
            string project = projectId;
            int revision = expectedRevision;
            string url = backend.TrimEnd('/') + "/api/v1/projects/" +
                UnityWebRequest.EscapeURL(project) + "/scan-cleaning/manual-region/propose";
            string asset = scanAssetId;
            string sourceSha256 = overlay.LoadedSourceSha256;
            if (overlay.LoadedProjectId != project || overlay.LoadedAssetId != asset ||
                overlay.SourceFrameId != "SCAN_CALIBRATED" || string.IsNullOrEmpty(sourceSha256))
            {
                LastStatus = "Brush proposal requires the calibrated source frame; reload the source scan.";
                yield break;
            }
            var body = new ManualRegionRequest
            {
                expected_revision = revision, asset_id = asset,
                coordinate_frame_id = overlay.SourceFrameId,
                source_sha256 = sourceSha256,
                remove_strokes = remove, keep_strokes = overlay.GetBrushStrokes(false, radiusMm)
            };
            using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(body)));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.timeout = 90;
                req.SetRequestHeader("Content-Type", "application/json");
                req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                var review = ReadResponse<ManualRegionReview>(req);
                if (project != projectId || revision != expectedRevision || asset != scanAssetId ||
                    overlay.LoadedProjectId != project || overlay.LoadedAssetId != asset ||
                    overlay.LoadedSourceSha256 != sourceSha256 || overlay.SourceFrameId != body.coordinate_frame_id)
                    LastStatus = "Project changed while brush proposal was being created.";
                else if (review == null || string.IsNullOrEmpty(review.workflow_id) ||
                    string.IsNullOrEmpty(review.proposal_sha256) || review.revision != revision + 1)
                    LastStatus = "Brush proposal needs clarification or was rejected; source remains unchanged.";
                else
                {
                    expectedRevision = review.revision;
                    pendingCleaningWorkflow = review.workflow_id;
                    pendingCleaningSha = review.proposal_sha256;
                    pendingCleaningRevision = review.revision;
                    var meshReview = review.mesh_review;
                    pendingCleaningReviewable = false;
                    if (review.status == "REVIEW_REQUIRED" && meshReview != null &&
                        !string.IsNullOrEmpty(meshReview.mask_sha256))
                    {
                        pendingCleaningReviewable = true;
                        pendingCleaningMask = meshReview.mask_sha256;
                        cleaningRemoved = meshReview.removed_face_count;
                        cleaningUncertain = meshReview.uncertain_face_count;
                        cleaningProtected = meshReview.protected_face_count;
                        overlay.ShowCleanupReview(review.after_preview_xyz_mm ?? Array.Empty<float>());
                        LastStatus = "Review sampled brush cleanup (max 128 strokes): remove " +
                            cleaningRemoved + " faces; uncertain " + cleaningUncertain + ", protected " + cleaningProtected +
                            ". Confirm to create a derived candidate.";
                    }
                    else LastStatus = "Brush proposal needs clarification; reject it or revise the strokes.";
                }
            }
        }

        private IEnumerator ConfirmManualRegion()
        {
            string path = "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) +
                "/scan-cleaning/" + UnityWebRequest.EscapeURL(pendingCleaningWorkflow) + "/confirm";
            var body = new ManualRegionConfirmation
            {
                expected_revision = pendingCleaningRevision, confirmed = true,
                mesh_mask_sha256 = pendingCleaningMask, proposal_sha256 = pendingCleaningSha
            };
            using (var req = new UnityWebRequest(backend.TrimEnd('/') + path, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(body)));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.timeout = 120;
                req.SetRequestHeader("Content-Type", "application/json");
                req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                var result = ReadResponse<BuildResponse>(req);
                if (result == null || string.IsNullOrEmpty(result.candidate_id))
                    LastStatus = "Brush cleanup confirmation failed: HTTP " + req.responseCode;
                else
                {
                    expectedRevision = Math.Max(expectedRevision, result.revision);
                    string candidate = result.candidate_id;
                    ClearPendingCleaningReview();
                    sourceOverlay?.ClearCleanupReview();
                    LastStatus = "Derived cleanup candidate " + candidate + " created; original source retained.";
                    workspace?.RefreshAndSelectCandidate(candidate);
                }
            }
        }

        private IEnumerator RejectManualRegion()
        {
            string path = "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) +
                "/scan-cleaning/" + UnityWebRequest.EscapeURL(pendingCleaningWorkflow) + "/reject";
            var body = new ManualRegionRejection
            {
                expected_revision = pendingCleaningRevision, proposal_sha256 = pendingCleaningSha
            };
            using (var req = new UnityWebRequest(backend.TrimEnd('/') + path, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(body)));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                var result = ReadResponse<RevisionResponse>(req);
                if (result == null || result.status != "DISMISSED")
                    LastStatus = "Brush proposal rejection failed: HTTP " + req.responseCode;
                else
                {
                    expectedRevision = Math.Max(expectedRevision, result.revision);
                    ClearPendingCleaningReview();
                    sourceOverlay?.ClearCleanupReview();
                    LastStatus = "Brush proposal discarded; source scan remains unchanged.";
                }
            }
        }

        private void ClearPendingCleaningReview()
        {
            pendingCleaningWorkflow = pendingCleaningSha = pendingCleaningMask = "";
            pendingCleaningRevision = 0;
            pendingCleaningReviewable = false;
        }

        private void ClearPendingAnalysis()
        {
            pendingAnalysis = null;
            pendingAnalysisProject = pendingAnalysisAsset = "";
            pendingAnalysisRevision = pendingAnalysisSelectionGeneration = 0;
        }

        private IEnumerator ProposeParameterChange(string candidateId, string featureId,
            string parameter, float deltaMm)
        {
            ReportDirectStatus("Loading selected CAD parameter...");
            int revision = expectedRevision;
            string project = projectId;
            string root = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(project);
            string url = root + "/cad/candidates/" + UnityWebRequest.EscapeURL(candidateId) +
                "/parameter-changes/propose";
            var requestBody = new ParameterChangeRequest
            {
                expected_revision = revision, feature_id = featureId,
                parameter = parameter, value = 0f
            };
            float beforeValue = 0f;
            using (var current = UnityWebRequest.Get(root + "/cad/candidates/" +
                UnityWebRequest.EscapeURL(candidateId)))
            {
                current.timeout = 30;
                current.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return current.SendWebRequest();
                if (current.result != UnityWebRequest.Result.Success ||
                    project != projectId || revision != expectedRevision)
                {
                    ReportDirectStatus("Could not read the selected candidate parameters.");
                    yield break;
                }
                var model = ReadResponse<CandidateParameterDetail>(current);
                if (model == null || model.parameter_values == null ||
                    !model.parameter_values.TryGetValue(parameter, out requestBody.value) ||
                    requestBody.value + deltaMm <= 0f || requestBody.value + deltaMm > 5000f)
                {
                    ReportDirectStatus("Selected feature is not an editable CAD parameter.");
                    yield break;
                }
                beforeValue = requestBody.value;
                requestBody.value += deltaMm;
            }
            using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(requestBody)));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.timeout = 30;
                req.SetRequestHeader("Content-Type", "application/json");
                req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                if (project != projectId || revision != expectedRevision)
                    ReportDirectStatus("Project changed while parameter proposal was being created.");
                else if (req.result != UnityWebRequest.Result.Success)
                    ReportDirectStatus("Parameter proposal failed: HTTP " + req.responseCode);
                else
                {
                    var proposal = ReadResponse<ParameterChangeProposal>(req);
                    if (proposal == null || proposal.status != "PROPOSAL" ||
                        string.IsNullOrEmpty(proposal.proposal_id) ||
                        string.IsNullOrEmpty(proposal.proposal_sha256) ||
                        proposal.candidate_id != candidateId || proposal.revision != revision + 1)
                        ReportDirectStatus("Server returned an invalid parameter proposal.");
                    else
                    {
                        expectedRevision = proposal.revision;
                        string previewUrl = root + "/candidate-changes/" +
                            UnityWebRequest.EscapeURL(proposal.proposal_id) +
                            "?expected_revision=" + proposal.revision;
                        using (var preview = UnityWebRequest.Get(previewUrl))
                        {
                            preview.timeout = 30;
                            preview.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                            yield return preview.SendWebRequest();
                            var exact = ReadResponse<ParameterChangePreview>(preview);
                            var diff = exact?.diff?.Get(parameter);
                            if (exact == null || exact.status != "PREVIEW" ||
                                exact.proposal_id != proposal.proposal_id ||
                                exact.proposal_sha256 != proposal.proposal_sha256 ||
                                exact.candidate_id != candidateId || exact.expected_revision != proposal.revision ||
                                diff == null || Mathf.Abs(diff.before - beforeValue) > 0.0001f ||
                                Mathf.Abs(diff.after - requestBody.value) > 0.0001f)
                                ReportDirectStatus("Proposal preview did not match; do not confirm it.");
                            else
                            {
                                pendingChangeId = proposal.proposal_id;
                                pendingChangeSha = proposal.proposal_sha256;
                                pendingChangeCandidate = candidateId;
                                pendingChangeProject = project;
                                pendingChangeRevision = proposal.revision;
                                pendingChangeFeature = featureId; pendingChangeParameter = parameter;
                                pendingChangeBefore = beforeValue; pendingChangeAfter = requestBody.value;
                                ReportDirectStatus("Review feature " + featureId + " / " + parameter + " (" +
                                    beforeValue.ToString("0.##") + " → " + requestBody.value.ToString("0.##") +
                                    " mm); confirm to build a new immutable candidate.");
                            }
                        }
                    }
                }
            }
        }

        [Serializable] private sealed class CandidateParameterDetail
        {
            public ParameterValues? parameter_values;
        }
        [Serializable] private sealed class ParameterValues
        {
            public float length, width, thickness, hole_diameter, pitch_x, pitch_y;
            public float outer_radius, bore_radius, height, arm_length_x, arm_length_z;
            public bool TryGetValue(string name, out float value)
            {
                value = name == "length" ? length : name == "width" ? width :
                    name == "thickness" ? thickness : name == "hole_diameter" ? hole_diameter :
                    name == "pitch_x" ? pitch_x : name == "pitch_y" ? pitch_y :
                    name == "outer_radius" ? outer_radius : name == "bore_radius" ? bore_radius :
                    name == "height" ? height : name == "arm_length_x" ? arm_length_x :
                    name == "arm_length_z" ? arm_length_z : 0f;
                return value > 0f;
            }
        }

        private IEnumerator ConfirmParameterChange()
        {
            string candidate = pendingChangeCandidate;
            string child = "";
            string path = "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) +
                "/candidate-changes/" + UnityWebRequest.EscapeURL(pendingChangeId) + "/confirm";
            var body = new ParameterChangeConfirmation
            {
                candidate_id = candidate, expected_revision = pendingChangeRevision,
                proposal_sha256 = pendingChangeSha
            };
            using (var req = new UnityWebRequest(backend.TrimEnd('/') + path, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(body)));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                var result = ReadResponse<BuildResponse>(req);
                if (result == null || string.IsNullOrEmpty(result.candidate_id))
                    ReportDirectStatus("Candidate change confirmation failed: HTTP " + req.responseCode);
                else
                {
                    child = result.candidate_id;
                    expectedRevision = Math.Max(expectedRevision, result.revision);
                    ReportDirectStatus("New immutable candidate " + child + " created.");
                    ClearPendingParameterChange();
                    if (workspace != null)
                    {
                        string parent = candidate;
                        string created = child;
                        undoManager?.RecordAction("Direct CAD parameter change",
                            () => workspace.RefreshAndSelectCandidate(parent),
                            () => workspace.RefreshAndSelectCandidate(created));
                        workspace.RefreshAndSelectCandidate(child);
                    }
                }
            }
        }

        private IEnumerator RejectParameterChange(string path)
        {
            string json = "{\"expected_revision\":" + pendingChangeRevision +
                ",\"proposal_sha256\":\"" + pendingChangeSha + "\"}";
            using (var req = new UnityWebRequest(backend.TrimEnd('/') + path, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                if (req.result == UnityWebRequest.Result.Success)
                {
                    ClearPendingParameterChange();
                    ReportDirectStatus("Parameter proposal discarded.");
                }
                else ReportDirectStatus("Could not reject proposal: HTTP " + req.responseCode);
            }
        }

        private void ClearPendingParameterChange()
        {
            pendingChangeId = pendingChangeSha = pendingChangeCandidate = pendingChangeProject = "";
            pendingChangeRevision = 0;
        }

        private IEnumerator CropRoutine(string cropBoundingBoxJson)
        {
            string url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) + "/scan-cleaning/crop/propose";
            string payload = "{\"expected_revision\":" + expectedRevision + ",\"asset_id\":\"" + scanAssetId + "\",\"bounds\":" + cropBoundingBoxJson + "}";
            using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(payload));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                if (!string.IsNullOrEmpty(bearerToken))
                    req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                if (req.result == UnityWebRequest.Result.Success)
                {
                    LastStatus = "Spatial 3D crop proposal submitted to backend.";
                }
                else
                {
                    LastStatus = "Crop proposal HTTP " + req.responseCode;
                }
            }
        }

        private IEnumerator CalibrationRoutine(string requestedProject, string assetId,
            int requestedRevision, float scaleMmPerSourceUnit, Action<bool>? completed)
        {
            int requestedGeneration = selectionGeneration;
            string url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(requestedProject) + "/calibrate";
            string payload = JsonUtility.ToJson(new CalibrationRequest
            {
                expected_revision = requestedRevision,
                asset_id = assetId,
                reference_id = "quest-source-scale-" + assetId,
                scale_mm_per_source_unit = scaleMmPerSourceUnit,
                user_confirmed = true
            });
            using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(payload));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                if (!string.IsNullOrEmpty(bearerToken))
                    req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                if (projectId != requestedProject || selectionGeneration != requestedGeneration)
                {
                    completed?.Invoke(false);
                    yield break;
                }
                if (req.result == UnityWebRequest.Result.Success)
                {
                    var result = ReadResponse<RevisionResponse>(req);
                    if (result == null || result.status != "USER_CONFIRMED" ||
                        !QuestWorkspaceRefresh.IsNextMutationRevision(requestedRevision, result.revision))
                    {
                        LastStatus = "Calibration response has invalid confirmation or project revision.";
                        completed?.Invoke(false);
                        yield break;
                    }
                    expectedRevision = Math.Max(expectedRevision, result.revision);
                    LastStatus = "Initial source calibration confirmed: " +
                        scaleMmPerSourceUnit.ToString("F6") + " mm/source unit";
                    completed?.Invoke(true);
                }
                else if (req.responseCode == 409 && req.downloadHandler != null &&
                         req.downloadHandler.text.Contains("CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED"))
                {
                    LastStatus = "This source already has confirmed calibration. It cannot be overwritten; reimport it as a new source to recalibrate.";
                    completed?.Invoke(false);
                }
                else
                {
                    LastStatus = "Calibration failed: HTTP " + req.responseCode;
                    completed?.Invoke(false);
                }
            }
        }
    }
}
