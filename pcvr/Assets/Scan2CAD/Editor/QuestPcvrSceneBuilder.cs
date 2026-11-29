// Editor-only one-click PCVR scene generator. Uses Meta's OVRCameraRig prefab;
// never substitutes a fake tracking camera. Do not run without Meta XR SDK.
#if UNITY_EDITOR
using System;
using System.IO;
using Meta.XR;
using Scan2CAD.PCVR;
using UnityEditor;
using UnityEditor.Events;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Events;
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
            Assign(wristMenu, "captureBridge", bridge);
            Assign(wristMenu, "workspace", workspace);
            Assign(wristMenu, "caliper", caliper);
            Assign(wristMenu, "radiusGauge", radiusGauge);
            Assign(wristMenu, "cropBox", cropBox);
            Assign(wristMenu, "pointBrush", pointBrush);
            Assign(wristMenu, "heatmapViewer", heatmap);
            Assign(wristMenu, "featureLines", featureLines);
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
            Assign(wristMenu, "jigGuide", jigGuide);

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

            var panel = new GameObject("Cockpit panel", typeof(RectTransform), typeof(Image));
            panel.transform.SetParent(canvasObject.transform, false);
            var panelRect = panel.GetComponent<RectTransform>();
            panelRect.sizeDelta = rect.sizeDelta;
            panel.GetComponent<Image>().color = new Color(.025f, .045f, .07f, .82f);

            // Keep the default HUD centered below the work area; the full
            // cockpit stays available on demand without covering the object.
            var compactPanel = new GameObject(
                "Compact passthrough HUD", typeof(RectTransform), typeof(Image));
            compactPanel.transform.SetParent(canvasObject.transform, false);
            var compactRect = compactPanel.GetComponent<RectTransform>();
            compactRect.sizeDelta = new Vector2(700, 190);
            compactRect.anchoredPosition = new Vector2(0, -330);
            compactPanel.GetComponent<Image>().color =
                new Color(.025f, .045f, .07f, .72f);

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
            Assign(hud, "panel", panel);
            Assign(hud, "compactPanel", compactPanel);
            var compactStatus = Text(
                compactPanel.transform, "Compact status", 20,
                0, 43, 650, 82, Color.white);
            compactStatus.alignment = TextAnchor.MiddleLeft;
            Assign(hud, "compactStatus", compactStatus);
            Assign(hud, "hudPointer", pointer);
            Button(compactPanel.transform, "LOD DETAIL", -110, -62,
                new Color(.14f, .36f, .42f), hud.CycleLod, 200, 54);
            Button(compactPanel.transform, "OTEVŘÍT STUDIO", 110, -62,
                new Color(.12f, .32f, .39f), hud.ToggleCompact, 200, 54);
            var title = Text(panel.transform, "Title", 28, 0, 480, 820, 55, Color.white);
            title.fontStyle = FontStyle.Bold;
            Assign(hud, "title", title);
            var stageLabel = Text(panel.transform, "Stage label", 18, 0, 435, 820, 36,
                new Color(.35f, .85f, 1f));
            stageLabel.fontStyle = FontStyle.Bold;
            Assign(hud, "stageLabel", stageLabel);

            // 4-Stage Guided Studio Pipeline Stepper Ribbon
            Button(panel.transform, "1. SNÍMÁNÍ", -280, 385, new Color(.08f, .36f, .32f), hud.SetStageScan);
            Button(panel.transform, "2. ČIŠTĚNÍ", -95, 385, new Color(.12f, .30f, .45f), hud.SetStageClean);
            Button(panel.transform, "3. CAD", 95, 385, new Color(.24f, .22f, .48f), hud.SetStageCad);
            Button(panel.transform, "4. KONTROLA", 280, 385, new Color(.45f, .24f, .18f), hud.SetStageInspect);
            Button(panel.transform, "PŘEDCHOZÍ KROK", -140, 335, new Color(.15f, .24f, .34f), hud.PrevStage);
            Button(panel.transform, "DALŠÍ KROK", 140, 335, new Color(.18f, .36f, .30f), hud.NextStage);

            Assign(hud, "workspaceLabel", Text(panel.transform, "Project / mode", 17, 0, 280, 842, 60,
                new Color(.73f, .87f, .95f)));
            Assign(hud, "modelLabel", Text(panel.transform, "Selected model", 16, 0, 220, 835, 60, Color.white));
            Assign(hud, "workflowLabel", Text(panel.transform, "Workflow", 16, 0, 168, 830, 44,
                new Color(.78f, .83f, .97f)));
            Assign(hud, "status", Text(panel.transform, "Live status", 15, 0, 115, 825, 70,
                new Color(.42f, 1f, .72f)));
            Assign(hud, "advice", Text(panel.transform, "Instructions", 14, 0, 35, 830, 75,
                new Color(.85f, .9f, .95f)));

            Button(panel.transform, "ZAVŘÍT STUDIO", 342, 480,
                new Color(.15f, .26f, .34f), hud.ToggleCompact);
            Button(panel.transform, "PŘEDCHOZÍ MODEL", -283, -20, new Color(.11f, .24f, .4f),
                workspace.PreviousModel);
            Button(panel.transform, "DALŠÍ MODEL", 0, -20, new Color(.11f, .24f, .4f),
                workspace.NextModel);
            Button(panel.transform, "RESET POHLEDU", 283, -20, new Color(.2f, .27f, .34f),
                workspace.ResetView);

            Button(panel.transform, "ODDÁLIT −", -283, -88, new Color(.2f, .26f, .34f),
                workspace.ZoomOut);
            Button(panel.transform, "KONTROLA / SNÍMÁNÍ", 0, -88, new Color(.28f, .28f, .48f),
                workspace.ToggleInspectionMode);
            Button(panel.transform, "PŘIBLÍŽIT +", 283, -88, new Color(.2f, .26f, .34f),
                workspace.ZoomIn);

            Button(panel.transform, "OBNOVIT PROJEKT", -283, -156, new Color(.15f, .34f, .4f),
                workspace.RefreshCatalog);
            Button(panel.transform, "DALŠÍ POSTUP", 0, -156, new Color(.19f, .3f, .4f),
                workspace.NextWorkflow);
            Button(panel.transform, "NOVÝ RE POSTUP", 283, -156, new Color(.16f, .38f, .28f),
                workspace.StartReverseEngineeringWorkflow);

            Button(panel.transform, "POZASTAVIT", -283, -224, new Color(.42f, .32f, .16f),
                workspace.PauseSelectedWorkflow);
            Button(panel.transform, "POKRAČOVAT", 0, -224, new Color(.17f, .37f, .22f),
                workspace.ResumeSelectedWorkflow);
            Button(panel.transform, "ZRUŠIT POSTUP", 283, -224, new Color(.5f, .2f, .19f),
                workspace.CancelSelectedWorkflow);

            Button(panel.transform, "ÚROVEŇ DETAILU", -283, -268, new Color(.18f, .38f, .42f),
                hud.CycleLod);
            Button(panel.transform, "VELIKOST OBJEKTU", 0, -268, new Color(.24f, .34f, .22f),
                hud.ToggleCalibrationPreset);
            Button(panel.transform, "KALIBROVAT PŘÍPRAVKEM", 283, -268, new Color(.42f, .26f, .36f),
                hud.StartJigCalibration);

            Button(panel.transform, "ŽIVÝ REŽIM (X)", -283, -313, new Color(.06f, .36f, .28f),
                hud.StartLive);
            Button(panel.transform, "SNÍMAT (A)", 0, -313, new Color(.09f, .28f, .46f),
                hud.CaptureKeyframe);
            Button(panel.transform, "DOKONČIT (Y)", 283, -313, new Color(.48f, .2f, .16f),
                hud.FinishLive);
            Button(panel.transform, "ANALYZOVAT ZDROJ", -283, -380,
                new Color(.20f, .38f, .35f), workspace.AnalyzeSelectedScan);
            Button(panel.transform, "STUDIO NA PC", 0, -380,
                new Color(.22f, .28f, .43f), workspace.OpenFullStudioOnDesktop);
            Button(panel.transform, "POTVRDIT KONTROLU*", 283, -380,
                new Color(.43f, .28f, .16f), workspace.AcceptReviewedObservations);
            Button(panel.transform, "PŘEDCHOZÍ PROJEKT", -283, -448,
                new Color(.16f, .24f, .35f), workspace.PreviousProject);
            Button(panel.transform, "OBNOVIT SEZNAM", 0, -448,
                new Color(.17f, .31f, .34f), workspace.RefreshProjects);
            Button(panel.transform, "DALŠÍ PROJEKT", 283, -448,
                new Color(.16f, .24f, .35f), workspace.NextProject);
            Button(panel.transform, "EXPORT STEP", -283, -518,
                new Color(.16f, .38f, .28f), hud.ExportStep);
            Button(panel.transform, "NAHRÁT OFFLINE (B)", 0, -518,
                new Color(.12f, .35f, .31f), hud.UploadOffline);
            Button(panel.transform, "EXPORT STL", 283, -518,
                new Color(.16f, .38f, .28f), hud.ExportStl);
            Button(panel.transform, "UPRAVIT VYBRANOU PLOCHU", -270, -585,
                new Color(.28f, .27f, .47f), hud.ArmDirectParameterEdit, 190, 52);
            Button(panel.transform, "NÁVRH ČIŠTĚNÍ", -90, -585,
                new Color(.18f, .38f, .42f), hud.ProposeBrushCleanup, 170, 52);
            Button(panel.transform, "POTVRDIT", 90, -585,
                new Color(.12f, .48f, .25f), hud.ConfirmDirectParameterChange, 160, 52);
            Button(panel.transform, "ODMÍTNOUT", 270, -585,
                new Color(.48f, .2f, .18f), hud.RejectDirectParameterChange, 160, 52);
        }

        private static Text Text(Transform parent, string name, int fontSize,
            float x, float y, float width, float height, Color color)
        {
            var node = new GameObject(name, typeof(RectTransform), typeof(Text));
            node.transform.SetParent(parent, false);
            var rect = node.GetComponent<RectTransform>();
            rect.anchoredPosition = new Vector2(x, y);
            rect.sizeDelta = new Vector2(width, height);
            var text = node.GetComponent<Text>();
            text.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
            if (text.font == null)
                text.font = Font.CreateDynamicFontFromOSFont("Arial", fontSize);
            text.fontSize = fontSize;
            text.resizeTextForBestFit = true;
            text.resizeTextMinSize = Mathf.Max(12, fontSize - 3);
            text.resizeTextMaxSize = fontSize;
            text.color = color;
            text.alignment = TextAnchor.MiddleCenter;
            text.horizontalOverflow = HorizontalWrapMode.Wrap;
            return text;
        }

        private static void Button(Transform parent, string label,
            float x, float y, Color color, UnityAction onClick,
            float width = 170, float height = 58)
        {
            var node = new GameObject(label, typeof(RectTransform), typeof(Image), typeof(Button));
            node.transform.SetParent(parent, false);
            var rect = node.GetComponent<RectTransform>();
            rect.anchoredPosition = new Vector2(x, y);
            rect.sizeDelta = new Vector2(width, height);
            node.GetComponent<Image>().color = color;
            var button = node.GetComponent<Button>();
            UnityEventTools.AddPersistentListener(button.onClick, onClick);
            var text = Text(node.transform, "Label", 15, 0, 0, width - 12, height - 8, Color.white);
            text.text = label;
        }
    }
}
#endif
