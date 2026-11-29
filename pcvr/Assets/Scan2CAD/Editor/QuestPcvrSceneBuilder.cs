// Editor-only one-click PCVR scene generator. Uses Meta's OVRCameraRig prefab;
// never substitutes a fake tracking camera. Do not run without Meta XR SDK.
#if UNITY_EDITOR
using System;
using System.IO;
using Meta.XR;
using Scan2CAD.PCVR;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.Rendering;
using UnityEngine.UI;

namespace Scan2CAD.EditorTools
{
    public static class QuestPcvrSceneBuilder
    {
        private const string ScenePath = "Assets/Scenes/Scan2CADQuestPCVR.unity";

        [MenuItem("Scan2CAD/Generate Quest PCVR Passthrough Scene")]
        public static void Generate()
        {
            var rig = LocateRig();
            if (rig == null)
            {
                if (Application.isBatchMode)
                    throw new InvalidOperationException(
                        "Meta XR SDK / OVRCameraRig prefab is missing. Import the Meta XR Core SDK before running the PCVR build.");
                EditorUtility.DisplayDialog("Meta XR SDK missing",
                    "Import a Meta XR Core SDK with OVRCameraRig prefab before generating the scene. " +
                    "Meta Horizon Link camera access requires a modern compatible MRUK package.",
                    "OK");
                return;
            }

            var scene = EditorSceneManager.NewScene(
                NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var rigObject = (GameObject)PrefabUtility.InstantiatePrefab(rig);
            rigObject.name = "Meta OVRCameraRig (passthrough)";
            var cameraRig = rigObject.GetComponent<OVRCameraRig>();
            var manager = rigObject.GetComponent<OVRManager>();
            if (cameraRig == null || manager == null || cameraRig.centerEyeAnchor == null)
                throw new InvalidOperationException("OVRCameraRig prefab lacks the required Meta XR components");
            manager.isInsightPassthroughEnabled = true;
            // Meta XR serializes the Camera API startup permission toggle in
            // OVRManager. The exact private field name may vary by SDK version.
            var managerProperties = new SerializedObject(manager);
            var cursor = managerProperties.GetIterator();
            if (cursor.NextVisible(true))
            {
                do
                {
                    if (cursor.propertyType == SerializedPropertyType.Boolean &&
                        cursor.name.IndexOf("PassthroughCameraAccess",
                            StringComparison.OrdinalIgnoreCase) >= 0)
                        cursor.boolValue = true;
                } while (cursor.NextVisible(false));
                managerProperties.ApplyModifiedPropertiesWithoutUndo();
            }
            var passthrough = rigObject.GetComponent<OVRPassthroughLayer>();
            if (passthrough == null)
                passthrough = rigObject.AddComponent<OVRPassthroughLayer>();
            var eyeCamera = cameraRig.centerEyeAnchor.GetComponent<Camera>();
            if (eyeCamera != null)
            {
                eyeCamera.clearFlags = CameraClearFlags.SolidColor;
                eyeCamera.backgroundColor = Color.clear;
                eyeCamera.nearClipPlane = 0.05f;
            }

            var left = AddCamera("Quest left RGB", PassthroughCameraAccess.CameraPositionType.Left);
            var right = AddCamera("Quest right RGB", PassthroughCameraAccess.CameraPositionType.Right);

            var aligned = new GameObject("Physical part alignment (adjust to real object)");
            aligned.transform.position = new Vector3(0f, 1.1f, 0.55f);
            var tagAnchor = new GameObject("AprilTag anchor (calibrate manually; disabled by default)");
            tagAnchor.transform.position = aligned.transform.position;

            var guid = GameObject.CreatePrimitive(PrimitiveType.Sphere);
            guid.name = "Next best view target";
            guid.transform.localScale = Vector3.one * 0.015f;
            guid.SetActive(false);
            var renderer = guid.GetComponent<Renderer>();
            if (renderer != null) renderer.sharedMaterial = MakeMaterial("NextViewHint", new Color(1f, .65f, .05f));

            var host = new GameObject("Scan2CAD PCVR capture services");
            var bridge = host.AddComponent<QuestCaptureBridge>();
            var realtime = host.AddComponent<QuestRealtimeStreamer>();
            var overlay = host.AddComponent<QuestSourceScanOverlay>();
            var align = host.AddComponent<QuestAlignmentControls>();
            var marker = host.AddComponent<QuestMarkerConfig>();
            var bootstrap = host.AddComponent<QuestSessionBootstrap>();
            var viewport = host.AddComponent<QuestVrModelViewport>();
            var workspace = host.AddComponent<QuestVrWorkspace>();
            Assign(bridge, "left", left);
            Assign(bridge, "right", right);
            Assign(bridge, "alignedObject", aligned.transform);
            Assign(bridge, "nextViewMarker", guid.transform);

            Assign(realtime, "bridge", bridge);
            Assign(realtime, "alignedObject", aligned.transform);
            Assign(realtime, "guidanceMarker", guid.transform);
            Assign(realtime, "markerConfig", marker);
            Assign(realtime, "experimentalPointMaterial", MakeMaterial("ObservedStereo", new Color(.12f, 1f, .55f)));

            var inHand = host.AddComponent<QuestInHandCapture>();
            Assign(inHand, "targetObject", aligned.transform);
            Assign(inHand, "controllerTransform", cameraRig.rightHandAnchor != null ? cameraRig.rightHandAnchor : cameraRig.trackingSpace);
            Assign(realtime, "inHandCapture", inHand);

            Assign(overlay, "bridge", bridge);
            Assign(overlay, "alignedObject", aligned.transform);
            Assign(overlay, "originalScanMaterial", MakeMaterial("OriginalScan", new Color(.1f, .75f, 1f)));
            Assign(overlay, "possibleOpenEdgesMaterial", MakeMaterial("OpenEdgesWarning", new Color(1f, .2f, .17f)));
            Assign(align, "alignedObject", aligned.transform);
            Assign(align, "head", cameraRig.centerEyeAnchor);

            Assign(marker, "markerAnchor", tagAnchor.transform);
            Assign(marker, "scannedObject", aligned.transform);
            Assign(bootstrap, "capture", bridge);
            Assign(bridge, "sourceOverlay", overlay);
            Assign(bootstrap, "realtime", realtime);
            Assign(bootstrap, "sourceOverlay", overlay);
            Assign(bootstrap, "workspace", workspace);

            Assign(viewport, "head", cameraRig.centerEyeAnchor);
            Assign(viewport, "trackingSpace", cameraRig.trackingSpace);
            Assign(viewport, "sourceSurface", MakeMaterial("InspectSourceSurface", new Color(.12f, .77f, 1f, .9f)));
            Assign(viewport, "cadSurface", MakeMaterial("InspectCADSurface", new Color(.82f, .78f, .95f, 1f)));
            Assign(viewport, "sourcePoints", MakeMaterial("InspectSourcePoints", new Color(.11f, .85f, 1f)));

            Assign(workspace, "bridge", bridge);
            Assign(workspace, "viewport", viewport);
            Assign(workspace, "realtime", realtime);
            Assign(workspace, "physicalAlignment", align);
            Assign(workspace, "physicalSource", overlay);
            Assign(workspace, "physicalCaptureRoot", aligned.transform);

            // In-VR Undo, Feature lines & Direct modeling services
            var undo = host.AddComponent<QuestUndoManager>();
            Assign(undo, "workspace", workspace);
            Assign(bridge, "workspace", workspace);
            Assign(bridge, "undoManager", undo);
            var featureLines = host.AddComponent<QuestFeatureLineOverlay>();
            Assign(featureLines, "captureBridge", bridge);
            Assign(featureLines, "alignedObject", aligned.transform);
            Assign(featureLines, "featureLineMaterial", MakeMaterial("FeatureLineCrease", new Color(0f, 0.9f, 1f, 0.95f)));

            var modeler = host.AddComponent<QuestDirectModeler>();
            Assign(bridge, "directModeler", modeler);
            Assign(viewport, "directModeler", modeler);
            Assign(modeler, "workspace", workspace);
            Assign(modeler, "bridge", bridge);
            Assign(modeler, "rightHandAnchor", cameraRig.rightHandAnchor != null ? cameraRig.rightHandAnchor : cameraRig.trackingSpace);
            Assign(modeler, "leftHandAnchor", cameraRig.leftHandAnchor != null ? cameraRig.leftHandAnchor : cameraRig.trackingSpace);

            var tagless = host.AddComponent<QuestTaglessAnchor>();
            Assign(tagless, "targetModelTransform", aligned.transform);

            var occlusion = host.AddComponent<QuestPassthroughOcclusion>();
            Assign(occlusion, "passthroughLayer", passthrough);

            // In-VR Holographic Metrology & Studio Palette
            var studio = new GameObject("Scan2CAD in-VR Studio Tools");
            var caliper = studio.AddComponent<QuestVirtualCaliper>();
            Assign(caliper, "captureBridge", bridge);
            Assign(caliper, "workspace", workspace);
            Assign(caliper, "probeA", cameraRig.leftHandAnchor != null ? cameraRig.leftHandAnchor : cameraRig.trackingSpace);

            var radiusGauge = studio.AddComponent<QuestRadiusGauge>();
            Assign(radiusGauge, "probeTip", cameraRig.rightHandAnchor != null ? cameraRig.rightHandAnchor : cameraRig.trackingSpace);

            var cropBox = studio.AddComponent<Quest3DCropBox>();
            Assign(cropBox, "captureBridge", bridge);
            Assign(cropBox, "undoManager", undo);

            var pointBrush = studio.AddComponent<QuestPointBrush>();
            Assign(pointBrush, "scanOverlay", overlay);
            Assign(pointBrush, "undoManager", undo);
            Assign(pointBrush, "brushTipTransform", cameraRig.rightHandAnchor != null ? cameraRig.rightHandAnchor : cameraRig.trackingSpace);

            var heatmap = studio.AddComponent<QuestHeatmapViewer>();
            Assign(heatmap, "captureBridge", bridge);
            Assign(heatmap, "workspace", workspace);
            Assign(heatmap, "heatmapMaterial", MakeMaterial("HeatmapPointsMat", Color.white));
            Assign(heatmap, "controllerRayOrigin", cameraRig.rightHandAnchor != null ? cameraRig.rightHandAnchor : cameraRig.trackingSpace);
            var heatmapLegend = new GameObject("Unsigned heatmap legend");
            heatmapLegend.transform.SetParent(cameraRig.centerEyeAnchor, false);
            heatmapLegend.transform.localPosition = new Vector3(.35f, -.20f, .75f);
            Assign(heatmap, "colorbarRoot", heatmapLegend);
            Assign(heatmap, "colorbarTopText", WorldText(heatmapLegend.transform, "Maximum unsigned distance", 0f));
            Assign(heatmap, "colorbarNominalText", WorldText(heatmapLegend.transform, "Tolerance", -.035f));
            Assign(heatmap, "colorbarBottomText", WorldText(heatmapLegend.transform, "Nominal distance", -.07f));
            Assign(heatmap, "statsSummaryText", WorldText(heatmapLegend.transform, "Heatmap status", -.12f));
            Assign(heatmap, "probeTooltipText", WorldText(heatmapLegend.transform, "Heatmap probe", -.16f));

            var wristRoot = new GameObject("Holographic Wrist Menu Canvas",
                typeof(RectTransform), typeof(Canvas),
                typeof(CanvasScaler), typeof(GraphicRaycaster));
            wristRoot.transform.SetParent(studio.transform, false);
            var wristCanvas = wristRoot.GetComponent<Canvas>();
            wristCanvas.renderMode = RenderMode.WorldSpace;
            var wristRaycaster = wristRoot.GetComponent<GraphicRaycaster>();

            var wristMenu = studio.AddComponent<QuestWristMenu>();
            Assign(wristMenu, "workspace", workspace);
            Assign(wristMenu, "undoManager", undo);
            Assign(wristMenu, "centerEyeAnchor", cameraRig.centerEyeAnchor);
            Assign(wristMenu, "leftWristAnchor", cameraRig.leftHandAnchor != null ? cameraRig.leftHandAnchor : cameraRig.trackingSpace);
            Assign(wristMenu, "menuRoot", wristRoot);

            var orchestrator = studio.AddComponent<QuestStudioOrchestrator>();
            Assign(orchestrator, "realtimeStreamer", realtime);
            Assign(orchestrator, "inHandCapture", inHand);
            Assign(orchestrator, "sourceOverlay", overlay);
            Assign(orchestrator, "cropBox", cropBox);
            Assign(orchestrator, "pointBrush", pointBrush);
            Assign(orchestrator, "featureLines", featureLines);
            Assign(orchestrator, "directModeler", modeler);
            Assign(orchestrator, "heatmapViewer", heatmap);
            Assign(orchestrator, "caliper", caliper);
            Assign(orchestrator, "radiusGauge", radiusGauge);
            Assign(orchestrator, "undoManager", undo);
            Assign(orchestrator, "captureBridge", bridge);
            Assign(orchestrator, "workspace", workspace);
            Assign(orchestrator, "wristMenu", wristMenu);
            Assign(wristMenu, "orchestrator", orchestrator);

            var calibSettings = studio.AddComponent<QuestCalibrationSettings>();
            var jigGuide = studio.AddComponent<QuestJigCalibrationGuide>();
            Assign(jigGuide, "probeTip", cameraRig.rightHandAnchor != null ? cameraRig.rightHandAnchor : cameraRig.trackingSpace);
            Assign(jigGuide, "calibrationSettings", calibSettings);
            Assign(jigGuide, "jigRootAnchor", aligned.transform);

            // Editor mouse input for a world-space cockpit; VR buttons have
            // direct OVRInput bindings (X/A/Y/Menu), independent of UI raycasting.
            new GameObject("Scan2CAD UI EventSystem",
                typeof(EventSystem), typeof(StandaloneInputModule));
            BuildHud(cameraRig.centerEyeAnchor, cameraRig.trackingSpace,
                realtime, bridge, overlay, bootstrap, workspace, viewport,
                wristCanvas, wristRaycaster, orchestrator, calibSettings, jigGuide,
                pointBrush, modeler, heatmap);

            Directory.CreateDirectory("Assets/Scenes");
            EditorSceneManager.SaveScene(scene, ScenePath);
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            AssetDatabase.SaveAssets();
            if (Application.isBatchMode)
            {
                Debug.Log("Scan2CAD PCVR scene generated for Windows build: " + ScenePath);
                return;
            }
            EditorUtility.DisplayDialog("Scan2CAD PCVR scene generated",
                "Scene: " + ScenePath + "\n\n" +
                "Enable Meta Horizon Link Developer Runtime Features / Passthrough over Link. " +
                "Assign XR loader and enable Passthrough Camera API access in OVRManager. " +
                "Set Scan2CAD environment variables, then Play in Unity Editor with Quest 3 connected. " +
                "Manual alignment and real-device calibration remain required.",
                "OK");
        }

        private static GameObject LocateRig()
        {
            foreach (var guid in AssetDatabase.FindAssets("OVRCameraRig t:Prefab"))
            {
                var path = AssetDatabase.GUIDToAssetPath(guid);
                var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(path);
                if (prefab != null && prefab.GetComponent<OVRCameraRig>() != null)
                    return prefab;
            }
            return null;
        }

        private static PassthroughCameraAccess AddCamera(
            string name, PassthroughCameraAccess.CameraPositionType position)
        {
            var target = new GameObject(name);
            var camera = target.AddComponent<PassthroughCameraAccess>();
            camera.CameraPosition = position;
            camera.RequestedResolution = new Vector2Int(1280, 960);
            return camera;
        }

        private static Material MakeMaterial(string name, Color color)
        {
            var shader = Shader.Find(name == "VrHudPointerRay"
                ? "Sprites/Default"
                : name == "HeatmapPointsMat"
                    ? "Scan2CAD/PointCloud"
                : name.EndsWith("Surface", StringComparison.Ordinal)
                    ? "Scan2CAD/Surface" : "Scan2CAD/PointCloud");
            if (shader == null) shader = Shader.Find("Unlit/Color");
            if (shader == null) shader = Shader.Find("Sprites/Default");
            if (shader == null) throw new InvalidOperationException("Unity unlit shader unavailable");
            var mat = new Material(shader) { name = name, color = color };
            Directory.CreateDirectory("Assets/Scan2CAD/Generated");
            string path = "Assets/Scan2CAD/Generated/" + name + ".mat";
            var existing = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (existing != null)
            {
                UnityEngine.Object.DestroyImmediate(mat);
                return existing;
            }
            AssetDatabase.CreateAsset(mat, path);
            return mat;
        }

        private static TextMesh WorldText(Transform parent, string name, float y)
        {
            var node = new GameObject(name, typeof(TextMesh));
            node.transform.SetParent(parent, false);
            node.transform.localPosition = new Vector3(0f, y, 0f);
            var text = node.GetComponent<TextMesh>();
            text.anchor = TextAnchor.MiddleLeft;
            text.fontSize = 32;
            text.characterSize = .006f;
            text.color = Color.white;
            return text;
        }

        private static void Assign(UnityEngine.Object component, string field, UnityEngine.Object value)
        {
            var so = new SerializedObject(component);
            var prop = so.FindProperty(field);
            if (prop == null) throw new InvalidOperationException("Missing serialized field: " + field);
            prop.objectReferenceValue = value;
            so.ApplyModifiedPropertiesWithoutUndo();
        }

        private static void BuildHud(
            Transform head, Transform trackingSpace, QuestRealtimeStreamer realtime,
            QuestCaptureBridge capture, QuestSourceScanOverlay overlay,
            QuestSessionBootstrap bootstrap, QuestVrWorkspace workspace,
            QuestVrModelViewport viewport,
            Canvas wristCanvas, GraphicRaycaster wristRaycaster,
            QuestStudioOrchestrator orchestrator,
            QuestCalibrationSettings calibrationSettings,
            QuestJigCalibrationGuide jigGuide,
            QuestPointBrush pointBrush, QuestDirectModeler modeler,
            QuestHeatmapViewer heatmapViewer)
        {
            var canvasObject = new GameObject(
                "Scan2CAD passthrough HUD",
                typeof(RectTransform), typeof(Canvas),
                typeof(CanvasScaler), typeof(GraphicRaycaster));
            canvasObject.transform.SetParent(head, false);
            canvasObject.transform.localPosition = new Vector3(0, -.02f, .72f);
            canvasObject.transform.localRotation = Quaternion.identity;
            canvasObject.transform.localScale = Vector3.one * .00095f;
            var canvas = canvasObject.GetComponent<Canvas>();
            canvas.renderMode = RenderMode.WorldSpace;
            canvas.worldCamera = head.GetComponent<Camera>();
            var rect = canvasObject.GetComponent<RectTransform>();
            rect.sizeDelta = new Vector2(900, 1240);

            var laser = new GameObject("Quest right-controller UI ray");
            var rayLine = laser.AddComponent<LineRenderer>();
            rayLine.useWorldSpace = true;
            rayLine.positionCount = 2;
            rayLine.startWidth = .0018f;
            rayLine.endWidth = .0010f;
            rayLine.sharedMaterial = MakeMaterial("VrHudPointerRay",
                new Color(.5f, .95f, 1f, .85f));
            var pointer = canvasObject.AddComponent<QuestVrHudPointer>();
            Assign(pointer, "canvas", canvas);
            Assign(pointer, "raycaster", canvasObject.GetComponent<GraphicRaycaster>());
            Assign(pointer, "secondaryCanvas", wristCanvas);
            Assign(pointer, "secondaryRaycaster", wristRaycaster);
            Assign(pointer, "trackingSpace", trackingSpace);
            Assign(pointer, "pointerLine", rayLine);
            Assign(viewport, "hudPointer", pointer);

            var hud = canvasObject.AddComponent<QuestCaptureHud>();
            Assign(hud, "realtime", realtime);
            Assign(hud, "workspace", workspace);
            Assign(hud, "capture", capture);
            Assign(hud, "sourceOverlay", overlay);
            Assign(hud, "session", bootstrap);
            Assign(hud, "orchestrator", orchestrator);
            Assign(hud, "pointBrush", pointBrush);
            Assign(hud, "directModeler", modeler);
            Assign(hud, "heatmapViewer", heatmapViewer);
            Assign(hud, "calibrationSettings", calibrationSettings);
            Assign(hud, "jigGuide", jigGuide);
            Assign(hud, "hudPointer", pointer);
            // QuestCaptureHud builds the same guided presentation at runtime for
            // editor Play mode and packaged companions. No serialized button wall.
        }

    }
}
#endif
