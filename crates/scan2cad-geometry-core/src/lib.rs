use std::collections::{HashMap, HashSet};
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

fn farthest_point_indices(
    points: &[f64],
    initial_nearest_sq: &[f64],
    count: usize,
) -> Option<Vec<c_int>> {
    if points.is_empty()
        || points.len() % 3 != 0
        || initial_nearest_sq.len() != points.len() / 3
        || count == 0
        || !points
            .iter()
            .chain(initial_nearest_sq)
            .all(|value| value.is_finite())
    {
        return None;
    }

    let mut nearest_sq = initial_nearest_sq.to_vec();
    let mut selected = Vec::with_capacity(count);
    let mut current = 0usize;
    for index in 1..nearest_sq.len() {
        if nearest_sq[index] > nearest_sq[current] {
            current = index;
        }
    }
    for _ in 0..count {
        selected.push(c_int::try_from(current).ok()?);
        let base = current * 3;
        let (x, y, z) = (points[base], points[base + 1], points[base + 2]);
        for (index, nearest) in nearest_sq.iter_mut().enumerate() {
            let point = index * 3;
            let dx = points[point] - x;
            let dy = points[point + 1] - y;
            let dz = points[point + 2] - z;
            *nearest = nearest.min(dx * dx + dy * dy + dz * dz);
        }
        current = 0;
        for index in 1..nearest_sq.len() {
            if nearest_sq[index] > nearest_sq[current] {
                current = index;
            }
        }
    }
    Some(selected)
}

fn qef_edge_cell_groups(
    coords: &[c_int],
    axes: &[c_int],
    resolution: c_int,
) -> Option<(Vec<i64>, Vec<c_int>, Vec<c_int>)> {
    if coords.len() != axes.len().checked_mul(3)?
        || resolution < 2
        || axes.len() > c_int::MAX as usize
        || i64::from(resolution - 1)
            .checked_mul(i64::from(resolution - 1))
            .and_then(|area| area.checked_mul(i64::from(resolution - 1)))
            .is_none()
        || !coords
            .chunks_exact(3)
            .all(|xyz| xyz.iter().all(|&value| value >= 0 && value < resolution))
    {
        return None;
    }

    let width = resolution - 1;
    let mut group_by_cell = HashMap::with_capacity(axes.len());
    let mut cell_keys = Vec::with_capacity(axes.len());
    let mut edge_groups = Vec::with_capacity(axes.len().saturating_mul(4));
    for (edge_id, (&axis, xyz)) in axes.iter().zip(coords.chunks_exact(3)).enumerate() {
        let axis = usize::try_from(axis).ok()?;
        if axis >= 3 || xyz[axis] >= width {
            return None;
        }
        let other_axes = match axis {
            0 => [1, 2],
            1 => [0, 2],
            _ => [0, 1],
        };
        for first_offset in [0, -1] {
            for second_offset in [0, -1] {
                let mut cell = [xyz[0], xyz[1], xyz[2]];
                cell[other_axes[0]] += first_offset;
                cell[other_axes[1]] += second_offset;
                if cell.iter().any(|&value| value < 0 || value >= width) {
                    continue;
                }
                let key = (cell[0] as i64 * width as i64 + cell[1] as i64) * width as i64
                    + cell[2] as i64;
                let group_id = *group_by_cell.entry(key).or_insert_with(|| {
                    cell_keys.push(key);
                    cell_keys.len() - 1
                });
                edge_groups.push((group_id, edge_id as c_int));
            }
        }
    }

    edge_groups.sort_by_key(|&(group_id, _)| group_id);
    let mut offsets = vec![0; cell_keys.len() + 1];
    for &(group_id, _) in &edge_groups {
        offsets[group_id + 1] += 1;
    }
    for group_id in 0..cell_keys.len() {
        offsets[group_id + 1] += offsets[group_id];
    }
    let edge_ids = edge_groups
        .into_iter()
        .map(|(_, edge_id)| edge_id)
        .collect();
    Some((cell_keys, offsets, edge_ids))
}

fn find_root(parent: &mut [usize], mut index: usize) -> usize {
    while parent[index] != index {
        parent[index] = parent[parent[index]];
        index = parent[index];
    }
    index
}

fn connected_components(coords: &[f64], radius: f64, min_points: usize) -> Option<Vec<c_int>> {
    if coords.len() % 3 != 0 || !radius.is_finite() || radius <= 0.0 || min_points == 0 {
        return None;
    }
    let radius_squared = radius * radius;
    if !radius_squared.is_finite() {
        return None;
    }
    let (points, _) = coords.as_chunks::<3>();
    let mut cells: HashMap<(i64, i64, i64), Vec<usize>> = HashMap::with_capacity(points.len());
    let mut keys = Vec::with_capacity(points.len());
    for point in points {
        if !point.iter().all(|value| value.is_finite()) {
            return None;
        }
        let mut key = [0_i64; 3];
        for axis in 0..3 {
            let cell = (point[axis] / radius).floor();
            if !cell.is_finite() || cell < i64::MIN as f64 || cell >= i64::MAX as f64 {
                return None;
            }
            key[axis] = cell as i64;
        }
        let key = (key[0], key[1], key[2]);
        keys.push(key);
    }
    for (index, key) in keys.iter().copied().enumerate() {
        cells.entry(key).or_default().push(index);
    }

    let mut parent: Vec<usize> = (0..points.len()).collect();
    for (index, point) in points.iter().enumerate() {
        let (cx, cy, cz) = keys[index];
        for dx in -1_i64..=1 {
            for dy in -1_i64..=1 {
                for dz in -1_i64..=1 {
                    let Some(x) = cx.checked_add(dx) else {
                        continue;
                    };
                    let Some(y) = cy.checked_add(dy) else {
                        continue;
                    };
                    let Some(z) = cz.checked_add(dz) else {
                        continue;
                    };
                    if let Some(candidates) = cells.get(&(x, y, z)) {
                        for &other in candidates.iter().filter(|&&other| other > index) {
                            let delta = [
                                point[0] - points[other][0],
                                point[1] - points[other][1],
                                point[2] - points[other][2],
                            ];
                            if delta.iter().map(|value| value * value).sum::<f64>()
                                <= radius_squared
                            {
                                let left = find_root(&mut parent, index);
                                let right = find_root(&mut parent, other);
                                if left != right {
                                    parent[right] = left;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    let mut group_sizes = vec![0; points.len()];
    for index in 0..points.len() {
        let root = find_root(&mut parent, index);
        group_sizes[root] += 1;
    }
    let mut groups: Vec<_> = group_sizes
        .into_iter()
        .enumerate()
        .filter(|(_, size)| *size >= min_points)
        .map(|(root, size)| (root, size))
        .collect();
    groups.sort_by(|left, right| right.1.cmp(&left.1).then(left.0.cmp(&right.0)));
    let mut labels_by_root = vec![-1; points.len()];
    for (label, (root, _)) in groups.iter().enumerate() {
        labels_by_root[*root] = label as c_int;
    }
    let mut labels = vec![-1; points.len()];
    for (index, label) in labels.iter_mut().enumerate() {
        *label = labels_by_root[find_root(&mut parent, index)];
    }
    Some(labels)
}

fn connected_face_components(face_count: usize, pairs: &[i64]) -> Option<(usize, Vec<c_int>)> {
    if face_count > c_int::MAX as usize || pairs.len() % 2 != 0 {
        return None;
    }
    let mut parent: Vec<usize> = (0..face_count).collect();
    let mut size = vec![1usize; face_count];
    for pair in pairs.chunks_exact(2) {
        let (mut left, mut right) = (
            usize::try_from(pair[0]).ok()?,
            usize::try_from(pair[1]).ok()?,
        );
        if left >= face_count || right >= face_count {
            return None;
        }
        while parent[left] != left {
            parent[left] = parent[parent[left]];
            left = parent[left];
        }
        while parent[right] != right {
            parent[right] = parent[parent[right]];
            right = parent[right];
        }
        if left != right {
            if size[left] < size[right] {
                std::mem::swap(&mut left, &mut right);
            }
            parent[right] = left;
            size[left] += size[right];
        }
    }

    let mut labels_by_root = vec![-1; face_count];
    let mut labels = vec![0; face_count];
    let mut component_count = 0;
    for (face, label) in labels.iter_mut().enumerate() {
        let mut root = face;
        while parent[root] != root {
            parent[root] = parent[parent[root]];
            root = parent[root];
        }
        if labels_by_root[root] < 0 {
            labels_by_root[root] = component_count;
            component_count += 1;
        }
        *label = labels_by_root[root];
    }
    Some((component_count as usize, labels))
}

fn mesh_boundary_successors(
    faces: &[c_int],
    vertex_count: usize,
) -> Option<(Vec<c_int>, Vec<c_int>)> {
    if faces.len() % 3 != 0
        || faces
            .iter()
            .any(|&index| index < 0 || index as usize >= vertex_count)
    {
        return None;
    }
    let mut seen = HashSet::with_capacity(faces.len());
    let mut edges = Vec::with_capacity(faces.len());
    for face in faces.chunks_exact(3) {
        for offset in 0..3 {
            let edge = (face[offset], face[(offset + 1) % 3]);
            if seen.insert(edge) {
                edges.push(edge);
            }
        }
    }
    let mut successors = vec![-1; vertex_count];
    let mut order = Vec::with_capacity(vertex_count);
    let mut has_successor = vec![false; vertex_count];
    for &(from, to) in &edges {
        if !seen.contains(&(to, from)) {
            let index = from as usize;
            if !has_successor[index] {
                order.push(from);
                has_successor[index] = true;
            }
            successors[index] = to;
        }
    }
    Some((successors, order))
}

fn jacobi_eigen_symmetric3(mut a: [[f64; 3]; 3]) -> ([f64; 3], [[f64; 3]; 3]) {
    let mut vectors = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];
    for _ in 0..24 {
        let (p, q) = [(0, 1), (0, 2), (1, 2)]
            .into_iter()
            .max_by(|&(p1, q1), &(p2, q2)| a[p1][q1].abs().total_cmp(&a[p2][q2].abs()))
            .unwrap();
        let apq = a[p][q];
        let scale = a[p][p].abs().max(a[q][q].abs()).max(1.0);
        if apq.abs() <= 1e-15 * scale {
            break;
        }
        let tau = (a[q][q] - a[p][p]) / (2.0 * apq);
        let t = if tau >= 0.0 {
            1.0 / (tau + (1.0 + tau * tau).sqrt())
        } else {
            -1.0 / (-tau + (1.0 + tau * tau).sqrt())
        };
        let c = 1.0 / (1.0 + t * t).sqrt();
        let s = t * c;
        a[p][p] -= t * apq;
        a[q][q] += t * apq;
        a[p][q] = 0.0;
        a[q][p] = 0.0;
        for r in 0..3 {
            if r == p || r == q {
                continue;
            }
            let arp = a[r][p];
            let arq = a[r][q];
            a[r][p] = c * arp - s * arq;
            a[p][r] = a[r][p];
            a[r][q] = s * arp + c * arq;
            a[q][r] = a[r][q];
        }
        for row in &mut vectors {
            let vrp = row[p];
            let vrq = row[q];
            row[p] = c * vrp - s * vrq;
            row[q] = s * vrp + c * vrq;
        }
    }
    ([a[0][0], a[1][1], a[2][2]], vectors)
}

fn solve_linear3(mut a: [[f64; 3]; 3], mut b: [f64; 3]) -> Option<[f64; 3]> {
    for col in 0..3 {
        let pivot = (col..3).max_by(|&r1, &r2| a[r1][col].abs().total_cmp(&a[r2][col].abs()))?;
        if !a[pivot][col].is_finite() || a[pivot][col].abs() <= f64::EPSILON {
            return None;
        }
        a.swap(col, pivot);
        b.swap(col, pivot);
        let divisor = a[col][col];
        for j in col..3 {
            a[col][j] /= divisor;
        }
        b[col] /= divisor;
        for row in 0..3 {
            if row == col {
                continue;
            }
            let factor = a[row][col];
            for j in col..3 {
                a[row][j] -= factor * a[col][j];
            }
            b[row] -= factor * b[col];
        }
    }
    b.iter().all(|value| value.is_finite()).then_some(b)
}

fn solve_cell_qef(points: &[f64], normals: &[f64], c_min: [f64; 3], c_max: [f64; 3]) -> [f64; 3] {
    let count = points.len() / 3;
    let mut mass = [0.0; 3];
    for point in points.chunks_exact(3) {
        for axis in 0..3 {
            mass[axis] += point[axis] / count as f64;
        }
    }
    if count == 1 {
        return std::array::from_fn(|axis| mass[axis].clamp(c_min[axis], c_max[axis]));
    }

    let mut ata = [[0.0; 3]; 3];
    let mut atb = [0.0; 3];
    for (point, normal) in points.chunks_exact(3).zip(normals.chunks_exact(3)) {
        let b = (0..3)
            .map(|axis| (point[axis] - mass[axis]) * normal[axis])
            .sum::<f64>();
        for row in 0..3 {
            atb[row] += normal[row] * b;
            for col in 0..3 {
                ata[row][col] += normal[row] * normal[col];
            }
        }
    }
    let (eigenvalues, eigenvectors) = jacobi_eigen_symmetric3(ata);
    let largest_singular = eigenvalues.iter().copied().fold(0.0_f64, f64::max).sqrt();
    let threshold = (0.1 * largest_singular).max(1e-4);
    let mut delta = [0.0; 3];
    for eigen in 0..3 {
        let value = eigenvalues[eigen].max(0.0);
        if value.sqrt() > threshold {
            let projection = (0..3)
                .map(|row| eigenvectors[row][eigen] * atb[row])
                .sum::<f64>()
                / value;
            for axis in 0..3 {
                delta[axis] += eigenvectors[axis][eigen] * projection;
            }
        }
    }
    let mut vertex = std::array::from_fn(|axis| mass[axis] + delta[axis]);
    if (0..3).any(|axis| vertex[axis] < c_min[axis] || vertex[axis] > c_max[axis]) {
        for axis in 0..3 {
            ata[axis][axis] += 0.05;
        }
        let delta_reg = solve_linear3(ata, atb).unwrap_or([0.0; 3]);
        for axis in 0..3 {
            vertex[axis] = (mass[axis] + delta_reg[axis]).clamp(c_min[axis], c_max[axis]);
        }
    }
    vertex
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
/// Caller must provide `count * 3` readable coordinates and `count` writable labels.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_connected_components(
    coords: *const c_double,
    count: c_int,
    radius: c_double,
    min_points: c_int,
    out_labels: *mut c_int,
    out_capacity: c_int,
) -> c_int {
    if coords.is_null()
        || out_labels.is_null()
        || count < 0
        || min_points <= 0
        || out_capacity < count
    {
        return -1;
    }
    let coords = unsafe { std::slice::from_raw_parts(coords, count as usize * 3) };
    let Some(labels) = connected_components(coords, radius, min_points as usize) else {
        return -1;
    };
    unsafe {
        std::ptr::copy_nonoverlapping(labels.as_ptr(), out_labels, labels.len());
    }
    0
}

/// # Safety
/// Caller provides `pair_count * 2` readable i64 indices, `face_count` writable labels,
/// and a writable component count.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_face_components(
    pairs: *const i64,
    pair_count: c_int,
    face_count: c_int,
    out_labels: *mut c_int,
    out_component_count: *mut c_int,
) -> c_int {
    if pair_count < 0 || face_count < 0 || out_component_count.is_null() {
        return -1;
    }
    if face_count > 0 && out_labels.is_null() || pair_count > 0 && pairs.is_null() {
        return -1;
    }
    let pairs = if pair_count == 0 {
        &[]
    } else {
        unsafe { std::slice::from_raw_parts(pairs, pair_count as usize * 2) }
    };
    let Some((count, labels)) = connected_face_components(face_count as usize, pairs) else {
        return -1;
    };
    if !labels.is_empty() {
        unsafe { std::ptr::copy_nonoverlapping(labels.as_ptr(), out_labels, labels.len()) };
    }
    unsafe { *out_component_count = count as c_int };
    0
}

/// # Safety
/// Caller provides `face_count * 3` readable indices, `vertex_count` writable successors,
/// and `vertex_count` writable ordered boundary sources.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_mesh_boundary_successors(
    faces: *const c_int,
    face_count: c_int,
    vertex_count: c_int,
    out_successors: *mut c_int,
    out_order: *mut c_int,
    out_count: *mut c_int,
) -> c_int {
    if faces.is_null()
        || out_successors.is_null()
        || out_order.is_null()
        || out_count.is_null()
        || face_count < 0
        || vertex_count < 0
    {
        return -1;
    }
    let faces = unsafe { std::slice::from_raw_parts(faces, face_count as usize * 3) };
    let Some((successors, order)) = mesh_boundary_successors(faces, vertex_count as usize) else {
        return -1;
    };
    unsafe {
        std::ptr::copy_nonoverlapping(successors.as_ptr(), out_successors, successors.len());
        std::ptr::copy_nonoverlapping(order.as_ptr(), out_order, order.len());
        *out_count = order.len() as c_int;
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

/// # Safety
/// Input buffers must match the dimensions in `offsets`; `vertices` must hold `cell_count * 3` floats.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_solve_cell_qef_batch(
    points: *const c_double,
    normals: *const c_double,
    offsets: *const usize,
    cell_count: usize,
    bounds: *const c_double,
    vertices: *mut c_double,
) -> c_int {
    if cell_count == 0
        || points.is_null()
        || normals.is_null()
        || offsets.is_null()
        || bounds.is_null()
        || vertices.is_null()
    {
        return -1;
    }
    let Some(offset_len) = cell_count.checked_add(1) else {
        return -1;
    };
    let Some(bounds_len) = cell_count.checked_mul(6) else {
        return -1;
    };
    let Some(vertices_len) = cell_count.checked_mul(3) else {
        return -1;
    };
    let offsets = unsafe { std::slice::from_raw_parts(offsets, offset_len) };
    let Some(crossing_count) = offsets.last().copied() else {
        return -1;
    };
    let Some(point_len) = crossing_count.checked_mul(3) else {
        return -1;
    };
    if offsets[0] != 0 || offsets.windows(2).any(|pair| pair[0] >= pair[1]) {
        return -1;
    }
    let points = unsafe { std::slice::from_raw_parts(points, point_len) };
    let normals = unsafe { std::slice::from_raw_parts(normals, point_len) };
    let bounds = unsafe { std::slice::from_raw_parts(bounds, bounds_len) };
    if !points
        .iter()
        .chain(normals)
        .chain(bounds)
        .all(|value| value.is_finite())
    {
        return -1;
    }
    let vertices = unsafe { std::slice::from_raw_parts_mut(vertices, vertices_len) };
    for cell in 0..cell_count {
        let min = [bounds[cell * 6], bounds[cell * 6 + 1], bounds[cell * 6 + 2]];
        let max = [
            bounds[cell * 6 + 3],
            bounds[cell * 6 + 4],
            bounds[cell * 6 + 5],
        ];
        if (0..3).any(|axis| min[axis] > max[axis]) {
            return -1;
        }
        let start = offsets[cell] * 3;
        let end = offsets[cell + 1] * 3;
        let vertex = solve_cell_qef(&points[start..end], &normals[start..end], min, max);
        vertices[cell * 3..cell * 3 + 3].copy_from_slice(&vertex);
    }
    0
}

/// # Safety
/// Caller must provide `edge_count * 3` coordinates, `edge_count` axes,
/// `capacity` writable cell keys and edge IDs, and `capacity + 1` offsets.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_qef_edge_cell_groups(
    coords: *const c_int,
    axes: *const c_int,
    edge_count: c_int,
    resolution: c_int,
    out_cell_keys: *mut i64,
    out_offsets: *mut c_int,
    out_edge_ids: *mut c_int,
    capacity: c_int,
) -> c_int {
    if coords.is_null()
        || axes.is_null()
        || out_cell_keys.is_null()
        || out_offsets.is_null()
        || out_edge_ids.is_null()
        || edge_count < 0
        || capacity < 0
    {
        return -1;
    }
    let Some(coord_len) = (edge_count as usize).checked_mul(3) else {
        return -1;
    };
    let coords = unsafe { std::slice::from_raw_parts(coords, coord_len) };
    let axes = unsafe { std::slice::from_raw_parts(axes, edge_count as usize) };
    let Some((cell_keys, offsets, edge_ids)) = qef_edge_cell_groups(coords, axes, resolution)
    else {
        return -1;
    };
    if cell_keys.len() > capacity as usize || edge_ids.len() > capacity as usize {
        return -2;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(cell_keys.as_ptr(), out_cell_keys, cell_keys.len());
        std::ptr::copy_nonoverlapping(offsets.as_ptr(), out_offsets, offsets.len());
        std::ptr::copy_nonoverlapping(edge_ids.as_ptr(), out_edge_ids, edge_ids.len());
    }
    c_int::try_from(cell_keys.len()).unwrap_or(-1)
}

/// # Safety
/// Caller must provide `point_count * 3` coordinates, `point_count` initial
/// squared distances, and `count` writable output indices.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_farthest_point_indices(
    points: *const c_double,
    point_count: c_int,
    initial_nearest_sq: *const c_double,
    count: c_int,
    out_indices: *mut c_int,
) -> c_int {
    if points.is_null()
        || initial_nearest_sq.is_null()
        || out_indices.is_null()
        || point_count <= 0
        || count <= 0
    {
        return -1;
    }
    let Some(coord_count) = (point_count as usize).checked_mul(3) else {
        return -1;
    };
    let points = unsafe { std::slice::from_raw_parts(points, coord_count) };
    let initial = unsafe { std::slice::from_raw_parts(initial_nearest_sq, point_count as usize) };
    let Some(indices) = farthest_point_indices(points, initial, count as usize) else {
        return -1;
    };
    unsafe {
        std::ptr::copy_nonoverlapping(indices.as_ptr(), out_indices, indices.len());
    }
    0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn farthest_point_indices_keep_first_tie_and_repeat_degenerate_point() {
        let points = [0.0; 12];
        let initial = [0.0; 4];
        assert_eq!(
            farthest_point_indices(&points, &initial, 7),
            Some(vec![0; 7])
        );
    }

    #[test]
    fn farthest_point_indices_reject_invalid_dimensions_and_nonfinite_values() {
        assert_eq!(farthest_point_indices(&[0.0; 4], &[0.0], 1), None);
        assert_eq!(farthest_point_indices(&[f64::NAN; 3], &[0.0], 1), None);
        assert_eq!(farthest_point_indices(&[0.0; 3], &[f64::INFINITY], 1), None);
        assert_eq!(farthest_point_indices(&[0.0; 3], &[0.0], 0), None);
    }

    #[test]
    fn qef_edge_cell_groups_preserve_first_cell_and_edge_order() {
        let result = qef_edge_cell_groups(&[1, 1, 1, 1, 1, 1], &[0, 1], 3).unwrap();
        assert_eq!(result.0, vec![7, 6, 5, 4, 3, 2]);
        assert_eq!(result.1, vec![0, 2, 4, 5, 6, 7, 8]);
        assert_eq!(result.2, vec![0, 1, 0, 1, 0, 0, 1, 1]);
    }

    #[test]
    fn qef_edge_cell_groups_filter_boundaries_and_reject_invalid_edges() {
        let result = qef_edge_cell_groups(&[0, 0, 0], &[0], 3).unwrap();
        assert_eq!(result, (vec![0], vec![0, 1], vec![0]));
        assert_eq!(qef_edge_cell_groups(&[3, 0, 0], &[0], 3), None);
        assert_eq!(qef_edge_cell_groups(&[0, 0, 0], &[3], 3), None);
        assert_eq!(qef_edge_cell_groups(&[0, 0, 0], &[0], 1), None);
    }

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
    fn mesh_boundary_preserves_python_first_edge_order() {
        let faces = [
            0, 1, 4, 0, 4, 3, 1, 2, 5, 1, 5, 4, 3, 4, 7, 3, 7, 6, 4, 5, 8, 4, 8, 7,
        ];
        let (successors, order) = mesh_boundary_successors(&faces, 9).unwrap();
        assert_eq!(order, [0, 3, 1, 2, 7, 6, 5, 8]);
        assert_eq!(
            order
                .iter()
                .map(|&i| successors[i as usize])
                .collect::<Vec<_>>(),
            [1, 0, 2, 5, 6, 3, 8, 7]
        );
    }

    #[test]
    fn mesh_boundary_rejects_out_of_range_faces_and_ignores_closed_edges() {
        assert!(mesh_boundary_successors(&[0, 1, 3], 3).is_none());
        let (successors, order) =
            mesh_boundary_successors(&[0, 1, 2, 1, 0, 3, 0, 2, 3, 2, 1, 3], 4).unwrap();
        assert!(order.is_empty());
        assert!(successors.iter().all(|&next| next == -1));
    }

    #[test]
    fn qef_solution_clamps_regularized_out_of_cell_vertex() {
        let points = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0];
        let normals = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0];
        let vertex = solve_cell_qef(&points, &normals, [0.0; 3], [0.5; 3]);
        assert_eq!(vertex, [0.5; 3]);
    }

    #[test]
    fn qef_solution_handles_rank_one_and_single_crossing() {
        let single = solve_cell_qef(&[2.0, -1.0, 0.5], &[1.0, 0.0, 0.0], [0.0; 3], [1.0; 3]);
        assert_eq!(single, [1.0, 0.0, 0.5]);
        let points = [-1.0, 0.0, 0.0, 1.0, 0.0, 0.0];
        let normals = [0.0, 0.0, 1.0, 0.0, 0.0, 1.0];
        let vertex = solve_cell_qef(&points, &normals, [-2.0; 3], [2.0; 3]);
        assert!(vertex.iter().all(|value| value.abs() <= 1e-12));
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
    fn connected_components_respect_radius_order_and_minimum_size() {
        let coords = vec![
            -2.0, 0.0, 0.0, -1.5, 0.0, 0.0, -1.5, 0.0, 0.0, 10.0, 0.0, 0.0, 10.0, 0.5, 0.0, 30.0,
            0.0, 0.0,
        ];
        assert_eq!(
            connected_components(&coords, 0.5, 2),
            Some(vec![0, 0, 0, 1, 1, -1])
        );
    }

    #[test]
    fn connected_face_components_keep_first_face_label_order_and_isolates() {
        assert_eq!(
            connected_face_components(6, &[2, 3, 0, 1, 1, 2]),
            Some((3, vec![0, 0, 0, 0, 1, 2]))
        );
        assert_eq!(connected_face_components(3, &[0, 3]), None);
        assert_eq!(connected_face_components(3, &[0]), None);
    }

    #[test]
    fn connected_components_break_equal_sizes_by_first_point() {
        let coords = vec![0.0, 0.0, 0.0, 0.5, 0.0, 0.0, 10.0, 0.0, 0.0, 10.5, 0.0, 0.0];
        assert_eq!(
            connected_components(&coords, 0.5, 2),
            Some(vec![0, 0, 1, 1])
        );
    }

    #[test]
    fn connected_components_reject_invalid_radius_and_nonfinite_points() {
        assert_eq!(connected_components(&[0.0, 0.0, 0.0], 0.0, 1), None);
        assert_eq!(connected_components(&[f64::NAN, 0.0, 0.0], 1.0, 1), None);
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
