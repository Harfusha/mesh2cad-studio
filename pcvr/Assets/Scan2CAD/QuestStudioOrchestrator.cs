using System;
using System.Collections;
using UnityEngine;
using UnityEngine.Networking;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// Central Guided Workflow Orchestrator for Scan2CAD VR Studio.
    /// Unifies scanning, point cloud cleaning, CAD reconstruction, and metrology
    /// into a cohesive 4-stage pipeline: [1. SCAN] -> [2. CLEAN] -> [3. CAD] -> [4. INSPECT].
    /// Automatically manages tool activation and synchronizes state with the desktop backend.
    /// </summary>
    public class QuestStudioOrchestrator : MonoBehaviour
    {
        public enum StudioStage
        {
            Scan = 0,
            Clean = 1,
            Cad = 2,
            InspectExport = 3
        }

        [Header("Active Stage")]
        [SerializeField] private StudioStage currentStage = StudioStage.Scan;

        [Header("Subsystem References")]
        [SerializeField] private QuestRealtimeStreamer realtimeStreamer;
        [SerializeField] private QuestInHandCapture inHandCapture;
        [SerializeField] private QuestSourceScanOverlay sourceOverlay;
        [SerializeField] private Quest3DCropBox cropBox;
        [SerializeField] private QuestPointBrush pointBrush;
        [SerializeField] private QuestFeatureLineOverlay featureLines;
        [SerializeField] private QuestDirectModeler directModeler;
        [SerializeField] private QuestHeatmapViewer heatmapViewer;
        [SerializeField] private QuestVirtualCaliper caliper;
        [SerializeField] private QuestRadiusGauge radiusGauge;
        [SerializeField] private QuestUndoManager undoManager;
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private QuestWristMenu wristMenu;
        private int stageSyncGeneration;

        public StudioStage CurrentStage => currentStage;

        public event Action<StudioStage> OnStageChanged;

        private void Start()
        {
            ApplyStageSubsystems(currentStage);
        }

        public void SetStage(StudioStage newStage, bool notifyBackend = true)
        {
            StudioStage previousStage = currentStage;
            int generation = ++stageSyncGeneration;
            currentStage = newStage;
            ApplyStageSubsystems(currentStage);
            if (notifyBackend && captureBridge != null)
            {
                StartCoroutine(PostStageToBackend(currentStage, previousStage, generation));
            }
            OnStageChanged?.Invoke(currentStage);
        }

        public void NextStage()
        {
            int next = ((int)currentStage + 1) % 4;
            SetStage((StudioStage)next);
        }

        public void PrevStage()
        {
            int prev = ((int)currentStage + 3) % 4;
            SetStage((StudioStage)prev);
        }

        public void ApplyStageSubsystems(StudioStage stage)
        {
            // STAGE 1: SCAN
            bool isScan = stage == StudioStage.Scan;
            if (inHandCapture != null) inHandCapture.enabled = isScan;
            if (sourceOverlay != null) sourceOverlay.gameObject.SetActive(true);

            // STAGE 2: CLEAN
            bool isClean = stage == StudioStage.Clean;
            if (cropBox != null) cropBox.enabled = isClean;
            if (pointBrush != null) pointBrush.enabled = isClean;

            // STAGE 3: CAD
            bool isCad = stage == StudioStage.Cad;
            if (featureLines != null) featureLines.enabled = isCad || stage == StudioStage.InspectExport;
            if (directModeler != null) directModeler.enabled = isCad;

            // STAGE 4: INSPECT & EXPORT
            bool isInspect = stage == StudioStage.InspectExport;
            if (heatmapViewer != null) heatmapViewer.enabled = isInspect;
            if (caliper != null) caliper.enabled = isInspect;
            if (radiusGauge != null) radiusGauge.enabled = isInspect;

            // Sync with Wrist Menu
            if (wristMenu != null)
            {
                switch (stage)
                {
                    case StudioStage.Scan:
                        wristMenu.SetStudioMode(QuestWristMenu.StudioMode.Capture);
                        break;
                    case StudioStage.Clean:
                        wristMenu.SetStudioMode(QuestWristMenu.StudioMode.Crop);
                        break;
                    case StudioStage.Cad:
                        wristMenu.SetStudioMode(QuestWristMenu.StudioMode.Reconstruct);
                        break;
                    case StudioStage.InspectExport:
                        wristMenu.SetStudioMode(QuestWristMenu.StudioMode.Inspect);
                        break;
                }
            }
        }

        private IEnumerator PostStageToBackend(StudioStage stage, StudioStage previousStage, int generation)
        {
            if (captureBridge == null || string.IsNullOrEmpty(captureBridge.ProjectId)) yield break;
            string stageName = stage switch
            {
                StudioStage.Scan => "scan",
                StudioStage.Clean => "clean",
                StudioStage.Cad => "cad",
                StudioStage.InspectExport => "inspect_export",
                _ => "scan"
            };
            string json = "{\"stage\":\"" + stageName + "\",\"stage_index\":" + (int)stage + ",\"source\":\"pcvr\"}";
            string url = captureBridge.LoopbackBackend.TrimEnd('/') + "/api/v1/projects/" +
                         UnityWebRequest.EscapeURL(captureBridge.ProjectId) + "/studio/stage";

            using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
            {
                byte[] bodyRaw = System.Text.Encoding.UTF8.GetBytes(json);
                req.uploadHandler = new UploadHandlerRaw(bodyRaw);
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                req.SetRequestHeader("Authorization", "Bearer " + captureBridge.BearerToken);
                req.timeout = 5;
                yield return req.SendWebRequest();
                if (req.result != UnityWebRequest.Result.Success && generation == stageSyncGeneration)
                {
                    currentStage = previousStage;
                    ApplyStageSubsystems(previousStage);
                    captureBridge.ReportStatus("Stage sync failed (HTTP " + req.responseCode + "); previous stage restored.");
                    OnStageChanged?.Invoke(previousStage);
                }
            }
        }
    }
}
