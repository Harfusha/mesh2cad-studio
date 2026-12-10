#nullable enable

using System;
using System.Collections.Generic;
using UnityEngine;

namespace Scan2CAD
{
    /// <summary>
    /// In-VR Undo / Redo Manager for Meta Quest.
    /// Provides reversible action tracking for point cloud editing,
    /// 3D crop bounds, metrology measurements, and direct CAD modeling.
    /// Supports controller shortcuts (Left X / Y buttons) and haptic feedback.
    /// </summary>
    public class QuestUndoManager : MonoBehaviour
    {
        public sealed class ReversibleAction
        {
            public string Description { get; }
            private readonly Action undoDelegate;
            private readonly Action? redoDelegate;
            private readonly Func<bool>? isCurrent;

            public ReversibleAction(string description, Action undo, Action? redo, Func<bool>? isCurrent = null)
            {
                Description = description ?? "Action";
                undoDelegate = undo;
                redoDelegate = redo;
                this.isCurrent = isCurrent;
            }

            internal bool IsCurrent => isCurrent?.Invoke() ?? true;

            public void ExecuteUndo()
            {
                undoDelegate?.Invoke();
            }

            public void ExecuteRedo()
            {
                redoDelegate?.Invoke();
            }
        }

        [Header("Configuration")]
        [SerializeField] private int maxUndoSteps = 50;
        [SerializeField] private bool controllerShortcutsEnabled = true;
        [SerializeField] private Scan2CAD.PCVR.QuestVrWorkspace? workspace = null;

        [Header("State")]
        [SerializeField] private string lastActionDescription = "None";
        private readonly Stack<ReversibleAction> undoStack = new Stack<ReversibleAction>();
        private readonly Stack<ReversibleAction> redoStack = new Stack<ReversibleAction>();
        private Scan2CAD.PCVR.QuestVrHudPointer? uiPointer;
        public void SetUiPointer(Scan2CAD.PCVR.QuestVrHudPointer? pointer) { uiPointer = pointer; }
        public bool CanUseHistory => workspace != null && !workspace.Readiness.Busy &&
            !workspace.Readiness.ReviewPending && !workspace.Readiness.CapturePending;

        public bool CanUndo => UndoCount > 0;
        public bool CanRedo => RedoCount > 0;
        public string LastActionDescription => lastActionDescription;
        public int UndoCount => CountCurrent(undoStack);
        public int RedoCount => CountCurrent(redoStack);

        private static int CountCurrent(Stack<ReversibleAction> history)
        {
            int count = 0;
            foreach (var action in history)
            {
                if (action.IsCurrent) count++;
            }
            return count;
        }

        private static ReversibleAction? PopCurrent(Stack<ReversibleAction> history)
        {
            while (history.Count > 0)
            {
                var action = history.Pop();
                if (action.IsCurrent) return action;
            }
            return null;
        }

        private void Update()
        {
            if (controllerShortcutsEnabled)
            {
                CheckControllerShortcuts();
            }
        }

        private void CheckControllerShortcuts()
        {
            // Only capture undo/redo shortcuts when in inspection or editing modes
            // to avoid collision with live capture controller bindings
            if (workspace == null || !workspace.IsInspectionMode || !CanUseHistory || !OVRManager.hasInputFocus ||
                (uiPointer != null && uiPointer.IsPointingAtUI)) return;

            // Left X button triggers Undo
            if (OVRInput.GetDown(OVRInput.RawButton.X, OVRInput.Controller.LTouch))
            {
                Undo();
            }
            // Left Y button triggers Redo
            else if (OVRInput.GetDown(OVRInput.RawButton.Y, OVRInput.Controller.LTouch) &&
                !(GetComponent<QuestHeatmapViewer>() is QuestHeatmapViewer comparison && comparison.enabled))
            {
                Redo();
            }
        }

        public void RecordAction(string description, Action? undoAction, Action? redoAction,
            Func<bool>? isCurrent = null)
        {
            if (undoAction == null) return;

            var action = new ReversibleAction(description, undoAction, redoAction, isCurrent);
            undoStack.Push(action);
            redoStack.Clear();

            lastActionDescription = description;

            // Trim oldest if exceeding max steps
            if (undoStack.Count > maxUndoSteps)
            {
                var temp = new List<ReversibleAction>(undoStack);
                temp.RemoveAt(temp.Count - 1);
                undoStack.Clear();
                for (int i = temp.Count - 1; i >= 0; i--)
                {
                    undoStack.Push(temp[i]);
                }
            }
        }

        public bool Undo()
        {
            if (!CanUseHistory) return false;

            var action = PopCurrent(undoStack);
            if (action == null) return false;
            action.ExecuteUndo();
            redoStack.Push(action);

            lastActionDescription = "Undo: " + action.Description;
            OVRInput.SetControllerVibration(0.2f, 0.1f, OVRInput.Controller.LTouch);
            return true;
        }

        public bool Redo()
        {
            if (!CanUseHistory) return false;

            var action = PopCurrent(redoStack);
            if (action == null) return false;
            action.ExecuteRedo();
            undoStack.Push(action);

            lastActionDescription = "Redo: " + action.Description;
            OVRInput.SetControllerVibration(0.2f, 0.1f, OVRInput.Controller.LTouch);
            return true;
        }

        public void ClearHistory()
        {
            undoStack.Clear();
            redoStack.Clear();
            lastActionDescription = "None";
        }
    }
}
