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
using UnityEngine;
using UnityEngine.Networking;

namespace Scan2CAD.PCVR
{
    public sealed class QuestCaptureBridge : MonoBehaviour
    {
        [SerializeField] private PassthroughCameraAccess left;
        [SerializeField] private PassthroughCameraAccess right;
        [SerializeField] private Transform alignedObject;
        [SerializeField] private Transform nextViewMarker;
        [SerializeField] private string backend = "http://127.0.0.1:8765";

        [Serializable] public sealed class Intrinsics
        {
            public float fx, fy, cx, cy;
            public int width, height;
        }

        [Serializable] public sealed class Frame
        {
            public string file, eye, sha256;
            public long timestamp_us;
            public float[] camera_to_stage, object_to_stage;
            public Intrinsics intrinsics;
        }

        [Serializable] public sealed class Manifest
        {
            public string schema = "scan2cad.quest.capture.v1";
            public string stage_frame = "UNITY_WORLD_METERS";
            public string motion_mode = "MANUAL_KEYFRAME";
            public string timestamp_source = "SENSOR";
            public string scan_asset_id;
            public Frame[] frames;
        }

        [Serializable] private sealed class View
        {
            public string status;
            public float yaw_deg, pitch_deg;
            public bool coverage_verified;
        }

        [Serializable] private sealed class UploadResponse
        {
            public string workflow_id, status;
            public int revision, frame_count;
            public View next_view;
        }

        private readonly List<Frame> frames = new List<Frame>();
        private readonly Dictionary<string, byte[]> images = new Dictionary<string, byte[]>();
        private string projectId;
        private string scanAssetId;
        private string bearerToken;
        private int expectedRevision;
        private bool uploading;
        private long lastCapturedLeftTimestampUs;
        private long lastCapturedRightTimestampUs;
        public string LastStatus { get; private set; } = "Not configured";
        public int FrameCount => frames.Count;
        public bool IsOfflineUploading => uploading;
        public string ProjectId => projectId;
        public string ScanAssetId => scanAssetId;
        public int CurrentRevision => expectedRevision;
        public string BearerToken => bearerToken;
        public string LoopbackBackend => backend;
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
        public event Action<Frame, byte[], Frame, byte[]> StereoPairCaptured;

        public void SetRealtimeRevision(int revision)
        {
            if (revision < expectedRevision) throw new ArgumentException("Revision rollback");
            expectedRevision = revision;
        }


        // Do not store a bearer token in a scene, prefab or PlayerPrefs.
        // Call after starting the existing loopback Scan2CAD server.
        public void ConfigureConnection(string token = null)
        {
            bearerToken = token ?? Environment.GetEnvironmentVariable("SCAN2CAD_SESSION_TOKEN");
            string server = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_SERVER");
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
                backend = uri.GetLeftPart(UriPartial.Authority);
            }
            if (string.IsNullOrEmpty(bearerToken) || bearerToken.Length < 32)
                throw new InvalidOperationException("SCAN2CAD_SESSION_TOKEN must contain 32+ characters");
            LastStatus = "Connected to local Scan2CAD server configuration";
        }

        public void SelectProject(string project, int revision)
        {
            if (uploading || StereoPairCaptured != null || frames.Count > 0)
                throw new InvalidOperationException("Finish active or offline capture before changing project");
            if (!Regex.IsMatch(project ?? "", @"^project-[0-9a-f]{24}$") || revision < 0)
                throw new ArgumentException("Invalid project selection or revision");
            if (string.IsNullOrEmpty(bearerToken))
                throw new InvalidOperationException("Configure connection before selecting a project");
            projectId = project;
            scanAssetId = null;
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
                !Regex.IsMatch(asset ?? "", @"^asset-[0-9a-f]{24}$") ||
                revision < 0)
                throw new ArgumentException("Invalid capture source or project");
            if (uploading || StereoPairCaptured != null || frames.Count > 0)
                throw new InvalidOperationException(
                    "Upload or explicitly clear pending offline stereopairs before changing source");
            scanAssetId = asset;
            expectedRevision = revision;
            frames.Clear();
            images.Clear();
            lastCapturedLeftTimestampUs = 0;
            lastCapturedRightTimestampUs = 0;
            LastStatus = "Capture source selected";
        }

        public void Configure(string project, string asset, int revision, string token = null)
        {
            ConfigureConnection(token);
            SelectProject(project, revision);
            SelectCaptureSource(asset, revision);
        }

        // Bind this action to a VR button or hand interaction in Unity.
        public void CaptureStereoPair()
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
            Matrix4x4 objectMatrix = alignedObject.localToWorldMatrix;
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
                    leftPose, leftSize, leftTs, leftSnapshot);
                var second = CaptureEye(right, "right", objectMatrix,
                    rightPose, rightSize, rightTs, rightSnapshot);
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
            long timestamp, Color32[] pixelSnapshot)
        {
            if (timestamp < 1000000000000L)
                throw new InvalidOperationException("Camera timestamp unavailable");
            var intrinsics = camera.Intrinsics;
            var sensor = intrinsics.SensorResolution;
            if (sensor.x <= 0 || sensor.y <= 0 || size.x <= 0 || size.y <= 0)
                throw new InvalidOperationException("Camera intrinsics unavailable");
            var texture = new Texture2D(size.x, size.y, TextureFormat.RGBA32, false);
            byte[] jpeg;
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
                fx = intrinsics.FocalLength.x * size.x / cropW,
                fy = intrinsics.FocalLength.y * size.y / cropH,
                cx = (intrinsics.PrincipalPoint.x - cropX) * size.x / cropW,
                cy = (intrinsics.PrincipalPoint.y - cropY) * size.y / cropH,
                width = size.x, height = size.y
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
                        UploadResponse response = null;
                        try { response = JsonUtility.FromJson<UploadResponse>(req.downloadHandler.text); }
                        catch (ArgumentException) { }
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
            if (string.IsNullOrEmpty(projectId)) return;
            StartCoroutine(AnalysisRoutine(family));
        }

        private IEnumerator AnalysisRoutine(string family)
        {
            LastStatus = "Analyzing scan for family " + family + "...";
            string url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) + "/analyze";
            string payload = "{\"expected_revision\":" + expectedRevision + ",\"family\":\"" + family + "\"}";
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
                    LastStatus = "Analysis complete. Reconstructing CAD model...";
                    yield return ReconstructRoutine(family);
                }
                else
                {
                    LastStatus = "Analysis failed: HTTP " + req.responseCode;
                }
            }
        }

        private IEnumerator ReconstructRoutine(string family)
        {
            string buildPath = family == "COAXIAL_THROUGH_BORE_SLEEVE" ? "sleeve" : "plate";
            string url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) + "/cad/build/" + buildPath;
            string payload = "{\"expected_revision\":" + expectedRevision + ",\"user_confirmed\":true}";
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
                    LastStatus = "CAD model successfully reconstructed in VR.";
                }
                else
                {
                    LastStatus = "Reconstruction failed: HTTP " + req.responseCode;
                }
            }
        }

        public void TriggerExport(string format)
        {
            if (string.IsNullOrEmpty(projectId)) return;
            StartCoroutine(ExportRoutine(format));
        }

        private IEnumerator ExportRoutine(string format)
        {
            string url;
            if (format.Equals("dxf", StringComparison.OrdinalIgnoreCase))
            {
                url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) + "/cad/dxf";
            }
            else if (format.Equals("svg", StringComparison.OrdinalIgnoreCase))
            {
                url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) + "/cad/drawing.svg";
            }
            else
            {
                url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) + "/cad/drawing";
            }
            using (var req = UnityWebRequest.Get(url))
            {
                if (!string.IsNullOrEmpty(bearerToken))
                    req.SetRequestHeader("Authorization", "Bearer " + bearerToken);
                yield return req.SendWebRequest();
                if (req.result == UnityWebRequest.Result.Success)
                {
                    LastStatus = "Export for " + format.ToUpperInvariant() + " downloaded successfully (" + req.downloadHandler.data.Length + " bytes).";
                }
                else
                {
                    LastStatus = "Export failed: HTTP " + req.responseCode;
                }
            }
        }

        public void TriggerCalibration(float scaleFactor)
        {
            if (string.IsNullOrEmpty(projectId)) return;
            StartCoroutine(CalibrationRoutine(scaleFactor));
        }

        public void TriggerCalibration(float measuredMm, float nominalMm)
        {
            if (measuredMm <= 0.0001f) return;
            float scaleFactor = nominalMm / measuredMm;
            TriggerCalibration(scaleFactor);
        }

        public void TriggerCrop(string cropBoundingBoxJson)
        {
            if (string.IsNullOrEmpty(projectId)) return;
            StartCoroutine(CropRoutine(cropBoundingBoxJson));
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

        private IEnumerator CalibrationRoutine(float scaleFactor)
        {
            string url = backend.TrimEnd('/') + "/api/v1/projects/" + UnityWebRequest.EscapeURL(projectId) + "/calibrate";
            string payload = "{\"expected_revision\":" + expectedRevision + ",\"scale_mm_per_source_unit\":" + scaleFactor.ToString(System.Globalization.CultureInfo.InvariantCulture) + ",\"user_confirmed\":true}";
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
                    LastStatus = "Calibration applied: scale " + scaleFactor.ToString("F4");
                }
            }
        }
    }
}
