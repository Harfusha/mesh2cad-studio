// Unity world-space VR UI pointer. No external webview or opaque VR desktop.
// Aim the right Quest controller at the cockpit; press right index trigger to
// activate real Unity UI buttons through GraphicRaycaster/EventSystem.
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

namespace Scan2CAD.PCVR
{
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
        private GameObject hovered;
        private GameObject pressed;
        private bool wasPressed;

        public bool IsPointingAtUI => hovered != null;

        private void Start()
        {
            if (EventSystem.current == null || raycaster == null)
            {
                enabled = false;
                return;
            }
            pointer = new PointerEventData(EventSystem.current)
            {
                pointerId = -150,
                button = PointerEventData.InputButton.Left,
            };
        }

        private void Update()
        {
            if (pointer == null || trackingSpace == null)
            {
                ReleasePress();
                hovered = null;
                if (pointerLine != null) pointerLine.enabled = false;
                return;
            }

            var controller = OVRInput.Controller.RTouch;
            Vector3 origin = trackingSpace.TransformPoint(
                OVRInput.GetLocalControllerPosition(controller));
            Quaternion rotation = trackingSpace.rotation *
                OVRInput.GetLocalControllerRotation(controller);
            Ray ray = new Ray(origin, rotation * Vector3.forward);

            Canvas activeCanvas = null;
            GraphicRaycaster activeRaycaster = null;
            float hitDistance = float.MaxValue;

            if (canvas != null && canvas.gameObject.activeInHierarchy && raycaster != null)
            {
                Plane plane = new Plane(canvas.transform.forward, canvas.transform.position);
                if (plane.Raycast(ray, out float d) && d > 0 && d <= maxDistance)
                {
                    activeCanvas = canvas;
                    activeRaycaster = raycaster;
                    hitDistance = d;
                }
            }

            if (secondaryCanvas != null && secondaryCanvas.gameObject.activeInHierarchy && secondaryRaycaster != null)
            {
                Plane planeSec = new Plane(secondaryCanvas.transform.forward, secondaryCanvas.transform.position);
                if (planeSec.Raycast(ray, out float dSec) && dSec > 0 && dSec <= maxDistance)
                {
                    if (dSec < hitDistance)
                    {
                        activeCanvas = secondaryCanvas;
                        activeRaycaster = secondaryRaycaster;
                        hitDistance = dSec;
                    }
                }
            }

            if (activeCanvas == null || activeRaycaster == null)
            {
                ReleasePress();
                hovered = null;
                RenderLine(origin, origin + ray.direction * .5f, false);
                return;
            }

            Vector3 point = ray.GetPoint(hitDistance);
            var camera = activeCanvas.worldCamera != null ? activeCanvas.worldCamera : Camera.main;
            if (camera == null)
            {
                ReleasePress();
                hovered = null;
                return;
            }
            pointer.position = RectTransformUtility.WorldToScreenPoint(camera, point);
            hits.Clear();
            activeRaycaster.Raycast(pointer, hits);
            var nextHovered = hits.Count > 0 ? hits[0].gameObject : null;
            if (nextHovered != hovered)
            {
                if (hovered != null)
                    ExecuteEvents.ExecuteHierarchy(hovered, pointer,
                        ExecuteEvents.pointerExitHandler);
                hovered = nextHovered;
                if (hovered != null)
                    ExecuteEvents.ExecuteHierarchy(hovered, pointer,
                        ExecuteEvents.pointerEnterHandler);
            }
            RenderLine(origin, point, hovered != null);

            bool active = OVRInput.Get(OVRInput.Axis1D.SecondaryIndexTrigger) > .65f;
            if (active && !wasPressed)
            {
                if (hovered != null)
                {
                    pressed = ExecuteEvents.GetEventHandler<IPointerClickHandler>(hovered);
                    if (pressed != null)
                    {
                        pointer.pointerPress = pressed;
                        pointer.pressPosition = pointer.position;
                        ExecuteEvents.Execute(pressed, pointer,
                            ExecuteEvents.pointerDownHandler);
                    }
                }
            }
            else if (!active && wasPressed)
            {
                ReleasePress();
            }
            wasPressed = active;
        }

        private void ReleasePress()
        {
            if (pressed != null && pointer != null)
            {
                ExecuteEvents.Execute(pressed, pointer,
                    ExecuteEvents.pointerUpHandler);
                var releasedOn = hovered == null ? null :
                    ExecuteEvents.GetEventHandler<IPointerClickHandler>(hovered);
                if (pressed == releasedOn)
                    ExecuteEvents.Execute(pressed, pointer,
                        ExecuteEvents.pointerClickHandler);
            }
            pressed = null;
            if (pointer != null) pointer.pointerPress = null;
            wasPressed = false;
        }

        private void RenderLine(Vector3 from, Vector3 to, bool active)
        {
            if (pointerLine == null) return;
            pointerLine.enabled = true;
            pointerLine.positionCount = 2;
            pointerLine.SetPosition(0, from);
            pointerLine.SetPosition(1, to);
            pointerLine.startWidth = active ? .002f : .0012f;
            pointerLine.endWidth = .001f;
        }

        private void OnDisable()
        {
            ReleasePress();
            if (pointerLine != null) pointerLine.enabled = false;
        }
    }
}
