using System;

namespace UnityEngine
{
    [AttributeUsage(AttributeTargets.Field)]
    internal sealed class SerializeField : Attribute { }

    [AttributeUsage(AttributeTargets.Field)]
    internal sealed class RangeAttribute(float min, float max) : Attribute
    {
        public float Min { get; } = min;
        public float Max { get; } = max;
    }

    [AttributeUsage(AttributeTargets.Field)]
    internal sealed class HeaderAttribute(string header) : Attribute
    {
        public string Header { get; } = header;
    }

    public class MonoBehaviour { }

    public class Transform
    {
        public Matrix4x4 worldToLocalMatrix => new();
        public Matrix4x4 localToWorldMatrix => new();
    }

    public struct Matrix4x4
    {
        public static Matrix4x4 operator *(Matrix4x4 left, Matrix4x4 right) => new();
        public float this[int row, int column] => row == column ? 1f : 0f;
    }

    public static class Debug
    {
        public static void LogError(string message) { }
        public static void LogWarning(string message) { }
    }
}
