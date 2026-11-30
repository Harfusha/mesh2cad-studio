using Scan2CAD.PCVR;

var checks = 0;
CheckInvalidInputs();
CheckCellBoundariesAndNegativeCoordinates();
CheckRandomizedBrushParity();
CheckOversizedQueriesRequestFallback();
CheckLargeCellRangeRequestsFallback();
CheckDenseCloudKeepsLargeGridRange();
Console.WriteLine($"PASS: {checks} spatial-index regression checks");

void CheckInvalidInputs()
{
    Expect(PointCloudSpatialIndex.TryCreate(null, 25f) is null, "null point cloud rejected");
    Expect(PointCloudSpatialIndex.TryCreate(Array.Empty<float>(), 25f) is null, "empty point cloud rejected");
    Expect(PointCloudSpatialIndex.TryCreate(new[] { 1f, 2f }, 25f) is null, "incomplete xyz tuple rejected");
    Expect(PointCloudSpatialIndex.TryCreate(new[] { 1f, 2f, 3f }, 0f) is null, "zero cell size rejected");
    Expect(PointCloudSpatialIndex.TryCreate(new[] { 1f, 2f, 3f }, float.NaN) is null, "NaN cell size rejected");
    Expect(PointCloudSpatialIndex.TryCreate(new[] { float.PositiveInfinity, 0f, 0f }, 25f) is null,
        "infinite point coordinate rejected");
    Expect(PointCloudSpatialIndex.TryCreate(new[] { float.NaN, 0f, 0f }, 25f) is null,
        "NaN point coordinate rejected");
    Expect(PointCloudSpatialIndex.TryCreate(new[] { float.MaxValue, 0f, 0f }, 1f) is null,
        "cell coordinate overflow rejected");
}

void CheckCellBoundariesAndNegativeCoordinates()
{
    float[] points =
    {
        -25f, 0f, 0f,
        -0.001f, 0f, 0f,
        0f, 0f, 0f,
        24.999f, 0f, 0f,
        25f, 0f, 0f,
        0f, -25f, 0f
    };
    var index = PointCloudSpatialIndex.TryCreate(points, 25f)!;
    var candidates = CollectCandidates(index, 0f, 0f, 0f, 25f);
    var actual = FilterWithinRadius(points, candidates, 0f, 0f, 0f, 25f);
    var expected = FilterWithinRadius(points, Enumerable.Range(0, points.Length / 3), 0f, 0f, 0f, 25f);
    Expect(actual.SetEquals(expected), "negative and exact cell boundaries preserve brush result");
    Expect(actual.Contains(0) && actual.Contains(4) && actual.Contains(5), "inclusive sphere boundary retained");

    Expect(index.TryGetCellRange(0f, 0f, 0f, -25f, out var negativeRadius), "negative radius query accepted");
    Expect(index.TryGetCellRange(0f, 0f, 0f, 25f, out var positiveRadius), "positive radius query accepted");
    Expect(negativeRadius.MinX == positiveRadius.MinX && negativeRadius.MaxX == positiveRadius.MaxX &&
        negativeRadius.MinY == positiveRadius.MinY && negativeRadius.MaxY == positiveRadius.MaxY &&
        negativeRadius.MinZ == positiveRadius.MinZ && negativeRadius.MaxZ == positiveRadius.MaxZ,
        "negative radius uses same conservative cell range");
}

void CheckLargeCellRangeRequestsFallback()
{
    var index = PointCloudSpatialIndex.TryCreate(new[] { 0f, 0f, 0f }, 50f)!;
    Expect(!index.TryGetCellRange(0f, 0f, 0f, 200f, out _),
        "large 200 mm brush range uses full-scan fallback");
}

void CheckDenseCloudKeepsLargeGridRange()
{
    var index = PointCloudSpatialIndex.TryCreate(new float[50_000 * 3], 25f)!;
    Expect(index.TryGetCellRange(0f, 0f, 0f, 100f, out _),
        "50,000-point cloud retains measured 100 mm grid range");
}

void CheckRandomizedBrushParity()
{
    var random = new Random(20261130);
    const int pointCount = 10_007;
    var points = new float[pointCount * 3];
    for (int i = 0; i < points.Length; i++)
        points[i] = (float)(random.NextDouble() * 2000d - 1000d);

    var index = PointCloudSpatialIndex.TryCreate(points, 25f)!;
    int queryCount = 0;
    for (int query = 0; query < 160; query++)
    {
        float x = (float)(random.NextDouble() * 1800d - 900d);
        float y = (float)(random.NextDouble() * 1800d - 900d);
        float z = (float)(random.NextDouble() * 1800d - 900d);
        float radius = (query % 3) switch { 0 => 5f, 1 => 25f, _ => 50f };
        var candidates = CollectCandidates(index, x, y, z, radius);
        Expect(candidates.Count == candidates.Distinct().Count(), "cell traversal emits each point once");
        var actual = FilterWithinRadius(points, candidates, x, y, z, radius);
        var expected = FilterWithinRadius(points, Enumerable.Range(0, pointCount), x, y, z, radius);
        Expect(actual.SetEquals(expected), $"seeded randomized query {query} matches full scan");
        queryCount++;
    }
    Console.WriteLine($"  parity: {queryCount} seeded queries x {pointCount:N0} points");
}

void CheckOversizedQueriesRequestFallback()
{
    var index = PointCloudSpatialIndex.TryCreate(new[] { 0f, 0f, 0f }, 25f)!;
    Expect(!index.TryGetCellRange(0f, 0f, 0f, 125f, out _), "large brush exceeds visit budget");
    Expect(!index.TryGetCellRange(float.MaxValue, 0f, 0f, 1f, out _), "unrepresentable query requests fallback");
    Expect(!index.TryGetCellRange(0f, 0f, 0f, float.PositiveInfinity, out _), "infinite radius requests fallback");
}

List<int> CollectCandidates(PointCloudSpatialIndex index, float x, float y, float z, float radius)
{
    Expect(index.TryGetCellRange(x, y, z, radius, out var range), "bounded query produces cell range");
    var candidates = new List<int>();
    for (int cx = range.MinX; cx <= range.MaxX; cx++)
    for (int cy = range.MinY; cy <= range.MaxY; cy++)
    for (int cz = range.MinZ; cz <= range.MaxZ; cz++)
        for (int point = index.GetCellHead(cx, cy, cz); point >= 0; point = index.GetNextPoint(point))
            candidates.Add(point);
    return candidates;
}

HashSet<int> FilterWithinRadius(float[] points, IEnumerable<int> candidates, float x, float y, float z, float radius)
{
    float radiusSquared = radius * radius;
    var result = new HashSet<int>();
    foreach (int point in candidates)
    {
        int offset = point * 3;
        float dx = points[offset] - x;
        float dy = points[offset + 1] - y;
        float dz = points[offset + 2] - z;
        if (dx * dx + dy * dy + dz * dz <= radiusSquared)
            result.Add(point);
    }
    return result;
}

void Expect(bool condition, string description)
{
    if (!condition)
        throw new InvalidOperationException($"FAIL: {description}");
    checks++;
}
