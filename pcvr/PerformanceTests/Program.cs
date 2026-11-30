using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;

#if !PCVR_SPATIAL_INDEX_PRESENT
Console.Error.WriteLine("Production PointCloudSpatialIndex is not implemented yet.");
return 2;
#else
using Scan2CAD.PCVR;

const int repeats = 21;
const int queryCount = 64;
var allResults = new List<object>();
if (PointCloudSpatialIndex.TryCreate(new[] { float.NaN, 0f, 0f }, 25f) != null ||
    PointCloudSpatialIndex.TryCreate(new[] { 0f, 0f }, 25f) != null ||
    PointCloudSpatialIndex.TryCreate(new[] { 0f, 0f, 0f }, 0f) != null)
    throw new InvalidOperationException("Malformed point clouds must use the full-scan fallback.");

float[] edgePoints = { -25f, 0f, 0f, -0.001f, 0f, 0f, 0f, 0f, 0f, 25f, 0f, 0f };
PointCloudSpatialIndex edgeIndex = PointCloudSpatialIndex.TryCreate(edgePoints, 25f)
    ?? throw new InvalidOperationException("Valid edge points did not build an index.");
VerifyAdaptiveParity(edgePoints, edgeIndex, new[]
{
    (X: 0f, Y: 0f, Z: 0f), (X: -25f, Y: 0f, Z: 0f), (X: 25f, Y: 0f, Z: 0f)
}, 25f);
float[] densePoints = new float[50_000 * 3];
PointCloudSpatialIndex denseIndex = PointCloudSpatialIndex.TryCreate(densePoints, 25f)
    ?? throw new InvalidOperationException("Valid dense points did not build an index.");
VerifyAdaptiveParity(densePoints, denseIndex, new[] { (X: 0f, Y: 0f, Z: 0f) }, 5f);

foreach (int pointCount in new[] { 12_000, 50_000 })
{
    float[] points = CreateSurface(pointCount);
    var centers = CreateCenters(queryCount);
    foreach (float cellSizeMm in new[] { 10f, 25f, 50f })
    {
        var buildTimer = Stopwatch.StartNew();
        PointCloudSpatialIndex index = PointCloudSpatialIndex.TryCreate(points, cellSizeMm);
        buildTimer.Stop();
        if (index == null) throw new InvalidOperationException("Valid point cloud did not build an index.");

        var radiusResults = new List<object>();
        foreach (float radiusMm in new[] { 5f, 25f, 100f, 200f })
        {
            VerifyParity(points, index, centers, radiusMm);
            VerifyAdaptiveParity(points, index, centers, radiusMm);
            var bruteTimes = new double[repeats];
            var gridTimes = new double[repeats];
            long expectedChecksum = 0;
            long actualChecksum = 0;
            for (int repeat = 0; repeat < repeats; repeat++)
            {
                bool gridFirst = (repeat & 1) != 0;
                if (gridFirst)
                {
                    (gridTimes[repeat], actualChecksum) = TimeGrid(points, index, centers, radiusMm);
                    (bruteTimes[repeat], expectedChecksum) = TimeBrute(points, centers, radiusMm);
                }
                else
                {
                    (bruteTimes[repeat], expectedChecksum) = TimeBrute(points, centers, radiusMm);
                    (gridTimes[repeat], actualChecksum) = TimeGrid(points, index, centers, radiusMm);
                }
            }
            if (expectedChecksum != actualChecksum)
                throw new InvalidOperationException("Timed query checksum differs after parity check.");
            radiusResults.Add(new
            {
                radius_mm = radiusMm,
                brute_median_ms = Median(bruteTimes) * 1000,
                grid_median_ms = Median(gridTimes) * 1000,
                speedup = Median(bruteTimes) / Median(gridTimes),
                brute_times_ms = bruteTimes.Select(value => value * 1000).ToArray(),
                grid_times_ms = gridTimes.Select(value => value * 1000).ToArray(),
                parity = true,
                queries_per_repeat = queryCount
            });
        }
        allResults.Add(new
        {
            points = pointCount,
            cell_size_mm = cellSizeMm,
            index_build_ms = buildTimer.Elapsed.TotalMilliseconds,
            radii = radiusResults
        });
    }
}

string helperPath = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory,
    "..", "..", "..", "..", "Assets", "Scan2CAD", "PointCloudSpatialIndex.cs"));
string helperSha = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(helperPath))).ToLowerInvariant();
string report = JsonSerializer.Serialize(new
{
    benchmark = "PCVR point brush full scan versus spatial hash",
    runtime = System.Runtime.InteropServices.RuntimeInformation.FrameworkDescription,
    os = System.Runtime.InteropServices.RuntimeInformation.OSDescription,
    unity_editor_version = "6000.5.4f1 (source not run in Unity Editor)",
    helper_sha256 = helperSha,
    processor_count = Environment.ProcessorCount,
    repeats,
    results = allResults
}, new JsonSerializerOptions { WriteIndented = true });
if (args.Length == 2 && args[0] == "--output")
    File.WriteAllText(args[1], report + Environment.NewLine);
Console.WriteLine(report);
return 0;

static float[] CreateSurface(int count)
{
    int width = (int)Math.Ceiling(Math.Sqrt(count));
    var points = new float[count * 3];
    for (int i = 0; i < count; i++)
    {
        int x = i % width;
        int y = i / width;
        points[i * 3] = x * 4.5f - width * 2.25f;
        points[i * 3 + 1] = y * 4.5f - width * 2.25f;
        points[i * 3 + 2] = 5f * MathF.Sin(x * 0.031f) * MathF.Cos(y * 0.027f);
    }
    return points;
}

static (float X, float Y, float Z)[] CreateCenters(int count)
{
    var centers = new (float X, float Y, float Z)[count];
    uint state = 0x9e3779b9;
    for (int i = 0; i < count; i++)
    {
        centers[i] = (Next(-500f, 500f), Next(-500f, 500f), Next(-8f, 8f));
    }
    return centers;

    float Next(float min, float max)
    {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        return min + (state / (float)uint.MaxValue) * (max - min);
    }
}

static void VerifyParity(float[] points, PointCloudSpatialIndex index,
    (float X, float Y, float Z)[] centers, float radiusMm)
{
    for (int query = 0; query < centers.Length; query++)
    {
        var brute = new List<int>();
        var accelerated = new List<int>();
        var center = centers[query];
        float radiusSquared = radiusMm * radiusMm;
        for (int point = 0; point < points.Length / 3; point++)
        {
            if (Within(points, point, center, radiusSquared)) brute.Add(point);
        }
        VisitGrid(index, points, center, radiusMm, radiusSquared, point => accelerated.Add(point));
        accelerated.Sort();
        if (!brute.SequenceEqual(accelerated))
            throw new InvalidOperationException($"Parity failed for query {query}, radius {radiusMm}mm.");
    }
}

static void VerifyAdaptiveParity(float[] points, PointCloudSpatialIndex index,
    (float X, float Y, float Z)[] centers, float radiusMm)
{
    int pointCount = points.Length / 3;
    int maximumCandidates = Math.Max(1, pointCount / 8);
    var candidates = new List<int>(maximumCandidates);
    float radiusSquared = radiusMm * radiusMm;
    foreach (var center in centers)
    {
        var brute = new List<int>();
        var accelerated = new List<int>();
        for (int point = 0; point < pointCount; point++)
            if (Within(points, point, center, radiusSquared)) brute.Add(point);

        candidates.Clear();
        bool indexed = index.TryGetCellRange(center.X, center.Y, center.Z, radiusMm,
            out PointCloudCellRange range);
        if (indexed)
        {
            for (int x = range.MinX; x <= range.MaxX && indexed; x++)
            for (int y = range.MinY; y <= range.MaxY && indexed; y++)
            for (int z = range.MinZ; z <= range.MaxZ; z++)
            {
                int point = index.GetCellHead(x, y, z);
                while (point >= 0)
                {
                    if (candidates.Count == maximumCandidates)
                    {
                        indexed = false;
                        candidates.Clear();
                        break;
                    }
                    candidates.Add(point);
                    point = index.GetNextPoint(point);
                }
            }
        }
        if (indexed)
        {
            foreach (int point in candidates)
                if (Within(points, point, center, radiusSquared)) accelerated.Add(point);
        }
        else
        {
            for (int point = 0; point < pointCount; point++)
                if (Within(points, point, center, radiusSquared)) accelerated.Add(point);
        }
        accelerated.Sort();
        if (!brute.SequenceEqual(accelerated))
            throw new InvalidOperationException("Adaptive index/fallback parity failed.");
    }
}

static (double Elapsed, long Checksum) TimeBrute(float[] points,
    (float X, float Y, float Z)[] centers, float radiusMm)
{
    float radiusSquared = radiusMm * radiusMm;
    long checksum = 0;
    var timer = Stopwatch.StartNew();
    foreach (var center in centers)
    for (int point = 0; point < points.Length / 3; point++)
        if (Within(points, point, center, radiusSquared)) checksum += point + 1;
    timer.Stop();
    return (timer.Elapsed.TotalSeconds, checksum);
}

static (double Elapsed, long Checksum) TimeGrid(float[] points,
    PointCloudSpatialIndex index, (float X, float Y, float Z)[] centers, float radiusMm)
{
    float radiusSquared = radiusMm * radiusMm;
    int pointCount = points.Length / 3;
    int maximumCandidates = pointCount / 8;
    var candidates = new List<int>(maximumCandidates);
    long checksum = 0;
    var timer = Stopwatch.StartNew();
    foreach (var center in centers)
    {
        candidates.Clear();
        bool indexed = false;
        if (index.TryGetCellRange(center.X, center.Y, center.Z, radiusMm, out PointCloudCellRange range))
        {
            indexed = true;
            for (int x = range.MinX; x <= range.MaxX && indexed; x++)
            for (int y = range.MinY; y <= range.MaxY && indexed; y++)
            for (int z = range.MinZ; z <= range.MaxZ; z++)
            {
                int point = index.GetCellHead(x, y, z);
                while (point >= 0)
                {
                    if (candidates.Count == maximumCandidates)
                    {
                        indexed = false;
                        candidates.Clear();
                        break;
                    }
                    candidates.Add(point);
                    point = index.GetNextPoint(point);
                }
            }
        }

        if (indexed)
        {
            for (int i = 0; i < candidates.Count; i++)
            {
                int point = candidates[i];
                if (Within(points, point, center, radiusSquared)) checksum += point + 1;
            }
        }
        else
        {
            for (int point = 0; point < pointCount; point++)
                if (Within(points, point, center, radiusSquared)) checksum += point + 1;
        }
    }
    timer.Stop();
    return (timer.Elapsed.TotalSeconds, checksum);
}

static void VisitGrid(PointCloudSpatialIndex index, float[] points,
    (float X, float Y, float Z) center, float radiusMm, float radiusSquared,
    Action<int> visit)
{
    if (!index.TryGetCellRange(center.X, center.Y, center.Z, radiusMm, out PointCloudCellRange range))
    {
        int count = points.Length / 3;
        for (int point = 0; point < count; point++)
            if (Within(points, point, center, radiusSquared)) visit(point);
        return;
    }
    for (int x = range.MinX; x <= range.MaxX; x++)
    for (int y = range.MinY; y <= range.MaxY; y++)
    for (int z = range.MinZ; z <= range.MaxZ; z++)
    {
        int point = index.GetCellHead(x, y, z);
        while (point >= 0)
        {
            if (Within(points, point, center, radiusSquared)) visit(point);
            point = index.GetNextPoint(point);
        }
    }
}

static bool Within(float[] points, int point, (float X, float Y, float Z) center, float radiusSquared)
{
    float dx = points[point * 3] - center.X;
    float dy = points[point * 3 + 1] - center.Y;
    float dz = points[point * 3 + 2] - center.Z;
    return dx * dx + dy * dy + dz * dz <= radiusSquared;
}

static double Median(double[] values)
{
    double[] ordered = values.Order().ToArray();
    return ordered[ordered.Length / 2];
}
#endif
