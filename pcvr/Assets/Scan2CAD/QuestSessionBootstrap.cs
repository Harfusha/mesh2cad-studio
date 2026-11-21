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
            if (capture == null || realtime == null || string.IsNullOrEmpty(pid) ||
                string.IsNullOrEmpty(aid) || string.IsNullOrEmpty(token) ||
                !int.TryParse(rawRevision, out int revision))
            {
                LastStatus = "Set SCAN2CAD_PCVR_PROJECT, ASSET, REVISION and SESSION_TOKEN";
                Debug.LogWarning("Scan2CAD PCVR: missing session configuration");
                return;
            }
            capture.Configure(pid, aid, revision, token);
            LastStatus = "Session configured";
            if (workspace == null)
            {
                // Legacy capture-only mode. VR workspace starts in inspection
                // and must not begin camera recording behind the user's back.
                if (sourceOverlay != null) sourceOverlay.LoadOriginalScan();
                realtime.StartRealtime();
            }
        }

        public void Finish() => realtime?.FinishRealtime();
    }
}
