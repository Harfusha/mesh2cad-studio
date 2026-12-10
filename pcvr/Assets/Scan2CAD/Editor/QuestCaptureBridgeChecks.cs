#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using Scan2CAD.PCVR;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Scan2CAD.EditorTools
{
    [InitializeOnLoad]
    public static class QuestCaptureBridgeChecks
    {
        private const string Pending = "Scan2CAD.CaptureBridgeChecks.Pending";
        private const string Deadline = "Scan2CAD.CaptureBridgeChecks.Deadline";
        private const string ProjectId = "project-000000000000000000000001";
        private const string AssetId = "asset-000000000000000000000001";
        private const string Original = "Previously verified STEP";
        private const string Replacement = "ISO-10303-21; Synthetic STEP fixture";
        private static readonly List<string> failures = new List<string>();
        private static QuestCaptureBridge? bridge;
        private static string candidate = "";
        private static string finalPath = "";
        private static string pendingPattern = "";
        private static int phase;
        private static bool exportedFileOwned;

        static QuestCaptureBridgeChecks()
        {
            if (SessionState.GetBool(Pending, false)) EditorApplication.update += Check;
        }

        public static void Run()
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            SessionState.SetFloat(Deadline, (float)EditorApplication.timeSinceStartup + 45f);
            SessionState.SetBool(Pending, true);
            EditorApplication.update += Check;
            EditorApplication.isPlaying = true;
        }

        private static void Check()
        {
            try
            {
                if (EditorApplication.timeSinceStartup >= SessionState.GetFloat(Deadline, 0f))
                    throw new InvalidOperationException("Capture check timed out in phase " + phase + ".");
                if (!EditorApplication.isPlaying) return;

                if (phase == 0)
                {
                    var host = new GameObject("PCVR capture bridge regression");
                    bridge = host.AddComponent<QuestCaptureBridge>();
                    var endpoint = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_SERVER");
                    var token = Environment.GetEnvironmentVariable("SCAN2CAD_SESSION_TOKEN");
                    if (string.IsNullOrEmpty(endpoint) || string.IsNullOrEmpty(token))
                        throw new InvalidOperationException("Start the loopback capture fixture first.");
                    bridge.ConfigureConnection(token);
                    try
                    {
                        foreach (var (attemptedEndpoint, attemptedToken) in new[]
                        {
                            ("http://127.0.0.1:1", "short"),
                            ("http://example.invalid:1", token + "-replacement"),
                        })
                        {
                            Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_SERVER", attemptedEndpoint);
                            try
                            {
                                bridge.ConfigureConnection(attemptedToken);
                                Expect(false, "Invalid connection was accepted.");
                            }
                            catch (InvalidOperationException)
                            {
                                Expect(bridge.BearerToken == token && bridge.LoopbackBackend == endpoint,
                                    "Rejected connection altered the active endpoint or token.");
                            }
                        }
                    }
                    finally
                    {
                        Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_SERVER", endpoint);
                    }
                    bridge.Configure(ProjectId, AssetId, 3, token);
                    bridge.CaptureStereoPair();
                    Expect(bridge.FrameCount == 0 && bridge.CameraStatus == "Stereo cameras not configured",
                        "Unwired cameras should report missing frames.");
                    candidate = "cad-" + Guid.NewGuid().ToString("N").Substring(0, 24);
                    string directory = Path.Combine(Application.persistentDataPath, "exports");
                    Directory.CreateDirectory(directory);
                    finalPath = Path.Combine(directory, candidate + ".step");
                    pendingPattern = candidate + ".step.*.partial";
                    using (var stream = new FileStream(finalPath, FileMode.CreateNew, FileAccess.Write))
                    using (var writer = new StreamWriter(stream))
                        writer.Write(Original);
                    exportedFileOwned = true;
                    bridge.TriggerExport("STEP", candidate);
                    phase = 1;
                    return;
                }

                if (bridge == null) throw new InvalidOperationException("The capture fixture was destroyed.");
                if (phase <= 3 && bridge.IsGuidedOperationRunning) return;
                switch (phase)
                {
                    case 1:
                        Expect(File.Exists(finalPath) && File.ReadAllText(finalPath) == Original,
                            "HTTP failure erased the last verified export.");
                        File.WriteAllText(finalPath, Original);
                        bridge.TriggerExport("STEP", candidate);
                        phase = 2;
                        return;
                    case 2:
                        Expect(File.Exists(finalPath) && File.ReadAllText(finalPath) == Original,
                            "Checksum failure erased the last verified export.");
                        File.WriteAllText(finalPath, Original);
                        bridge.TriggerExport("STEP", candidate);
                        phase = 3;
                        return;
                    case 3:
                        Expect(File.Exists(finalPath) && File.ReadAllText(finalPath) == Replacement,
                            "Verified retry did not publish the new export.");
                        Expect(Directory.GetFiles(Path.GetDirectoryName(finalPath) ?? "", pendingPattern).Length == 0,
                            "Export left a partial file.");
                        bridge.ProposeDirectParameterChange(candidate, "hole", "hole_diameter", 1f);
                        phase = 4;
                        return;
                    case 4:
                        if (bridge.IsGuidedOperationRunning) return;
                        Expect(!bridge.HasPendingReview, "Malformed parameter response created a review.");
                        bridge.ProposeDirectParameterChange(candidate, "hole", "hole_diameter", 1f);
                        phase = 5;
                        return;
                    case 5:
                        if (bridge.IsGuidedOperationRunning) return;
                        Expect(bridge.LastStatus == "Parameter proposal failed: HTTP 409",
                            "Parameter edits did not recover after malformed JSON.");
                        if (failures.Count == 0) Debug.Log("PCVR capture bridge checks passed");
                        Exit(failures.Count == 0 ? 0 : 1);
                        return;
                }
            }
            catch (Exception exception)
            {
                Debug.LogException(exception);
                Exit(1);
            }
        }

        private static void Expect(bool condition, string message)
        {
            if (!condition) failures.Add(message);
        }

        private static void Exit(int code)
        {
            EditorApplication.update -= Check;
            SessionState.EraseBool(Pending);
            SessionState.EraseFloat(Deadline);
            foreach (string failure in failures) Debug.LogError(failure);
            if (exportedFileOwned) File.Delete(finalPath);
            if (bridge != null) UnityEngine.Object.Destroy(bridge.gameObject);
            EditorApplication.Exit(code);
        }
    }
}
