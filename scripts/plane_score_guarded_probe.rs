// Benchmark-only prototype. Caller must supply valid non-overlapping arrays.
#[no_mangle]
pub unsafe extern "C" fn score_guarded(
    points: *const f64,
    point_count: usize,
    planes: *const f64,
    plane_count: usize,
    threshold: f64,
    counts: *mut usize,
    uncertain: *mut u8,
) {
    let points = std::slice::from_raw_parts(points, point_count * 3);
    let planes = std::slice::from_raw_parts(planes, plane_count * 4);
    let counts = std::slice::from_raw_parts_mut(counts, plane_count);
    let uncertain = std::slice::from_raw_parts_mut(uncertain, plane_count);
    for ((plane, count), flag) in planes.chunks_exact(4).zip(counts.iter_mut()).zip(uncertain.iter_mut()) {
        *count = 0;
        *flag = 0;
        for p in points.chunks_exact(3) {
            let a = p[0] * plane[0];
            let b = p[1] * plane[1];
            let c = p[2] * plane[2];
            let distance = (a + b + c + plane[3]).abs();
            let margin = 64.0 * f64::EPSILON * (a.abs() + b.abs() + c.abs() + plane[3].abs() + threshold.abs()) + 64.0 * f64::MIN_POSITIVE;
            if !distance.is_finite() || !margin.is_finite() || (distance - threshold).abs() <= margin {
                *flag = 1;
            }
            if distance <= threshold {
                *count += 1;
            }
        }
    }
}
