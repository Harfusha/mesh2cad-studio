using UnityEngine;
using UnityEngine.UI;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>Small quick-action surface; the main orchestrator owns workflow/tool state.</summary>
    public sealed class QuestWristMenu : MonoBehaviour
    {
        [SerializeField] private Transform leftWristAnchor;
        [SerializeField] private Transform centerEyeAnchor;
        [SerializeField] private GameObject menuRoot;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private QuestUndoManager undoManager;
        [SerializeField] private QuestStudioOrchestrator orchestrator;
        private QuestCaptureHud hud;
        private Text title, primaryLabel, openLabel, projectsLabel, undoLabel, languageLabel;
        private bool isMenuVisible, pinnedOpen, dismissedUntilLowered;
        private bool gazeRequested;
        private float gazeChangedAt, vibrationUntil;
        public bool IsMenuVisible => isMenuVisible;

        private void Start() { if (menuRoot != null) menuRoot.SetActive(false); }

        public void BindHud(QuestCaptureHud guidedHud)
        {
            hud = guidedHud;
            if (menuRoot == null) return;
            foreach (Transform child in menuRoot.transform)
            {
                child.gameObject.SetActive(false);
                Destroy(child.gameObject);
            }
            menuRoot.transform.SetParent(leftWristAnchor != null ? leftWristAnchor : transform, false);
            menuRoot.transform.localPosition = new Vector3(0f, .07f, .035f);
            menuRoot.transform.localRotation = Quaternion.Euler(65f, 0f, 0f);
            menuRoot.transform.localScale = Vector3.one * .00035f;
            var rect = menuRoot.GetComponent<RectTransform>();
            if (rect != null) rect.sizeDelta = new Vector2(570, 226);
            var canvas = menuRoot.GetComponent<Canvas>();
            if (canvas != null && centerEyeAnchor != null) canvas.worldCamera = centerEyeAnchor.GetComponent<Camera>();
            var panel = QuestHudElements.Panel(menuRoot.transform, "Quick actions", 570, 226, 0, 0);
            var brand = QuestHudElements.Text(panel.transform, "Scan2CAD", 18, -70, 87, 390, 25);
            brand.text = "Scan2CAD";
            brand.alignment = TextAnchor.MiddleLeft;
            brand.color = QuestHudElements.Highlight;
            title = QuestHudElements.Text(panel.transform, "Step", 24, -70, 53, 390, 34);
            title.alignment = TextAnchor.MiddleLeft;
            title.fontStyle = FontStyle.Bold;
            languageLabel = QuestHudElements.Button(panel.transform, "", QuestUiText.ToggleLanguage, 204, 67, 122, 49).GetComponentInChildren<Text>(true);
            primaryLabel = QuestHudElements.Button(panel.transform, "", () => hud.RunWristAction(), 0, -5, 530, 56, true).GetComponentInChildren<Text>(true);
            undoLabel = QuestHudElements.Button(panel.transform, "", TriggerUndo, -180, -70, 166, 54).GetComponentInChildren<Text>(true);
            projectsLabel = QuestHudElements.Button(panel.transform, "", () => hud.OpenProjects(), 0, -70, 166, 54).GetComponentInChildren<Text>(true);
            openLabel = QuestHudElements.Button(panel.transform, "", () => hud.OpenWorkspace(), 180, -70, 166, 54).GetComponentInChildren<Text>(true);
            RefreshLabels();
        }

        public void RefreshLabels()
        {
            if (title == null) return;
            int stage = orchestrator != null ? (int)orchestrator.CurrentStage : 0;
            title.text = QuestUiText.T("step", stage + 1, QuestUiText.T(QuestGuidedWorkflow.StageKey(stage)));
            primaryLabel.text = hud != null ? hud.RequiresReview ? QuestUiText.T("open_review") : hud.RecommendedActionLabel : QuestUiText.T("next");
            QuestHudElements.SetAvailable(primaryLabel.GetComponentInParent<Button>(true), hud != null && hud.CanRunRecommendedAction);
            openLabel.text = QuestUiText.T("show_workspace");
            projectsLabel.text = QuestUiText.T("projects_tab");
            QuestHudElements.SetAvailable(projectsLabel.GetComponentInParent<Button>(true), hud != null && hud.CanOpenProjects);
            undoLabel.text = QuestUiText.T("undo");
            QuestHudElements.SetAvailable(undoLabel.GetComponentInParent<Button>(true), undoManager != null && undoManager.CanUseHistory && undoManager.CanUndo);
            languageLabel.text = QuestUiText.Language == "cs" ? "English" : "Čeština";
        }

        private void Update()
        {
            if (vibrationUntil > 0 && Time.unscaledTime >= vibrationUntil)
            {
                OVRInput.SetControllerVibration(0, 0, OVRInput.Controller.LTouch);
                vibrationUntil = 0;
            }
            if (leftWristAnchor == null || centerEyeAnchor == null || menuRoot == null) return;
            Vector3 wristToEye = (centerEyeAnchor.position - leftWristAnchor.position).normalized;
            float alignment = Vector3.Dot(leftWristAnchor.up, wristToEye);
            // Hysteresis and dwell prevent the palette flickering while aiming at a button.
            bool gaze = alignment > (isMenuVisible ? .4f : .65f);
            if (dismissedUntilLowered && !gaze) dismissedUntilLowered = false;
            bool requested = pinnedOpen || (gaze && !dismissedUntilLowered);
            if (requested != gazeRequested) { gazeRequested = requested; gazeChangedAt = Time.unscaledTime; }
            if (requested == isMenuVisible || Time.unscaledTime - gazeChangedAt < .25f) return;
            SetVisible(requested);
        }

        private void SetVisible(bool visible)
        {
            isMenuVisible = visible;
            if (menuRoot != null) menuRoot.SetActive(visible);
            if (visible)
            {
                RefreshLabels();
                OVRInput.SetControllerVibration(.15f, .1f, OVRInput.Controller.LTouch);
                vibrationUntil = Time.unscaledTime + .06f;
            }
        }
        public void TriggerUndo() => undoManager?.Undo();
        public void TriggerRedo() => undoManager?.Redo();
        public void ToggleMenuManual()
        {
            pinnedOpen = !isMenuVisible;
            dismissedUntilLowered = isMenuVisible;
            SetVisible(!isMenuVisible);
        }
        private void OnDisable() => OVRInput.SetControllerVibration(0, 0, OVRInput.Controller.LTouch);
    }
}
