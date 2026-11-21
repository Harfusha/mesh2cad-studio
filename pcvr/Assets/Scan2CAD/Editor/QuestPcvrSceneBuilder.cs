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
            if (passthrough == null) passthrough = rigObject.AddComponent<OVRPassthroughLayer>();
            passthrough.overlayType = OVROverlay.OverlayType.Underlay;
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
            Assign(bridge, "left", left);
            Assign(bridge, "right", right);
            Assign(bridge, "alignedObject", aligned.transform);
            Assign(bridge, "nextViewMarker", guid.transform);

            Assign(realtime, "bridge", bridge);
            Assign(realtime, "alignedObject", aligned.transform);
            Assign(realtime, "guidanceMarker", guid.transform);
            Assign(realtime, "markerConfig", marker);
            Assign(realtime, "experimentalPointMaterial", MakeMaterial("ObservedStereo", new Color(.12f, 1f, .55f)));

            Assign(overlay, "bridge", bridge);
            Assign(overlay, "alignedObject", aligned.transform);
            Assign(overlay, "originalScanMaterial", MakeMaterial("OriginalScan", new Color(.1f, .75f, 1f)));
            Assign(overlay, "possibleOpenEdgesMaterial", MakeMaterial("OpenEdgesWarning", new Color(1f, .2f, .17f)));
            Assign(align, "alignedObject", aligned.transform);
            Assign(align, "head", cameraRig.centerEyeAnchor);
            Assign(align, "capture", bridge);

            Assign(marker, "markerAnchor", tagAnchor.transform);
            Assign(marker, "scannedObject", aligned.transform);
            Assign(bootstrap, "capture", bridge);
            Assign(bootstrap, "realtime", realtime);
            Assign(bootstrap, "sourceOverlay", overlay);

            // Editor mouse input for a world-space cockpit; VR buttons have
            // direct OVRInput bindings (X/A/Y/Menu), independent of UI raycasting.
            new GameObject("Scan2CAD UI EventSystem",
                typeof(EventSystem), typeof(StandaloneInputModule));
            BuildHud(cameraRig.centerEyeAnchor, realtime, bridge, overlay, bootstrap);

            Directory.CreateDirectory("Assets/Scenes");
            EditorSceneManager.SaveScene(scene, ScenePath);
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            AssetDatabase.SaveAssets();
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
            var shader = Shader.Find("Scan2CAD/PointCloud");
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

        private static void Assign(UnityEngine.Object component, string field, UnityEngine.Object value)
        {
            var so = new SerializedObject(component);
            var prop = so.FindProperty(field);
            if (prop == null) throw new InvalidOperationException("Missing serialized field: " + field);
            prop.objectReferenceValue = value;
            so.ApplyModifiedPropertiesWithoutUndo();
        }

        private static void BuildHud(
            Transform head, QuestRealtimeStreamer realtime,
            QuestCaptureBridge capture, QuestSourceScanOverlay overlay,
            QuestSessionBootstrap bootstrap)
        {
            var canvasObject = new GameObject(
                "Scan2CAD passthrough HUD",
                typeof(RectTransform), typeof(Canvas),
                typeof(CanvasScaler), typeof(GraphicRaycaster));
            canvasObject.transform.SetParent(head, false);
            canvasObject.transform.localPosition = new Vector3(.32f, -.08f, .78f);
            canvasObject.transform.localRotation = Quaternion.Euler(0, -14, 0);
            canvasObject.transform.localScale = Vector3.one * .001f;
            var canvas = canvasObject.GetComponent<Canvas>();
            canvas.renderMode = RenderMode.WorldSpace;
            canvas.worldCamera = head.GetComponent<Camera>();
            var rect = canvasObject.GetComponent<RectTransform>();
            rect.sizeDelta = new Vector2(520, 560);

            var panel = new GameObject("Cockpit panel", typeof(RectTransform), typeof(Image));
            panel.transform.SetParent(canvasObject.transform, false);
            var panelRect = panel.GetComponent<RectTransform>();
            panelRect.sizeDelta = rect.sizeDelta;
            panel.GetComponent<Image>().color = new Color(.025f, .045f, .07f, .82f);

            var hud = canvasObject.AddComponent<QuestCaptureHud>();
            Assign(hud, "realtime", realtime);
            Assign(hud, "capture", capture);
            Assign(hud, "sourceOverlay", overlay);
            Assign(hud, "session", bootstrap);
            Assign(hud, "panel", panel);
            Assign(hud, "title", Text(panel.transform, "Title", 24, 0, 215, 480, 60, Color.white));
            Assign(hud, "status", Text(panel.transform, "Live status", 18, 0, 120, 480, 115,
                new Color(.45f, 1f, .72f)));
            Assign(hud, "advice", Text(panel.transform, "Instructions", 15, 0, -35, 480, 170,
                new Color(.85f, .9f, .95f)));
            Button(panel.transform, "Start live (X)", -155, -208, new Color(.06f, .36f, .28f),
                hud.StartLive);
            Button(panel.transform, "Capture (A)", 0, -208, new Color(.09f, .28f, .46f),
                hud.CaptureKeyframe);
            Button(panel.transform, "Finish (Y)", 155, -208, new Color(.48f, .2f, .16f),
                hud.FinishLive);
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
            text.color = color;
            text.alignment = TextAnchor.MiddleCenter;
            text.horizontalOverflow = HorizontalWrapMode.Wrap;
            return text;
        }

        private static void Button(Transform parent, string label,
            float x, float y, Color color, UnityAction onClick)
        {
            var node = new GameObject(label, typeof(RectTransform), typeof(Image), typeof(Button));
            node.transform.SetParent(parent, false);
            var rect = node.GetComponent<RectTransform>();
            rect.anchoredPosition = new Vector2(x, y);
            rect.sizeDelta = new Vector2(146, 62);
            node.GetComponent<Image>().color = color;
            var button = node.GetComponent<Button>();
            UnityEventTools.AddPersistentListener(button.onClick, onClick);
            var text = Text(node.transform, "Label", 16, 0, 0, 138, 55, Color.white);
            text.text = label;
        }
    }
}
#endif
