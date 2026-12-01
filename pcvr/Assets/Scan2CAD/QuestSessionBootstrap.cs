// PCVR session bootstrap from local Windows process environment.
// Keeps the bearer secret OUT of serialized Unity scenes and Git repository.
using System;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    public sealed class QuestSessionBootstrap : MonoBehaviour
    {
        [SerializeField] private QuestCaptureBridge capture;

        private void Start()
        {
            var pid = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_PROJECT");
            var aid = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_ASSET");
            var token = Environment.GetEnvironmentVariable("SCAN2CAD_SESSION_TOKEN");
            var rawRevision = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_REVISION");
            if (capture == null)
            {
                Debug.LogError("Scan2CAD PCVR: missing capture bridge");
                return;
            }
            if (string.IsNullOrEmpty(token))
            {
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
                }
            }
            catch (Exception error)
            {
                Debug.LogError("Scan2CAD PCVR bootstrap failed: " + error.GetType().Name);
            }
        }
    }
}
