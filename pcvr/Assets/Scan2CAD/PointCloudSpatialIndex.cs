#nullable enable

using System;
using System.Collections.Generic;

namespace Scan2CAD.PCVR
{
    public readonly struct PointCloudCellRange
    {
        public readonly int MinX;
        public readonly int MaxX;
        public readonly int MinY;
        public readonly int MaxY;
        public readonly int MinZ;
        public readonly int MaxZ;

        public PointCloudCellRange(int minX, int maxX, int minY, int maxY, int minZ, int maxZ)
        {
            MinX = minX;
            MaxX = maxX;
            MinY = minY;
            MaxY = maxY;
            MinZ = minZ;
            MaxZ = maxZ;
        }
    }

    public sealed class PointCloudSpatialIndex
    {
        private const long MinimumCellVisits = 512;
        private const long MaximumCellVisits = 1_024;
        private readonly float cellSizeMm;
        private readonly Dictionary<PointCloudCell, int> cellHeads;
        private readonly int[] nextPoint;

        private PointCloudSpatialIndex(float cellSize, Dictionary<PointCloudCell, int> heads, int[] next)
        {
            cellSizeMm = cellSize;
            cellHeads = heads;
            nextPoint = next;
        }

        public static PointCloudSpatialIndex? TryCreate(float[]? xyzMm, float cellSizeMm)
        {
            if (xyzMm == null || xyzMm.Length == 0 || xyzMm.Length % 3 != 0 ||
                !IsFinite(cellSizeMm) || cellSizeMm <= 0f)
                return null;

            int pointCount = xyzMm.Length / 3;
            var heads = new Dictionary<PointCloudCell, int>();
            var next = new int[pointCount];
            for (int point = 0; point < pointCount; point++)
            {
                int offset = point * 3;
                float x = xyzMm[offset];
                float y = xyzMm[offset + 1];
                float z = xyzMm[offset + 2];
                if (!IsFinite(x) || !IsFinite(y) || !IsFinite(z) ||
                    !TryCellCoordinate(x, cellSizeMm, out int cellX) ||
                    !TryCellCoordinate(y, cellSizeMm, out int cellY) ||
                    !TryCellCoordinate(z, cellSizeMm, out int cellZ))
                    return null;

                var cell = new PointCloudCell(cellX, cellY, cellZ);
                next[point] = heads.TryGetValue(cell, out int head) ? head : -1;
                heads[cell] = point;
            }
            return new PointCloudSpatialIndex(cellSizeMm, heads, next);
        }

        public bool TryGetCellRange(float xMm, float yMm, float zMm, float radiusMm,
            out PointCloudCellRange range)
        {
            range = default;
            if (!IsFinite(xMm) || !IsFinite(yMm) || !IsFinite(zMm) || !IsFinite(radiusMm))
                return false;

            double radius = Math.Abs((double)radiusMm);
            double extent = Math.Max(Math.Max(Math.Abs((double)xMm), Math.Abs((double)yMm)),
                Math.Max(Math.Abs((double)zMm), radius));
            double margin = Math.Max(0.001, extent * 2e-7);
            if (!TryCellCoordinate(xMm - radius - margin, cellSizeMm, out int minX) ||
                !TryCellCoordinate(xMm + radius + margin, cellSizeMm, out int maxX) ||
                !TryCellCoordinate(yMm - radius - margin, cellSizeMm, out int minY) ||
                !TryCellCoordinate(yMm + radius + margin, cellSizeMm, out int maxY) ||
                !TryCellCoordinate(zMm - radius - margin, cellSizeMm, out int minZ) ||
                !TryCellCoordinate(zMm + radius + margin, cellSizeMm, out int maxZ))
                return false;

            long xCount = (long)maxX - minX + 1;
            long yCount = (long)maxY - minY + 1;
            long zCount = (long)maxZ - minZ + 1;
            long cellVisitLimit = Math.Min(MaximumCellVisits,
                Math.Max(MinimumCellVisits, nextPoint.Length / 48));
            if (xCount <= 0 || yCount <= 0 || zCount <= 0 ||
                maxX == int.MaxValue || maxY == int.MaxValue || maxZ == int.MaxValue ||
                xCount > cellVisitLimit / yCount ||
                xCount * yCount > cellVisitLimit / zCount)
                return false;

            range = new PointCloudCellRange(minX, maxX, minY, maxY, minZ, maxZ);
            return true;
        }

        public int GetCellHead(int x, int y, int z)
        {
            return cellHeads.TryGetValue(new PointCloudCell(x, y, z), out int head) ? head : -1;
        }

        public int GetNextPoint(int pointIndex)
        {
            return nextPoint[pointIndex];
        }

        private static bool TryCellCoordinate(double coordinateMm, float cellSizeMm, out int cell)
        {
            double value = Math.Floor(coordinateMm / cellSizeMm);
            if (double.IsNaN(value) || double.IsInfinity(value) ||
                value < int.MinValue || value > int.MaxValue)
            {
                cell = 0;
                return false;
            }
            cell = (int)value;
            return true;
        }

        private static bool IsFinite(float value)
        {
            return !float.IsNaN(value) && !float.IsInfinity(value);
        }
    }

    internal readonly struct PointCloudCell : IEquatable<PointCloudCell>
    {
        private readonly int x;
        private readonly int y;
        private readonly int z;

        public PointCloudCell(int cellX, int cellY, int cellZ)
        {
            x = cellX;
            y = cellY;
            z = cellZ;
        }

        public bool Equals(PointCloudCell other)
        {
            return x == other.x && y == other.y && z == other.z;
        }

        public override bool Equals(object? obj)
        {
            return obj is PointCloudCell other && Equals(other);
        }

        public override int GetHashCode()
        {
            unchecked
            {
                int hash = x;
                hash = hash * 397 ^ y;
                return hash * 397 ^ z;
            }
        }
    }
}
