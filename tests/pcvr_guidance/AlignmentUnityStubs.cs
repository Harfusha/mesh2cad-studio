using UnityEngine;

internal static class OVRInput
{
    internal enum Controller { None, LTouch, RTouch }
    internal enum Axis1D { PrimaryHandTrigger }
    internal enum Axis2D { PrimaryThumbstick, SecondaryThumbstick }

    internal static float Get(Axis1D axis, Controller controller) => 0f;
    internal static Vector2 Get(Axis2D axis) => new();
}

internal static class OVRManager
{
    internal static bool hasInputFocus => true;
}

namespace Scan2CAD.PCVR
{
    internal static class QuestVrModelViewport
    {
        internal static Pose? ReadGripPose(
            OVRInput.Controller controller,
            bool held,
            Transform? parent) => null;
    }
}
