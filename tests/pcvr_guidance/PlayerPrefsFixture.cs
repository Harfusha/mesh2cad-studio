// This fixture substitutes only local preference I/O. It is NOT a Unity runtime mock.
namespace UnityEngine
{
    public static class PlayerPrefs
    {
        private static readonly Dictionary<string, string> Values = new();
        public static string GetString(string key, string defaultValue) => Values.GetValueOrDefault(key, defaultValue);
        public static void SetString(string key, string value) => Values[key] = value;
        public static void Save() { }
    }
}
