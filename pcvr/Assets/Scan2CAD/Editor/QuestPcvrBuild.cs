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
using UnityEditor.XR.Management.Metadata;
using UnityEngine;
using UnityEngine.SceneManagement;
using UnityEngine.XR.Management;

namespace Scan2CAD.EditorTools
{
    public static class QuestPcvrBuild
    {
        private const string ScenePath = "Assets/Scenes/Scan2CADQuestPCVR.unity";
        private const string DistributionRelativePath = "dist/pcvr/Scan2CAD_VR.exe";
        private const string CompanyName = "Scan2CAD Studio";
        private const string ProductName = "Scan2CAD VR";
        private const string OpenXRLoaderType = "UnityEngine.XR.OpenXR.OpenXRLoader";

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
                    hasPassthrough |= layer != null;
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
                {
                    var missing = new System.Collections.Generic.List<string>();
                    if (!hasRig) missing.Add("OVRManager");
                    if (!hasPassthrough) missing.Add("OVRPassthroughLayer");
                    if (!hasLeft) missing.Add("left PassthroughCameraAccess");
                    if (!hasRight) missing.Add("right PassthroughCameraAccess");
                    if (!hasWorkspace) missing.Add("QuestVrWorkspace");
                    if (!hasViewport) missing.Add("QuestVrModelViewport");
                    if (!hasHud) missing.Add("QuestCaptureHud");
                    if (!hasPointer) missing.Add("QuestVrHudPointer");
                    return "Generated scene is missing: " + string.Join(", ", missing) + ".";
                }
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

        private static void EnsureWindowsOpenXR()
        {
            XRGeneralSettingsPerBuildTarget store = null;
            string[] storeIds = AssetDatabase.FindAssets("t:XRGeneralSettingsPerBuildTarget");
            if (storeIds.Length > 0)
            {
                string storePath = AssetDatabase.GUIDToAssetPath(storeIds[0]);
                store = AssetDatabase.LoadAssetAtPath<XRGeneralSettingsPerBuildTarget>(storePath);
            }
            if (store == null)
            {
                const string settingsDirectory = "Assets/XR/Settings";
                Directory.CreateDirectory(settingsDirectory);
                store = ScriptableObject.CreateInstance<XRGeneralSettingsPerBuildTarget>();
                AssetDatabase.CreateAsset(
                    store, settingsDirectory + "/XRGeneralSettingsPerBuildTarget.asset");
            }

            EditorBuildSettings.AddConfigObject(XRGeneralSettings.k_SettingsKey, store, true);
            if (!store.HasSettingsForBuildTarget(BuildTargetGroup.Standalone))
                store.CreateDefaultSettingsForBuildTarget(BuildTargetGroup.Standalone);
            if (!store.HasManagerSettingsForBuildTarget(BuildTargetGroup.Standalone))
                store.CreateDefaultManagerSettingsForBuildTarget(BuildTargetGroup.Standalone);

            XRGeneralSettings settings = store.SettingsForBuildTarget(BuildTargetGroup.Standalone);
            XRManagerSettings manager = settings != null ? settings.Manager : null;
            if (manager == null)
                throw new InvalidOperationException("Could not create Windows XR manager settings.");
            if (!XRPackageMetadataStore.IsLoaderAssigned(
                    OpenXRLoaderType, BuildTargetGroup.Standalone) &&
                !XRPackageMetadataStore.AssignLoader(
                    manager, OpenXRLoaderType, BuildTargetGroup.Standalone))
                throw new InvalidOperationException("Could not enable the Windows OpenXR loader.");

            manager.automaticLoading = true;
            manager.automaticRunning = true;
            EditorUtility.SetDirty(manager);
            EditorUtility.SetDirty(settings);
            EditorUtility.SetDirty(store);
            AssetDatabase.SaveAssets();
        }

        [MenuItem("Scan2CAD/Build Windows PCVR Companion")]
        public static void BuildWindows()
        {
            BuildWindowsCore(configureProject: true);
        }

        public static void BuildWindowsFromSource()
        {
            BuildWindowsCore(configureProject: false);
        }

        private static void BuildWindowsCore(bool configureProject)
        {
            if (EditorApplication.isPlaying)
                throw new InvalidOperationException("Stop Play mode before building PCVR.");
            string buildId = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_BUILD_ID");
            Guid parsedBuildId = Guid.Empty;
            if (buildId != null &&
                (buildId.Length != 32 || !Guid.TryParseExact(buildId, "N", out parsedBuildId)))
                throw new InvalidOperationException(
                    "SCAN2CAD_PCVR_BUILD_ID must be a 32-character hexadecimal GUID in N format.");
            if (configureProject)
                EnsureWindowsOpenXR();
            Validate();

            string version = Environment.GetEnvironmentVariable("SCAN2CAD_PCVR_VERSION");
            if (string.IsNullOrWhiteSpace(version))
                throw new InvalidOperationException(
                    "SCAN2CAD_PCVR_VERSION must be set from the repository version before building.");
            if (!configureProject)
                ValidateCurrentProjectSettings(version);

            string projectRoot = Directory.GetParent(Application.dataPath).FullName;
            string repositoryRoot = Directory.GetParent(projectRoot).FullName;
            string distributionRelativePath = DistributionRelativePath;
            if (buildId != null)
            {
                distributionRelativePath = "dist/.pcvr-build-" +
                    parsedBuildId.ToString("N") + "/Scan2CAD_VR.exe";
            }
            string outputPath = Path.GetFullPath(Path.Combine(
                repositoryRoot,
                distributionRelativePath.Replace('/', Path.DirectorySeparatorChar)));
            Directory.CreateDirectory(Path.GetDirectoryName(outputPath));
            var options = new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = outputPath,
                target = BuildTarget.StandaloneWindows64,
                options = BuildOptions.None,
            };
            Debug.Log("Building Scan2CAD Windows PCVR companion...");
            string previousCompany = PlayerSettings.companyName;
            string previousProduct = PlayerSettings.productName;
            string previousVersion = PlayerSettings.bundleVersion;
            BuildReport report;
            try
            {
                if (configureProject && previousCompany != CompanyName) PlayerSettings.companyName = CompanyName;
                if (configureProject && previousProduct != ProductName) PlayerSettings.productName = ProductName;
                if (configureProject && previousVersion != version) PlayerSettings.bundleVersion = version;
                report = BuildPipeline.BuildPlayer(options);
            }
            finally
            {
                if (configureProject && PlayerSettings.companyName != previousCompany) PlayerSettings.companyName = previousCompany;
                if (configureProject && PlayerSettings.productName != previousProduct) PlayerSettings.productName = previousProduct;
                if (configureProject && PlayerSettings.bundleVersion != previousVersion) PlayerSettings.bundleVersion = previousVersion;
            }
            if (report.summary.result != UnityEditor.Build.Reporting.BuildResult.Succeeded)
                throw new InvalidOperationException(
                    "Scan2CAD PCVR build failed: " + report.summary.result +
                    ", errors: " + report.summary.totalErrors);
            Debug.Log("Scan2CAD PCVR build finished at " + outputPath +
                ". Camera permissions and stereo metrology require Quest 3 testing.");
        }

        private static void ValidateCurrentProjectSettings(string version)
        {
            if (PlayerSettings.companyName != CompanyName ||
                PlayerSettings.productName != ProductName ||
                PlayerSettings.bundleVersion != version)
                throw new InvalidOperationException(
                    "Committed PCVR PlayerSettings must already match the company, product and repository version.");

            var xrSettings = XRGeneralSettingsPerBuildTarget
                .XRGeneralSettingsForBuildTarget(BuildTargetGroup.Standalone);
            var manager = xrSettings != null ? xrSettings.Manager : null;
            if (xrSettings == null || !xrSettings.InitManagerOnStart ||
                manager == null || !manager.automaticLoading || !manager.automaticRunning)
                throw new InvalidOperationException(
                    "Committed Windows OpenXR settings must already enable manager startup, automatic loading and running.");
        }
    }
}
#endif
