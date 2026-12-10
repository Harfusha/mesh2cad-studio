#nullable enable
using System;
using Scan2CAD.PCVR;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;

namespace Scan2CAD.EditorTools
{
    [InitializeOnLoad]
    public static class QuestStageSyncChecks
    {
        private const string Pending = "Scan2CAD.StageSyncChecks.Pending";
        private const string Deadline = "Scan2CAD.StageSyncChecks.Deadline";
        private const string DesktopRoundTrip = "Scan2CAD.StageSyncChecks.DesktopRoundTrip";
        private const string DesktopModel = "Scan2CAD.StageSyncChecks.DesktopModel";
        private static bool sawClean;
        private static bool clicked;
        private static double nextRead;
        private static UnityWebRequest? reading;

        static QuestStageSyncChecks()
        {
            if (SessionState.GetBool(Pending, false)) EditorApplication.update += Check;
        }

        public static void Run() => Start(desktopRoundTrip: false);

        public static void RunDesktopRoundTrip() => Start(desktopRoundTrip: true);

        public static void RunDesktopModelHandoff()
        {
            string? model = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_CANDIDATE");
            if (string.IsNullOrEmpty(model)) throw new InvalidOperationException("The desktop model is required.");
            SessionState.SetString(DesktopModel, model);
            Start(desktopRoundTrip: false);
        }

        private static void Start(bool desktopRoundTrip)
        {
            EditorSceneManager.OpenScene("Assets/Scenes/Scan2CADQuestPCVR.unity");
            SessionState.SetFloat(Deadline, (float)EditorApplication.timeSinceStartup + 60f);
            SessionState.SetBool(Pending, true);
            SessionState.SetBool(DesktopRoundTrip, desktopRoundTrip);
            EditorApplication.update += Check;
            EditorApplication.isPlaying = true;
        }

        private static void Check()
        {
            try
            {
                string desktopModel = SessionState.GetString(DesktopModel, "");
                if (EditorApplication.timeSinceStartup > SessionState.GetFloat(Deadline, 0f))
                {
                    if (!string.IsNullOrEmpty(desktopModel))
                        throw new InvalidOperationException("PCVR did not restore the desktop CAD model preview.");
                    throw new InvalidOperationException(clicked
                        ? "HUD action did not persist the Prepare stage through the PCVR API."
                        : "The synthetic project did not expose the Prepare scan HUD button.");
                }
                if (!EditorApplication.isPlaying) return;
                if (!string.IsNullOrEmpty(desktopModel))
                {
                    var workspace = UnityEngine.Object.FindAnyObjectByType<QuestVrWorkspace>();
                    if (workspace != null && workspace.SelectedCandidateId == desktopModel && workspace.HasSelectedPreview)
                    {
                        Debug.Log("PCVR restored the desktop CAD model and preview");
                        Exit(0);
                    }
                    return;
                }

                if (!clicked)
                {
                    if (SessionState.GetBool(DesktopRoundTrip, false))
                    {
                        var orchestrator = UnityEngine.Object.FindAnyObjectByType<QuestStudioOrchestrator>();
                        if (orchestrator == null) return;
                        if (!sawClean)
                        {
                            if (orchestrator.CurrentStage != QuestStudioOrchestrator.StudioStage.Clean) return;
                            sawClean = true;
                            Debug.Log("PCVR observed the initial Prepare stage");
                        }
                        if (orchestrator.CurrentStage != QuestStudioOrchestrator.StudioStage.Scan) return;
                    }

                    var hud = UnityEngine.Object.FindAnyObjectByType<QuestCaptureHud>();
                    if (hud == null) return;
                    foreach (var button in hud.GetComponentsInChildren<Button>())
                    {
                        if (!button.IsInteractable() ||
                            button.GetComponentInChildren<Text>()?.text != QuestUiText.T("prepare_scan_action")) continue;
                        button.onClick.Invoke();
                        clicked = true;
                        break;
                    }
                    return;
                }

                if (reading is { } request)
                {
                    if (!request.isDone) return;
                    using (request)
                    {
                        reading = null;
                        if (request.result == UnityWebRequest.Result.Success)
                        {
                            var snapshot = JsonUtility.FromJson<StageSnapshot>(request.downloadHandler.text);
                            if (snapshot?.stage == "clean" && snapshot.source == "pcvr")
                            {
                                Debug.Log("PCVR HUD stage write verified");
                                Exit(0);
                                return;
                            }
                        }
                    }
                }

                if (EditorApplication.timeSinceStartup < nextRead) return;
                nextRead = EditorApplication.timeSinceStartup + 1.0;
                var bridge = UnityEngine.Object.FindAnyObjectByType<QuestCaptureBridge>();
                if (bridge == null || string.IsNullOrEmpty(bridge.ProjectId)) return;
                reading = UnityWebRequest.Get(bridge.LoopbackBackend.TrimEnd('/') + "/api/v1/projects/" +
                    UnityWebRequest.EscapeURL(bridge.ProjectId) + "/studio/stage");
                reading.SetRequestHeader("Authorization", "Bearer " + bridge.BearerToken);
                reading.timeout = 5;
                reading.SendWebRequest();
            }
            catch (Exception exception)
            {
                Debug.LogException(exception);
                Exit(1);
            }
        }

        private static void Exit(int code)
        {
            reading?.Dispose();
            reading = null;
            SessionState.EraseBool(Pending);
            SessionState.EraseBool(DesktopRoundTrip);
            SessionState.EraseString(DesktopModel);
            SessionState.EraseFloat(Deadline);
            EditorApplication.update -= Check;
            EditorApplication.Exit(code);
        }

        [Serializable]
        private sealed class StageSnapshot
        {
            public string? stage = null;
            public string? source = null;
        }
    }
}
