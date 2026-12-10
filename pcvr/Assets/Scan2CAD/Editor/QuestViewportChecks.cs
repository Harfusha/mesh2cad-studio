#nullable enable
using System;
using Scan2CAD.PCVR;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Scan2CAD.EditorTools
{
    [InitializeOnLoad]
    public static class QuestViewportChecks
    {
        private const string Pending = "Scan2CAD.ViewportChecks.Pending";
        private const string Deadline = "Scan2CAD.ViewportChecks.Deadline";
        private static Material? testMaterial;
        private static Mesh? formerHeatmap;
        private static GameObject? viewportHost;
        private static int disposalFrame = -1;

        static QuestViewportChecks()
        {
            if (SessionState.GetBool(Pending, false)) EditorApplication.update += Check;
        }

        public static void Run()
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            SessionState.SetFloat(Deadline, (float)EditorApplication.timeSinceStartup + 40f);
            SessionState.SetBool(Pending, true);
            EditorApplication.update += Check;
            EditorApplication.isPlaying = true;
        }

        private static void Check()
        {
            try
            {
                Require(EditorApplication.timeSinceStartup < SessionState.GetFloat(Deadline, 0f),
                    "Viewport lifecycle smoke timed out.");
                if (!EditorApplication.isPlaying) return;
                if (disposalFrame == -1)
                {
                    ExerciseViewport();
                    disposalFrame = Time.frameCount;
                    return;
                }
                if (Time.frameCount <= disposalFrame + 1) return;
                Require(formerHeatmap == null, "Removing the viewport leaked its runtime heatmap mesh.");
                Debug.Log("PCVR viewport lifecycle checks passed");
                Exit(0);
            }
            catch (Exception exception)
            {
                Debug.LogException(exception);
                Exit(1);
            }
        }

        private static void ExerciseViewport()
        {
            viewportHost = new GameObject("PCVR viewport regression");
            var viewport = viewportHost.AddComponent<QuestVrModelViewport>();
            viewport.SetInspectMode(true);
            float[] triangle = { -10, -10, 0, 0, 10, 0, 10, -10, 0 };
            int[] indices = { 0, 1, 2 };
            Require(viewport.Display("Source", "source", "mm", "SOURCE_SCAN",
                triangle, indices, Array.Empty<float>()), "Valid scan preview failed.");
            var scanCollider = viewportHost.GetComponentInChildren<MeshCollider>();
            if (scanCollider == null)
                throw new InvalidOperationException("The source preview has no calibration collider.");
            Require(scanCollider.gameObject.activeInHierarchy, "The calibration collider is inactive.");

            float[] invalid = { float.NaN, 0, 0 };
            bool accepted = viewport.Display("Invalid", "invalid", "mm", "CAD_CANDIDATE",
                triangle, indices, invalid);
            Require(!accepted && viewport.ModelLabel == "Source" && !viewport.IsShowingCandidate("invalid") &&
                scanCollider.gameObject.activeInHierarchy, "Invalid replacement changed the existing preview.");

            var duplicateBinding = new QuestVrModelViewport.FeatureFaceBinding
            {
                triangle_index = 0, feature_id = "hole", parameter_key = "hole_diameter", surface_type = "cylinder"
            };
            Require(!viewport.Display("Duplicate", "duplicate", "mm", "CAD_CANDIDATE",
                triangle, indices, Array.Empty<float>(), new[] { duplicateBinding, duplicateBinding }) &&
                viewport.ModelLabel == "Source" && scanCollider.gameObject.activeInHierarchy,
                "Duplicate CAD bindings replaced the source preview.");

            Require(viewport.Display("CAD", "cad", "mm", "CAD_CANDIDATE",
                triangle, indices, Array.Empty<float>()), "Valid CAD replacement failed.");
            Require(!scanCollider.gameObject.activeInHierarchy,
                "The retired source collider stayed active during CAD replacement.");
            var ray = new Ray(Vector3.forward, Vector3.back);
            Require(!viewport.TryRaycastScanPoint(ray, out _, out _),
                "A CAD preview could pick a calibration point from the previous source.");

            var shader = Shader.Find("Sprites/Default");
            Require(shader != null, "Unity's built-in sprite shader was unavailable.");
            testMaterial = new Material(shader);
            Require(viewport.ApplyHeatmapPoints("cad", new float[] { 0, 0, 0, 40, 20, 10 },
                new[] { Color.red, Color.blue }, testMaterial), "Valid heatmap did not attach.");
            Transform? heatmapTransform = null;
            foreach (var filter in viewportHost.GetComponentsInChildren<MeshFilter>())
                if (filter.sharedMesh != null && filter.sharedMesh.name == "Unsigned scan-to-CAD distance samples")
                {
                    formerHeatmap = filter.sharedMesh;
                    heatmapTransform = filter.transform;
                    break;
                }
            if (formerHeatmap == null || heatmapTransform == null)
                throw new InvalidOperationException("Expected a native heatmap mesh before viewport disposal.");
            Require(!viewport.ApplyHeatmapPoints("cad", invalid, new[] { Color.blue }, testMaterial) &&
                viewport.TryPickHeatmapSample(ray, 0.01f, out Color sample) && sample == Color.red,
                "A malformed heatmap displaced the previous samples.");

            heatmapTransform.SetPositionAndRotation(new Vector3(0.5f, -0.2f, 0.6f), Quaternion.Euler(12, 43, 21));
            heatmapTransform.localScale = new Vector3(1.3f, 2.1f, 0.7f);
            Vector3 target = heatmapTransform.TransformPoint(formerHeatmap.vertices[1]);
            Vector3 origin = target + Vector3.forward;
            Require(viewport.TryPickHeatmapSample(new Ray(origin, Vector3.back), 0.001f, out sample) &&
                sample == Color.blue, "World-space probe missed the transformed blue sample.");
            Require(!viewport.TryPickHeatmapSample(new Ray(origin, Vector3.forward), 0.001f, out _),
                "A probe matched a sample behind the ray origin.");
            UnityEngine.Object.Destroy(viewport);
        }

        private static void Require(bool condition, string message)
        {
            if (!condition) throw new InvalidOperationException(message);
        }

        private static void Exit(int code)
        {
            EditorApplication.update -= Check;
            SessionState.EraseBool(Pending);
            SessionState.EraseFloat(Deadline);
            if (viewportHost != null) UnityEngine.Object.Destroy(viewportHost);
            if (testMaterial != null) UnityEngine.Object.Destroy(testMaterial);
            EditorApplication.Exit(code);
        }
    }
}
