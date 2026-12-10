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

    public class MonoBehaviour
    {
        public T? GetComponent<T>() where T : class => null;
    }

    public sealed class GameObject
    {
        public void SetActive(bool active) { }
    }

    public class Transform
    {
        public Matrix4x4 worldToLocalMatrix => new();
        public Matrix4x4 localToWorldMatrix => new();
        public GameObject gameObject { get; } = new();
        public Vector3 localScale { get; set; }
        public Vector3 position { get; set; }
        public Quaternion rotation { get; set; }
        public Vector3 eulerAngles { get; set; }
        public Vector3 forward => new(0f, 0f, 1f);
        public Vector3 right => new(1f, 0f, 0f);
        public Transform? parent { get; set; }
        public void Rotate(Vector3 axis, float angle, Space relativeTo) { }
        public void SetPositionAndRotation(Vector3 position, Quaternion rotation) { }
        public T[] GetComponentsInChildren<T>() where T : class => Array.Empty<T>();
    }

    public struct Matrix4x4
    {
        public static Matrix4x4 operator *(Matrix4x4 left, Matrix4x4 right) => new();
        public float this[int row, int column] => row == column ? 1f : 0f;
        public Vector3 GetColumn(int column) => new();
    }

    public struct Vector2
    {
        public float x;
        public float y;
    }

    public readonly struct Color(float r, float g, float b, float a)
    {
        public readonly float r = r;
        public readonly float g = g;
        public readonly float b = b;
        public readonly float a = a;
    }

    public struct Vector3
    {
        public Vector3(float x, float y, float z) => (this.x, this.y, this.z) = (x, y, z);
        public float x;
        public float y;
        public float z;
        public Vector3 normalized => this;
        public static Vector3 up => new(0f, 1f, 0f);
        public static Vector3 ProjectOnPlane(Vector3 vector, Vector3 planeNormal) => vector;
        public static Vector3 operator +(Vector3 left, Vector3 right) => new();
        public static Vector3 operator -(Vector3 left, Vector3 right) => new();
        public static Vector3 operator *(Vector3 vector, float scalar) => new();
        public static Vector3 operator *(float scalar, Vector3 vector) => new();
    }

    public struct Quaternion
    {
        public static Quaternion Inverse(Quaternion value) => new();
        public static Quaternion LookRotation(Vector3 forward, Vector3 upwards) => new();
        public static Vector3 operator *(Quaternion rotation, Vector3 point) => new();
        public static Quaternion operator *(Quaternion left, Quaternion right) => new();
    }

    public struct Pose
    {
        public Vector3 position;
        public Quaternion rotation;
    }

    public struct Bounds
    {
        public Vector3 min;
    }

    public sealed class Renderer
    {
        public Bounds bounds { get; set; }
    }

    public enum Space { World }

    public static class Mathf
    {
        public static float Clamp(float value, float min, float max) => Math.Clamp(value, min, max);
        public static float Round(float value) => value;
        public static float Min(float left, float right) => left < right ? left : right;
    }

    public static class Time
    {
        public static float deltaTime => 0f;
        public static float time => 0f;
    }

    public static class Debug
    {
        public static void LogError(string message) { }
        public static void LogWarning(string message) { }
    }
}
