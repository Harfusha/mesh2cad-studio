// A single pointer owner resolves both actual UI hits before model tools read input.
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

namespace Scan2CAD.PCVR
{
    [DefaultExecutionOrder(-100)]
    public sealed class QuestVrHudPointer : MonoBehaviour
    {
        [SerializeField] private Canvas canvas;
        [SerializeField] private GraphicRaycaster raycaster;
        [SerializeField] private Canvas secondaryCanvas;
        [SerializeField] private GraphicRaycaster secondaryRaycaster;
        [SerializeField] private Transform trackingSpace;
        [SerializeField] private LineRenderer pointerLine;
        [SerializeField] private float maxDistance = 2.5f;
        private readonly List<RaycastResult> hits = new List<RaycastResult>();
        private PointerEventData pointer;
        private GameObject hovered, pressed;
        private Slider draggedSlider;
        private bool wasPressed;
        private bool waitForTriggerRelease;
        public bool IsPointingAtUI => hovered != null || pressed != null || draggedSlider != null;

        private void Start()
        {
            if (EventSystem.current == null || raycaster == null) { enabled = false; return; }
            pointer = new PointerEventData(EventSystem.current)
            { pointerId = -150, button = PointerEventData.InputButton.Left };
        }

        private void Update()
        {
            var controller = OVRInput.Controller.RTouch;
            if (pointer == null || trackingSpace == null || !OVRManager.hasInputFocus ||
                !OVRInput.GetControllerPositionTracked(controller) ||
                !OVRInput.GetControllerOrientationTracked(controller))
            {
                ClearPointer();
                return;
            }
            Vector3 origin = trackingSpace.TransformPoint(OVRInput.GetLocalControllerPosition(controller));
            Quaternion rotation = trackingSpace.rotation * OVRInput.GetLocalControllerRotation(controller);
            var ray = new Ray(origin, rotation * Vector3.forward);
            float nearest = float.MaxValue;
            Vector2 screenPosition = Vector2.zero;
            GameObject hit = null;
            FindHit(canvas, raycaster, ray, ref nearest, ref screenPosition, ref hit);
            FindHit(secondaryCanvas, secondaryRaycaster, ray, ref nearest, ref screenPosition, ref hit);
            pointer.position = screenPosition;
            if (hovered != hit)
            {
                if (hovered != null) ExecuteEvents.ExecuteHierarchy(hovered, pointer, ExecuteEvents.pointerExitHandler);
                hovered = hit;
                if (hovered != null) ExecuteEvents.ExecuteHierarchy(hovered, pointer, ExecuteEvents.pointerEnterHandler);
            }
            bool down = OVRInput.Get(OVRInput.Axis1D.PrimaryIndexTrigger, controller) > .65f;
            if (!down) waitForTriggerRelease = false;
            if (down && !wasPressed && !waitForTriggerRelease && hovered != null)
            {
                var slider = hovered.GetComponentInParent<Slider>();
                if (slider != null && slider.IsInteractable()) draggedSlider = slider;
                else
                {
                    pressed = ExecuteEvents.GetEventHandler<IPointerClickHandler>(hovered);
                    if (pressed != null)
                    {
                        pointer.pointerPress = pressed; pointer.pressPosition = pointer.position;
                        ExecuteEvents.Execute(pressed, pointer, ExecuteEvents.pointerDownHandler);
                    }
                }
            }
            else if (!down && wasPressed) ReleasePress(true);
            if (down && draggedSlider != null) ApplySliderRay(draggedSlider, ray);
            else if (down && hovered == null) ReleasePress(false);
            wasPressed = down;
            RenderLine(origin, origin + ray.direction * (hit != null ? nearest : .5f), hit != null);
        }

        internal static void ApplySliderRay(Slider slider, Ray ray)
        {
            if (!slider.isActiveAndEnabled || !slider.IsInteractable() || !(slider.fillRect?.parent is RectTransform track)) return;
            if (!new Plane(track.forward, track.position).Raycast(ray, out float distance)) return;
            float localX = track.InverseTransformPoint(ray.GetPoint(distance)).x;
            slider.normalizedValue = Mathf.InverseLerp(track.rect.xMin, track.rect.xMax, localX);
        }

        private void FindHit(Canvas target, GraphicRaycaster caster, Ray ray, ref float nearest,
            ref Vector2 position, ref GameObject targetObject)
        {
            if (target == null || !target.gameObject.activeInHierarchy || caster == null) return;
            var plane = new Plane(target.transform.forward, target.transform.position);
            if (!plane.Raycast(ray, out float distance) || distance <= 0 || distance > maxDistance || distance >= nearest) return;
            var camera = target.worldCamera != null ? target.worldCamera : Camera.main;
            if (camera == null) return;
            var screen = RectTransformUtility.WorldToScreenPoint(camera, ray.GetPoint(distance));
            pointer.position = screen;
            hits.Clear(); caster.Raycast(pointer, hits);
            if (hits.Count == 0) return;
            nearest = distance; position = screen; targetObject = hits[0].gameObject;
        }

        private void ReleasePress(bool allowClick)
        {
            draggedSlider = null;
            if (pressed != null && pointer != null)
            {
                ExecuteEvents.Execute(pressed, pointer, ExecuteEvents.pointerUpHandler);
                var release = hovered == null ? null : ExecuteEvents.GetEventHandler<IPointerClickHandler>(hovered);
                if (allowClick && pressed == release && pressed.activeInHierarchy)
                    ExecuteEvents.Execute(pressed, pointer, ExecuteEvents.pointerClickHandler);
            }
            pressed = null;
            if (pointer != null) pointer.pointerPress = null;
        }
        private void ClearPointer()
        {
            ReleasePress(false);
            if (hovered != null && pointer != null) ExecuteEvents.ExecuteHierarchy(hovered, pointer, ExecuteEvents.pointerExitHandler);
            hovered = null; wasPressed = false;
            waitForTriggerRelease = true;
            if (pointerLine != null) pointerLine.enabled = false;
        }
        private void RenderLine(Vector3 from, Vector3 to, bool active)
        {
            if (pointerLine == null) return;
            pointerLine.enabled = true; pointerLine.positionCount = 2;
            pointerLine.SetPosition(0, from); pointerLine.SetPosition(1, to);
            pointerLine.startWidth = active ? .002f : .0012f; pointerLine.endWidth = .001f;
        }
        private void OnDisable() => ClearPointer();
        private void OnApplicationFocus(bool focused) { if (!focused) ClearPointer(); }
    }
}
