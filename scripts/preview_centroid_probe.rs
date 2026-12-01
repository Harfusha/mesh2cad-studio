// Benchmark-only prototype: caller must supply valid non-overlapping arrays.
#[no_mangle]
pub unsafe extern "C" fn centroid_deltas(
    points: *const f64,
    neighbors: *const usize,
    n: usize,
    k: usize,
    output: *mut f64,
) {
    let points = std::slice::from_raw_parts(points, n * 3);
    let neighbors = std::slice::from_raw_parts(neighbors, n * k);
    let output = std::slice::from_raw_parts_mut(output, n * 3);
    for row in 0..n {
        let mut sum = [0.0f64; 3];
        for &idx in &neighbors[row * k..(row + 1) * k] {
            for axis in 0..3 {
                sum[axis] += points[idx * 3 + axis];
            }
        }
        for axis in 0..3 {
            output[row * 3 + axis] = sum[axis] / k as f64 - points[row * 3 + axis];
        }
    }
}
