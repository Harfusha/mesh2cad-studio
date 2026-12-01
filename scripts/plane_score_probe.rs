// Benchmark-only prototype. Caller must supply valid non-overlapping arrays.
#[no_mangle]
pub unsafe extern "C" fn score(
    points: *const f64,
    point_count: usize,
    planes: *const f64,
    plane_count: usize,
    threshold: f64,
    counts: *mut usize,
) {
    let points = std::slice::from_raw_parts(points, point_count * 3);
    let planes = std::slice::from_raw_parts(planes, plane_count * 4);
    let counts = std::slice::from_raw_parts_mut(counts, plane_count);
    for (plane, count) in planes.chunks_exact(4).zip(counts.iter_mut()) {
        *count = points
            .chunks_exact(3)
            .filter(|p| {
                (p[0] * plane[0] + p[1] * plane[1] + p[2] * plane[2] + plane[3]).abs()
                    <= threshold
            })
            .count();
    }
}
