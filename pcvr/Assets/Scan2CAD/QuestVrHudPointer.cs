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
            if (pointer == null || canvas == null || raycaster == null ||
                trackingSpace == null || !canvas.gameObject.activeInHierarchy)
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
            Plane plane = new Plane(canvas.transform.forward, canvas.transform.position);
            float distance;
            if (!plane.Raycast(ray, out distance) || distance <= 0 ||
                distance > maxDistance)
            {
                ReleasePress();
                hovered = null;
                RenderLine(origin, origin + ray.direction * .5f, false);
                return;
            }
            Vector3 point = ray.GetPoint(distance);
            var camera = canvas.worldCamera;
            if (camera == null)
            {
                ReleasePress();
                hovered = null;
                return;
            }
            pointer.position = RectTransformUtility.WorldToScreenPoint(camera, point);
            hits.Clear();
            raycaster.Raycast(pointer, hits);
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
