using System;

namespace UnityEngine
{
    [AttributeUsage(AttributeTargets.Field)]
    internal sealed class SerializeField : Attribute { }

    public class MonoBehaviour { }

    public static class Debug
    {
        public static void LogError(string message) { }
        public static void LogWarning(string message) { }
    }
}
