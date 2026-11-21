// Minimal cockpit in passthrough: physical environment stays visible.
// The panel is head-locked at the edge of the field of view, not a VR room.
using UnityEngine;
using UnityEngine.UI;

namespace Scan2CAD.PCVR
{
    public sealed class QuestCaptureHud : MonoBehaviour
    {
        [SerializeField] private QuestRealtimeStreamer realtime;
        [SerializeField] private QuestCaptureBridge capture;
        [SerializeField] private QuestSourceScanOverlay sourceOverlay;
        [SerializeField] private QuestSessionBootstrap session;
        [SerializeField] private Text title;
        [SerializeField] private Text status;
        [SerializeField] private Text advice;
        [SerializeField] private GameObject panel;
        [SerializeField] private float updateInterval = 0.2f;

        private float nextUpdate;
        private bool hidden;

        private void Update()
        {
            // Controllers are available even when UI ray interaction isn't configured.
            if (OVRInput.GetDown(OVRInput.Button.Three)) StartLive();
            if (OVRInput.GetDown(OVRInput.Button.Four)) FinishLive();
            if (OVRInput.GetDown(OVRInput.Button.Start)) TogglePanel();
            if (Time.unscaledTime < nextUpdate) return;
            nextUpdate = Time.unscaledTime + updateInterval;
            if (title != null) title.text = "Scan2CAD | QUEST PCVR";
            if (status != null)
            {
                status.text = realtime != null
                    ? (realtime.IsConnected ? "LIVE  " : "READY  ") + realtime.LastStatus +
                      "\nStereo points: " + realtime.LivePoints.ToString("N0")
                    : "Capture service not connected";
            }
            if (advice != null)
            {
                advice.text = "A: Capture stereo pair\nX: Start live  |  Y: Finish\n" +
                              "Joysticks: Align scan  |  Menu: Hide panel\n" +
                              "Colored dots are NOT verified geometry.";
                if (capture != null && !string.IsNullOrEmpty(capture.LastStatus) &&
                    !capture.LastStatus.StartsWith("Captured"))
                    advice.text += "\n" + capture.LastStatus;
            }
        }

        public void StartLive() => realtime?.StartRealtime();
        public void CaptureKeyframe() => realtime?.CaptureKeyframe();
        public void FinishLive() => realtime?.FinishRealtime();
        public void ReloadSource() => sourceOverlay?.LoadOriginalScan();

        public void TogglePanel()
        {
            hidden = !hidden;
            if (panel != null) panel.SetActive(!hidden);
        }
    }
}
