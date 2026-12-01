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
    let max_coord = points.iter().fold(0.0f64, |largest, p| largest.max(p.abs()));
    for ((plane, count), flag) in planes.chunks_exact(4).zip(counts.iter_mut()).zip(uncertain.iter_mut()) {
        *count = 0;
        *flag = 0;
        let scale = max_coord * (plane[0].abs() + plane[1].abs() + plane[2].abs()) + plane[3].abs() + threshold.abs();
        let margin = 64.0 * f64::EPSILON * scale + 64.0 * f64::MIN_POSITIVE;
        if !margin.is_finite() {
            *flag = 1;
            continue;
        }
        let mut nearest = f64::INFINITY;
        for p in points.chunks_exact(3) {
            let distance = (p[0] * plane[0] + p[1] * plane[1] + p[2] * plane[2] + plane[3]).abs();
            nearest = nearest.min((distance - threshold).abs());
            *count += (distance <= threshold) as usize;
        }
        *flag = (nearest <= margin) as u8;
    }
}
