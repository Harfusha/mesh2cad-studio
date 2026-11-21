// PCVR session bootstrap from local Windows process environment.
// Keeps the bearer secret OUT of serialized Unity scenes and Git repository.
using System;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    public sealed class QuestSessionBootstrap : MonoBehaviour
    {
        [SerializeField] private QuestCaptureBridge capture;
        [SerializeField] private QuestRealtimeStreamer realtime;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private QuestSourceScanOverlay sourceOverlay;
        [SerializeField] private bool autoStart = true;
        public string LastStatus { get; private set; } = "Not initialized";

        private void Start()
        {
            if (!autoStart) return;
            var pid = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_PROJECT");
            var aid = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_ASSET");
            var token = Environment.GetEnvironmentVariable("SCAN2CAD_SESSION_TOKEN");
            var rawRevision = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_REVISION");
            if (capture == null || string.IsNullOrEmpty(token))
            {
                LastStatus = "Set SCAN2CAD_SESSION_TOKEN to pair with local Scan2CAD";
                Debug.LogWarning("Scan2CAD PCVR: missing backend secret");
                return;
            }
            try
            {
                capture.ConfigureConnection(token);
                // All project/source variables are OPTIONAL when the headset
                // includes QuestVrWorkspace: project selection occurs in VR.
                if (!string.IsNullOrEmpty(pid) && !string.IsNullOrEmpty(aid) &&
                    int.TryParse(rawRevision, out int revision))
                {
                    capture.SelectProject(pid, revision);
                    capture.SelectCaptureSource(aid, revision);
                    LastStatus = "Selected configured project and source";
                }
                else
                {
                    LastStatus = "Choose project and source in VR";
                }
                if (workspace == null && !string.IsNullOrEmpty(capture.ScanAssetId))
                {
                    // Legacy capture-only mode. Do not start camera streaming
                    // behind the user's back in the new inspection workspace.
                    if (sourceOverlay != null) sourceOverlay.LoadOriginalScan();
                    realtime?.StartRealtime();
                }
            }
            catch (Exception error)
            {
                LastStatus = "VR bootstrap failed: " + error.GetType().Name;
                Debug.LogError("Scan2CAD PCVR bootstrap: " + LastStatus);
            }
        }

        public void Finish() => realtime?.FinishRealtime();
    }
}
