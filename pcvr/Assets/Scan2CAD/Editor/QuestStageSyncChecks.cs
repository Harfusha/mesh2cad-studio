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
        private static bool clicked;
        private static double nextRead;
        private static UnityWebRequest? reading;

        static QuestStageSyncChecks()
        {
            if (SessionState.GetBool(Pending, false)) EditorApplication.update += Check;
        }

        public static void Run()
        {
            EditorSceneManager.OpenScene("Assets/Scenes/Scan2CADQuestPCVR.unity");
            SessionState.SetFloat(Deadline, (float)EditorApplication.timeSinceStartup + 60f);
            SessionState.SetBool(Pending, true);
            EditorApplication.update += Check;
            EditorApplication.isPlaying = true;
        }

        private static void Check()
        {
            try
            {
                if (EditorApplication.timeSinceStartup > SessionState.GetFloat(Deadline, 0f))
                    throw new InvalidOperationException(clicked
                        ? "HUD action did not persist the Prepare stage through the PCVR API."
                        : "The synthetic project did not expose the Prepare scan HUD button.");
                if (!EditorApplication.isPlaying) return;

                if (!clicked)
                {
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
