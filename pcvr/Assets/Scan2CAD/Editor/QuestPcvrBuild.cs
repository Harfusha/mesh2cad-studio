// Reproducible Windows PCVR build entry point (Unity 6 + Meta XR SDK).
// Must run on a real Unity editor installation. A successful compiler/build
// does NOT certify headset camera access or 3D scanning accuracy.
#if UNITY_EDITOR
using System;
using System.IO;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEditor.XR.Management;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Scan2CAD.EditorTools
{
    public static class QuestPcvrBuild
    {
        private const string ScenePath = "Assets/Scenes/Scan2CADQuestPCVR.unity";
        private const string OutputPath = "Builds/Scan2CAD-PCVR.exe";

        [MenuItem("Scan2CAD/Validate Quest PCVR Project")]
        public static void Validate()
        {
            string failure = Check();
            if (failure != null)
                throw new InvalidOperationException("Scan2CAD PCVR preflight: " + failure);
            Debug.Log("Scan2CAD PCVR source/scene preflight passed. " +
                "This does not replace Quest/Link hardware validation.");
        }

        private static string Check()
        {
            if (AssetDatabase.LoadAssetAtPath<SceneAsset>(ScenePath) == null)
                return "Scene missing. Run Scan2CAD > Generate Quest PCVR Passthrough Scene.";
            if (AssetDatabase.FindAssets("OVRCameraRig t:Prefab").Length == 0)
                return "Meta XR Core SDK OVRCameraRig prefab missing.";
            // Actually inspect the generated scene. A package type existing
            // somewhere in the editor does not prove both camera components
            // were included in the PCVR scene.
            Scene inspection = EditorSceneManager.OpenScene(
                ScenePath, OpenSceneMode.Additive);
            try
            {
                bool hasRig = false, hasPassthrough = false;
                bool hasLeft = false, hasRight = false;
                bool hasWorkspace = false, hasViewport = false;
                bool hasHud = false, hasPointer = false;
                foreach (var root in inspection.GetRootGameObjects())
                {
                    hasRig |= root.GetComponentInChildren<OVRManager>(true) != null;
                    var layer = root.GetComponentInChildren<OVRPassthroughLayer>(true);
                    if (layer != null && layer.overlayType == OVROverlay.OverlayType.Underlay)
                        hasPassthrough = true;
                    foreach (var camera in root.GetComponentsInChildren<Meta.XR.PassthroughCameraAccess>(true))
                    {
                        hasLeft |= camera.CameraPosition ==
                            Meta.XR.PassthroughCameraAccess.CameraPositionType.Left;
                        hasRight |= camera.CameraPosition ==
                            Meta.XR.PassthroughCameraAccess.CameraPositionType.Right;
                    }
                    hasWorkspace |= root.GetComponentInChildren<Scan2CAD.PCVR.QuestVrWorkspace>(true) != null;
                    hasViewport |= root.GetComponentInChildren<Scan2CAD.PCVR.QuestVrModelViewport>(true) != null;
                    hasHud |= root.GetComponentInChildren<Scan2CAD.PCVR.QuestCaptureHud>(true) != null;
                    hasPointer |= root.GetComponentInChildren<Scan2CAD.PCVR.QuestVrHudPointer>(true) != null;
                }
                if (!hasRig || !hasPassthrough || !hasLeft || !hasRight ||
                    !hasWorkspace || !hasViewport || !hasHud || !hasPointer)
                    return "Generated scene is missing Meta passthrough, both cameras or VR workspace/UI.";
            }
            finally
            {
                EditorSceneManager.CloseScene(inspection, true);
            }
            var xrSettings = XRGeneralSettingsPerBuildTarget
                .XRGeneralSettingsForBuildTarget(BuildTargetGroup.Standalone);
            if (xrSettings == null || xrSettings.Manager == null ||
                xrSettings.Manager.activeLoaders == null ||
                xrSettings.Manager.activeLoaders.Count == 0)
                return "Windows XR loader is not enabled. In Project Settings > XR Plug-in Management > PC Standalone, enable OpenXR.";
            bool hasOpenXR = false;
            foreach (var loader in xrSettings.Manager.activeLoaders)
                if (loader != null && loader.GetType().Name.IndexOf(
                        "OpenXR", StringComparison.OrdinalIgnoreCase) >= 0)
                    hasOpenXR = true;
            if (!hasOpenXR)
                return "No active OpenXR loader for Windows Standalone PCVR. Configure XR Plug-in Management before building.";

            var scenes = EditorBuildSettings.scenes;
            bool included = false;
            foreach (var scene in scenes)
                if (scene.path == ScenePath && scene.enabled)
                    included = true;
            if (!included)
                return "Generated PCVR scene is not enabled in Build Settings.";
            return null;
        }

        [MenuItem("Scan2CAD/Build Windows PCVR Companion")]
        public static void BuildWindows()
        {
            Validate();
            if (EditorApplication.isPlaying)
                throw new InvalidOperationException("Stop Play mode before building PCVR.");
            var options = new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = OutputPath,
                target = BuildTarget.StandaloneWindows64,
                options = BuildOptions.None,
            };
            Directory.CreateDirectory("Builds");
            Debug.Log("Building Scan2CAD Windows PCVR companion...");
            BuildReport report = BuildPipeline.BuildPlayer(options);
            if (report.summary.result != UnityEditor.Build.Reporting.BuildResult.Succeeded)
                throw new InvalidOperationException(
                    "Scan2CAD PCVR build failed: " + report.summary.result +
                    ", errors: " + report.summary.totalErrors);
            Debug.Log("Scan2CAD PCVR build finished at " + OutputPath +
                ". Camera permissions and stereo metrology require Quest 3 testing.");
        }
    }
}
#endif
