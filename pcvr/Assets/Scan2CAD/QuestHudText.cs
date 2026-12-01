using System;
using System.Collections.Generic;
using System.Globalization;

namespace Scan2CAD.PCVR
{
    /// <summary>Bounded display text. Full names and messages remain in technical details.</summary>
    public static class QuestHudText
    {
        public static string ShortLabel(string value, int maxElements = 48)
        {
            if (string.IsNullOrWhiteSpace(value)) return "";
            string line = value.Replace('\r', ' ').Replace('\n', ' ').Trim();
            if (line.Length <= maxElements) return line;
            var elements = new StringInfo(line);
            if (elements.LengthInTextElements <= maxElements) return line;
            return elements.SubstringByTextElements(0, Math.Max(1, maxElements - 1)) + "…";
        }

        // Wrap at word boundaries, but split long IDs so nothing can silently disappear.
        public static List<string> Pages(string value, int columns = 40, int linesPerPage = 4)
        {
            if (columns < 2 || linesPerPage < 1) throw new ArgumentOutOfRangeException();
            var lines = new List<string>();
            foreach (string original in (value ?? "").Replace("\r", "").Split('\n'))
            {
                string remaining = original.Trim();
                if (remaining.Length == 0) { lines.Add(""); continue; }
                while (remaining.Length > columns)
                {
                    int split = remaining.LastIndexOf(' ', columns, columns + 1);
                    if (split <= 0) split = columns;
                    if (char.IsHighSurrogate(remaining[split - 1])) split--;
                    lines.Add(remaining.Substring(0, split).TrimEnd());
                    remaining = remaining.Substring(split).TrimStart();
                }
                if (remaining.Length > 0) lines.Add(remaining);
            }
            var pages = new List<string>();
            for (int first = 0; first < lines.Count; first += linesPerPage)
                pages.Add(string.Join("\n", lines.GetRange(first, Math.Min(linesPerPage, lines.Count - first))));
            if (pages.Count == 0) pages.Add("");
            return pages;
        }
    }
}
