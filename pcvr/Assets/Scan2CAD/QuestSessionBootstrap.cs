// PCVR session bootstrap from local Windows process environment.
// Keeps the bearer secret OUT of serialized Unity scenes and Git repository.
#nullable enable
using System;
using System.Globalization;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    public sealed class QuestSessionBootstrap : MonoBehaviour
    {
        [SerializeField] private QuestCaptureBridge? capture = null;

        private void Start()
        {
            var bridge = capture;
            var pid = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_PROJECT");
            var aid = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_ASSET");
            var cid = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_CANDIDATE");
            var token = Environment.GetEnvironmentVariable("SCAN2CAD_SESSION_TOKEN");
            var rawRevision = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_REVISION");
            if (bridge == null)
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
                bridge.ConfigureConnection(token);
                // All project/source variables are OPTIONAL when the headset
                // includes QuestVrWorkspace: project selection occurs in VR.
                if (pid is not { } project || !IsPcvrIdentifier(project, "project-") ||
                    !int.TryParse(rawRevision, NumberStyles.None, CultureInfo.InvariantCulture, out int revision)) return;
                if (aid is { } asset && cid is null && IsPcvrIdentifier(asset, "asset-"))
                {
                    bridge.SelectProject(project, revision);
                    bridge.SelectCaptureSource(asset, revision);
                }
                else if (cid is { } candidate && aid is null && IsPcvrIdentifier(candidate, "cad-"))
                {
                    bridge.SelectProject(project, revision);
                    bridge.DesktopCandidateId = candidate;
                }
            }
            catch (Exception error)
            {
                Debug.LogError("Scan2CAD PCVR bootstrap failed: " + error.GetType().Name);
            }
        }

        internal static bool IsPcvrIdentifier(string? value, string prefix)
        {
            if (value is null || value.Length != prefix.Length + 24 ||
                !value.StartsWith(prefix, StringComparison.Ordinal)) return false;

            for (var index = prefix.Length; index < value.Length; index++)
            {
                var character = value[index];
                if (!(character >= '0' && character <= '9') && !(character >= 'a' && character <= 'f'))
                    return false;
            }
            return true;
        }
    }
}
