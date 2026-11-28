use std::collections::HashMap;
use std::os::raw::{c_char, c_double, c_int};

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BoundingBoxResult {
    pub min_x: c_double,
    pub min_y: c_double,
    pub min_z: c_double,
    pub max_x: c_double,
    pub max_y: c_double,
    pub max_z: c_double,
    pub center_x: c_double,
    pub center_y: c_double,
    pub center_z: c_double,
    pub extent_x: c_double,
    pub extent_y: c_double,
    pub extent_z: c_double,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PlaneRansacResult {
    pub normal_x: c_double,
    pub normal_y: c_double,
    pub normal_z: c_double,
    pub d: c_double,
    pub inlier_count: c_int,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CylinderRansacResult {
    pub axis_x: c_double,
    pub axis_y: c_double,
    pub axis_z: c_double,
    pub center_x: c_double,
    pub center_y: c_double,
    pub center_z: c_double,
    pub radius: c_double,
    pub inlier_count: c_int,
    pub rms_error: c_double,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DeviationStatsResult {
    pub min_deviation: c_double,
    pub max_deviation: c_double,
    pub mean_deviation: c_double,
    pub rms_deviation: c_double,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SphereRansacResult {
    pub center_x: c_double,
    pub center_y: c_double,
    pub center_z: c_double,
    pub radius: c_double,
    pub inlier_count: c_int,
    pub rms_error: c_double,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BatchNearestResult {
    pub min_deviation: c_double,
    pub max_deviation: c_double,
    pub mean_deviation: c_double,
    pub rms_deviation: c_double,
    pub inlier_count: c_int,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Circle2DResult {
    pub center_x: c_double,
    pub center_y: c_double,
    pub radius: c_double,
    pub rms_error: c_double,
    pub inlier_count: c_int,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SymmetryEvalResult {
    pub mean_error: c_double,
    pub rms_error: c_double,
    pub max_error: c_double,
    pub symmetric_ratio: c_double,
    pub inlier_count: c_int,
}

type VoxelKey = (i64, i64, i64);
type VoxelAccum = (f64, f64, f64, usize);

fn unique_voxel_first_indices(coords: &[c_int]) -> Option<Vec<c_int>> {
    if !coords.len().is_multiple_of(3) {
        return None;
    }
    let mut first_by_voxel = HashMap::with_capacity(coords.len() / 3);
    for (index, xyz) in coords.chunks_exact(3).enumerate() {
        first_by_voxel
            .entry((xyz[0], xyz[1], xyz[2]))
            .or_insert(index as c_int);
    }
    let mut voxels: Vec<_> = first_by_voxel.into_iter().collect();
    voxels.sort_unstable_by_key(|(key, _)| *key);
    Some(voxels.into_iter().map(|(_, index)| index).collect())
}

/// Computes axis-aligned bounding box and extents for points [N * 3].
pub fn compute_bounding_box(coords: &[f64]) -> Option<BoundingBoxResult> {
    if coords.len() < 3 || !coords.len().is_multiple_of(3) {
        return None;
    }
    let mut min_x = f64::INFINITY;
    let mut min_y = f64::INFINITY;
    let mut min_z = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    let mut max_z = f64::NEG_INFINITY;

    let (chunks, _) = coords.as_chunks::<3>();
    for chunk in chunks {
        let x = chunk[0];
        let y = chunk[1];
        let z = chunk[2];
        if x < min_x {
            min_x = x;
        }
        if x > max_x {
            max_x = x;
        }
        if y < min_y {
            min_y = y;
        }
        if y > max_y {
            max_y = y;
        }
        if z < min_z {
            min_z = z;
        }
        if z > max_z {
            max_z = z;
        }
    }

    Some(BoundingBoxResult {
        min_x,
        min_y,
        min_z,
        max_x,
        max_y,
        max_z,
        center_x: (min_x + max_x) * 0.5,
        center_y: (min_y + max_y) * 0.5,
        center_z: (min_z + max_z) * 0.5,
        extent_x: max_x - min_x,
        extent_y: max_y - min_y,
        extent_z: max_z - min_z,
    })
}

/// Spatial voxel grid downsampling. Returns downsampled flat coords [M * 3].
pub fn voxel_downsample(coords: &[f64], voxel_size: f64) -> Vec<f64> {
    if coords.len() < 3
        || !coords.len().is_multiple_of(3)
        || !voxel_size.is_finite()
        || voxel_size <= 0.0
        || coords.iter().any(|value| !value.is_finite())
    {
        return Vec::new();
    }
    let mut grid: HashMap<VoxelKey, VoxelAccum> = HashMap::new();

    let (chunks, _) = coords.as_chunks::<3>();
    for chunk in chunks {
        let x = chunk[0];
        let y = chunk[1];
        let z = chunk[2];
        let scaled = [
            (x / voxel_size).floor(),
            (y / voxel_size).floor(),
            (z / voxel_size).floor(),
        ];
        if scaled.iter().any(|value| {
            !value.is_finite() || *value < i64::MIN as f64 || *value >= i64::MAX as f64
        }) {
            return Vec::new();
        }
        let key = (scaled[0] as i64, scaled[1] as i64, scaled[2] as i64);
        let entry = grid.entry(key).or_insert((0.0, 0.0, 0.0, 0));
        entry.0 += x;
        entry.1 += y;
        entry.2 += z;
        entry.3 += 1;
    }

    let mut entries: Vec<_> = grid.into_iter().collect();
    entries.sort_unstable_by_key(|(key, _)| *key);
    let mut result = Vec::with_capacity(entries.len() * 3);
    for (_, (sx, sy, sz, count)) in entries {
        let c = count as f64;
        result.push(sx / c);
        result.push(sy / c);
        result.push(sz / c);
    }
    result
}

/// Reports the voxel representative and output-order contract used by the bridge.
#[no_mangle]
pub extern "C" fn s2c_rust_voxel_version() -> c_int {
    2
}

/// Fast deterministic RANSAC plane fitting on flat point array.
pub fn fit_plane_ransac(
    coords: &[f64],
    distance_threshold: f64,
    max_iterations: usize,
) -> Option<PlaneRansacResult> {
    let n = coords.len() / 3;
    if n < 3 || distance_threshold <= 0.0 {
        return None;
    }

    let mut best_inliers = 0;
    let mut best_plane = (0.0, 0.0, 1.0, 0.0);

    let iters = max_iterations.clamp(10, 500);
    let step = (n / 3).max(1);

    for iter in 0..iters {
        let i1 = (iter * 17 + 1) % n;
        let i2 = (i1 + step) % n;
        let i3 = (i2 + step) % n;
        if i1 == i2 || i2 == i3 || i1 == i3 {
            continue;
        }

        let p1 = [coords[i1 * 3], coords[i1 * 3 + 1], coords[i1 * 3 + 2]];
        let p2 = [coords[i2 * 3], coords[i2 * 3 + 1], coords[i2 * 3 + 2]];
        let p3 = [coords[i3 * 3], coords[i3 * 3 + 1], coords[i3 * 3 + 2]];

        let v1 = [p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]];
        let v2 = [p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2]];

        // Cross product v1 x v2
        let nx = v1[1] * v2[2] - v1[2] * v2[1];
        let ny = v1[2] * v2[0] - v1[0] * v2[2];
        let nz = v1[0] * v2[1] - v1[1] * v2[0];
        let norm = (nx * nx + ny * ny + nz * nz).sqrt();
        if norm < 1e-9 {
            continue;
        }
        let nx = nx / norm;
        let ny = ny / norm;
        let nz = nz / norm;
        let d = -(nx * p1[0] + ny * p1[1] + nz * p1[2]);

        let mut inliers = 0;
        let (chunks, _) = coords.as_chunks::<3>();
        for chunk in chunks {
            let dist = (nx * chunk[0] + ny * chunk[1] + nz * chunk[2] + d).abs();
            if dist <= distance_threshold {
                inliers += 1;
            }
        }

        if inliers > best_inliers {
            best_inliers = inliers;
            best_plane = (nx, ny, nz, d);
        }
    }

    Some(PlaneRansacResult {
        normal_x: best_plane.0,
        normal_y: best_plane.1,
        normal_z: best_plane.2,
        d: best_plane.3,
        inlier_count: best_inliers as c_int,
    })
}

/// Fast deterministic RANSAC cylinder fitting on flat point array [N * 3].
pub fn fit_cylinder_ransac(
    coords: &[f64],
    distance_threshold: f64,
    max_iterations: usize,
) -> Option<CylinderRansacResult> {
    let n = coords.len() / 3;
    if n < 6 || distance_threshold <= 0.0 {
        return None;
    }
    let (chunks, _) = coords.as_chunks::<3>();

    let (sum_x, sum_y, sum_z) = chunks
        .iter()
        .fold((0.0, 0.0, 0.0), |(ax, ay, az), [x, y, z]| {
            (ax + x, ay + y, az + z)
        });
    let center = [sum_x / n as f64, sum_y / n as f64, sum_z / n as f64];

    let mut candidate_axes: Vec<[f64; 3]> = vec![[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];

    let iters = max_iterations.clamp(10, 500);
    for i in 0..iters {
        let i1 = (i * 37 + 1) % n;
        let i2 = (i * 73 + 17) % n;
        if i1 == i2 {
            continue;
        }
        let p1 = chunks[i1];
        let p2 = chunks[i2];
        let dx = p2[0] - p1[0];
        let dy = p2[1] - p1[1];
        let dz = p2[2] - p1[2];
        let len = (dx * dx + dy * dy + dz * dz).sqrt();
        if len > 1e-4 {
            candidate_axes.push([dx / len, dy / len, dz / len]);
        }
    }

    let mut best_inliers = 0;
    let mut best_axis = [0.0, 0.0, 1.0];
    let mut best_radius = 0.0;
    let mut best_rms = 0.0;

    for axis in candidate_axes {
        let mut sum_r = 0.0;
        let mut sample_count = 0;
        let step = (n / 100).max(1);
        for chunk in chunks.iter().step_by(step) {
            let vx = chunk[0] - center[0];
            let vy = chunk[1] - center[1];
            let vz = chunk[2] - center[2];
            let dot = vx * axis[0] + vy * axis[1] + vz * axis[2];
            let perp_x = vx - dot * axis[0];
            let perp_y = vy - dot * axis[1];
            let perp_z = vz - dot * axis[2];
            let r = (perp_x * perp_x + perp_y * perp_y + perp_z * perp_z).sqrt();
            sum_r += r;
            sample_count += 1;
        }
        if sample_count == 0 {
            continue;
        }
        let cand_radius = sum_r / sample_count as f64;
        if cand_radius <= 0.0 {
            continue;
        }

        let mut inliers = 0;
        let mut sum_sq_err = 0.0;
        for chunk in chunks {
            let vx = chunk[0] - center[0];
            let vy = chunk[1] - center[1];
            let vz = chunk[2] - center[2];
            let dot = vx * axis[0] + vy * axis[1] + vz * axis[2];
            let perp_x = vx - dot * axis[0];
            let perp_y = vy - dot * axis[1];
            let perp_z = vz - dot * axis[2];
            let r = (perp_x * perp_x + perp_y * perp_y + perp_z * perp_z).sqrt();
            let err = (r - cand_radius).abs();
            if err <= distance_threshold {
                inliers += 1;
                sum_sq_err += err * err;
            }
        }

        if inliers > best_inliers {
            best_inliers = inliers;
            best_axis = axis;
            best_radius = cand_radius;
            best_rms = (sum_sq_err / inliers.max(1) as f64).sqrt();
        }
    }

    if best_inliers == 0 {
        return None;
    }

    Some(CylinderRansacResult {
        axis_x: best_axis[0],
        axis_y: best_axis[1],
        axis_z: best_axis[2],
        center_x: center[0],
        center_y: center[1],
        center_z: center[2],
        radius: best_radius,
        inlier_count: best_inliers as c_int,
        rms_error: best_rms,
    })
}

/// Compute signed point-to-plane deviations and return statistical aggregate summary.
pub fn compute_plane_deviations(
    coords: &[f64],
    normal: [f64; 3],
    d: f64,
    out_deviations: &mut [f64],
) -> Option<DeviationStatsResult> {
    let n = coords.len() / 3;
    if n == 0 || out_deviations.len() < n {
        return None;
    }
    let (chunks, _) = coords.as_chunks::<3>();
    let mut min_dev = f64::INFINITY;
    let mut max_dev = f64::NEG_INFINITY;
    let mut sum_dev = 0.0;
    let mut sum_sq = 0.0;

    for (i, chunk) in chunks.iter().enumerate() {
        let dev = normal[0] * chunk[0] + normal[1] * chunk[1] + normal[2] * chunk[2] + d;
        out_deviations[i] = dev;
        if dev < min_dev {
            min_dev = dev;
        }
        if dev > max_dev {
            max_dev = dev;
        }
        sum_dev += dev;
        sum_sq += dev * dev;
    }

    Some(DeviationStatsResult {
        min_deviation: min_dev,
        max_deviation: max_dev,
        mean_deviation: sum_dev / n as f64,
        rms_deviation: (sum_sq / n as f64).sqrt(),
    })
}

/// Fit 3D sphere to point cloud using RANSAC.
pub fn fit_sphere_ransac(
    coords: &[f64],
    distance_threshold: f64,
    max_iterations: usize,
) -> Option<SphereRansacResult> {
    if coords.len() < 12 || !coords.len().is_multiple_of(3) {
        return None;
    }
    let (points, _) = coords.as_chunks::<3>();
    let n = points.len();
    if n < 4 {
        return None;
    }

    let mut best_inliers = 0;
    let mut best_rms = f64::INFINITY;
    let mut best_center = [0.0, 0.0, 0.0];
    let mut best_radius = 0.0;

    let mut rng_state: u64 = 0x853c49e6748fea9b ^ (n as u64);
    let mut next_rand = || -> usize {
        rng_state = rng_state
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        ((rng_state >> 33) as usize) % n
    };

    let iterations = max_iterations.clamp(10, 500);
    for _ in 0..iterations {
        let i1 = next_rand();
        let mut i2 = next_rand();
        while i2 == i1 {
            i2 = next_rand();
        }
        let mut i3 = next_rand();
        while i3 == i1 || i3 == i2 {
            i3 = next_rand();
        }
        let mut i4 = next_rand();
        while i4 == i1 || i4 == i2 || i4 == i3 {
            i4 = next_rand();
        }

        let p1 = points[i1];
        let p2 = points[i2];
        let p3 = points[i3];
        let p4 = points[i4];

        let a1 = [
            2.0 * (p2[0] - p1[0]),
            2.0 * (p2[1] - p1[1]),
            2.0 * (p2[2] - p1[2]),
        ];
        let a2 = [
            2.0 * (p3[0] - p1[0]),
            2.0 * (p3[1] - p1[1]),
            2.0 * (p3[2] - p1[2]),
        ];
        let a3 = [
            2.0 * (p4[0] - p1[0]),
            2.0 * (p4[1] - p1[1]),
            2.0 * (p4[2] - p1[2]),
        ];

        let sq = |p: [f64; 3]| p[0] * p[0] + p[1] * p[1] + p[2] * p[2];
        let b1 = sq(p2) - sq(p1);
        let b2 = sq(p3) - sq(p1);
        let b3 = sq(p4) - sq(p1);

        let det = a1[0] * (a2[1] * a3[2] - a2[2] * a3[1]) - a1[1] * (a2[0] * a3[2] - a2[2] * a3[0])
            + a1[2] * (a2[0] * a3[1] - a2[1] * a3[0]);

        if det.abs() < 1e-9 {
            continue;
        }

        let det_x = b1 * (a2[1] * a3[2] - a2[2] * a3[1]) - a1[1] * (b2 * a3[2] - a2[2] * b3)
            + a1[2] * (b2 * a3[1] - a2[1] * b3);

        let det_y = a1[0] * (b2 * a3[2] - a2[2] * b3) - b1 * (a2[0] * a3[2] - a2[2] * a3[0])
            + a1[2] * (a2[0] * b3 - b2 * a3[0]);

        let det_z = a1[0] * (a2[1] * b3 - b2 * a3[1]) - a1[1] * (a2[0] * b3 - b2 * a3[0])
            + b1 * (a2[0] * a3[1] - a2[1] * a3[0]);

        let cx = det_x / det;
        let cy = det_y / det;
        let cz = det_z / det;

        let radius = ((p1[0] - cx).powi(2) + (p1[1] - cy).powi(2) + (p1[2] - cz).powi(2)).sqrt();
        if radius <= 0.0 || radius > 10_000.0 || !radius.is_finite() {
            continue;
        }

        let mut inlier_count = 0;
        let mut sq_err_sum = 0.0;
        for pt in points {
            let dist_to_c =
                ((pt[0] - cx).powi(2) + (pt[1] - cy).powi(2) + (pt[2] - cz).powi(2)).sqrt();
            let err = (dist_to_c - radius).abs();
            if err <= distance_threshold {
                inlier_count += 1;
                sq_err_sum += err * err;
            }
        }

        if inlier_count > best_inliers
            || (inlier_count == best_inliers && sq_err_sum < best_rms * (best_inliers as f64))
        {
            best_inliers = inlier_count;
            best_rms = (sq_err_sum / (inlier_count as f64).max(1.0)).sqrt();
            best_center = [cx, cy, cz];
            best_radius = radius;
        }
    }

    if best_inliers >= 4 {
        Some(SphereRansacResult {
            center_x: best_center[0],
            center_y: best_center[1],
            center_z: best_center[2],
            radius: best_radius,
            inlier_count: best_inliers as c_int,
            rms_error: best_rms,
        })
    } else {
        None
    }
}

struct KdNode {
    point_idx: usize,
    axis: usize,
    left: Option<usize>,
    right: Option<usize>,
}

fn build_kdtree_recursive(
    nodes: &mut Vec<KdNode>,
    indices: &mut [usize],
    points: &[[f64; 3]],
    depth: usize,
) -> Option<usize> {
    if indices.is_empty() {
        return None;
    }
    let axis = depth % 3;
    let mid = indices.len() / 2;
    indices.select_nth_unstable_by(mid, |&a, &b| {
        points[a][axis]
            .partial_cmp(&points[b][axis])
            .unwrap_or(std::cmp::Ordering::Equal)
    });

    let node_idx = nodes.len();
    nodes.push(KdNode {
        point_idx: indices[mid],
        axis,
        left: None,
        right: None,
    });

    let (left_slice, rest) = indices.split_at_mut(mid);
    let right_slice = &mut rest[1..];

    let left = build_kdtree_recursive(nodes, left_slice, points, depth + 1);
    let right = build_kdtree_recursive(nodes, right_slice, points, depth + 1);

    nodes[node_idx].left = left;
    nodes[node_idx].right = right;

    Some(node_idx)
}

fn kdtree_nearest(
    nodes: &[KdNode],
    points: &[[f64; 3]],
    node_idx: usize,
    query: [f64; 3],
    best_dist_sq: &mut f64,
    best_idx: &mut usize,
) {
    let node = &nodes[node_idx];
    let pt = points[node.point_idx];
    let dx = query[0] - pt[0];
    let dy = query[1] - pt[1];
    let dz = query[2] - pt[2];
    let dist_sq = dx * dx + dy * dy + dz * dz;

    if dist_sq < *best_dist_sq {
        *best_dist_sq = dist_sq;
        *best_idx = node.point_idx;
    }

    let axis = node.axis;
    let diff = query[axis] - pt[axis];

    let (first, second) = if diff <= 0.0 {
        (node.left, node.right)
    } else {
        (node.right, node.left)
    };

    if let Some(first_idx) = first {
        kdtree_nearest(nodes, points, first_idx, query, best_dist_sq, best_idx);
    }

    if diff * diff < *best_dist_sq {
        if let Some(second_idx) = second {
            kdtree_nearest(nodes, points, second_idx, query, best_dist_sq, best_idx);
        }
    }
}

/// Computes batch nearest-neighbor Euclidean distances from query points to reference points using a 3D KD-Tree.
pub fn compute_batch_nearest_deviations(
    query_coords: &[f64],
    ref_coords: &[f64],
    tolerance: f64,
    out_distances: &mut [f64],
) -> Option<BatchNearestResult> {
    if query_coords.len() < 3 || !query_coords.len().is_multiple_of(3) {
        return None;
    }
    if ref_coords.len() < 3 || !ref_coords.len().is_multiple_of(3) {
        return None;
    }
    let (query_points, _) = query_coords.as_chunks::<3>();
    let (ref_points, _) = ref_coords.as_chunks::<3>();
    if out_distances.len() < query_points.len() {
        return None;
    }

    let mut indices: Vec<usize> = (0..ref_points.len()).collect();
    let mut nodes = Vec::with_capacity(ref_points.len());
    let root = build_kdtree_recursive(&mut nodes, &mut indices, ref_points, 0)?;

    let mut min_dev = f64::INFINITY;
    let mut max_dev = 0.0;
    let mut sum_dev = 0.0;
    let mut sum_sq_dev = 0.0;
    let mut inlier_count = 0;

    for (i, &q) in query_points.iter().enumerate() {
        let mut best_sq = f64::INFINITY;
        let mut best_idx = 0;
        kdtree_nearest(&nodes, ref_points, root, q, &mut best_sq, &mut best_idx);
        let dist = best_sq.sqrt();
        out_distances[i] = dist;

        if dist < min_dev {
            min_dev = dist;
        }
        if dist > max_dev {
            max_dev = dist;
        }
        sum_dev += dist;
        sum_sq_dev += best_sq;
        if dist <= tolerance {
            inlier_count += 1;
        }
    }

    let n = query_points.len() as f64;
    Some(BatchNearestResult {
        min_deviation: min_dev,
        max_deviation: max_dev,
        mean_deviation: sum_dev / n,
        rms_deviation: (sum_sq_dev / n).sqrt(),
        inlier_count: inlier_count as c_int,
    })
}

/// Fits a 2D circle to a set of planar coordinates [x0, y0, x1, y1, ...] using algebraic Kåsa method.
pub fn fit_circle_2d(coords_2d: &[f64], distance_threshold: f64) -> Option<Circle2DResult> {
    if coords_2d.len() < 6 || !coords_2d.len().is_multiple_of(2) {
        return None;
    }
    let n = (coords_2d.len() / 2) as f64;
    let mut sum_x = 0.0;
    let mut sum_y = 0.0;
    let mut sum_x2 = 0.0;
    let mut sum_y2 = 0.0;
    let mut sum_xy = 0.0;
    let mut sum_x3 = 0.0;
    let mut sum_y3 = 0.0;
    let mut sum_xy2 = 0.0;
    let mut sum_x2y = 0.0;

    for i in 0..(coords_2d.len() / 2) {
        let x = coords_2d[i * 2];
        let y = coords_2d[i * 2 + 1];
        let x2 = x * x;
        let y2 = y * y;
        sum_x += x;
        sum_y += y;
        sum_x2 += x2;
        sum_y2 += y2;
        sum_xy += x * y;
        sum_x3 += x * x2;
        sum_y3 += y * y2;
        sum_xy2 += x * y2;
        sum_x2y += x2 * y;
    }

    let a00 = sum_x2;
    let a01 = sum_xy;
    let a02 = sum_x;
    let a10 = sum_xy;
    let a11 = sum_y2;
    let a12 = sum_y;
    let a20 = sum_x;
    let a21 = sum_y;
    let a22 = n;

    let b0 = sum_x3 + sum_xy2;
    let b1 = sum_x2y + sum_y3;
    let b2 = sum_x2 + sum_y2;

    let det = a00 * (a11 * a22 - a12 * a21) - a01 * (a10 * a22 - a12 * a20)
        + a02 * (a10 * a21 - a11 * a20);

    if det.abs() < 1e-12 {
        return None;
    }

    let det_x =
        b0 * (a11 * a22 - a12 * a21) - a01 * (b1 * a22 - a12 * b2) + a02 * (b1 * a21 - a11 * b2);

    let det_y =
        a00 * (b1 * a22 - a12 * b2) - b0 * (a10 * a22 - a12 * a20) + a02 * (a10 * b2 - b1 * a20);

    let det_c =
        a00 * (a11 * b2 - b1 * a21) - a01 * (a10 * b2 - b1 * a20) + b0 * (a10 * a21 - a11 * a20);

    let two_a = det_x / det;
    let two_b = det_y / det;
    let c = det_c / det;

    let center_x = two_a * 0.5;
    let center_y = two_b * 0.5;
    let r_sq = c + center_x * center_x + center_y * center_y;
    if r_sq <= 0.0 {
        return None;
    }
    let radius = r_sq.sqrt();

    let mut inlier_count = 0;
    let mut sum_sq_err = 0.0;
    for i in 0..(coords_2d.len() / 2) {
        let dx = coords_2d[i * 2] - center_x;
        let dy = coords_2d[i * 2 + 1] - center_y;
        let dist = (dx * dx + dy * dy).sqrt();
        let err = (dist - radius).abs();
        sum_sq_err += err * err;
        if err <= distance_threshold {
            inlier_count += 1;
        }
    }

    Some(Circle2DResult {
        center_x,
        center_y,
        radius,
        rms_error: (sum_sq_err / n).sqrt(),
        inlier_count: inlier_count as c_int,
    })
}

/// Evaluates reflection symmetry of 3D point cloud across plane n · x = d using KD-Tree nearest neighbor lookup.
pub fn evaluate_reflection_symmetry(
    points_coords: &[f64],
    normal: [f64; 3],
    d: f64,
    tolerance: f64,
) -> Option<SymmetryEvalResult> {
    if points_coords.len() < 9 || !points_coords.len().is_multiple_of(3) {
        return None;
    }
    let (points, _) = points_coords.as_chunks::<3>();
    let n_norm = (normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]).sqrt();
    if n_norm < 1e-9 {
        return None;
    }
    let norm = [normal[0] / n_norm, normal[1] / n_norm, normal[2] / n_norm];

    let mut indices: Vec<usize> = (0..points.len()).collect();
    let mut nodes = Vec::with_capacity(points.len());
    let root = build_kdtree_recursive(&mut nodes, &mut indices, points, 0)?;

    let mut max_err = 0.0;
    let mut sum_err = 0.0;
    let mut sum_sq_err = 0.0;
    let mut inliers = 0;

    for &p in points.iter() {
        let dist_to_plane = p[0] * norm[0] + p[1] * norm[1] + p[2] * norm[2] - d;
        let p_mirrored = [
            p[0] - 2.0 * dist_to_plane * norm[0],
            p[1] - 2.0 * dist_to_plane * norm[1],
            p[2] - 2.0 * dist_to_plane * norm[2],
        ];

        let mut best_sq = f64::INFINITY;
        let mut best_idx = 0;
        kdtree_nearest(
            &nodes,
            points,
            root,
            p_mirrored,
            &mut best_sq,
            &mut best_idx,
        );
        let dist = best_sq.sqrt();

        if dist > max_err {
            max_err = dist;
        }
        sum_err += dist;
        sum_sq_err += best_sq;
        if dist <= tolerance {
            inliers += 1;
        }
    }

    let n = points.len() as f64;
    Some(SymmetryEvalResult {
        mean_error: sum_err / n,
        rms_error: (sum_sq_err / n).sqrt(),
        max_error: max_err,
        symmetric_ratio: (inliers as f64) / n,
        inlier_count: inliers as c_int,
    })
}

// ---------------------------------------------------------
// C-ABI Export Interface for ctypes / native link
// ---------------------------------------------------------

#[no_mangle]
pub extern "C" fn s2c_rust_version() -> *const c_char {
    static VERSION: &[u8] = b"Scan2CAD Native Geometry Core (Rust 1.99.1)\0";
    VERSION.as_ptr() as *const c_char
}

/// # Safety
/// Caller must ensure `coords` points to at least `count` valid `f64` numbers
/// and `out_result` points to writable memory for `BoundingBoxResult`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_bounding_box(
    coords: *const c_double,
    count: c_int,
    out_result: *mut BoundingBoxResult,
) -> c_int {
    if coords.is_null() || out_result.is_null() || count < 3 {
        return -1;
    }
    let slice = unsafe { std::slice::from_raw_parts(coords, count as usize) };
    if let Some(res) = compute_bounding_box(slice) {
        unsafe {
            *out_result = res;
        }
        0
    } else {
        -1
    }
}

/// # Safety
/// Caller must ensure `coords` and `out_buffer` point to valid memory arrays,
/// and `out_count` points to writable `c_int`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_voxel_downsample(
    coords: *const c_double,
    count: c_int,
    voxel_size: c_double,
    out_buffer: *mut c_double,
    out_capacity: c_int,
    out_count: *mut c_int,
) -> c_int {
    if coords.is_null()
        || out_buffer.is_null()
        || out_count.is_null()
        || count < 3
        || count % 3 != 0
        || !voxel_size.is_finite()
        || voxel_size <= 0.0
    {
        return -1;
    }
    let slice = unsafe { std::slice::from_raw_parts(coords, count as usize) };
    let downsampled = voxel_downsample(slice, voxel_size);
    let down_len = downsampled.len();

    unsafe {
        *out_count = down_len as c_int;
    }

    if down_len > out_capacity as usize {
        return -2; // Buffer too small
    }

    unsafe {
        std::ptr::copy_nonoverlapping(downsampled.as_ptr(), out_buffer, down_len);
    }
    0
}

/// # Safety
/// Caller must provide `count * 3` readable coordinates and writable output buffers.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_voxel_first_indices(
    coords: *const c_int,
    count: c_int,
    out_buffer: *mut c_int,
    out_capacity: c_int,
    out_count: *mut c_int,
) -> c_int {
    if coords.is_null()
        || out_buffer.is_null()
        || out_count.is_null()
        || count < 0
        || out_capacity < 0
    {
        return -1;
    }
    let coords = unsafe { std::slice::from_raw_parts(coords, count as usize * 3) };
    let Some(indices) = unique_voxel_first_indices(coords) else {
        return -1;
    };
    unsafe {
        *out_count = indices.len() as c_int;
    }
    if indices.len() > out_capacity as usize {
        return -2;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(indices.as_ptr(), out_buffer, indices.len());
    }
    0
}

/// # Safety
/// Caller must ensure `coords` points to `count` valid `f64` floats and
/// `out_result` points to writable `PlaneRansacResult`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_plane_ransac(
    coords: *const c_double,
    count: c_int,
    distance_threshold: c_double,
    max_iterations: c_int,
    out_result: *mut PlaneRansacResult,
) -> c_int {
    if coords.is_null() || out_result.is_null() || count < 9 {
        return -1;
    }
    let slice = unsafe { std::slice::from_raw_parts(coords, count as usize) };
    if let Some(res) = fit_plane_ransac(slice, distance_threshold, max_iterations as usize) {
        unsafe {
            *out_result = res;
        }
        0
    } else {
        -1
    }
}

/// # Safety
/// Caller must ensure `coords` points to `count` valid `f64` floats and
/// `out_result` points to writable `CylinderRansacResult`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_cylinder_ransac(
    coords: *const c_double,
    count: c_int,
    distance_threshold: c_double,
    max_iterations: c_int,
    out_result: *mut CylinderRansacResult,
) -> c_int {
    if coords.is_null() || out_result.is_null() || count < 18 {
        return -1;
    }
    let slice = unsafe { std::slice::from_raw_parts(coords, count as usize) };
    if let Some(res) = fit_cylinder_ransac(slice, distance_threshold, max_iterations as usize) {
        unsafe {
            *out_result = res;
        }
        0
    } else {
        -1
    }
}

/// # Safety
/// Caller must ensure `coords` has `count` elements, `out_deviations` has `count / 3` elements,
/// and `out_stats` points to writable `DeviationStatsResult`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_plane_deviations(
    coords: *const c_double,
    count: c_int,
    nx: c_double,
    ny: c_double,
    nz: c_double,
    d: c_double,
    out_deviations: *mut c_double,
    out_stats: *mut DeviationStatsResult,
) -> c_int {
    if coords.is_null() || out_deviations.is_null() || out_stats.is_null() || count < 3 {
        return -1;
    }
    let n = (count / 3) as usize;
    let slice = unsafe { std::slice::from_raw_parts(coords, count as usize) };
    let out_slice = unsafe { std::slice::from_raw_parts_mut(out_deviations, n) };
    if let Some(stats) = compute_plane_deviations(slice, [nx, ny, nz], d, out_slice) {
        unsafe {
            *out_stats = stats;
        }
        0
    } else {
        -1
    }
}

/// # Safety
/// Caller must ensure `coords` points to `count` valid `f64` floats and
/// `out_result` points to writable `SphereRansacResult`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_sphere_ransac(
    coords: *const c_double,
    count: c_int,
    distance_threshold: c_double,
    max_iterations: c_int,
    out_result: *mut SphereRansacResult,
) -> c_int {
    if coords.is_null() || out_result.is_null() || count < 12 {
        return -1;
    }
    let slice = unsafe { std::slice::from_raw_parts(coords, count as usize) };
    if let Some(res) = fit_sphere_ransac(slice, distance_threshold, max_iterations as usize) {
        unsafe {
            *out_result = res;
        }
        0
    } else {
        -1
    }
}

/// # Safety
/// Caller must ensure `query_coords` has `query_count` elements, `ref_coords` has `ref_count` elements,
/// `out_distances` has `query_count / 3` elements, and `out_result` points to writable `BatchNearestResult`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_batch_nearest_deviations(
    query_coords: *const c_double,
    query_count: c_int,
    ref_coords: *const c_double,
    ref_count: c_int,
    tolerance: c_double,
    out_distances: *mut c_double,
    out_result: *mut BatchNearestResult,
) -> c_int {
    if query_coords.is_null()
        || ref_coords.is_null()
        || out_distances.is_null()
        || out_result.is_null()
        || query_count < 3
        || ref_count < 3
    {
        return -1;
    }
    let q_slice = unsafe { std::slice::from_raw_parts(query_coords, query_count as usize) };
    let r_slice = unsafe { std::slice::from_raw_parts(ref_coords, ref_count as usize) };
    let out_d_slice =
        unsafe { std::slice::from_raw_parts_mut(out_distances, (query_count / 3) as usize) };
    if let Some(res) = compute_batch_nearest_deviations(q_slice, r_slice, tolerance, out_d_slice) {
        unsafe {
            *out_result = res;
        }
        0
    } else {
        -1
    }
}

/// # Safety
/// Caller must ensure `coords_2d` has `count` valid `f64` elements and `out_result` points to writable `Circle2DResult`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_fit_circle_2d(
    coords_2d: *const c_double,
    count: c_int,
    distance_threshold: c_double,
    out_result: *mut Circle2DResult,
) -> c_int {
    if coords_2d.is_null() || out_result.is_null() || count < 6 {
        return -1;
    }
    let slice = unsafe { std::slice::from_raw_parts(coords_2d, count as usize) };
    if let Some(res) = fit_circle_2d(slice, distance_threshold) {
        unsafe {
            *out_result = res;
        }
        0
    } else {
        -1
    }
}

/// # Safety
/// Caller must ensure `coords` has `count` valid `f64` elements and `out_result` points to writable `SymmetryEvalResult`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_evaluate_reflection_symmetry(
    coords: *const c_double,
    count: c_int,
    nx: c_double,
    ny: c_double,
    nz: c_double,
    d: c_double,
    tolerance: c_double,
    out_result: *mut SymmetryEvalResult,
) -> c_int {
    if coords.is_null() || out_result.is_null() || count < 9 {
        return -1;
    }
    let slice = unsafe { std::slice::from_raw_parts(coords, count as usize) };
    if let Some(res) = evaluate_reflection_symmetry(slice, [nx, ny, nz], d, tolerance) {
        unsafe {
            *out_result = res;
        }
        0
    } else {
        -1
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_compute_bounding_box() {
        let pts = vec![0.0, 0.0, 0.0, 10.0, 20.0, 30.0, -5.0, 5.0, 15.0];
        let bbox = compute_bounding_box(&pts).unwrap();
        assert_eq!(bbox.min_x, -5.0);
        assert_eq!(bbox.max_x, 10.0);
        assert_eq!(bbox.extent_x, 15.0);
        assert_eq!(bbox.extent_z, 30.0);
    }

    #[test]
    fn test_voxel_downsample() {
        let pts = vec![1.0, 1.0, 1.0, 1.1, 1.1, 1.1, 10.0, 10.0, 10.0];
        let down = voxel_downsample(&pts, 2.0);
        assert_eq!(down.len() / 3, 2);
    }

    #[test]
    fn voxel_output_is_sorted_and_uses_centroids() {
        let pts = vec![0.1, 0.0, 0.0, 0.4, 0.0, 0.0, -0.1, 0.0, 0.0];
        let expected = vec![-0.1, 0.0, 0.0, 0.25, 0.0, 0.0];
        assert_eq!(voxel_downsample(&pts, 1.0), expected);
        assert_eq!(voxel_downsample(&pts, 1.0), expected);
        assert_eq!(s2c_rust_voxel_version(), 2);
    }

    #[test]
    fn voxel_first_indices_keep_first_duplicate_and_lexicographic_order() {
        let coords = vec![1, 0, 0, -1, 0, 0, 1, 0, 0, 0, -2, 1, 0, -2, 1];
        assert_eq!(unique_voxel_first_indices(&coords), Some(vec![1, 3, 0]));
    }

    #[test]
    fn voxel_downsample_rejects_malformed_input() {
        assert!(voxel_downsample(&[0.0, 1.0, 2.0, 3.0], 1.0).is_empty());
        assert!(voxel_downsample(&[0.0, f64::NAN, 2.0], 1.0).is_empty());
        assert!(voxel_downsample(&[0.0, 1.0, 2.0], f64::INFINITY).is_empty());
    }

    #[test]
    fn test_plane_ransac() {
        let pts = vec![
            0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 2.0, 2.0, 0.0,
        ];
        let res = fit_plane_ransac(&pts, 0.01, 20).unwrap();
        assert_eq!(res.inlier_count, 5);
        assert!((res.normal_z.abs() - 1.0).abs() < 1e-4);
    }

    #[test]
    fn test_cylinder_ransac() {
        // Cylinder around Z axis: radius 5.0
        let mut pts = Vec::new();
        for z in [0.0, 10.0, 20.0] {
            for angle_deg in [0.0, 60.0, 120.0, 180.0, 240.0, 300.0] {
                let rad = angle_deg * std::f64::consts::PI / 180.0;
                pts.push(5.0 * rad.cos());
                pts.push(5.0 * rad.sin());
                pts.push(z);
            }
        }
        let res = fit_cylinder_ransac(&pts, 0.05, 50).unwrap();
        assert_eq!(res.inlier_count, 18);
        assert!((res.radius - 5.0).abs() < 0.1);
        assert!((res.axis_z.abs() - 1.0).abs() < 0.1);
    }

    #[test]
    fn test_plane_deviations() {
        let pts = vec![0.0, 0.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, -1.0];
        let mut devs = vec![0.0; 3];
        let stats = compute_plane_deviations(&pts, [0.0, 0.0, 1.0], 0.0, &mut devs).unwrap();
        assert_eq!(devs, vec![0.0, 2.0, -1.0]);
        assert_eq!(stats.min_deviation, -1.0);
        assert_eq!(stats.max_deviation, 2.0);
    }

    #[test]
    fn test_sphere_ransac() {
        // Sphere with center (1.0, 2.0, 3.0) and radius 10.0
        let mut pts = Vec::new();
        let center = [1.0, 2.0, 3.0];
        let r = 10.0;
        let directions = [
            [1.0, 0.0, 0.0],
            [-1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, -1.0, 0.0],
            [0.0, 0.0, 1.0],
            [0.0, 0.0, -1.0],
            [0.577, 0.577, 0.577],
            [-0.577, 0.577, 0.577],
            [0.577, -0.577, 0.577],
            [0.577, 0.577, -0.577],
        ];
        for d in directions {
            pts.push(center[0] + r * d[0]);
            pts.push(center[1] + r * d[1]);
            pts.push(center[2] + r * d[2]);
        }
        let res = fit_sphere_ransac(&pts, 0.05, 50).unwrap();
        assert!(res.inlier_count >= 8);
        assert!((res.radius - 10.0).abs() < 0.2);
        assert!((res.center_x - 1.0).abs() < 0.2);
        assert!((res.center_y - 2.0).abs() < 0.2);
        assert!((res.center_z - 3.0).abs() < 0.2);
    }

    #[test]
    fn test_batch_nearest_deviations() {
        let ref_pts = vec![0.0, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 10.0, 0.0];
        let query_pts = vec![0.0, 0.0, 1.0, 10.0, 2.0, 0.0];
        let mut out_d = vec![0.0; 2];
        let stats =
            compute_batch_nearest_deviations(&query_pts, &ref_pts, 1.5, &mut out_d).unwrap();
        assert!((out_d[0] - 1.0).abs() < 1e-4);
        assert!((out_d[1] - 2.0).abs() < 1e-4);
        assert!((stats.min_deviation - 1.0).abs() < 1e-4);
        assert!((stats.max_deviation - 2.0).abs() < 1e-4);
        assert_eq!(stats.inlier_count, 1);
    }

    #[test]
    fn test_fit_circle_2d() {
        let mut pts = Vec::new();
        let (cx, cy, r) = (15.0, -10.0, 25.0);
        for i in 0..16 {
            let theta = (i as f64) * std::f64::consts::PI * 2.0 / 16.0;
            pts.push(cx + r * theta.cos());
            pts.push(cy + r * theta.sin());
        }
        let res = fit_circle_2d(&pts, 0.05).unwrap();
        assert!((res.center_x - 15.0).abs() < 1e-4);
        assert!((res.center_y - -10.0).abs() < 1e-4);
        assert!((res.radius - 25.0).abs() < 1e-4);
        assert_eq!(res.inlier_count, 16);
        assert!(res.rms_error < 1e-4);
    }

    #[test]
    fn test_evaluate_reflection_symmetry() {
        // Symmetric point cloud across YZ plane (x = 0)
        let pts = vec![
            -10.0, 5.0, 2.0, 10.0, 5.0, 2.0, -20.0, 0.0, 1.0, 20.0, 0.0, 1.0, -5.0, 3.0, 0.0, 5.0,
            3.0, 0.0,
        ];
        let res = evaluate_reflection_symmetry(&pts, [1.0, 0.0, 0.0], 0.0, 0.1).unwrap();
        assert_eq!(res.inlier_count, 6);
        assert!((res.symmetric_ratio - 1.0).abs() < 1e-6);
        assert!(res.rms_error < 1e-6);

        // Asymmetric plane (x = 5)
        let res_asym = evaluate_reflection_symmetry(&pts, [1.0, 0.0, 0.0], 5.0, 0.1).unwrap();
        assert!(res_asym.symmetric_ratio < 0.5);
    }
}
