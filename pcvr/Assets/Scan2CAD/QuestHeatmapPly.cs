#nullable enable
using System;
using System.Globalization;
using System.IO;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    internal static class QuestHeatmapPly
    {
        internal static (float[] Points, Color[] Colors) Parse(string text, int expectedCount)
        {
            using (var reader = new StringReader(text))
            {
                if (reader.ReadLine() != "ply" || reader.ReadLine() != "format ascii 1.0")
                    throw new FormatException("Unsupported heatmap PLY format");
                string? line;
                int vertexCount = -1;
                int property = 0;
                string[] expected = { "property float x", "property float y", "property float z",
                    "property uchar red", "property uchar green", "property uchar blue" };
                bool endHeader = false;
                while ((line = reader.ReadLine()) != null)
                {
                    if (line.StartsWith("element vertex ", StringComparison.Ordinal))
                        vertexCount = int.Parse(line.Substring(15), CultureInfo.InvariantCulture);
                    else if (property < expected.Length && line.StartsWith("property ", StringComparison.Ordinal))
                    {
                        if (line != expected[property++]) throw new FormatException("Unexpected heatmap PLY property");
                    }
                    else if (line == "end_header") { endHeader = true; break; }
                }
                if (!endHeader || vertexCount != expectedCount || vertexCount <= 0 || vertexCount > 500000 || property != 6)
                    throw new FormatException("Invalid heatmap PLY header");

                var points = new float[vertexCount * 3];
                var colors = new Color[vertexCount];
                Span<int> positions = stackalloc int[12];
                for (int i = 0; i < vertexCount; ++i)
                {
                    string row = reader.ReadLine() ?? "";
                    int count = 0, pos = 0;
                    while (pos < row.Length)
                    {
                        while (pos < row.Length && char.IsWhiteSpace(row[pos])) ++pos;
                        if (pos == row.Length) break;
                        if (count == 6) throw new FormatException("Invalid heatmap PLY vertex");
                        positions[count * 2] = pos;
                        while (pos < row.Length && !char.IsWhiteSpace(row[pos])) ++pos;
                        positions[count * 2 + 1] = pos - positions[count * 2];
                        ++count;
                    }
                    if (count != 6) throw new FormatException("Invalid heatmap PLY vertex");
                    float x = float.Parse(row.AsSpan(positions[0], positions[1]), NumberStyles.Float | NumberStyles.AllowThousands, CultureInfo.InvariantCulture);
                    float y = float.Parse(row.AsSpan(positions[2], positions[3]), NumberStyles.Float | NumberStyles.AllowThousands, CultureInfo.InvariantCulture);
                    float z = float.Parse(row.AsSpan(positions[4], positions[5]), NumberStyles.Float | NumberStyles.AllowThousands, CultureInfo.InvariantCulture);
                    int r = int.Parse(row.AsSpan(positions[6], positions[7]), NumberStyles.Integer, CultureInfo.InvariantCulture);
                    int g = int.Parse(row.AsSpan(positions[8], positions[9]), NumberStyles.Integer, CultureInfo.InvariantCulture);
                    int b = int.Parse(row.AsSpan(positions[10], positions[11]), NumberStyles.Integer, CultureInfo.InvariantCulture);
                    if (!Finite(x) || !Finite(y) || !Finite(z) || Math.Abs(x) > 1e9f ||
                        Math.Abs(y) > 1e9f || Math.Abs(z) > 1e9f ||
                        r < 0 || r > 255 || g < 0 || g > 255 || b < 0 || b > 255)
                        throw new FormatException("Out-of-range heatmap PLY vertex");
                    int point = i * 3;
                    points[point] = x;
                    points[point + 1] = y;
                    points[point + 2] = z;
                    colors[i] = new Color(r / 255f, g / 255f, b / 255f, 1f);
                }
                return (points, colors);
            }
        }

        private static bool Finite(float value) => !float.IsNaN(value) && !float.IsInfinity(value);
    }
}
