use std::collections::{HashMap, HashSet};
use std::os::raw::{c_char, c_double, c_int};
use std::slice;

mod evidence_voxel;
mod voxel_cluster_labels;

#[allow(clippy::too_many_arguments)]
pub fn stereo_lr_consistency(
    left: &[f32],
    right: &[f32],
    height: usize,
    width: usize,
    num_disparities: c_int,
    lr_tolerance: c_double,
    min_disparity: c_double,
    valid_out: &mut [u8],
    error_out: &mut [f32],
    y_out: &mut [i64],
    x_out: &mut [c_int],
) -> bool {
    let Some(len) = height.checked_mul(width) else {
        return false;
    };
    if width == 0
        || width > c_int::MAX as usize
        || num_disparities <= 0
        || left.len() != len
        || right.len() != len
        || valid_out.len() != len
        || error_out.len() != len
        || y_out.len() != len
        || x_out.len() != len
    {
        return false;
    }

    for index in 0..len {
        let y = index / width;
        let x = index % width;
        let disparity = left[index];
        let rounded_x = ((x as f64) - (disparity as f64)).round_ties_even();
        let x_index = if !rounded_x.is_finite()
            || rounded_x < c_int::MIN as f64
            || rounded_x > c_int::MAX as f64
        {
            c_int::MIN
        } else {
            rounded_x as c_int
        };
        let in_bounds = x_index >= 0 && (x_index as usize) < width;
        let clamped_x = (x_index as i64).clamp(0, (width - 1) as i64) as usize;
        let matched = right[y * width + clamped_x];
        let error = (disparity - matched).abs();

        valid_out[index] = (disparity.is_finite()
            && (disparity as f64) > min_disparity
            && (disparity as f64) < num_disparities as f64
            && in_bounds
            && matched > 0.0
            && (error as f64) <= lr_tolerance) as u8;
        error_out[index] = error;
        y_out[index] = y as i64;
        x_out[index] = clamped_x as c_int;
    }
    true
}

/// # Safety
/// All non-null pointers must reference readable or writable buffers of `height * width` elements.
#[allow(clippy::too_many_arguments)]
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_stereo_lr_consistency(
    left: *const f32,
    right: *const f32,
    height: c_int,
    width: c_int,
    num_disparities: c_int,
    lr_tolerance: c_double,
    min_disparity: c_double,
    valid_out: *mut u8,
    error_out: *mut f32,
    y_out: *mut i64,
    x_out: *mut c_int,
) -> c_int {
    if left.is_null()
        || right.is_null()
        || valid_out.is_null()
        || error_out.is_null()
        || y_out.is_null()
        || x_out.is_null()
        || height <= 0
        || width <= 0
    {
        return 0;
    }
    let Some(len) = (height as usize).checked_mul(width as usize) else {
        return 0;
    };
    let left = slice::from_raw_parts(left, len);
    let right = slice::from_raw_parts(right, len);
    let valid_out = slice::from_raw_parts_mut(valid_out, len);
    let error_out = slice::from_raw_parts_mut(error_out, len);
    let y_out = slice::from_raw_parts_mut(y_out, len);
    let x_out = slice::from_raw_parts_mut(x_out, len);
    stereo_lr_consistency(
        left,
        right,
        height as usize,
        width as usize,
        num_disparities,
        lr_tolerance,
        min_disparity,
        valid_out,
        error_out,
        y_out,
        x_out,
    ) as c_int
}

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
    for (index, xyz) in coords.as_chunks::<3>().0.iter().enumerate() {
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
        || !points.len().is_multiple_of(3)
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
            .as_chunks::<3>()
            .0
            .iter()
            .all(|xyz| xyz.iter().all(|&value| value >= 0 && value < resolution))
    {
        return None;
    }

    let width = resolution - 1;
    let mut group_by_cell = HashMap::with_capacity(axes.len());
    let mut cell_keys = Vec::with_capacity(axes.len());
    let mut edge_groups = Vec::with_capacity(axes.len().saturating_mul(4));
    for (edge_id, (&axis, xyz)) in axes
        .iter()
        .zip(coords.as_chunks::<3>().0.iter())
        .enumerate()
    {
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

fn qef_dual_contouring_faces(
    coords: &[c_int],
    axes: &[c_int],
    negative: &[c_int],
    cell_vertex_ids: &[c_int],
    resolution: usize,
) -> Option<Vec<c_int>> {
    if resolution < 2 || !coords.len().is_multiple_of(3) {
        return None;
    }
    let edge_count = coords.len() / 3;
    if axes.len() != edge_count || negative.len() != edge_count {
        return None;
    }
    let width = resolution.checked_sub(1)?;
    let cell_count = width.checked_mul(width)?.checked_mul(width)?;
    if cell_vertex_ids.len() != cell_count {
        return None;
    }
    let mut faces = Vec::with_capacity(edge_count.checked_mul(6)?);
    for edge in 0..edge_count {
        let at = edge * 3;
        let (x, y, z) = (coords[at], coords[at + 1], coords[at + 2]);
        let axis = axes[edge];
        if !(0..=2).contains(&axis)
            || [x, y, z]
                .iter()
                .any(|&value| value < 0 || value as usize >= resolution)
            || [x, y, z][axis as usize] as usize >= width
        {
            return None;
        }
        let cells = match axis {
            0 if y > 0 && z > 0 => [[x, y - 1, z - 1], [x, y, z - 1], [x, y, z], [x, y - 1, z]],
            1 if x > 0 && z > 0 => [[x - 1, y, z - 1], [x - 1, y, z], [x, y, z], [x, y, z - 1]],
            2 if x > 0 && y > 0 => [[x - 1, y - 1, z], [x, y - 1, z], [x, y, z], [x - 1, y, z]],
            _ => continue,
        };
        let mut q = [0; 4];
        let mut complete = true;
        for (index, [cx, cy, cz]) in cells.into_iter().enumerate() {
            if [cx, cy, cz]
                .iter()
                .any(|&value| value < 0 || value as usize >= width)
            {
                complete = false;
                break;
            }
            let key = (cx as usize * width + cy as usize) * width + cz as usize;
            q[index] = cell_vertex_ids[key];
            complete &= q[index] >= 0;
        }
        if !complete {
            continue;
        }
        let [i0, i1, i2, i3] = q;
        if negative[edge] != 0 {
            faces.extend_from_slice(&[i0, i1, i2, i0, i2, i3]);
        } else {
            faces.extend_from_slice(&[i0, i2, i1, i0, i3, i2]);
        }
    }
    Some(faces)
}

// The explicit slices mirror the grouped native input buffers.
#[allow(clippy::too_many_arguments)]
fn solve_grouped_cell_qefs(
    points: &[f64],
    normals: &[f64],
    cell_keys: &[i64],
    offsets: &[c_int],
    edge_ids: &[c_int],
    origin: [f64; 3],
    cell_size: [f64; 3],
    margin: [f64; 3],
    resolution: usize,
) -> Option<Vec<f64>> {
    if resolution < 2
        || points.is_empty()
        || !points.len().is_multiple_of(3)
        || normals.len() != points.len()
        || cell_keys.is_empty()
        || offsets.len() != cell_keys.len() + 1
        || offsets.first() != Some(&0)
        || offsets.last().copied()? as usize != edge_ids.len()
    {
        return None;
    }
    let width = resolution - 1;
    let cell_limit = i64::try_from(width.checked_mul(width)?.checked_mul(width)?).ok()?;
    if cell_keys.iter().any(|&key| key < 0 || key >= cell_limit)
        || offsets
            .windows(2)
            .any(|pair| pair[0] < 0 || pair[1] <= pair[0])
        || edge_ids
            .iter()
            .any(|&edge| edge < 0 || edge as usize >= points.len() / 3)
        || !points
            .iter()
            .chain(normals)
            .chain(origin.iter())
            .chain(cell_size.iter())
            .chain(margin.iter())
            .all(|value| value.is_finite())
        || cell_size.iter().any(|&value| value <= 0.0)
        || (0..3).any(|axis| margin[axis] < 0.0 || margin[axis] >= cell_size[axis] * 0.5)
    {
        return None;
    }

    let mut vertices = Vec::with_capacity(cell_keys.len() * 3);
    for (group, &key) in cell_keys.iter().enumerate() {
        let mut group_points =
            Vec::with_capacity((offsets[group + 1] - offsets[group]) as usize * 3);
        let mut group_normals = Vec::with_capacity(group_points.capacity());
        for &edge in &edge_ids[offsets[group] as usize..offsets[group + 1] as usize] {
            let start = edge as usize * 3;
            group_points.extend_from_slice(&points[start..start + 3]);
            group_normals.extend_from_slice(&normals[start..start + 3]);
        }
        let key = key as usize;
        let x = key / (width * width);
        let remainder = key % (width * width);
        let y = remainder / width;
        let z = remainder % width;
        let cell = [x, y, z];
        let minimum = std::array::from_fn(|axis| {
            origin[axis] + cell[axis] as f64 * cell_size[axis] + margin[axis]
        });
        let maximum =
            std::array::from_fn(|axis| minimum[axis] + cell_size[axis] - 2.0 * margin[axis]);
        vertices.extend_from_slice(&solve_cell_qef(
            &group_points,
            &group_normals,
            minimum,
            maximum,
        ));
    }
    Some(vertices)
}

fn find_root(parent: &mut [usize], mut index: usize) -> usize {
    while parent[index] != index {
        parent[index] = parent[parent[index]];
        index = parent[index];
    }
    index
}

fn connected_components(coords: &[f64], radius: f64, min_points: usize) -> Option<Vec<c_int>> {
    if !coords.len().is_multiple_of(3) || !radius.is_finite() || radius <= 0.0 || min_points == 0 {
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
    if face_count > c_int::MAX as usize || !pairs.len().is_multiple_of(2) {
        return None;
    }
    let mut parent: Vec<usize> = (0..face_count).collect();
    let mut size = vec![1usize; face_count];
    for pair in pairs.as_chunks::<2>().0 {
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
    if !faces.len().is_multiple_of(3)
        || faces
            .iter()
            .any(|&index| index < 0 || index as usize >= vertex_count)
    {
        return None;
    }
    let mut seen = HashSet::with_capacity(faces.len());
    let mut edges = Vec::with_capacity(faces.len());
    for face in faces.as_chunks::<3>().0 {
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
        for value in a[col].iter_mut().skip(col) {
            *value /= divisor;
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
    for point in points.as_chunks::<3>().0 {
        for axis in 0..3 {
            mass[axis] += point[axis] / count as f64;
        }
    }
    if count == 1 {
        return std::array::from_fn(|axis| mass[axis].clamp(c_min[axis], c_max[axis]));
    }

    let mut ata = [[0.0; 3]; 3];
    let mut atb = [0.0; 3];
    for (point, normal) in points
        .as_chunks::<3>()
        .0
        .iter()
        .zip(normals.as_chunks::<3>().0.iter())
    {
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
        for (axis, row) in ata.iter_mut().enumerate() {
            row[axis] += 0.05;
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

    if dist_sq < *best_dist_sq || (dist_sq == *best_dist_sq && node.point_idx < *best_idx) {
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

    if diff * diff <= *best_dist_sq {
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

/// Computes exact nearest-reference indices and distances for 3D query points.
pub fn compute_batch_nearest_indices(
    query_coords: &[f64],
    ref_coords: &[f64],
    out_indices: &mut [usize],
    out_distances: &mut [f64],
) -> Option<()> {
    if query_coords.len() < 3
        || !query_coords.len().is_multiple_of(3)
        || ref_coords.len() < 3
        || !ref_coords.len().is_multiple_of(3)
        || !query_coords
            .iter()
            .chain(ref_coords)
            .all(|value| value.is_finite())
    {
        return None;
    }
    let (queries, _) = query_coords.as_chunks::<3>();
    let (references, _) = ref_coords.as_chunks::<3>();
    if out_indices.len() < queries.len() || out_distances.len() < queries.len() {
        return None;
    }

    let mut order: Vec<usize> = (0..references.len()).collect();
    let mut nodes = Vec::with_capacity(references.len());
    let root = build_kdtree_recursive(&mut nodes, &mut order, references, 0)?;
    for (index, &query) in queries.iter().enumerate() {
        let mut best_squared = f64::INFINITY;
        let mut nearest = 0;
        kdtree_nearest(
            &nodes,
            references,
            root,
            query,
            &mut best_squared,
            &mut nearest,
        );
        out_indices[index] = nearest;
        out_distances[index] = best_squared.sqrt();
    }
    Some(())
}

fn kdtree_two_nearest(
    nodes: &[KdNode],
    points: &[[f64; 3]],
    node_idx: usize,
    query: [f64; 3],
    best: &mut (f64, usize),
    second_sq: &mut f64,
) {
    let node = &nodes[node_idx];
    let point = points[node.point_idx];
    let dx = query[0] - point[0];
    let dy = query[1] - point[1];
    let dz = query[2] - point[2];
    let distance_sq = dx * dx + dy * dy + dz * dz;
    if distance_sq < best.0 || (distance_sq == best.0 && node.point_idx < best.1) {
        *second_sq = best.0;
        *best = (distance_sq, node.point_idx);
    } else if distance_sq < *second_sq {
        *second_sq = distance_sq;
    }
    let diff = query[node.axis] - point[node.axis];
    let (first, second) = if diff <= 0.0 {
        (node.left, node.right)
    } else {
        (node.right, node.left)
    };
    if let Some(idx) = first {
        kdtree_two_nearest(nodes, points, idx, query, best, second_sq);
    }
    if diff * diff <= *second_sq {
        if let Some(idx) = second {
            kdtree_two_nearest(nodes, points, idx, query, best, second_sq);
        }
    }
}

pub fn compute_batch_nearest_indices_with_ties(
    query_coords: &[f64],
    ref_coords: &[f64],
    out_indices: &mut [usize],
    out_distances: &mut [f64],
    ambiguous: &mut [u8],
) -> Option<()> {
    if query_coords.len() < 3
        || !query_coords.len().is_multiple_of(3)
        || ref_coords.len() < 3
        || !ref_coords.len().is_multiple_of(3)
        || !query_coords
            .iter()
            .chain(ref_coords)
            .all(|value| value.is_finite())
    {
        return None;
    }
    let (queries, _) = query_coords.as_chunks::<3>();
    let (references, _) = ref_coords.as_chunks::<3>();
    if out_indices.len() < queries.len()
        || out_distances.len() < queries.len()
        || ambiguous.len() < queries.len()
    {
        return None;
    }
    let mut order: Vec<usize> = (0..references.len()).collect();
    let mut nodes = Vec::with_capacity(references.len());
    let root = build_kdtree_recursive(&mut nodes, &mut order, references, 0)?;
    for (index, &query) in queries.iter().enumerate() {
        let mut best = (f64::INFINITY, usize::MAX);
        let mut second_sq = f64::INFINITY;
        kdtree_two_nearest(&nodes, references, root, query, &mut best, &mut second_sq);
        if !best.0.is_finite() {
            return None;
        }
        let distance = best.0.sqrt();
        let margin = 1e-12 * (1.0 + distance);
        let limit_sq = (distance + margin) * (distance + margin);
        ambiguous[index] = u8::from(second_sq <= limit_sq);
        out_indices[index] = best.1;
        out_distances[index] = distance;
    }
    Some(())
}

/// Computes exact nearest point-to-segment distances for 2D query coordinates.
pub fn point_segment_distances_2d(points: &[f64], segments: &[f64]) -> Option<Vec<f64>> {
    if !points.len().is_multiple_of(2) || segments.is_empty() || !segments.len().is_multiple_of(4) {
        return None;
    }
    if points.is_empty() {
        return Some(Vec::new());
    }
    if !points.iter().chain(segments).all(|value| value.is_finite()) {
        return None;
    }

    let queries = points.as_chunks::<2>().0;
    let line_segments = segments.as_chunks::<4>().0;
    let pair_count = queries.len().saturating_mul(line_segments.len());
    let workers = if pair_count >= 262_144 {
        std::thread::available_parallelism()
            .map_or(1, |count| count.get().min(4))
            .min(queries.len())
    } else {
        1
    };
    point_segment_distances_2d_with_workers(queries, line_segments, workers)
}

fn point_segment_distances_2d_with_workers(
    queries: &[[f64; 2]],
    line_segments: &[[f64; 4]],
    workers: usize,
) -> Option<Vec<f64>> {
    if queries.is_empty() {
        return Some(Vec::new());
    }
    if line_segments.is_empty() || workers == 0 {
        return None;
    }

    let prepared_segments: Vec<[f64; 5]> = line_segments
        .iter()
        .map(|&[x0, y0, x1, y1]| {
            let dx = x1 - x0;
            let dy = y1 - y0;
            [x0, y0, dx, dy, dx * dx + dy * dy]
        })
        .collect();
    let worker_count = workers.min(queries.len());
    let chunk_size = queries.len().div_ceil(worker_count);
    let mut distances = vec![0.0; queries.len()];

    if worker_count == 1 {
        fill_point_segment_distances_2d(queries, &prepared_segments, &mut distances);
    } else {
        std::thread::scope(|scope| {
            for (chunk_index, output_chunk) in distances.chunks_mut(chunk_size).enumerate() {
                let first_query = chunk_index * chunk_size;
                let query_chunk = &queries[first_query..first_query + output_chunk.len()];
                let prepared_segments = &prepared_segments;
                scope.spawn(move || {
                    fill_point_segment_distances_2d(query_chunk, prepared_segments, output_chunk);
                });
            }
        });
    }

    distances
        .iter()
        .all(|distance| distance.is_finite())
        .then_some(distances)
}

fn fill_point_segment_distances_2d(
    queries: &[[f64; 2]],
    prepared_segments: &[[f64; 5]],
    distances: &mut [f64],
) {
    for (row, &[qx, qy]) in queries.iter().enumerate() {
        let mut best_squared = f64::INFINITY;
        for &[x0, y0, dx, dy, squared_length] in prepared_segments {
            let projection = if squared_length > 0.0 {
                (((qx - x0) * dx + (qy - y0) * dy) / squared_length).clamp(0.0, 1.0)
            } else {
                0.0
            };
            let rx = x0 + projection * dx - qx;
            let ry = y0 + projection * dy - qy;
            best_squared = best_squared.min(rx * rx + ry * ry);
        }
        distances[row] = best_squared.sqrt();
    }
}

/// Intersects each triangle with a plane, preserving face and edge traversal order.
pub fn section_segments(
    vertices: &[f64],
    faces: &[i64],
    origin: [f64; 3],
    normal: [f64; 3],
    tolerance: f64,
) -> Option<(Vec<f64>, usize, usize)> {
    if vertices.is_empty()
        || !vertices.len().is_multiple_of(3)
        || faces.is_empty()
        || !faces.len().is_multiple_of(3)
        || !tolerance.is_finite()
        || tolerance < 0.0
        || !origin.iter().chain(&normal).all(|value| value.is_finite())
        || !vertices.iter().all(|value| value.is_finite())
    {
        return None;
    }
    let points = vertices.as_chunks::<3>().0;
    if faces
        .iter()
        .any(|index| *index < 0 || *index as usize >= points.len())
    {
        return None;
    }
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    let subtract = |a: [f64; 3], b: [f64; 3]| [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    let norm = |a: [f64; 3]| dot(a, a).sqrt();
    let mut segments = Vec::with_capacity(faces.len() * 2);
    let mut coplanar = 0;
    let mut ambiguous = 0;
    for face in faces.as_chunks::<3>().0 {
        let triangle = [
            points[face[0] as usize],
            points[face[1] as usize],
            points[face[2] as usize],
        ];
        let distances = triangle.map(|point| dot(subtract(point, origin), normal));
        if !distances.iter().all(|distance| distance.is_finite()) {
            return None;
        }
        if distances.iter().all(|distance| distance.abs() <= tolerance) {
            coplanar += 1;
            continue;
        }
        let mut intersections = [[0.0; 3]; 6];
        let mut intersection_count = 0;
        for (start, end) in [(0, 1), (1, 2), (2, 0)] {
            let start_distance = distances[start];
            let end_distance = distances[end];
            if start_distance.abs() <= tolerance && end_distance.abs() <= tolerance {
                intersections[intersection_count] = triangle[start];
                intersections[intersection_count + 1] = triangle[end];
                intersection_count += 2;
            } else if start_distance.abs() <= tolerance {
                intersections[intersection_count] = triangle[start];
                intersection_count += 1;
            } else if end_distance.abs() <= tolerance {
                intersections[intersection_count] = triangle[end];
                intersection_count += 1;
            } else if (start_distance < 0.0 && end_distance > 0.0)
                || (end_distance < 0.0 && start_distance > 0.0)
            {
                let ratio = start_distance / (start_distance - end_distance);
                intersections[intersection_count] = std::array::from_fn(|axis| {
                    triangle[start][axis] + ratio * (triangle[end][axis] - triangle[start][axis])
                });
                intersection_count += 1;
            }
        }
        let mut unique = [[0.0; 3]; 6];
        let mut unique_count = 0;
        for point in &intersections[..intersection_count] {
            if !unique[..unique_count]
                .iter()
                .any(|prior| norm(subtract(*point, *prior)) <= tolerance)
            {
                unique[unique_count] = *point;
                unique_count += 1;
            }
        }
        if unique_count == 2 {
            if norm(subtract(unique[1], unique[0])) > tolerance {
                segments.extend_from_slice(&unique[0]);
                segments.extend_from_slice(&unique[1]);
            }
        } else if unique_count > 2 {
            ambiguous += 1;
        }
    }
    if !segments.iter().all(|value| value.is_finite()) {
        return None;
    }
    Some((segments, coplanar, ambiguous))
}

fn exact_point_triangle_distance_with_sensitivity(
    point: [f64; 3],
    triangle: [[f64; 3]; 3],
) -> Option<(f64, bool)> {
    let subtract = |a: [f64; 3], b: [f64; 3]| [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    let norm = |a: [f64; 3]| dot(a, a).sqrt();
    let [a, b, c] = triangle;
    let ab = subtract(b, a);
    let ac = subtract(c, a);
    let normal = [
        ab[1] * ac[2] - ab[2] * ac[1],
        ab[2] * ac[0] - ab[0] * ac[2],
        ab[0] * ac[1] - ab[1] * ac[0],
    ];
    let normal_sq = dot(normal, normal);
    let edge_product = dot(ab, ab) * dot(ac, ac);
    let sensitive = !normal_sq.is_finite()
        || !edge_product.is_finite()
        || normal_sq <= f64::EPSILON * edge_product.max(f64::MIN_POSITIVE);
    if !sensitive {
        let signed = dot(subtract(point, a), normal);
        let projected =
            std::array::from_fn(|axis| point[axis] - (signed / normal_sq) * normal[axis]);
        let v = subtract(projected, a);
        let d00 = dot(ab, ab);
        let d01 = dot(ab, ac);
        let d11 = dot(ac, ac);
        let d20 = dot(v, ab);
        let d21 = dot(v, ac);
        let denominator = d00 * d11 - d01 * d01;
        let beta = (d11 * d20 - d01 * d21) / denominator;
        let gamma = (d00 * d21 - d01 * d20) / denominator;
        let alpha = 1.0 - beta - gamma;
        if alpha >= 0.0 && beta >= 0.0 && gamma >= 0.0 {
            let distance = signed.abs() / normal_sq.sqrt();
            return distance.is_finite().then_some((distance, false));
        }
    }
    let segment_distance = |start: [f64; 3], end: [f64; 3]| {
        let edge = subtract(end, start);
        let length_sq = dot(edge, edge);
        if length_sq <= f64::MIN_POSITIVE {
            return norm(subtract(point, start));
        }
        let projection = (dot(subtract(point, start), edge) / length_sq).clamp(0.0, 1.0);
        norm(std::array::from_fn(|axis| {
            point[axis] - (start[axis] + projection * edge[axis])
        }))
    };
    let distance = segment_distance(a, b)
        .min(segment_distance(b, c))
        .min(segment_distance(c, a));
    distance.is_finite().then_some((distance, sensitive))
}

fn exact_point_triangle_distance(point: [f64; 3], triangle: [[f64; 3]; 3]) -> Option<f64> {
    exact_point_triangle_distance_with_sensitivity(point, triangle).map(|result| result.0)
}

const MIN_PARALLEL_POINT_TRIANGLE_PAIRS: usize = 50_000;

#[inline(always)]
fn point_triangle_map_range<T, F>(points: &[f64], triangles: &[f64], map_pair: &F) -> Option<Vec<T>>
where
    F: Fn([f64; 3], [[f64; 3]; 3]) -> Option<T> + Sync,
{
    let mut outputs = Vec::with_capacity(points.len() / 3);
    for (point, triangle) in points
        .as_chunks::<3>()
        .0
        .iter()
        .zip(triangles.as_chunks::<9>().0)
    {
        let triangle = [
            [triangle[0], triangle[1], triangle[2]],
            [triangle[3], triangle[4], triangle[5]],
            [triangle[6], triangle[7], triangle[8]],
        ];
        outputs.push(map_pair(*point, triangle)?);
    }
    Some(outputs)
}

#[cfg(test)]
fn point_triangle_distances_range(points: &[f64], triangles: &[f64]) -> Option<Vec<f64>> {
    point_triangle_map_range(points, triangles, &exact_point_triangle_distance)
}

fn point_triangle_map<T, F>(points: &[f64], triangles: &[f64], map_pair: F) -> Option<Vec<T>>
where
    T: Send,
    F: Fn([f64; 3], [[f64; 3]; 3]) -> Option<T> + Sync,
{
    if points.is_empty()
        || !points.len().is_multiple_of(3)
        || !triangles.len().is_multiple_of(9)
        || points.len() / 3 != triangles.len() / 9
        || !points
            .iter()
            .chain(triangles)
            .all(|value| value.is_finite())
    {
        return None;
    }

    let pair_count = points.len() / 3;
    let workers = if pair_count < MIN_PARALLEL_POINT_TRIANGLE_PAIRS {
        1
    } else {
        std::thread::available_parallelism()
            .map(usize::from)
            .unwrap_or(1)
            .min(16)
            .min(pair_count / 16_384)
    };
    if workers < 2 {
        return point_triangle_map_range(points, triangles, &map_pair);
    }

    let pairs_per_worker = pair_count.div_ceil(workers);
    let map_pair = &map_pair;
    let parallel = std::thread::scope(|scope| -> Result<Option<Vec<T>>, ()> {
        let mut handles = Vec::with_capacity(workers);
        for start in (0..pair_count).step_by(pairs_per_worker) {
            let end = (start + pairs_per_worker).min(pair_count);
            match std::thread::Builder::new().spawn_scoped(scope, move || {
                point_triangle_map_range(
                    &points[start * 3..end * 3],
                    &triangles[start * 9..end * 9],
                    map_pair,
                )
            }) {
                Ok(handle) => handles.push(handle),
                Err(_) => {
                    for handle in handles {
                        let _ = handle.join();
                    }
                    return Err(());
                }
            }
        }

        let mut outputs = Vec::with_capacity(pair_count);
        for handle in handles {
            match handle.join() {
                Ok(Some(mut chunk)) => outputs.append(&mut chunk),
                Ok(None) => return Ok(None),
                Err(_) => return Err(()),
            }
        }
        Ok(Some(outputs))
    });
    match parallel {
        Ok(result) => result,
        Err(()) => point_triangle_map_range(points, triangles, map_pair),
    }
}

/// Computes exact paired distances and the adapter's near-degenerate correction mask.
pub fn point_triangle_distances_with_sensitivity(
    points: &[f64],
    triangles: &[f64],
) -> Option<(Vec<f64>, Vec<u8>)> {
    let pairs = point_triangle_map(
        points,
        triangles,
        exact_point_triangle_distance_with_sensitivity,
    )?;
    Some((
        pairs.iter().map(|pair| pair.0).collect(),
        pairs.into_iter().map(|pair| u8::from(pair.1)).collect(),
    ))
}

/// Computes exact distances for paired 3D points and triangle coordinates.
pub fn point_triangle_distances(points: &[f64], triangles: &[f64]) -> Option<Vec<f64>> {
    point_triangle_map(points, triangles, exact_point_triangle_distance)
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
pub extern "C" fn s2c_rust_abi_version() -> c_int {
    1
}

#[no_mangle]
pub extern "C" fn s2c_rust_version() -> *const c_char {
    static VERSION: &[u8] = b"Scan2CAD Native Geometry Core (Rust 1.99.1)\0";
    VERSION.as_ptr() as *const c_char
}

/// Group triangle edges in first-encounter order, retaining the first two face indices.
///
/// # Safety
/// Arrays must be valid, aligned, non-overlapping, and have their specified lengths.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_feature_edge_groups(
    faces: *const i64,
    faces_len: usize,
    output: *mut i64,
    output_len: usize,
    count: *mut usize,
) -> c_int {
    if faces.is_null()
        || output.is_null()
        || count.is_null()
        || !(faces as usize).is_multiple_of(std::mem::align_of::<i64>())
        || !(output as usize).is_multiple_of(std::mem::align_of::<i64>())
        || !(count as usize).is_multiple_of(std::mem::align_of::<usize>())
        || faces_len == 0
        || !faces_len.is_multiple_of(3)
        || faces_len > 750_000
        || faces_len
            .checked_mul(5)
            .is_none_or(|required| output_len < required)
    {
        return -1;
    }
    let faces = unsafe { std::slice::from_raw_parts(faces, faces_len) };
    let mut lookup = HashMap::<(i64, i64), usize>::new();
    let mut rows = Vec::<[i64; 5]>::new();
    if lookup.try_reserve(faces_len).is_err() || rows.try_reserve_exact(faces_len).is_err() {
        return -1;
    }
    for (face_index, face) in faces.as_chunks::<3>().0.iter().enumerate() {
        for (a, b) in [(0, 1), (1, 2), (2, 0)] {
            let key = (face[a].min(face[b]), face[a].max(face[b]));
            if let Some(&index) = lookup.get(&key) {
                let row = &mut rows[index];
                if row[4] == 1 {
                    row[3] = face_index as i64;
                }
                row[4] += 1;
            } else {
                lookup.insert(key, rows.len());
                rows.push([key.0, key.1, face_index as i64, -1, 1]);
            }
        }
    }
    unsafe {
        std::ptr::copy_nonoverlapping(rows.as_ptr().cast::<i64>(), output, rows.len() * 5);
        *count = rows.len();
    }
    0
}

/// Return sorted keys for edges incident to exactly one triangle.
/// The high 32 bits hold the larger vertex index, matching Trimesh preview order.
///
/// # Safety
/// Arrays must be valid, aligned, non-overlapping, and have their specified lengths.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_preview_boundary_keys(
    faces: *const i64,
    faces_len: usize,
    vertex_count: usize,
    output: *mut u64,
    output_len: usize,
    count: *mut usize,
) -> c_int {
    if faces.is_null()
        || output.is_null()
        || count.is_null()
        || !(faces as usize).is_multiple_of(std::mem::align_of::<i64>())
        || !(output as usize).is_multiple_of(std::mem::align_of::<u64>())
        || !(count as usize).is_multiple_of(std::mem::align_of::<usize>())
        || !(3..=1_000_000).contains(&vertex_count)
        || faces_len == 0
        || !faces_len.is_multiple_of(3)
        || faces_len > 6_000_000
        || output_len < faces_len
    {
        return -1;
    }

    let faces = unsafe { std::slice::from_raw_parts(faces, faces_len) };
    let keys = unsafe { std::slice::from_raw_parts_mut(output, faces_len) };
    for (face, row) in faces
        .as_chunks::<3>()
        .0
        .iter()
        .zip(keys.as_chunks_mut::<3>().0)
    {
        let [a, b, c] = *face;
        if [a, b, c]
            .into_iter()
            .any(|index| !(0..vertex_count as i64).contains(&index))
        {
            return -1;
        }
        let key = |x: i64, y: i64| ((x.max(y) as u64) << 32) | x.min(y) as u64;
        *row = [key(a, b), key(b, c), key(c, a)];
    }
    keys.sort_unstable();

    let mut found = 0;
    let mut start = 0;
    while start < keys.len() {
        let key = keys[start];
        let mut end = start + 1;
        while end < keys.len() && keys[end] == key {
            end += 1;
        }
        if end == start + 1 {
            keys[found] = key;
            found += 1;
        }
        start = end;
    }
    unsafe { *count = found };
    0
}

/// Compute boundary graph counts directly from labeled triangles.
/// Returns 1 for degenerate triangles or edges shared by different owners.
///
/// # Safety
/// Pointers must refer to valid, aligned, non-overlapping arrays of the stated
/// lengths; the output array must be writable.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_full_boundary(
    faces: *const u64,
    faces_len: usize,
    owners: *const u64,
    owners_len: usize,
    component_count: usize,
    output: *mut u64,
    output_len: usize,
) -> c_int {
    if faces.is_null()
        || owners.is_null()
        || output.is_null()
        || !(faces as usize).is_multiple_of(std::mem::align_of::<u64>())
        || !(owners as usize).is_multiple_of(std::mem::align_of::<u64>())
        || !(output as usize).is_multiple_of(std::mem::align_of::<u64>())
        || owners_len == 0
        || owners_len > 250_000
        || component_count == 0
        || component_count > 250_000
        || owners_len.checked_mul(3) != Some(faces_len)
        || output_len != component_count
    {
        return -1;
    }
    let faces = unsafe { std::slice::from_raw_parts(faces, faces_len) };
    let owners = unsafe { std::slice::from_raw_parts(owners, owners_len) };
    if owners.iter().any(|owner| *owner >= component_count as u64) {
        return -1;
    }
    if faces
        .as_chunks::<3>()
        .0
        .iter()
        .any(|face| face[0] == face[1] || face[1] == face[2] || face[2] == face[0])
    {
        return 1;
    }
    let mut edges = HashMap::<(u64, u64), (u64, usize)>::new();
    if edges.try_reserve(faces_len).is_err() {
        return -1;
    }
    for (index, owner) in owners.iter().enumerate() {
        for (a, b) in [(0, 1), (1, 2), (2, 0)] {
            let first = faces[index * 3 + a];
            let second = faces[index * 3 + b];
            let entry = edges
                .entry((first.min(second), first.max(second)))
                .or_insert((*owner, 0));
            if entry.0 != *owner {
                return 1;
            }
            entry.1 += 1;
        }
    }
    let boundary_count = edges.values().filter(|(_, count)| *count == 1).count();
    let Some(max_vertices) = boundary_count.checked_mul(2) else {
        return -1;
    };
    let mut ids = HashMap::<(u64, u64), usize>::new();
    let mut parent = Vec::<usize>::new();
    if ids.try_reserve(max_vertices).is_err() || parent.try_reserve_exact(max_vertices).is_err() {
        return -1;
    }
    for ((first, second), (owner, count)) in edges {
        if count != 1 {
            continue;
        }
        let a = *ids.entry((owner, first)).or_insert_with(|| {
            let id = parent.len();
            parent.push(id);
            id
        });
        let b = *ids.entry((owner, second)).or_insert_with(|| {
            let id = parent.len();
            parent.push(id);
            id
        });
        let a_root = find_root(&mut parent, a);
        let b_root = find_root(&mut parent, b);
        if a_root != b_root {
            parent[b_root] = a_root;
        }
    }
    let output = unsafe { std::slice::from_raw_parts_mut(output, output_len) };
    output.fill(0);
    for ((owner, _), index) in ids {
        if find_root(&mut parent, index) == index {
            output[owner as usize] += 1;
        }
    }
    0
}

/// Compute per-component Euler characteristics from indexed triangles.
///
/// # Safety
/// Pointers must refer to valid, aligned, non-overlapping arrays of the stated
/// lengths; the output array must be writable.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_component_euler(
    faces: *const u64,
    faces_len: usize,
    owners: *const u64,
    owners_len: usize,
    component_count: usize,
    output: *mut i64,
    output_len: usize,
) -> c_int {
    if faces.is_null()
        || owners.is_null()
        || output.is_null()
        || !(faces as usize).is_multiple_of(std::mem::align_of::<u64>())
        || !(owners as usize).is_multiple_of(std::mem::align_of::<u64>())
        || !(output as usize).is_multiple_of(std::mem::align_of::<i64>())
        || owners_len == 0
        || owners_len > 250_000
        || component_count == 0
        || component_count > 250_000
        || owners_len.checked_mul(3) != Some(faces_len)
        || output_len != component_count
    {
        return -1;
    }
    let faces = unsafe { std::slice::from_raw_parts(faces, faces_len) };
    let owners = unsafe { std::slice::from_raw_parts(owners, owners_len) };
    if owners.iter().any(|owner| *owner >= component_count as u64) {
        return -1;
    }
    let mut counts = Vec::<i64>::new();
    let mut vertices = HashSet::<(u64, u64)>::new();
    if counts.try_reserve_exact(component_count).is_err()
        || vertices.try_reserve(faces_len).is_err()
    {
        return -1;
    }
    counts.resize(component_count, 0);
    for (index, owner) in owners.iter().enumerate() {
        counts[*owner as usize] += 1;
        for axis in 0..3 {
            if vertices.insert((*owner, faces[index * 3 + axis])) {
                counts[*owner as usize] += 1;
            }
        }
    }
    drop(vertices);
    let mut edges = HashSet::<(u64, u64, u64)>::new();
    if edges.try_reserve(faces_len).is_err() {
        return -1;
    }
    for (index, owner) in owners.iter().enumerate() {
        for (a, b) in [(0, 1), (1, 2), (2, 0)] {
            let first = faces[index * 3 + a];
            let second = faces[index * 3 + b];
            if edges.insert((*owner, first.min(second), first.max(second))) {
                counts[*owner as usize] -= 1;
            }
        }
    }
    unsafe { std::slice::from_raw_parts_mut(output, output_len) }.copy_from_slice(&counts);
    0
}

/// Count connected boundary graphs separately for each face component.
///
/// # Safety
/// Pointers must refer to valid, aligned, non-overlapping arrays of the stated
/// lengths; the output array must be writable.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_boundary_components(
    edges: *const u64,
    edges_len: usize,
    owners: *const u64,
    owners_len: usize,
    component_count: usize,
    output: *mut u64,
    output_len: usize,
) -> c_int {
    if edges.is_null()
        || owners.is_null()
        || output.is_null()
        || !(edges as usize).is_multiple_of(std::mem::align_of::<u64>())
        || !(owners as usize).is_multiple_of(std::mem::align_of::<u64>())
        || !(output as usize).is_multiple_of(std::mem::align_of::<u64>())
        || owners_len == 0
        || owners_len > 750_000
        || component_count == 0
        || component_count > 250_000
        || owners_len.checked_mul(2) != Some(edges_len)
        || output_len != component_count
    {
        return -1;
    }
    let edges = unsafe { std::slice::from_raw_parts(edges, edges_len) };
    let owners = unsafe { std::slice::from_raw_parts(owners, owners_len) };
    if owners.iter().any(|owner| *owner >= component_count as u64) {
        return -1;
    }
    let mut ids = HashMap::<(u64, u64), usize>::new();
    let mut parent = Vec::<usize>::new();
    if ids.try_reserve(edges_len).is_err() || parent.try_reserve_exact(edges_len).is_err() {
        return -1;
    }
    for (index, owner) in owners.iter().enumerate() {
        let a = *ids.entry((*owner, edges[2 * index])).or_insert_with(|| {
            let id = parent.len();
            parent.push(id);
            id
        });
        let b = *ids
            .entry((*owner, edges[2 * index + 1]))
            .or_insert_with(|| {
                let id = parent.len();
                parent.push(id);
                id
            });
        let a_root = find_root(&mut parent, a);
        let b_root = find_root(&mut parent, b);
        if a_root != b_root {
            parent[b_root] = a_root;
        }
    }
    let output = unsafe { std::slice::from_raw_parts_mut(output, output_len) };
    output.fill(0);
    for ((owner, _), index) in ids {
        if find_root(&mut parent, index) == index {
            output[owner as usize] += 1;
        }
    }
    0
}

/// Compute three weighted XYZ averages for each pair of faces.
///
/// # Safety
/// Pointers must refer to valid, aligned, non-overlapping arrays of the stated
/// lengths; the output array must be writable.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_weighted_face_pairs(
    values: *const f64,
    values_len: usize,
    weights: *const f64,
    weights_len: usize,
    output: *mut f64,
    output_len: usize,
) -> c_int {
    let n = weights_len / 2;
    if values.is_null()
        || weights.is_null()
        || output.is_null()
        || !(values as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !(weights as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !(output as usize).is_multiple_of(std::mem::align_of::<f64>())
        || n == 0
        || n > 250_000
        || !weights_len.is_multiple_of(2)
        || n.checked_mul(18) != Some(values_len)
        || n.checked_mul(9) != Some(output_len)
    {
        return -1;
    }
    let values = unsafe { std::slice::from_raw_parts(values, values_len) };
    let weights = unsafe { std::slice::from_raw_parts(weights, weights_len) };
    if values
        .iter()
        .any(|value| !value.is_finite() || value.abs() > 1e100)
        || weights.as_chunks::<2>().0.iter().any(|pair| {
            pair.iter()
                .any(|weight| !weight.is_finite() || *weight < 0.0 || *weight > 1e100)
                || !((pair[0] + pair[1]).is_finite() && pair[0] + pair[1] > 0.0)
        })
    {
        return -1;
    }
    let output = unsafe { std::slice::from_raw_parts_mut(output, output_len) };
    for i in 0..n {
        let w0 = weights[i * 2];
        let w1 = weights[i * 2 + 1];
        let total = w0 + w1;
        for channel in 0..3 {
            for axis in 0..3 {
                let offset = i * 18 + channel * 6 + axis;
                output[i * 9 + channel * 3 + axis] =
                    ((0.0 + values[offset] * w0) + values[offset + 3] * w1) / total;
            }
        }
    }
    0
}

/// Compute centroid offsets for rows of neighbor indices.
///
/// # Safety
/// Pointers must refer to valid, aligned, non-overlapping arrays of the stated
/// lengths; the output array must be writable.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_neighbor_centroid_deltas(
    coords: *const f64,
    coords_len: usize,
    neighbors: *const i64,
    neighbors_len: usize,
    k: usize,
    output: *mut f64,
    output_len: usize,
) -> c_int {
    let n = coords_len / 3;
    if coords.is_null()
        || neighbors.is_null()
        || output.is_null()
        || !(coords as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !(neighbors as usize).is_multiple_of(std::mem::align_of::<i64>())
        || !(output as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !coords_len.is_multiple_of(3)
        || n == 0
        || k == 0
        || k > 15
        || n.checked_mul(k) != Some(neighbors_len)
        || coords_len > isize::MAX as usize / std::mem::size_of::<f64>()
        || neighbors_len > isize::MAX as usize / std::mem::size_of::<i64>()
        || output_len < coords_len
    {
        return -1;
    }
    let points = unsafe { std::slice::from_raw_parts(coords, coords_len) };
    let indices = unsafe { std::slice::from_raw_parts(neighbors, neighbors_len) };
    if indices
        .iter()
        .any(|&index| index < 0 || index as usize >= n)
    {
        return -1;
    }
    let output = unsafe { std::slice::from_raw_parts_mut(output, coords_len) };
    for row in 0..n {
        let mut sums = [0.0f64; 3];
        for &index in &indices[row * k..(row + 1) * k] {
            let base = index as usize * 3;
            for axis in 0..3 {
                sums[axis] += points[base + axis];
            }
        }
        for axis in 0..3 {
            output[row * 3 + axis] = sums[axis] / k as f64 - points[row * 3 + axis];
        }
    }
    0
}

/// Score candidate planes and flag scores that need reference recalculation.
///
/// # Safety
/// All pointers must reference valid, aligned, non-overlapping buffers of the
/// specified lengths. Output buffers must be writable.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_plane_scores_guarded(
    coords: *const f64,
    coords_len: usize,
    planes: *const f64,
    planes_len: usize,
    threshold: f64,
    counts: *mut usize,
    counts_len: usize,
    uncertain: *mut u8,
    uncertain_len: usize,
) -> c_int {
    let plane_count = planes_len / 4;
    if coords.is_null()
        || planes.is_null()
        || counts.is_null()
        || uncertain.is_null()
        || !(coords as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !(planes as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !(counts as usize).is_multiple_of(std::mem::align_of::<usize>())
        || !coords_len.is_multiple_of(3)
        || !planes_len.is_multiple_of(4)
        || coords_len > isize::MAX as usize / std::mem::size_of::<f64>()
        || planes_len > isize::MAX as usize / std::mem::size_of::<f64>()
        || plane_count > counts_len
        || plane_count > uncertain_len
        || plane_count > isize::MAX as usize / std::mem::size_of::<usize>()
        || !threshold.is_finite()
        || threshold < 0.0
    {
        return -1;
    }
    let points = unsafe { std::slice::from_raw_parts(coords, coords_len) };
    let candidates = unsafe { std::slice::from_raw_parts(planes, planes_len) };
    if points.iter().any(|value| !value.is_finite())
        || candidates.iter().any(|value| !value.is_finite())
    {
        return -1;
    }
    let counts = unsafe { std::slice::from_raw_parts_mut(counts, plane_count) };
    let flags = unsafe { std::slice::from_raw_parts_mut(uncertain, plane_count) };
    let max_coord = points
        .iter()
        .fold(0.0f64, |largest, p| largest.max(p.abs()));
    for ((plane, count), flag) in candidates
        .as_chunks::<4>()
        .0
        .iter()
        .zip(counts.iter_mut())
        .zip(flags.iter_mut())
    {
        *count = 0;
        let scale = max_coord * (plane[0].abs() + plane[1].abs() + plane[2].abs())
            + plane[3].abs()
            + threshold.abs();
        let margin = 64.0 * f64::EPSILON * scale + 64.0 * f64::MIN_POSITIVE;
        if !margin.is_finite() || scale > f64::MAX * 0.5 {
            *flag = 1;
            continue;
        }
        let mut nearest = f64::INFINITY;
        for point in points.as_chunks::<3>().0 {
            let distance =
                (point[0] * plane[0] + point[1] * plane[1] + point[2] * plane[2] + plane[3]).abs();
            nearest = nearest.min((distance - threshold).abs());
            *count += (distance <= threshold) as usize;
        }
        *flag = (nearest <= margin) as u8;
    }
    0
}

/// Compute binary STL triangle areas and validate geometry, in file order.
///
/// # Safety
/// `data` and `areas` must reference valid, non-overlapping buffers of the
/// specified lengths; `areas` must be aligned and writable.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_stl_areas(
    data: *const u8,
    byte_len: usize,
    areas: *mut f64,
    area_len: usize,
) -> c_int {
    if data.is_null()
        || areas.is_null()
        || !(areas as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !byte_len.is_multiple_of(50)
        || byte_len > isize::MAX as usize
        || byte_len / 50 > area_len
        || byte_len / 50 > isize::MAX as usize / std::mem::size_of::<f64>()
    {
        return -1;
    }
    let records = unsafe { std::slice::from_raw_parts(data, byte_len) };
    let output = unsafe { std::slice::from_raw_parts_mut(areas, byte_len / 50) };
    let (mut invalid_vertex, mut invalid_normal, mut reversed) = (false, false, false);
    for (record, output_area) in records.as_chunks::<50>().0.iter().zip(output.iter_mut()) {
        let value = |index: usize| {
            let offset = index * 4;
            f32::from_le_bytes(record[offset..offset + 4].try_into().unwrap()) as f64
        };
        let normal = [value(0), value(1), value(2)];
        let v = [
            value(3),
            value(4),
            value(5),
            value(6),
            value(7),
            value(8),
            value(9),
            value(10),
            value(11),
        ];
        invalid_vertex |= v.iter().any(|x| !x.is_finite());
        invalid_normal |= normal.iter().any(|x| !x.is_finite());
        let a = [v[3] - v[0], v[4] - v[1], v[5] - v[2]];
        let b = [v[6] - v[0], v[7] - v[1], v[8] - v[2]];
        let cross = [
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        ];
        let area = (cross[0] * cross[0] + cross[1] * cross[1] + cross[2] * cross[2]).sqrt() * 0.5;
        let normal_len =
            (normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]).sqrt();
        let dot = normal[0] * cross[0] + normal[1] * cross[1] + normal[2] * cross[2];
        reversed |= normal_len > 1e-6 && area > 1e-9 && dot < -1e-6;
        *output_area = area;
    }
    if invalid_vertex {
        1
    } else if invalid_normal {
        2
    } else if reversed {
        3
    } else {
        0
    }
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
pub unsafe extern "C" fn s2c_rust_sensor_ray_voxels(
    points: *const f32,
    count: c_int,
    origin: *const f32,
    voxel_size: c_double,
    inv_voxel_size: c_double,
    out_buffer: *mut c_int,
    out_capacity: c_int,
    out_counts: *mut usize,
) -> c_int {
    const MAX_STEPS: usize = 2000;
    if points.is_null()
        || origin.is_null()
        || out_buffer.is_null()
        || out_counts.is_null()
        || count < 0
        || out_capacity < 0
        || !voxel_size.is_finite()
        || voxel_size <= 0.0
        || !inv_voxel_size.is_finite()
        || inv_voxel_size <= 0.0
        || (out_capacity as usize) < count as usize * MAX_STEPS * 3
    {
        return -1;
    }

    let points = unsafe { slice::from_raw_parts(points, count as usize * 3) };
    let origin = unsafe { slice::from_raw_parts(origin, 3) };
    let out = unsafe { slice::from_raw_parts_mut(out_buffer, out_capacity as usize) };
    let counts = unsafe { slice::from_raw_parts_mut(out_counts, count as usize) };
    let ray_step = voxel_size * 0.5;

    for (ray_index, count_for_ray) in counts.iter_mut().enumerate() {
        let base = ray_index * 3;
        let direction = [
            points[base] - origin[0],
            points[base + 1] - origin[1],
            points[base + 2] - origin[2],
        ];
        let dist = (direction[0] * direction[0]
            + direction[1] * direction[1]
            + direction[2] * direction[2])
            .sqrt();
        *count_for_ray = 0;
        if !dist.is_finite() || (dist as f64) < voxel_size * 2.0 {
            continue;
        }

        let max_t = dist as f64 - voxel_size * 1.5;
        if max_t <= 0.0 {
            continue;
        }
        if max_t - voxel_size > ray_step * MAX_STEPS as f64 {
            return -2; // Keep Python's exact accumulation on clipped long-range rays.
        }

        let unit = [
            direction[0] / dist,
            direction[1] / dist,
            direction[2] / dist,
        ];
        let mut cur_t = voxel_size.max(max_t - ray_step * MAX_STEPS as f64);
        let mut visited = HashSet::new();
        let mut steps = 0usize;
        while cur_t < max_t && steps < MAX_STEPS {
            steps += 1;
            let sample = [
                origin[0] + unit[0] * cur_t as f32,
                origin[1] + unit[1] * cur_t as f32,
                origin[2] + unit[2] * cur_t as f32,
            ];
            let scaled = [
                (sample[0] as f64 * inv_voxel_size) as f32,
                (sample[1] as f64 * inv_voxel_size) as f32,
                (sample[2] as f64 * inv_voxel_size) as f32,
            ];
            if scaled.iter().any(|value| {
                !value.is_finite() || *value < i32::MIN as f32 || *value >= 2_147_483_648.0
            }) {
                return -3; // Python integers remain exact outside the i32 ABI range.
            }
            let coord = (
                scaled[0].floor() as c_int,
                scaled[1].floor() as c_int,
                scaled[2].floor() as c_int,
            );
            if visited.insert(coord) {
                let offset = (ray_index * MAX_STEPS + *count_for_ray) * 3;
                out[offset] = coord.0;
                out[offset + 1] = coord.1;
                out[offset + 2] = coord.2;
                *count_for_ray += 1;
            }
            cur_t += ray_step;
        }
    }
    0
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
        || out_capacity < 0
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

#[cfg(test)]
mod voxel_capacity_tests {
    use super::s2c_rust_voxel_downsample;

    #[test]
    fn negative_capacity_is_rejected_without_writes() {
        let points = [0.0, 0.0, 0.0];
        let mut output = [7.0; 3];
        let mut count = 42;
        let status = unsafe {
            s2c_rust_voxel_downsample(points.as_ptr(), 3, 1.0, output.as_mut_ptr(), -1, &mut count)
        };
        assert_eq!(status, -1);
        assert_eq!(output, [7.0; 3]);
        assert_eq!(count, 42);
        let status = unsafe {
            s2c_rust_voxel_downsample(points.as_ptr(), 3, 1.0, output.as_mut_ptr(), 2, &mut count)
        };
        assert_eq!(status, -2);
        assert_eq!(output, [7.0; 3]);
        assert_eq!(count, 3);
        let status = unsafe {
            s2c_rust_voxel_downsample(points.as_ptr(), 3, 1.0, output.as_mut_ptr(), 3, &mut count)
        };
        assert_eq!(status, 0);
        assert_eq!(output, points);
    }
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
/// Inputs must be valid `f64` arrays; outputs must have `query_count / 3` writable entries.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_batch_nearest_indices(
    query_coords: *const c_double,
    query_count: c_int,
    ref_coords: *const c_double,
    ref_count: c_int,
    out_indices: *mut usize,
    out_distances: *mut c_double,
) -> c_int {
    if query_coords.is_null()
        || ref_coords.is_null()
        || out_indices.is_null()
        || out_distances.is_null()
        || query_count < 3
        || query_count % 3 != 0
        || ref_count < 3
        || ref_count % 3 != 0
    {
        return -1;
    }
    let queries = unsafe { std::slice::from_raw_parts(query_coords, query_count as usize) };
    let references = unsafe { std::slice::from_raw_parts(ref_coords, ref_count as usize) };
    let count = (query_count / 3) as usize;
    let indices = unsafe { std::slice::from_raw_parts_mut(out_indices, count) };
    let distances = unsafe { std::slice::from_raw_parts_mut(out_distances, count) };
    if compute_batch_nearest_indices(queries, references, indices, distances).is_some() {
        0
    } else {
        -1
    }
}

/// # Safety
/// Inputs and outputs must have the declared sizes and must not overlap.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_batch_nearest_with_ties(
    query_coords: *const c_double,
    query_count: c_int,
    ref_coords: *const c_double,
    ref_count: c_int,
    out_indices: *mut usize,
    out_distances: *mut c_double,
    out_ambiguous: *mut u8,
) -> c_int {
    if query_coords.is_null()
        || ref_coords.is_null()
        || out_indices.is_null()
        || out_distances.is_null()
        || out_ambiguous.is_null()
        || query_count < 3
        || query_count % 3 != 0
        || ref_count < 3
        || ref_count % 3 != 0
    {
        return -1;
    }
    let queries = unsafe { std::slice::from_raw_parts(query_coords, query_count as usize) };
    let references = unsafe { std::slice::from_raw_parts(ref_coords, ref_count as usize) };
    let count = (query_count / 3) as usize;
    let indices = unsafe { std::slice::from_raw_parts_mut(out_indices, count) };
    let distances = unsafe { std::slice::from_raw_parts_mut(out_distances, count) };
    let ambiguous = unsafe { std::slice::from_raw_parts_mut(out_ambiguous, count) };
    if compute_batch_nearest_indices_with_ties(queries, references, indices, distances, ambiguous)
        .is_some()
    {
        0
    } else {
        -1
    }
}

/// # Safety
/// Pointers must reference the declared number of input/output `f64` elements.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_point_segment_distances_2d(
    points: *const c_double,
    point_value_count: c_int,
    segments: *const c_double,
    segment_value_count: c_int,
    out_distances: *mut c_double,
) -> c_int {
    if points.is_null()
        || segments.is_null()
        || out_distances.is_null()
        || point_value_count <= 0
        || segment_value_count <= 0
    {
        return -1;
    }
    let points = unsafe { std::slice::from_raw_parts(points, point_value_count as usize) };
    let segments = unsafe { std::slice::from_raw_parts(segments, segment_value_count as usize) };
    let out =
        unsafe { std::slice::from_raw_parts_mut(out_distances, (point_value_count / 2) as usize) };
    let Some(distances) = point_segment_distances_2d(points, segments) else {
        return -1;
    };
    if distances.len() != out.len() {
        return -1;
    }
    out.copy_from_slice(&distances);
    0
}

/// # Safety
/// Inputs contain `vertex_value_count` and `face_index_count` elements; outputs provide the declared capacities.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_section_segments(
    vertices: *const c_double,
    vertex_value_count: c_int,
    faces: *const i64,
    face_index_count: c_int,
    origin: *const c_double,
    normal: *const c_double,
    tolerance: c_double,
    out_segments: *mut c_double,
    out_value_capacity: c_int,
    out_counts: *mut c_int,
) -> c_int {
    if vertices.is_null()
        || faces.is_null()
        || origin.is_null()
        || normal.is_null()
        || out_segments.is_null()
        || out_counts.is_null()
        || vertex_value_count <= 0
        || face_index_count <= 0
        || out_value_capacity < face_index_count.saturating_mul(2)
        || face_index_count % 3 != 0
    {
        return -1;
    }
    let vertices = unsafe { std::slice::from_raw_parts(vertices, vertex_value_count as usize) };
    let faces = unsafe { std::slice::from_raw_parts(faces, face_index_count as usize) };
    let origin = unsafe { std::slice::from_raw_parts(origin, 3) };
    let normal = unsafe { std::slice::from_raw_parts(normal, 3) };
    let out = unsafe { std::slice::from_raw_parts_mut(out_segments, out_value_capacity as usize) };
    let counts = unsafe { std::slice::from_raw_parts_mut(out_counts, 3) };
    if origin.len() != 3 || normal.len() != 3 {
        return -1;
    }
    let Some((segments, coplanar, ambiguous)) = section_segments(
        vertices,
        faces,
        [origin[0], origin[1], origin[2]],
        [normal[0], normal[1], normal[2]],
        tolerance,
    ) else {
        return -1;
    };
    if segments.len() > out.len() {
        return -1;
    }
    out[..segments.len()].copy_from_slice(&segments);
    counts[0] = (segments.len() / 6) as c_int;
    counts[1] = coplanar as c_int;
    counts[2] = ambiguous as c_int;
    0
}

fn pocket_pair_candidates(
    normals: &[f64],
    distances: &[f64],
    has_faces: &[u8],
    facet_normals: &[f64],
    facet_valid: &[u8],
    top_face_in_bounds: &[u8],
) -> Option<Vec<(usize, usize, f64)>> {
    let count = distances.len();
    if count < 2
        || normals.len() != count.checked_mul(3)?
        || facet_normals.len() != normals.len()
        || has_faces.len() != count
        || facet_valid.len() != count
        || top_face_in_bounds.len() != count
    {
        return None;
    }
    let mut pairs = Vec::with_capacity(count);
    for floor in 0..count {
        if has_faces[floor] == 0 {
            continue;
        }
        let floor_offset = floor * 3;
        let floor_facet_valid = facet_valid[floor] != 0;
        for top in 0..count {
            if floor == top || has_faces[top] == 0 {
                continue;
            }
            let top_offset = top * 3;
            if floor_facet_valid && top_face_in_bounds[top] != 0 && facet_valid[top] != 0 {
                let facet_dot = (0..3)
                    .map(|axis| {
                        facet_normals[floor_offset + axis] * facet_normals[top_offset + axis]
                    })
                    .sum::<f64>();
                if (facet_dot - 0.7).abs() <= 1e-12 {
                    return None;
                }
                if facet_dot < 0.7 {
                    continue;
                }
            }
            let normal_dot = (0..3)
                .map(|axis| normals[floor_offset + axis] * normals[top_offset + axis])
                .sum::<f64>();
            if (normal_dot - 0.98).abs() <= 1e-12 {
                return None;
            }
            if normal_dot > 0.98 {
                let raw_depth = distances[top] - distances[floor];
                let depth = if floor_facet_valid {
                    let facet_dir_dot = (0..3)
                        .map(|axis| {
                            facet_normals[floor_offset + axis] * normals[floor_offset + axis]
                        })
                        .sum::<f64>();
                    raw_depth * facet_dir_dot.signum()
                } else {
                    raw_depth
                };
                if (depth - 0.8).abs() <= 1e-12 {
                    return None;
                }
                if depth > 0.8 {
                    pairs.push((floor, top, depth));
                    break;
                }
            }
        }
    }
    Some(pairs)
}

fn fixture_alignment_candidate_indices(
    sample: &[f64],
    target: &[f64],
    source_triplets: &[c_int],
    target_triplets: &[c_int],
    tolerance: f64,
) -> Option<Vec<c_int>> {
    if sample.is_empty()
        || !sample.len().is_multiple_of(3)
        || target.is_empty()
        || !target.len().is_multiple_of(3)
        || source_triplets.is_empty()
        || !source_triplets.len().is_multiple_of(3)
        || target_triplets.len() != source_triplets.len()
        || !tolerance.is_finite()
        || tolerance <= 0.0
    {
        return None;
    }
    let sample_count = sample.len() / 3;
    let target_count = target.len() / 3;
    let attempt_count = source_triplets.len() / 3;
    let max_length_error = tolerance * 3.0;
    let mut accepted = Vec::with_capacity(attempt_count);
    for attempt in 0..attempt_count {
        let offset = attempt * 3;
        let source_ids = &source_triplets[offset..offset + 3];
        let target_ids = &target_triplets[offset..offset + 3];
        if source_ids
            .iter()
            .any(|&index| index < 0 || index as usize >= sample_count)
            || target_ids
                .iter()
                .any(|&index| index < 0 || index as usize >= target_count)
        {
            return None;
        }
        if source_ids[0] == source_ids[1]
            || source_ids[0] == source_ids[2]
            || source_ids[1] == source_ids[2]
            || target_ids[0] == target_ids[1]
            || target_ids[0] == target_ids[2]
            || target_ids[1] == target_ids[2]
        {
            continue;
        }
        let mut max_error: f64 = 0.0;
        for left in 0..3 {
            for right in (left + 1)..3 {
                let source_left = source_ids[left] as usize * 3;
                let source_right = source_ids[right] as usize * 3;
                let target_left = target_ids[left] as usize * 3;
                let target_right = target_ids[right] as usize * 3;
                let mut source_squared = 0.0;
                let mut target_squared = 0.0;
                for axis in 0..3 {
                    let source_left_value = sample[source_left + axis];
                    let source_right_value = sample[source_right + axis];
                    let target_left_value = target[target_left + axis];
                    let target_right_value = target[target_right + axis];
                    if !source_left_value.is_finite()
                        || !source_right_value.is_finite()
                        || !target_left_value.is_finite()
                        || !target_right_value.is_finite()
                    {
                        return None;
                    }
                    let source_delta = source_left_value - source_right_value;
                    let target_delta = target_left_value - target_right_value;
                    source_squared += source_delta * source_delta;
                    target_squared += target_delta * target_delta;
                }
                let error = (source_squared.sqrt() - target_squared.sqrt()).abs();
                if (error - max_length_error).abs() <= 1e-12 {
                    return None;
                }
                max_error = max_error.max(error);
            }
        }
        if max_error <= max_length_error {
            accepted.push(attempt as c_int);
        }
    }
    Some(accepted)
}

/// # Safety
/// Input arrays have the declared lengths and `out_indices` has one slot per attempt.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_fixture_alignment_candidates(
    sample: *const c_double,
    sample_value_count: c_int,
    target: *const c_double,
    target_value_count: c_int,
    source_triplets: *const c_int,
    target_triplets: *const c_int,
    attempt_count: c_int,
    tolerance: c_double,
    out_indices: *mut c_int,
) -> c_int {
    if sample.is_null()
        || target.is_null()
        || source_triplets.is_null()
        || target_triplets.is_null()
        || out_indices.is_null()
        || sample_value_count <= 0
        || sample_value_count % 3 != 0
        || target_value_count <= 0
        || target_value_count % 3 != 0
        || attempt_count <= 0
    {
        return -1;
    }
    let sample = unsafe { slice::from_raw_parts(sample, sample_value_count as usize) };
    let target = unsafe { slice::from_raw_parts(target, target_value_count as usize) };
    let triplet_value_count = match (attempt_count as usize).checked_mul(3) {
        Some(count) => count,
        None => return -1,
    };
    let source_triplets = unsafe { slice::from_raw_parts(source_triplets, triplet_value_count) };
    let target_triplets = unsafe { slice::from_raw_parts(target_triplets, triplet_value_count) };
    let accepted = match fixture_alignment_candidate_indices(
        sample,
        target,
        source_triplets,
        target_triplets,
        tolerance,
    ) {
        Some(indices) => indices,
        None => return -1,
    };
    let out_indices = unsafe { slice::from_raw_parts_mut(out_indices, attempt_count as usize) };
    out_indices[..accepted.len()].copy_from_slice(&accepted);
    c_int::try_from(accepted.len()).unwrap_or(-1)
}

/// # Safety
/// Every input buffer has the declared number of values; outputs have `feature_count` slots.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_pocket_pair_candidates(
    normals: *const c_double,
    distances: *const c_double,
    has_faces: *const u8,
    facet_normals: *const c_double,
    facet_valid: *const u8,
    top_face_in_bounds: *const u8,
    feature_count: c_int,
    out_pairs: *mut c_int,
    out_depths: *mut c_double,
) -> c_int {
    if feature_count < 2
        || normals.is_null()
        || distances.is_null()
        || has_faces.is_null()
        || facet_normals.is_null()
        || facet_valid.is_null()
        || top_face_in_bounds.is_null()
        || out_pairs.is_null()
        || out_depths.is_null()
    {
        return -1;
    }
    let count = feature_count as usize;
    let pair_count = match pocket_pair_candidates(
        unsafe { slice::from_raw_parts(normals, count * 3) },
        unsafe { slice::from_raw_parts(distances, count) },
        unsafe { slice::from_raw_parts(has_faces, count) },
        unsafe { slice::from_raw_parts(facet_normals, count * 3) },
        unsafe { slice::from_raw_parts(facet_valid, count) },
        unsafe { slice::from_raw_parts(top_face_in_bounds, count) },
    ) {
        Some(pairs) => pairs,
        None => return -1,
    };
    let out_pairs = unsafe { slice::from_raw_parts_mut(out_pairs, count * 2) };
    let out_depths = unsafe { slice::from_raw_parts_mut(out_depths, count) };
    for (index, (floor, top, depth)) in pair_count.iter().copied().enumerate() {
        out_pairs[index * 2] = floor as c_int;
        out_pairs[index * 2 + 1] = top as c_int;
        out_depths[index] = depth;
    }
    c_int::try_from(pair_count.len()).unwrap_or(-1)
}

/// # Safety
/// Inputs contain the declared number of `f64` values and `out_distances` has one slot per pair.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_point_triangle_distances(
    points: *const c_double,
    point_value_count: c_int,
    triangles: *const c_double,
    triangle_value_count: c_int,
    out_distances: *mut c_double,
) -> c_int {
    if points.is_null()
        || triangles.is_null()
        || out_distances.is_null()
        || point_value_count <= 0
        || triangle_value_count <= 0
        || point_value_count % 3 != 0
        || triangle_value_count % 9 != 0
        || point_value_count / 3 != triangle_value_count / 9
    {
        return -1;
    }
    let points = unsafe { std::slice::from_raw_parts(points, point_value_count as usize) };
    let triangles = unsafe { std::slice::from_raw_parts(triangles, triangle_value_count as usize) };
    let output_count = (point_value_count / 3) as usize;
    let out = unsafe { std::slice::from_raw_parts_mut(out_distances, output_count) };
    let Some(distances) = point_triangle_distances(points, triangles) else {
        return -1;
    };
    if distances.len() != out.len() {
        return -1;
    }
    out.copy_from_slice(&distances);
    0
}

/// # Safety
/// Inputs contain the declared number of `f64` values and each output has one slot per pair.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_point_triangle_distances_with_sensitivity(
    points: *const c_double,
    point_value_count: c_int,
    triangles: *const c_double,
    triangle_value_count: c_int,
    out_distances: *mut c_double,
    out_sensitive: *mut u8,
) -> c_int {
    if points.is_null()
        || triangles.is_null()
        || out_distances.is_null()
        || out_sensitive.is_null()
        || point_value_count <= 0
        || triangle_value_count <= 0
        || point_value_count % 3 != 0
        || triangle_value_count % 9 != 0
        || point_value_count / 3 != triangle_value_count / 9
    {
        return -1;
    }
    let points = unsafe { std::slice::from_raw_parts(points, point_value_count as usize) };
    let triangles = unsafe { std::slice::from_raw_parts(triangles, triangle_value_count as usize) };
    let output_count = (point_value_count / 3) as usize;
    let out_distances = unsafe { std::slice::from_raw_parts_mut(out_distances, output_count) };
    let out_sensitive = unsafe { std::slice::from_raw_parts_mut(out_sensitive, output_count) };
    let Some((distances, sensitive)) = point_triangle_distances_with_sensitivity(points, triangles)
    else {
        return -1;
    };
    if distances.len() != output_count || sensitive.len() != output_count {
        return -1;
    }
    out_distances.copy_from_slice(&distances);
    out_sensitive.copy_from_slice(&sensitive);
    0
}

fn indexed_point_triangle_minima(
    points: &[f64],
    vertices: &[f64],
    faces: &[i64],
    query_ids: &[i64],
    face_ids: &[i64],
) -> Option<Vec<f64>> {
    if !points.len().is_multiple_of(3)
        || !vertices.len().is_multiple_of(3)
        || !faces.len().is_multiple_of(3)
        || query_ids.len() != face_ids.len()
        || query_ids.is_empty()
        || points
            .iter()
            .chain(vertices)
            .any(|value| !value.is_finite())
    {
        return None;
    }

    let query_count = points.len() / 3;
    let vertex_count = vertices.len() / 3;
    let face_count = faces.len() / 3;
    let mut minima = vec![f64::INFINITY; query_count];
    for (&query_id, &face_id) in query_ids.iter().zip(face_ids) {
        let query_id = usize::try_from(query_id).ok()?;
        let face_id = usize::try_from(face_id).ok()?;
        if query_id >= query_count || face_id >= face_count {
            return None;
        }

        let face = &faces[face_id * 3..face_id * 3 + 3];
        let mut triangle = [[0.0; 3]; 3];
        for (corner, &vertex_id) in face.iter().enumerate() {
            let vertex_id = usize::try_from(vertex_id).ok()?;
            if vertex_id >= vertex_count {
                return None;
            }
            let start = vertex_id * 3;
            triangle[corner].copy_from_slice(&vertices[start..start + 3]);
        }

        let start = query_id * 3;
        let point = [points[start], points[start + 1], points[start + 2]];
        let distance = exact_point_triangle_distance(point, triangle)?;
        if !distance.is_finite() {
            return None;
        }
        minima[query_id] = minima[query_id].min(distance);
    }

    minima
        .iter()
        .all(|value| value.is_finite())
        .then_some(minima)
}

fn indexed_point_triangle_minima_range(
    points: &[f64],
    vertices: &[f64],
    faces: &[i64],
    query_ids: &[i64],
    face_ids: &[i64],
    query_count: usize,
) -> Option<Vec<f64>> {
    let vertex_count = vertices.len() / 3;
    let face_count = faces.len() / 3;
    let mut minima = vec![f64::INFINITY; query_count];
    for (&query_id, &face_id) in query_ids.iter().zip(face_ids) {
        let query_id = usize::try_from(query_id).ok()?;
        let face_id = usize::try_from(face_id).ok()?;
        if query_id >= query_count || face_id >= face_count {
            return None;
        }
        let face = &faces[face_id * 3..face_id * 3 + 3];
        let mut triangle = [[0.0; 3]; 3];
        for (corner, &vertex_id) in face.iter().enumerate() {
            let vertex_id = usize::try_from(vertex_id).ok()?;
            if vertex_id >= vertex_count {
                return None;
            }
            let start = vertex_id * 3;
            triangle[corner].copy_from_slice(&vertices[start..start + 3]);
        }
        let start = query_id * 3;
        let distance = exact_point_triangle_distance(
            [points[start], points[start + 1], points[start + 2]],
            triangle,
        )?;
        if !distance.is_finite() {
            return None;
        }
        minima[query_id] = minima[query_id].min(distance);
    }
    Some(minima)
}

fn indexed_point_triangle_minima_parallel(
    points: &[f64],
    vertices: &[f64],
    faces: &[i64],
    query_ids: &[i64],
    face_ids: &[i64],
) -> Option<Vec<f64>> {
    const MIN_PARALLEL_CANDIDATE_PAIRS: usize = 50_000;
    if !points.len().is_multiple_of(3)
        || !vertices.len().is_multiple_of(3)
        || !faces.len().is_multiple_of(3)
        || query_ids.len() != face_ids.len()
        || query_ids.is_empty()
        || points
            .iter()
            .chain(vertices)
            .any(|value| !value.is_finite())
    {
        return None;
    }
    let query_count = points.len() / 3;
    if query_ids.len() < MIN_PARALLEL_CANDIDATE_PAIRS {
        let minima = indexed_point_triangle_minima_range(
            points,
            vertices,
            faces,
            query_ids,
            face_ids,
            query_count,
        )?;
        return minima
            .iter()
            .all(|value| value.is_finite())
            .then_some(minima);
    }
    let available = std::thread::available_parallelism()
        .map(usize::from)
        .unwrap_or(1);
    let workers = available.min(4).min(query_ids.len() / 16_384);
    if workers < 2 {
        let minima = indexed_point_triangle_minima_range(
            points,
            vertices,
            faces,
            query_ids,
            face_ids,
            query_count,
        )?;
        return minima
            .iter()
            .all(|value| value.is_finite())
            .then_some(minima);
    }

    let pairs_per_worker = query_ids.len().div_ceil(workers);
    let parallel = std::thread::scope(|scope| -> Result<Option<Vec<f64>>, ()> {
        let mut handles = Vec::with_capacity(workers);
        for start in (0..query_ids.len()).step_by(pairs_per_worker) {
            let end = (start + pairs_per_worker).min(query_ids.len());
            let worker_queries = &query_ids[start..end];
            let worker_faces = &face_ids[start..end];
            match std::thread::Builder::new().spawn_scoped(scope, move || {
                indexed_point_triangle_minima_range(
                    points,
                    vertices,
                    faces,
                    worker_queries,
                    worker_faces,
                    query_count,
                )
            }) {
                Ok(handle) => handles.push(handle),
                Err(_) => {
                    for handle in handles {
                        let _ = handle.join();
                    }
                    return Err(());
                }
            }
        }

        let mut minima = vec![f64::INFINITY; query_count];
        for handle in handles {
            let local = match handle.join() {
                Ok(Some(local)) => local,
                Ok(None) => return Ok(None),
                Err(_) => return Err(()),
            };
            for (minimum, candidate) in minima.iter_mut().zip(local) {
                *minimum = minimum.min(candidate);
            }
        }
        Ok(minima
            .iter()
            .all(|value| value.is_finite())
            .then_some(minima))
    });
    match parallel {
        Ok(result) => result,
        Err(()) => indexed_point_triangle_minima(points, vertices, faces, query_ids, face_ids),
    }
}

/// # Safety
/// All pointers must address the declared number of readable or writable elements.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_indexed_point_triangle_minima(
    points: *const c_double,
    point_value_count: c_int,
    vertices: *const c_double,
    vertex_value_count: c_int,
    faces: *const i64,
    face_index_count: c_int,
    query_ids: *const i64,
    face_ids: *const i64,
    candidate_count: c_int,
    out_minima: *mut c_double,
) -> c_int {
    if points.is_null()
        || vertices.is_null()
        || faces.is_null()
        || query_ids.is_null()
        || face_ids.is_null()
        || out_minima.is_null()
        || point_value_count <= 0
        || vertex_value_count <= 0
        || face_index_count <= 0
        || candidate_count <= 0
        || point_value_count % 3 != 0
        || vertex_value_count % 3 != 0
        || face_index_count % 3 != 0
    {
        return -1;
    }

    let points = unsafe { std::slice::from_raw_parts(points, point_value_count as usize) };
    let vertices = unsafe { std::slice::from_raw_parts(vertices, vertex_value_count as usize) };
    let faces = unsafe { std::slice::from_raw_parts(faces, face_index_count as usize) };
    let query_ids = unsafe { std::slice::from_raw_parts(query_ids, candidate_count as usize) };
    let face_ids = unsafe { std::slice::from_raw_parts(face_ids, candidate_count as usize) };
    let Some(minima) =
        indexed_point_triangle_minima_parallel(points, vertices, faces, query_ids, face_ids)
    else {
        return -1;
    };

    let out = unsafe { std::slice::from_raw_parts_mut(out_minima, minima.len()) };
    if out.iter().any(|value| value.is_nan() || *value < 0.0) {
        return -1;
    }
    for (current, candidate) in out.iter_mut().zip(minima) {
        *current = current.min(candidate);
    }
    0
}

#[cfg(test)]
mod indexed_point_triangle_tests {
    use super::{
        indexed_point_triangle_minima, indexed_point_triangle_minima_parallel,
        point_triangle_distances, point_triangle_distances_range,
    };

    #[test]
    fn indexed_minima_match_paired_distances_and_reject_bad_indices() {
        let points = [0.25, 0.25, 1.0, 2.0, 2.0, 3.0, 0.5, 0.5, 0.0];
        let vertices = [
            0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 2.0, 0.0, 1.0, 2.0, 0.0, 1.0, 2.0, 0.0,
            1.0, 0.0, 0.0, 2.0, 1.0, 0.0, 2.0, 0.0, 1.0, 2.0,
        ];
        let faces = [0, 1, 2, 3, 4, 5, 6, 7, 8];
        let query_ids = [0, 0, 1, 1, 2, 2];
        let face_ids = [0, 2, 1, 0, 2, 1];
        let mut paired_points = Vec::new();
        let mut paired_triangles = Vec::new();
        for (&query_id, &face_id) in query_ids.iter().zip(&face_ids) {
            let point_start = query_id as usize * 3;
            paired_points.extend_from_slice(&points[point_start..point_start + 3]);
            for &vertex_id in &faces[face_id as usize * 3..face_id as usize * 3 + 3] {
                let vertex_start = vertex_id as usize * 3;
                paired_triangles.extend_from_slice(&vertices[vertex_start..vertex_start + 3]);
            }
        }
        let distances = point_triangle_distances(&paired_points, &paired_triangles).unwrap();
        let mut expected = [f64::INFINITY; 3];
        for (&query_id, &distance) in query_ids.iter().zip(&distances) {
            expected[query_id as usize] = expected[query_id as usize].min(distance);
        }
        assert_eq!(
            indexed_point_triangle_minima(&points, &vertices, &faces, &query_ids, &face_ids),
            Some(expected.to_vec())
        );
        assert!(indexed_point_triangle_minima(&points, &vertices, &faces, &[3], &[0]).is_none());
        assert!(indexed_point_triangle_minima(&points, &vertices, &faces, &[0], &[3]).is_none());
    }

    #[test]
    fn parallel_indexed_minima_match_sequential_ordered_and_shuffled_pairs() {
        let points = [0.25, 0.25, 1.0, 2.0, 2.0, 3.0, 0.5, 0.5, 0.0];
        let vertices = [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0];
        let faces = [0, 1, 2];
        let query_ids: Vec<i64> = (0..65_536).map(|index| (index % 3) as i64).collect();
        let face_ids = vec![0; query_ids.len()];

        let sequential =
            indexed_point_triangle_minima(&points, &vertices, &faces, &query_ids, &face_ids);
        assert_eq!(
            indexed_point_triangle_minima_parallel(
                &points, &vertices, &faces, &query_ids, &face_ids
            ),
            sequential
        );

        let mut shuffled: Vec<_> = query_ids.iter().copied().zip(face_ids).collect();
        shuffled.reverse();
        let (queries, faces): (Vec<_>, Vec<_>) = shuffled.into_iter().unzip();
        assert_eq!(
            indexed_point_triangle_minima_parallel(
                &points,
                &vertices,
                &[0, 1, 2],
                &queries,
                &faces
            ),
            indexed_point_triangle_minima(&points, &vertices, &[0, 1, 2], &queries, &faces)
        );
    }

    #[test]
    fn parallel_paired_distances_match_sequential_exactly() {
        let mut points = Vec::with_capacity(65_536 * 3);
        let mut triangles = Vec::with_capacity(65_536 * 9);
        for index in 0..65_536 {
            let x = (index % 97) as f64;
            let y = (index % 53) as f64;
            points.extend_from_slice(&[x + 0.25, y + 0.25, 0.125]);
            triangles.extend_from_slice(&[x, y, 0.0, x + 1.0, y, 0.0, x, y + 1.0, 0.0]);
        }
        let sequential = point_triangle_distances_range(&points, &triangles);
        let parallel = point_triangle_distances(&points, &triangles);
        assert_eq!(parallel, sequential);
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
/// Input buffers must match their counts; vertices must hold `cell_count * 3` floats.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_solve_grouped_cell_qef(
    points: *const c_double,
    normals: *const c_double,
    point_count: c_int,
    cell_keys: *const i64,
    offsets: *const c_int,
    edge_ids: *const c_int,
    assignment_count: c_int,
    cell_count: c_int,
    origin: *const c_double,
    cell_size: *const c_double,
    margin: *const c_double,
    resolution: c_int,
    vertices: *mut c_double,
) -> c_int {
    if points.is_null()
        || normals.is_null()
        || cell_keys.is_null()
        || offsets.is_null()
        || edge_ids.is_null()
        || origin.is_null()
        || cell_size.is_null()
        || margin.is_null()
        || vertices.is_null()
        || point_count <= 0
        || assignment_count <= 0
        || cell_count <= 0
        || resolution < 2
    {
        return -1;
    }
    let Some(point_len) = (point_count as usize).checked_mul(3) else {
        return -1;
    };
    let Some(cell_len) = (cell_count as usize).checked_mul(3) else {
        return -1;
    };
    let points = unsafe { std::slice::from_raw_parts(points, point_len) };
    let normals = unsafe { std::slice::from_raw_parts(normals, point_len) };
    let cell_keys = unsafe { std::slice::from_raw_parts(cell_keys, cell_count as usize) };
    let offsets = unsafe { std::slice::from_raw_parts(offsets, cell_count as usize + 1) };
    let edge_ids = unsafe { std::slice::from_raw_parts(edge_ids, assignment_count as usize) };
    let origin = unsafe { std::slice::from_raw_parts(origin, 3) };
    let cell_size = unsafe { std::slice::from_raw_parts(cell_size, 3) };
    let margin = unsafe { std::slice::from_raw_parts(margin, 3) };
    let Ok(origin) = <[f64; 3]>::try_from(origin) else {
        return -1;
    };
    let Ok(cell_size) = <[f64; 3]>::try_from(cell_size) else {
        return -1;
    };
    let Ok(margin) = <[f64; 3]>::try_from(margin) else {
        return -1;
    };
    let Some(result) = solve_grouped_cell_qefs(
        points,
        normals,
        cell_keys,
        offsets,
        edge_ids,
        origin,
        cell_size,
        margin,
        resolution as usize,
    ) else {
        return -1;
    };
    unsafe { std::ptr::copy_nonoverlapping(result.as_ptr(), vertices, cell_len) };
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
/// Caller must provide `edge_count * 3` coordinates, `edge_count` axes and signs,
/// `(resolution - 1)^3` cell IDs, and `capacity` writable face indices.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_qef_dual_contouring_faces(
    coords: *const c_int,
    axes: *const c_int,
    negative: *const c_int,
    edge_count: c_int,
    cell_vertex_ids: *const c_int,
    resolution: c_int,
    out_faces: *mut c_int,
    capacity: c_int,
) -> c_int {
    if coords.is_null()
        || axes.is_null()
        || negative.is_null()
        || cell_vertex_ids.is_null()
        || out_faces.is_null()
        || edge_count < 0
        || resolution < 2
        || capacity < 0
    {
        return -1;
    }
    let Some(coord_count) = (edge_count as usize).checked_mul(3) else {
        return -1;
    };
    let width = resolution as usize - 1;
    let Some(cell_count) = width.checked_mul(width).and_then(|v| v.checked_mul(width)) else {
        return -1;
    };
    let coords = unsafe { std::slice::from_raw_parts(coords, coord_count) };
    let axes = unsafe { std::slice::from_raw_parts(axes, edge_count as usize) };
    let negative = unsafe { std::slice::from_raw_parts(negative, edge_count as usize) };
    let cell_vertex_ids = unsafe { std::slice::from_raw_parts(cell_vertex_ids, cell_count) };
    let Some(faces) =
        qef_dual_contouring_faces(coords, axes, negative, cell_vertex_ids, resolution as usize)
    else {
        return -1;
    };
    if faces.len() > capacity as usize {
        return -2;
    }
    unsafe { std::ptr::copy_nonoverlapping(faces.as_ptr(), out_faces, faces.len()) };
    c_int::try_from(faces.len() / 3).unwrap_or(-1)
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

fn rasterize_triangle_samples(
    uv: &[f64],
    depths: &[f64],
    width: usize,
    height: usize,
    step: usize,
    mut emit: impl FnMut(usize, f64) -> bool,
) -> Option<c_int> {
    if uv.len() != 6
        || depths.len() != 3
        || width == 0
        || height == 0
        || step == 0
        || uv.iter().any(|value| !value.is_finite())
        || depths
            .iter()
            .any(|value| !value.is_finite() || *value <= 0.0)
    {
        return None;
    }
    let grid_width = width.checked_add(step - 1).map(|value| value / step)?;
    let grid_height = height.checked_add(step - 1).map(|value| value / step)?;
    let xs = [uv[0], uv[2], uv[4]];
    let ys = [uv[1], uv[3], uv[5]];
    let min_x = xs.into_iter().fold(f64::INFINITY, f64::min);
    let max_x = xs.into_iter().fold(f64::NEG_INFINITY, f64::max);
    let min_y = ys.into_iter().fold(f64::INFINITY, f64::min);
    let max_y = ys.into_iter().fold(f64::NEG_INFINITY, f64::max);
    if max_x < 0.0 || min_x > 1.0 || max_y < 0.0 || min_y > 1.0 {
        return Some(0);
    }

    let min_x = min_x.clamp(0.0, 1.0);
    let max_x = max_x.clamp(0.0, 1.0);
    let min_y = min_y.clamp(0.0, 1.0);
    let max_y = max_y.clamp(0.0, 1.0);
    let col0 = ((min_x * width as f64 / step as f64 - 0.5).ceil() as isize)
        .clamp(0, grid_width as isize - 1);
    let col1 =
        ((max_x * width as f64 / step as f64 - 0.5).floor() as isize).min(grid_width as isize - 1);
    let row0 = ((min_y * height as f64 / step as f64 - 0.5).ceil() as isize)
        .clamp(0, grid_height as isize - 1);
    let row1 = ((max_y * height as f64 / step as f64 - 0.5).floor() as isize)
        .min(grid_height as isize - 1);
    if col0 > col1 || row0 > row1 {
        return Some(0);
    }
    let (col0, col1, row0, row1) = (col0 as usize, col1 as usize, row0 as usize, row1 as usize);
    let checks = (row1 - row0 + 1).checked_mul(col1 - col0 + 1)?;
    let checks = c_int::try_from(checks).ok()?;
    let (ax, ay) = (uv[0], uv[1]);
    let (bx, by) = (uv[2], uv[3]);
    let (cx, cy) = (uv[4], uv[5]);
    let denominator = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
    if denominator.abs() <= 1e-15 {
        return Some(checks);
    }

    for row in row0..=row1 {
        let py = (((row as f64 + 0.5) * step as f64).min(height as f64 - 0.5)) / height as f64;
        for col in col0..=col1 {
            let px = (((col as f64 + 0.5) * step as f64).min(width as f64 - 0.5)) / width as f64;
            let w0 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / denominator;
            let w1 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / denominator;
            let w2 = 1.0 - w0 - w1;
            if w0 < -1e-12 || w1 < -1e-12 || w2 < -1e-12 {
                continue;
            }
            let inverse_depth = w0 / depths[0] + w1 / depths[1] + w2 / depths[2];
            if inverse_depth.is_finite() && inverse_depth > 0.0 {
                let cell = row * grid_width + col;
                if !emit(cell, 1.0 / inverse_depth) {
                    return None;
                }
            }
        }
    }
    Some(checks)
}

/// # Safety
/// Caller must provide six UV values, three positive depths, and a writable
/// depth buffer with at least `ceil(width / step) * ceil(height / step)` entries;
/// the buffer must not overlap the inputs.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_rasterize_triangle_depth(
    uv: *const c_double,
    depths: *const c_double,
    image_width: c_int,
    image_height: c_int,
    sample_step: c_int,
    depth_buffer: *mut c_double,
    depth_buffer_len: usize,
) -> c_int {
    if uv.is_null()
        || depths.is_null()
        || depth_buffer.is_null()
        || image_width <= 0
        || image_height <= 0
        || sample_step <= 0
    {
        return -1;
    }
    let width = image_width as usize;
    let height = image_height as usize;
    let step = sample_step as usize;
    let Some(cell_count) = width
        .checked_add(step - 1)
        .and_then(|value| value.checked_div(step))
        .and_then(|grid_width| {
            height
                .checked_add(step - 1)
                .and_then(|value| value.checked_div(step))
                .and_then(|grid_height| grid_width.checked_mul(grid_height))
        })
    else {
        return -1;
    };
    if depth_buffer_len < cell_count {
        return -1;
    }
    let uv = unsafe { std::slice::from_raw_parts(uv, 6) };
    let depths = unsafe { std::slice::from_raw_parts(depths, 3) };
    let depth_buffer = unsafe { std::slice::from_raw_parts_mut(depth_buffer, cell_count) };
    rasterize_triangle_samples(uv, depths, width, height, step, |cell, depth| {
        depth_buffer[cell] = depth_buffer[cell].min(depth);
        true
    })
    .unwrap_or(-1)
}

/// # Safety
/// Caller must provide `triangle_count * 6` UV values, `triangle_count * 3`
/// positive depths, and a writable depth buffer with enough cells; buffers must
/// not overlap. Returns accumulated raster checks, stopping after the first
/// triangle that makes the total exceed `max_checks`.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_rasterize_triangles_depth(
    uv: *const c_double,
    depths: *const c_double,
    triangle_count: usize,
    image_width: c_int,
    image_height: c_int,
    sample_step: c_int,
    max_checks: c_int,
    depth_buffer: *mut c_double,
    depth_buffer_len: usize,
) -> c_int {
    if uv.is_null()
        || depths.is_null()
        || depth_buffer.is_null()
        || image_width <= 0
        || image_height <= 0
        || sample_step <= 0
        || max_checks < 0
    {
        return -1;
    }
    let Some(uv_len) = triangle_count.checked_mul(6) else {
        return -1;
    };
    let Some(depth_len) = triangle_count.checked_mul(3) else {
        return -1;
    };
    let width = image_width as usize;
    let height = image_height as usize;
    let step = sample_step as usize;
    let Some(cell_count) = width
        .checked_add(step - 1)
        .and_then(|value| value.checked_div(step))
        .and_then(|grid_width| {
            height
                .checked_add(step - 1)
                .and_then(|value| value.checked_div(step))
                .and_then(|grid_height| grid_width.checked_mul(grid_height))
        })
    else {
        return -1;
    };
    if depth_buffer_len < cell_count {
        return -1;
    }
    let uv = unsafe { std::slice::from_raw_parts(uv, uv_len) };
    let depths = unsafe { std::slice::from_raw_parts(depths, depth_len) };
    let depth_buffer = unsafe { std::slice::from_raw_parts_mut(depth_buffer, cell_count) };
    let mut total_checks = 0i64;
    for index in 0..triangle_count {
        let triangle_checks = rasterize_triangle_samples(
            &uv[index * 6..index * 6 + 6],
            &depths[index * 3..index * 3 + 3],
            width,
            height,
            step,
            |cell, depth| {
                depth_buffer[cell] = depth_buffer[cell].min(depth);
                true
            },
        );
        let Some(triangle_checks) = triangle_checks else {
            return -1;
        };
        total_checks += i64::from(triangle_checks);
        if total_checks > i64::from(max_checks) {
            return c_int::try_from(total_checks).unwrap_or(-1);
        }
    }
    c_int::try_from(total_checks).unwrap_or(-1)
}

/// # Safety
/// Caller must provide six UV values, three positive depths, a writable
/// `capacity`-sized cell/depth pair, and a writable checks value; output buffers
/// must not overlap the inputs or one another.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_rasterize_triangle_samples(
    uv: *const c_double,
    depths: *const c_double,
    image_width: c_int,
    image_height: c_int,
    sample_step: c_int,
    out_cells: *mut i64,
    out_depths: *mut c_double,
    capacity: usize,
    out_checks: *mut c_int,
) -> c_int {
    if uv.is_null()
        || depths.is_null()
        || out_cells.is_null()
        || out_depths.is_null()
        || out_checks.is_null()
        || image_width <= 0
        || image_height <= 0
        || sample_step <= 0
    {
        return -1;
    }
    let uv = unsafe { std::slice::from_raw_parts(uv, 6) };
    let depths = unsafe { std::slice::from_raw_parts(depths, 3) };
    let out_cells = unsafe { std::slice::from_raw_parts_mut(out_cells, capacity) };
    let out_depths = unsafe { std::slice::from_raw_parts_mut(out_depths, capacity) };
    let mut count = 0usize;
    let Some(checks) = rasterize_triangle_samples(
        uv,
        depths,
        image_width as usize,
        image_height as usize,
        sample_step as usize,
        |cell, depth| {
            if count >= capacity {
                return false;
            }
            out_cells[count] = cell as i64;
            out_depths[count] = depth;
            count += 1;
            true
        },
    ) else {
        return -1;
    };
    unsafe { *out_checks = checks };
    c_int::try_from(count).unwrap_or(-1)
}

/// # Safety
/// The caller must provide `triangle_count * 6` UV values, `triangle_count * 3`
/// positive depths, an occlusion buffer with enough grid cells, and two
/// writable byte outputs of `triangle_count` elements. Buffers must not overlap.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_classify_triangle_visibility_batch(
    uv: *const c_double,
    depths: *const c_double,
    triangle_count: usize,
    image_width: c_int,
    image_height: c_int,
    sample_step: c_int,
    max_checks: c_int,
    occlusion_depth: *const c_double,
    occlusion_depth_len: usize,
    out_visible: *mut u8,
    out_hidden: *mut u8,
) -> c_int {
    if uv.is_null()
        || depths.is_null()
        || occlusion_depth.is_null()
        || out_visible.is_null()
        || out_hidden.is_null()
        || image_width <= 0
        || image_height <= 0
        || sample_step <= 0
        || max_checks < 0
    {
        return -1;
    }
    let Some(uv_len) = triangle_count.checked_mul(6) else {
        return -1;
    };
    let Some(depth_len) = triangle_count.checked_mul(3) else {
        return -1;
    };
    let width = image_width as usize;
    let height = image_height as usize;
    let step = sample_step as usize;
    let Some(grid_width) = width
        .checked_add(step - 1)
        .and_then(|value| value.checked_div(step))
    else {
        return -1;
    };
    let Some(grid_height) = height
        .checked_add(step - 1)
        .and_then(|value| value.checked_div(step))
    else {
        return -1;
    };
    let Some(cell_count) = grid_width.checked_mul(grid_height) else {
        return -1;
    };
    if occlusion_depth_len < cell_count {
        return -1;
    }
    let uv = unsafe { std::slice::from_raw_parts(uv, uv_len) };
    let depths = unsafe { std::slice::from_raw_parts(depths, depth_len) };
    let occlusion_depth = unsafe { std::slice::from_raw_parts(occlusion_depth, cell_count) };
    let out_visible = unsafe { std::slice::from_raw_parts_mut(out_visible, triangle_count) };
    let out_hidden = unsafe { std::slice::from_raw_parts_mut(out_hidden, triangle_count) };
    out_visible.fill(0);
    out_hidden.fill(0);
    let mut total_checks = 0i64;
    for index in 0..triangle_count {
        let mut sample_count = 0usize;
        let mut all_visible = true;
        let mut all_hidden = true;
        let Some(checks) = rasterize_triangle_samples(
            &uv[index * 6..index * 6 + 6],
            &depths[index * 3..index * 3 + 3],
            width,
            height,
            step,
            |cell, depth| {
                let nearest = occlusion_depth[cell];
                let tolerance = 1e-4_f64.max(depth * 1e-4);
                let finite = nearest.is_finite();
                all_visible &= finite && (depth - nearest).abs() <= tolerance;
                all_hidden &= finite && depth > nearest + tolerance;
                sample_count += 1;
                true
            },
        ) else {
            return -1;
        };
        if sample_count > 0 {
            out_visible[index] = u8::from(all_visible);
            out_hidden[index] = u8::from(all_hidden);
        }
        total_checks += i64::from(checks);
        if total_checks > i64::from(max_checks) {
            return c_int::try_from(total_checks).unwrap_or(-1);
        }
    }
    c_int::try_from(total_checks).unwrap_or(-1)
}

/// # Safety
/// Input slices must each contain `count` face triplets/scalars; `out_tied`
/// must contain `count` writable bytes and must not overlap any input slice.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_classify_photo_depth_ties(
    faces: *const i64,
    cells: *const i64,
    depths: *const c_double,
    tolerances: *const c_double,
    count: usize,
    has_cells: c_int,
    out_tied: *mut u8,
) -> c_int {
    if faces.is_null()
        || depths.is_null()
        || tolerances.is_null()
        || out_tied.is_null()
        || (has_cells != 0 && cells.is_null())
        || (has_cells != 0 && has_cells != 1)
    {
        return -1;
    }
    let Some(face_len) = count.checked_mul(3) else {
        return -1;
    };
    let faces = unsafe { std::slice::from_raw_parts(faces, face_len) };
    let depths = unsafe { std::slice::from_raw_parts(depths, count) };
    let tolerances = unsafe { std::slice::from_raw_parts(tolerances, count) };
    let out_tied = unsafe { std::slice::from_raw_parts_mut(out_tied, count) };
    out_tied.fill(0);
    if depths.iter().any(|depth| !depth.is_finite())
        || tolerances
            .iter()
            .any(|tolerance| !tolerance.is_finite() || *tolerance < 0.0)
    {
        return -1;
    }

    let face_chunks = faces.as_chunks::<3>().0;
    let mut face_counts = HashMap::<[i64; 3], usize>::with_capacity(count);
    for face in face_chunks {
        let mut key = [face[0], face[1], face[2]];
        key.sort_unstable();
        *face_counts.entry(key).or_default() += 1;
    }
    for (index, face) in face_chunks.iter().enumerate() {
        let mut key = [face[0], face[1], face[2]];
        key.sort_unstable();
        out_tied[index] = u8::from(face_counts[&key] > 1);
    }

    if has_cells == 1 {
        let cells = unsafe { std::slice::from_raw_parts(cells, count) };
        let mut order: Vec<usize> = (0..count).collect();
        order.sort_unstable_by(|left, right| {
            cells[*left]
                .cmp(&cells[*right])
                .then_with(|| depths[*left].total_cmp(&depths[*right]))
        });
        for pair in order.windows(2) {
            let left = pair[0];
            let right = pair[1];
            if cells[left] == cells[right]
                && (depths[right] - depths[left]).abs() <= tolerances[left].max(tolerances[right])
            {
                out_tied[left] = 1;
                out_tied[right] = 1;
            }
        }
    }
    0
}

/// Marks all rows that share a complete quantized triangle key.
///
/// # Safety
/// For nonzero count, keys must point to count initialized rows of nine i64s.
/// The output must provide count writable bytes and must not overlap keys.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_duplicate_photo_face_keys(
    keys: *const i64,
    count: usize,
    duplicate: *mut u8,
) -> c_int {
    if count == 0 {
        return 0;
    }
    if keys.is_null()
        || !keys.is_aligned()
        || duplicate.is_null()
        || count > isize::MAX as usize / std::mem::size_of::<[i64; 9]>()
    {
        return -1;
    }
    let mut order = Vec::new();
    if order.try_reserve_exact(count).is_err() {
        return -1;
    }
    order.extend(0..count);

    let keys = unsafe { std::slice::from_raw_parts(keys.cast::<[i64; 9]>(), count) };
    let duplicate = unsafe { std::slice::from_raw_parts_mut(duplicate, count) };
    duplicate.fill(0);
    order.sort_unstable_by_key(|&index| &keys[index]);
    for pair in order.windows(2) {
        let (left, right) = (pair[0], pair[1]);
        if keys[left] == keys[right] {
            duplicate[left] = 1;
            duplicate[right] = 1;
        }
    }
    0
}

fn clip_projected_polygon_to_image(
    uv: &[f64],
    depths: &[f64],
) -> Option<([f64; 16], [f64; 8], usize)> {
    if !(3..=4).contains(&depths.len())
        || uv.len() != depths.len() * 2
        || uv.iter().any(|value| !value.is_finite())
        || depths
            .iter()
            .any(|value| !value.is_finite() || *value <= 0.0)
    {
        return None;
    }
    let mut polygon = [[0.0; 3]; 8];
    let mut clipped = [[0.0; 3]; 8];
    for index in 0..depths.len() {
        polygon[index] = [uv[index * 2], uv[index * 2 + 1], 1.0 / depths[index]];
    }
    let mut count = depths.len();
    for (axis, boundary, keep_greater) in [
        (0usize, 0.0, true),
        (0usize, 1.0, false),
        (1usize, 0.0, true),
        (1usize, 1.0, false),
    ] {
        if count == 0 {
            break;
        }
        let mut output_count = 0;
        let mut previous = polygon[count - 1];
        let mut previous_inside = if keep_greater {
            previous[axis] >= boundary
        } else {
            previous[axis] <= boundary
        };
        for current in polygon.iter().take(count).copied() {
            let current_inside = if keep_greater {
                current[axis] >= boundary
            } else {
                current[axis] <= boundary
            };
            if current_inside != previous_inside {
                let fraction = (boundary - previous[axis]) / (current[axis] - previous[axis]);
                let mut intersection = [0.0; 3];
                for coordinate in 0..3 {
                    intersection[coordinate] = previous[coordinate]
                        + fraction * (current[coordinate] - previous[coordinate]);
                }
                intersection[axis] = boundary;
                if intersection[2].is_finite() && intersection[2] > 0.0 {
                    if output_count >= clipped.len() {
                        return None;
                    }
                    clipped[output_count] = intersection;
                    output_count += 1;
                }
            }
            if current_inside {
                if output_count >= clipped.len() {
                    return None;
                }
                clipped[output_count] = current;
                output_count += 1;
            }
            previous = current;
            previous_inside = current_inside;
        }
        std::mem::swap(&mut polygon, &mut clipped);
        count = output_count;
    }
    let mut out_uv = [0.0; 16];
    let mut out_depths = [0.0; 8];
    if count < 3 {
        return Some((out_uv, out_depths, 0));
    }
    for index in 0..count {
        out_uv[index * 2] = polygon[index][0];
        out_uv[index * 2 + 1] = polygon[index][1];
        out_depths[index] = 1.0 / polygon[index][2];
        if !out_depths[index].is_finite() || out_depths[index] <= 0.0 {
            return None;
        }
    }
    Some((out_uv, out_depths, count))
}

/// # Safety
/// The caller must provide `polygon_count` records of four UV vertices and
/// depths, plus output buffers for eight vertices and depths per polygon.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_clip_polygons_to_image(
    uv: *const c_double,
    depths: *const c_double,
    vertex_counts: *const c_int,
    polygon_count: usize,
    out_uv: *mut c_double,
    out_depths: *mut c_double,
    out_counts: *mut c_int,
) -> c_int {
    if polygon_count == 0
        || uv.is_null()
        || depths.is_null()
        || vertex_counts.is_null()
        || out_uv.is_null()
        || out_depths.is_null()
        || out_counts.is_null()
    {
        return -1;
    }
    let Some(input_uv_len) = polygon_count.checked_mul(8) else {
        return -1;
    };
    let Some(input_depth_len) = polygon_count.checked_mul(4) else {
        return -1;
    };
    let Some(output_uv_len) = polygon_count.checked_mul(16) else {
        return -1;
    };
    let Some(output_depth_len) = polygon_count.checked_mul(8) else {
        return -1;
    };
    let input_uv = unsafe { std::slice::from_raw_parts(uv, input_uv_len) };
    let input_depths = unsafe { std::slice::from_raw_parts(depths, input_depth_len) };
    let vertex_counts = unsafe { std::slice::from_raw_parts(vertex_counts, polygon_count) };
    let output_uv = unsafe { std::slice::from_raw_parts_mut(out_uv, output_uv_len) };
    let output_depths = unsafe { std::slice::from_raw_parts_mut(out_depths, output_depth_len) };
    let output_counts = unsafe { std::slice::from_raw_parts_mut(out_counts, polygon_count) };
    for index in 0..polygon_count {
        let count = vertex_counts[index];
        if !(0..=4).contains(&count) {
            return -1;
        }
        let Some((clipped_uv, clipped_depths, clipped_count)) = clip_projected_polygon_to_image(
            &input_uv[index * 8..index * 8 + count as usize * 2],
            &input_depths[index * 4..index * 4 + count as usize],
        ) else {
            if count < 3 {
                output_counts[index] = 0;
                continue;
            }
            return -1;
        };
        output_uv[index * 16..index * 16 + 16].copy_from_slice(&clipped_uv);
        output_depths[index * 8..index * 8 + 8].copy_from_slice(&clipped_depths);
        output_counts[index] = clipped_count as c_int;
    }
    0
}

/// # Safety
/// The caller must provide `polygon_count` records of four UV vertices and
/// depths, one vertex count per polygon, and a writable depth buffer with at
/// least `ceil(width / step) * ceil(height / step)` entries. Buffers must not
/// overlap. Returns accumulated raster checks, including the first excess.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_clip_rasterize_polygons_to_image(
    uv: *const c_double,
    depths: *const c_double,
    vertex_counts: *const c_int,
    polygon_count: usize,
    image_width: c_int,
    image_height: c_int,
    sample_step: c_int,
    max_checks: c_int,
    depth_buffer: *mut c_double,
    depth_buffer_len: usize,
) -> c_int {
    if polygon_count == 0
        || uv.is_null()
        || depths.is_null()
        || vertex_counts.is_null()
        || depth_buffer.is_null()
        || image_width <= 0
        || image_height <= 0
        || sample_step <= 0
        || max_checks < 0
    {
        return -1;
    }
    let Some(uv_len) = polygon_count.checked_mul(8) else {
        return -1;
    };
    let Some(depth_len) = polygon_count.checked_mul(4) else {
        return -1;
    };
    let width = image_width as usize;
    let height = image_height as usize;
    let step = sample_step as usize;
    let Some(cell_count) = width
        .checked_add(step - 1)
        .and_then(|value| value.checked_div(step))
        .and_then(|grid_width| {
            height
                .checked_add(step - 1)
                .and_then(|value| value.checked_div(step))
                .and_then(|grid_height| grid_width.checked_mul(grid_height))
        })
    else {
        return -1;
    };
    if depth_buffer_len < cell_count {
        return -1;
    }
    let uv = unsafe { std::slice::from_raw_parts(uv, uv_len) };
    let depths = unsafe { std::slice::from_raw_parts(depths, depth_len) };
    let vertex_counts = unsafe { std::slice::from_raw_parts(vertex_counts, polygon_count) };
    let depth_buffer = unsafe { std::slice::from_raw_parts_mut(depth_buffer, cell_count) };
    let mut total_checks = 0i64;
    for index in 0..polygon_count {
        let count = vertex_counts[index];
        if !(0..=4).contains(&count) {
            return -1;
        }
        if count < 3 {
            continue;
        }
        let Some((clipped_uv, clipped_depths, clipped_count)) = clip_projected_polygon_to_image(
            &uv[index * 8..index * 8 + count as usize * 2],
            &depths[index * 4..index * 4 + count as usize],
        ) else {
            return -1;
        };
        for fan in 1..clipped_count.saturating_sub(1) {
            let triangle_uv = [
                clipped_uv[0],
                clipped_uv[1],
                clipped_uv[fan * 2],
                clipped_uv[fan * 2 + 1],
                clipped_uv[(fan + 1) * 2],
                clipped_uv[(fan + 1) * 2 + 1],
            ];
            let triangle_depths = [
                clipped_depths[0],
                clipped_depths[fan],
                clipped_depths[fan + 1],
            ];
            let Some(checks) = rasterize_triangle_samples(
                &triangle_uv,
                &triangle_depths,
                width,
                height,
                step,
                |cell, depth| {
                    depth_buffer[cell] = depth_buffer[cell].min(depth);
                    true
                },
            ) else {
                return -1;
            };
            total_checks += i64::from(checks);
            if total_checks > i64::from(max_checks) {
                return c_int::try_from(total_checks).unwrap_or(-1);
            }
        }
    }
    c_int::try_from(total_checks).unwrap_or(-1)
}

fn is_ascii_ply_float(token: &[u8]) -> bool {
    let mut i = 0;
    if matches!(token.first(), Some(b'+' | b'-')) {
        i += 1;
    }
    let start = i;
    while i < token.len() && token[i].is_ascii_digit() {
        i += 1;
    }
    let mut digits = i - start;
    if token.get(i) == Some(&b'.') {
        i += 1;
        let start = i;
        while i < token.len() && token[i].is_ascii_digit() {
            i += 1;
        }
        digits += i - start;
    }
    if digits == 0 {
        return false;
    }
    if matches!(token.get(i), Some(b'e' | b'E')) {
        i += 1;
        if matches!(token.get(i), Some(b'+' | b'-')) {
            i += 1;
        }
        let start = i;
        while i < token.len() && token[i].is_ascii_digit() {
            i += 1;
        }
        if i == start {
            return false;
        }
    }
    i == token.len()
}

fn validate_ascii_ply_vertices(bytes: &[u8], expected: usize, columns: usize) -> bool {
    let mut rows = 0;
    for line in bytes.split_inclusive(|&byte| byte == b'\n') {
        if line.len() > 2048 {
            return false;
        }
        let mut count = 0;
        for field in line
            .split(|byte| matches!(*byte, b' ' | 9..=13))
            .filter(|field| !field.is_empty())
        {
            if !is_ascii_ply_float(field) {
                return false;
            }
            count += 1;
        }
        if count != columns {
            return false;
        }
        rows += 1;
    }
    rows == expected
}

/// Returns 1 only when each bounded vertex row has canonical numeric fields.
///
/// # Safety
/// `data` must point to `len` readable bytes for the duration of this call.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_validate_ascii_ply_vertices(
    data: *const u8,
    len: usize,
    rows: usize,
    columns: usize,
) -> i32 {
    if data.is_null() || len > isize::MAX as usize {
        return 0;
    }
    i32::from(validate_ascii_ply_vertices(
        std::slice::from_raw_parts(data, len),
        rows,
        columns,
    ))
}

fn parse_ascii_ply_triangles(
    bytes: &[u8],
    expected: usize,
    limit: u64,
    mut output: Option<&mut [u64]>,
) -> bool {
    let mut rows = 0usize;
    for line in bytes.split_inclusive(|&byte| byte == b'\n') {
        if line.len() > 2048 || rows >= expected {
            return false;
        }
        let mut fields = line
            .split(|byte| matches!(*byte, b' ' | 9..=13))
            .filter(|field| !field.is_empty());
        if fields.next() != Some(&b"3"[..]) {
            return false;
        }
        for column in 0..3 {
            let Some(field) = fields.next() else {
                return false;
            };
            if field.is_empty() || field.len() > 9 || !field.iter().all(u8::is_ascii_digit) {
                return false;
            }
            let value = field
                .iter()
                .fold(0u64, |value, byte| value * 10 + u64::from(byte - b'0'));
            if value > limit {
                return false;
            }
            if let Some(ref mut values) = output {
                values[rows * 3 + column] = value;
            }
        }
        if fields.next().is_some() {
            return false;
        }
        rows += 1;
    }
    rows == expected
}

fn validate_ascii_ply_triangles(bytes: &[u8], expected: usize, limit: u64) -> bool {
    parse_ascii_ply_triangles(bytes, expected, limit, None)
}

/// Returns 1 only for canonical, bounded triangle rows; 0 requests fallback.
///
/// # Safety
/// `data` must point to `len` readable bytes for the duration of this call.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_validate_ascii_ply_triangles(
    data: *const u8,
    len: usize,
    rows: usize,
    limit: u64,
) -> i32 {
    if data.is_null() || len > isize::MAX as usize {
        return 0;
    }
    i32::from(validate_ascii_ply_triangles(
        std::slice::from_raw_parts(data, len),
        rows,
        limit,
    ))
}

/// Extracts validated triangle indices into caller-owned scratch memory.
///
/// # Safety
/// The input and output buffers must be valid, aligned, and nonoverlapping.
/// Output may be partially written when validation fails.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_extract_ascii_ply_triangles(
    data: *const u8,
    len: usize,
    rows: usize,
    limit: u64,
    output: *mut u64,
    output_len: usize,
) -> i32 {
    if data.is_null()
        || output.is_null()
        || len > isize::MAX as usize
        || rows > 4096
        || output_len < rows * 3
        || !output.is_aligned()
    {
        return 0;
    }
    let bytes = unsafe { std::slice::from_raw_parts(data, len) };
    let values = unsafe { std::slice::from_raw_parts_mut(output, rows * 3) };
    i32::from(parse_ascii_ply_triangles(bytes, rows, limit, Some(values)))
}

/// Stably remove each `step`th point and bucket remaining rows by octant.
///
/// # Safety
/// Input/output buffers must be aligned, valid, and nonoverlapping. `offsets`
/// must reference nine writable `u64` values.
#[allow(clippy::too_many_arguments)]
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_octree_partition(
    points: *const f32,
    points_len: usize,
    step: usize,
    midpoint: *const f32,
    colors: *const u8,
    colors_len: usize,
    child_points: *mut f32,
    child_points_len: usize,
    child_colors: *mut u8,
    child_colors_len: usize,
    offsets: *mut u64,
    offsets_len: usize,
) -> c_int {
    if points.is_null()
        || midpoint.is_null()
        || child_points.is_null()
        || offsets.is_null()
        || !(points as usize).is_multiple_of(std::mem::align_of::<f32>())
        || !(midpoint as usize).is_multiple_of(std::mem::align_of::<f32>())
        || !(child_points as usize).is_multiple_of(std::mem::align_of::<f32>())
        || !(offsets as usize).is_multiple_of(std::mem::align_of::<u64>())
        || !points_len.is_multiple_of(3)
        || points_len > isize::MAX as usize / std::mem::size_of::<f32>()
        || child_points_len > isize::MAX as usize / std::mem::size_of::<f32>()
        || colors_len > isize::MAX as usize
        || child_colors_len > isize::MAX as usize
        || offsets_len > isize::MAX as usize / std::mem::size_of::<u64>()
        || step < 2
        || offsets_len != 9
    {
        return -1;
    }
    let n = points_len / 3;
    if n < 2 {
        return -1;
    }
    let sampled_count = (n - 1) / step + 1;
    let child_count = n - sampled_count;
    let Some(expected_child_len) = child_count.checked_mul(3) else {
        return -1;
    };
    let Some(expected_colors_len) = n.checked_mul(3) else {
        return -1;
    };
    if child_count == 0 || child_points_len != expected_child_len {
        return -1;
    }
    let has_colors = !colors.is_null();
    if has_colors != !child_colors.is_null()
        || (has_colors
            && (colors_len != expected_colors_len
                || child_colors_len != expected_child_len
                || !(colors as usize).is_multiple_of(std::mem::align_of::<u8>())
                || !(child_colors as usize).is_multiple_of(std::mem::align_of::<u8>())))
        || (!has_colors && (colors_len != 0 || child_colors_len != 0))
    {
        return -1;
    }

    let points = std::slice::from_raw_parts(points, points_len);
    let midpoint = std::slice::from_raw_parts(midpoint, 3);
    let colors = if has_colors {
        Some(std::slice::from_raw_parts(colors, colors_len))
    } else {
        None
    };
    let child_points = std::slice::from_raw_parts_mut(child_points, child_points_len);
    let mut child_colors = if has_colors {
        Some(std::slice::from_raw_parts_mut(
            child_colors,
            child_colors_len,
        ))
    } else {
        None
    };
    let offsets = std::slice::from_raw_parts_mut(offsets, offsets_len);
    let mut counts = [0usize; 8];
    for index in (0..n).filter(|index| index % step != 0) {
        let base = index * 3;
        let octant = (u8::from(points[base] >= midpoint[0]) as usize)
            | ((u8::from(points[base + 1] >= midpoint[1]) as usize) << 1)
            | ((u8::from(points[base + 2] >= midpoint[2]) as usize) << 2);
        counts[octant] += 1;
    }
    offsets[0] = 0;
    for octant in 0..8 {
        offsets[octant + 1] = offsets[octant] + counts[octant] as u64;
    }
    let mut cursors = [0usize; 8];
    for octant in 0..8 {
        cursors[octant] = offsets[octant] as usize;
    }
    for index in (0..n).filter(|index| index % step != 0) {
        let source = index * 3;
        let octant = (u8::from(points[source] >= midpoint[0]) as usize)
            | ((u8::from(points[source + 1] >= midpoint[1]) as usize) << 1)
            | ((u8::from(points[source + 2] >= midpoint[2]) as usize) << 2);
        let target = cursors[octant] * 3;
        child_points[target..target + 3].copy_from_slice(&points[source..source + 3]);
        if let (Some(source_colors), Some(target_colors)) = (colors, child_colors.as_deref_mut()) {
            target_colors[target..target + 3].copy_from_slice(&source_colors[source..source + 3]);
        }
        cursors[octant] += 1;
    }
    0
}

#[cfg(test)]
mod tests {
    #[test]
    fn octree_partition_stably_buckets_points_and_colors() {
        let points = [
            0.0, 0.0, 0.0, // sampled
            1.0, -1.0, -1.0, // octant 1
            0.0, 0.0, 0.0, // sampled
            2.0, -2.0, -2.0, // octant 1, stable after prior row
            0.0, 0.0, 0.0, // sampled
            -1.0, 2.0, -1.0, // octant 2
            0.0, 0.0, 0.0, // sampled
            3.0, 3.0, 3.0, // octant 7
        ];
        let colors: [u8; 24] = std::array::from_fn(|index| index as u8);
        let midpoint = [0.0f32; 3];
        let mut child_points = [0.0f32; 12];
        let mut child_colors = [0u8; 12];
        let mut offsets = [0u64; 9];
        let status = unsafe {
            super::s2c_rust_octree_partition(
                points.as_ptr(),
                points.len(),
                2,
                midpoint.as_ptr(),
                colors.as_ptr(),
                colors.len(),
                child_points.as_mut_ptr(),
                child_points.len(),
                child_colors.as_mut_ptr(),
                child_colors.len(),
                offsets.as_mut_ptr(),
                offsets.len(),
            )
        };
        assert_eq!(status, 0);
        assert_eq!(offsets, [0, 0, 2, 3, 3, 3, 3, 3, 4]);
        assert_eq!(
            child_points,
            [1.0, -1.0, -1.0, 2.0, -2.0, -2.0, -1.0, 2.0, -1.0, 3.0, 3.0, 3.0]
        );
        assert_eq!(child_colors, [3, 4, 5, 9, 10, 11, 15, 16, 17, 21, 22, 23]);
        assert_eq!(
            unsafe {
                super::s2c_rust_octree_partition(
                    points.as_ptr(),
                    points.len(),
                    2,
                    midpoint.as_ptr(),
                    colors.as_ptr(),
                    colors.len(),
                    child_points.as_mut_ptr(),
                    child_points.len(),
                    child_colors.as_mut_ptr(),
                    child_colors.len(),
                    offsets.as_mut_ptr(),
                    offsets.len() - 1,
                )
            },
            -1
        );
    }

    #[test]
    fn preview_boundary_keys_exclude_shared_edges_and_keep_packed_order() {
        let faces = [3i64, 1, 2, 1, 3, 4, 3, 1, 5];
        let mut output = [0u64; 9];
        let mut count = 0usize;
        assert_eq!(
            unsafe {
                s2c_rust_preview_boundary_keys(
                    faces.as_ptr(),
                    faces.len(),
                    6,
                    output.as_mut_ptr(),
                    output.len(),
                    &mut count,
                )
            },
            0
        );
        assert_eq!(
            output[..count],
            [
                (2 << 32) | 1,
                (3 << 32) | 2,
                (4 << 32) | 1,
                (4 << 32) | 3,
                (5 << 32) | 1,
                (5 << 32) | 3
            ]
        );
        for (vertex_count, output_len) in [(5, 9), (6, 8)] {
            assert_eq!(
                unsafe {
                    s2c_rust_preview_boundary_keys(
                        faces.as_ptr(),
                        faces.len(),
                        vertex_count,
                        output.as_mut_ptr(),
                        output_len,
                        &mut count,
                    )
                },
                -1
            );
        }
    }

    #[test]
    fn feature_edge_groups_preserve_order_and_reject_bad_buffers() {
        let faces: [i64; 9] = [0, 1, 2, 2, 1, 3, 0, 0, 1];
        let mut output = [0_i64; 45];
        let mut count = 0_usize;
        let status = unsafe {
            super::s2c_rust_feature_edge_groups(
                faces.as_ptr(),
                faces.len(),
                output.as_mut_ptr(),
                output.len(),
                &mut count,
            )
        };
        assert_eq!(status, 0);
        assert_eq!(count, 6);
        assert_eq!(
            &output[..30],
            &[
                0, 1, 0, 2, 3, 1, 2, 0, 1, 2, 0, 2, 0, -1, 1, 1, 3, 1, -1, 1, 2, 3, 1, -1, 1, 0, 0,
                2, -1, 1
            ]
        );
        let short = unsafe {
            super::s2c_rust_feature_edge_groups(
                faces.as_ptr(),
                faces.len(),
                output.as_mut_ptr(),
                5,
                &mut count,
            )
        };
        assert_eq!(short, -1);
        assert_eq!(
            unsafe {
                super::s2c_rust_feature_edge_groups(
                    std::ptr::null(),
                    9,
                    output.as_mut_ptr(),
                    output.len(),
                    &mut count,
                )
            },
            -1
        );
        assert_eq!(
            unsafe {
                super::s2c_rust_feature_edge_groups(
                    faces.as_ptr(),
                    8,
                    output.as_mut_ptr(),
                    output.len(),
                    &mut count,
                )
            },
            -1
        );
        assert_eq!(
            unsafe {
                super::s2c_rust_feature_edge_groups(
                    faces.as_ptr(),
                    750_003,
                    output.as_mut_ptr(),
                    output.len(),
                    &mut count,
                )
            },
            -1
        );
        assert_eq!(
            unsafe {
                super::s2c_rust_feature_edge_groups(
                    faces.as_ptr(),
                    9,
                    output.as_mut_ptr(),
                    output.len(),
                    std::ptr::null_mut(),
                )
            },
            -1
        );
    }
    use super::*;

    #[test]
    fn ascii_ply_vertex_validator_fails_closed() {
        for token in [&b"1"[..], b"-1.", b"+.3", b"1e-3", b".2E+9"] {
            assert!(is_ascii_ply_float(token));
        }
        for token in [
            &b""[..],
            b"+",
            b".",
            b"1e",
            b"nan",
            b"1_2",
            b"1e-",
            b"1.2.3",
        ] {
            assert!(!is_ascii_ply_float(token));
        }
        assert!(validate_ascii_ply_vertices(b"1 2 3\n-1 .2 +3E4\n", 2, 3));
        assert!(!validate_ascii_ply_vertices(b"1 2 3\n1 2\n", 2, 3));
        assert_eq!(
            unsafe { s2c_rust_validate_ascii_ply_vertices(std::ptr::null(), 3, 1, 3) },
            0
        );
    }

    #[test]
    fn ascii_ply_triangle_validator_fails_closed() {
        assert!(validate_ascii_ply_triangles(b"3 0 1 2\r\n3\t2 1 0", 2, 2));
        for row in [
            &b"3 0 1 3\n"[..],
            b"3 0 -1 2\n",
            b"03 0 1 2\n",
            b"3 0 1 2 extra\n",
            b"3 0 1 2\n\n",
        ] {
            assert!(!validate_ascii_ply_triangles(row, 1, 2));
        }
        assert!(!validate_ascii_ply_triangles(b"3 0 1 2\n", 2, 2));
        assert_eq!(
            unsafe { s2c_rust_validate_ascii_ply_triangles(std::ptr::null(), 3, 1, 2) },
            0
        );
    }

    #[test]
    fn ascii_ply_triangle_extract_validates_buffers_and_rows() {
        let data = b"3 0 1 2\r\n3\t2 1 0";
        let mut output = [99_u64; 6];
        assert_eq!(
            unsafe {
                s2c_rust_extract_ascii_ply_triangles(
                    data.as_ptr(),
                    data.len(),
                    2,
                    2,
                    output.as_mut_ptr(),
                    5,
                )
            },
            0
        );
        assert_eq!(output, [99; 6]);
        assert_eq!(
            unsafe {
                s2c_rust_extract_ascii_ply_triangles(
                    data.as_ptr(),
                    data.len(),
                    2,
                    2,
                    output.as_mut_ptr(),
                    6,
                )
            },
            1
        );
        assert_eq!(output, [0, 1, 2, 2, 1, 0]);
        let bad = b"3 0 1 3\n";
        assert_eq!(
            unsafe {
                s2c_rust_extract_ascii_ply_triangles(
                    bad.as_ptr(),
                    bad.len(),
                    1,
                    2,
                    output.as_mut_ptr(),
                    6,
                )
            },
            0
        );
        assert_eq!(
            unsafe {
                s2c_rust_extract_ascii_ply_triangles(
                    data.as_ptr(),
                    data.len(),
                    2,
                    2,
                    std::ptr::null_mut(),
                    6,
                )
            },
            0
        );
        let misaligned = unsafe { (output.as_mut_ptr() as *mut u8).add(1).cast::<u64>() };
        assert_eq!(
            unsafe {
                s2c_rust_extract_ascii_ply_triangles(data.as_ptr(), data.len(), 2, 2, misaligned, 6)
            },
            0
        );
        assert_eq!(
            unsafe {
                s2c_rust_extract_ascii_ply_triangles(
                    data.as_ptr(),
                    data.len(),
                    4097,
                    2,
                    output.as_mut_ptr(),
                    6,
                )
            },
            0
        );
    }

    #[test]
    fn full_boundary_checks_shared_vertices_invalid_edges_and_buffers() {
        let faces = [0u64, 1, 2, 0, 2, 3, 0, 4, 5];
        let owners = [0u64, 0, 1];
        let mut output = [9u64; 3];
        let status = unsafe {
            s2c_rust_full_boundary(
                faces.as_ptr(),
                faces.len(),
                owners.as_ptr(),
                owners.len(),
                3,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, 0);
        assert_eq!(output, [1, 1, 0]);
        output.fill(9);
        let split = [0u64, 1, 1];
        let status = unsafe {
            s2c_rust_full_boundary(
                faces.as_ptr(),
                faces.len(),
                split.as_ptr(),
                split.len(),
                3,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, 1);
        assert_eq!(output, [9; 3]);
        let bad_faces = [0u64, 0, 1, 0, 2, 3, 0, 4, 5];
        let status = unsafe {
            s2c_rust_full_boundary(
                bad_faces.as_ptr(),
                bad_faces.len(),
                owners.as_ptr(),
                owners.len(),
                3,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, 1);
        assert_eq!(output, [9; 3]);
        let misaligned = unsafe { (faces.as_ptr() as *const u8).add(1) as *const u64 };
        let bad_owners = [0u64, 0, 3];
        for (ptr, face_len, owner_ptr, owner_len, count, out_len) in [
            (
                misaligned,
                faces.len(),
                owners.as_ptr(),
                owners.len(),
                3,
                output.len(),
            ),
            (
                faces.as_ptr(),
                faces.len() - 1,
                owners.as_ptr(),
                owners.len(),
                3,
                output.len(),
            ),
            (
                faces.as_ptr(),
                faces.len(),
                bad_owners.as_ptr(),
                bad_owners.len(),
                3,
                output.len(),
            ),
            (
                faces.as_ptr(),
                faces.len(),
                owners.as_ptr(),
                owners.len(),
                3,
                output.len() - 1,
            ),
            (
                faces.as_ptr(),
                faces.len(),
                owners.as_ptr(),
                250_001,
                3,
                output.len(),
            ),
        ] {
            let status = unsafe {
                s2c_rust_full_boundary(
                    ptr,
                    face_len,
                    owner_ptr,
                    owner_len,
                    count,
                    output.as_mut_ptr(),
                    out_len,
                )
            };
            assert_eq!(status, -1);
            assert_eq!(output, [9; 3]);
        }
        let status = unsafe {
            s2c_rust_full_boundary(
                std::ptr::null(),
                faces.len(),
                owners.as_ptr(),
                owners.len(),
                3,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(output, [9; 3]);
    }

    #[test]
    fn component_euler_checks_ownership_degeneracy_and_buffers() {
        let faces = [0u64, 1, 2, 0, 2, 3, 0, 4, 5, 0, 0, 6];
        let owners = [0u64, 0, 1, 2];
        let mut output = [9i64; 4];
        let status = unsafe {
            s2c_rust_component_euler(
                faces.as_ptr(),
                faces.len(),
                owners.as_ptr(),
                owners.len(),
                4,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, 0);
        assert_eq!(output, [1, 1, 1, 0]);
        output.fill(9);
        let bad = [0u64, 0, 1, 4];
        let status = unsafe {
            s2c_rust_component_euler(
                faces.as_ptr(),
                faces.len(),
                bad.as_ptr(),
                bad.len(),
                4,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(output, [9; 4]);
        let status = unsafe {
            s2c_rust_component_euler(
                faces.as_ptr(),
                faces.len() - 1,
                owners.as_ptr(),
                owners.len(),
                4,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(output, [9; 4]);
        let misaligned = unsafe { (faces.as_ptr() as *const u8).add(1) as *const u64 };
        for (ptr, face_len, owner_len, count, out_len) in [
            (misaligned, faces.len(), owners.len(), 4, output.len()),
            (
                faces.as_ptr(),
                faces.len(),
                owners.len(),
                4,
                output.len() - 1,
            ),
            (faces.as_ptr(), faces.len(), 250_001, 4, output.len()),
            (std::ptr::null(), faces.len(), owners.len(), 4, output.len()),
        ] {
            let status = unsafe {
                s2c_rust_component_euler(
                    ptr,
                    face_len,
                    owners.as_ptr(),
                    owner_len,
                    count,
                    output.as_mut_ptr(),
                    out_len,
                )
            };
            assert_eq!(status, -1);
            assert_eq!(output, [9; 4]);
        }
    }

    #[test]
    fn boundary_components_checks_owners_and_shared_vertices() {
        let edges = [0u64, 1, 1, 2, 0, 3];
        let owners = [0u64, 0, 1];
        let mut output = [9u64; 3];
        let status = unsafe {
            s2c_rust_boundary_components(
                edges.as_ptr(),
                edges.len(),
                owners.as_ptr(),
                owners.len(),
                3,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, 0);
        assert_eq!(output, [1, 1, 0]);
        output.fill(9);
        let bad_owners = [0u64, 0, 3];
        let status = unsafe {
            s2c_rust_boundary_components(
                edges.as_ptr(),
                edges.len(),
                bad_owners.as_ptr(),
                bad_owners.len(),
                3,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(output, [9; 3]);
        let status = unsafe {
            s2c_rust_boundary_components(
                edges.as_ptr(),
                edges.len() - 1,
                owners.as_ptr(),
                owners.len(),
                3,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(output, [9; 3]);
        let misaligned = unsafe { (edges.as_ptr() as *const u8).add(1) as *const u64 };
        for (ptr, edge_len, owner_len, count, out_len) in [
            (misaligned, edges.len(), owners.len(), 3, output.len()),
            (
                edges.as_ptr(),
                edges.len(),
                owners.len(),
                3,
                output.len() - 1,
            ),
            (edges.as_ptr(), edges.len(), 750_001, 3, output.len()),
            (std::ptr::null(), edges.len(), owners.len(), 3, output.len()),
        ] {
            let status = unsafe {
                s2c_rust_boundary_components(
                    ptr,
                    edge_len,
                    owners.as_ptr(),
                    owner_len,
                    count,
                    output.as_mut_ptr(),
                    out_len,
                )
            };
            assert_eq!(status, -1);
            assert_eq!(output, [9; 3]);
        }
    }

    #[test]
    fn weighted_face_pairs_checks_buffers_inputs_and_signed_zero() {
        let values = [-0.0f64; 18];
        let weights = [1.0f64, 1.0];
        let mut output = [7.0f64; 9];
        let status = unsafe {
            s2c_rust_weighted_face_pairs(
                values.as_ptr(),
                values.len(),
                weights.as_ptr(),
                weights.len(),
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, 0);
        assert!(output.iter().all(|value| value.to_bits() == 0));
        output.fill(7.0);
        let status = unsafe {
            s2c_rust_weighted_face_pairs(
                values.as_ptr(),
                values.len() - 1,
                weights.as_ptr(),
                weights.len(),
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(output, [7.0; 9]);
        let bad_weights = [f64::NAN, 1.0];
        let status = unsafe {
            s2c_rust_weighted_face_pairs(
                values.as_ptr(),
                values.len(),
                bad_weights.as_ptr(),
                bad_weights.len(),
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(output, [7.0; 9]);
        for bad in [[-1.0, 1.0], [0.0, 0.0], [1e101, 1.0], [f64::INFINITY, 1.0]] {
            let status = unsafe {
                s2c_rust_weighted_face_pairs(
                    values.as_ptr(),
                    values.len(),
                    bad.as_ptr(),
                    bad.len(),
                    output.as_mut_ptr(),
                    output.len(),
                )
            };
            assert_eq!(status, -1);
            assert_eq!(output, [7.0; 9]);
        }
        let mut bad_values = values;
        bad_values[0] = f64::INFINITY;
        let status = unsafe {
            s2c_rust_weighted_face_pairs(
                bad_values.as_ptr(),
                bad_values.len(),
                weights.as_ptr(),
                weights.len(),
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(output, [7.0; 9]);
        let misaligned = unsafe { (values.as_ptr() as *const u8).add(1) as *const f64 };
        for (ptr, value_len, weight_len, output_len) in [
            (misaligned, values.len(), weights.len(), output.len()),
            (
                values.as_ptr(),
                values.len(),
                weights.len(),
                output.len() - 1,
            ),
            (values.as_ptr(), values.len(), 500_002, output.len()),
        ] {
            let status = unsafe {
                s2c_rust_weighted_face_pairs(
                    ptr,
                    value_len,
                    weights.as_ptr(),
                    weight_len,
                    output.as_mut_ptr(),
                    output_len,
                )
            };
            assert_eq!(status, -1);
            assert_eq!(output, [7.0; 9]);
        }
        let status = unsafe {
            s2c_rust_weighted_face_pairs(
                std::ptr::null(),
                values.len(),
                weights.as_ptr(),
                weights.len(),
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
    }

    #[test]
    fn neighbor_centroid_deltas_checks_indices_and_lengths() {
        let points = [0.0, 0.0, 0.0, 2.0, 4.0, 6.0];
        let neighbors = [0i64, 1, 1, 0];
        let mut output = [0.0; 6];
        let status = unsafe {
            s2c_rust_neighbor_centroid_deltas(
                points.as_ptr(),
                points.len(),
                neighbors.as_ptr(),
                neighbors.len(),
                2,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, 0);
        assert_eq!(output, [1.0, 2.0, 3.0, -1.0, -2.0, -3.0]);
        let bad = [0i64, 1, -1, 0];
        let status = unsafe {
            s2c_rust_neighbor_centroid_deltas(
                points.as_ptr(),
                points.len(),
                bad.as_ptr(),
                bad.len(),
                2,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
        let status = unsafe {
            s2c_rust_neighbor_centroid_deltas(
                points.as_ptr(),
                points.len(),
                neighbors.as_ptr(),
                neighbors.len() - 1,
                2,
                output.as_mut_ptr(),
                output.len(),
            )
        };
        assert_eq!(status, -1);
    }

    #[test]
    fn plane_score_guarded_validates_buffers_and_flags_boundaries() {
        let points = [1.0, 0.0, 0.0, 3.0, 0.0, 0.0];
        let planes = [1.0, 0.0, 0.0, 0.0];
        let mut counts = [0usize];
        let mut flags = [0u8];
        let call = |p: &[f64], q: &[f64], t: f64, out: &mut [usize], flags: &mut [u8]| unsafe {
            s2c_rust_plane_scores_guarded(
                p.as_ptr(),
                p.len(),
                q.as_ptr(),
                q.len(),
                t,
                out.as_mut_ptr(),
                out.len(),
                flags.as_mut_ptr(),
                flags.len(),
            )
        };
        assert_eq!(call(&points, &planes, 1.0, &mut counts, &mut flags), 0);
        assert_eq!(counts, [1]);
        assert_eq!(flags, [1]);
        assert_eq!(call(&points, &planes, 2.0, &mut counts, &mut flags), 0);
        assert_eq!(counts, [1]);
        assert_eq!(flags, [0]);
        assert_eq!(
            call(&points[..5], &planes, 1.0, &mut counts, &mut flags),
            -1
        );
        assert_eq!(
            call(&points, &planes[..3], 1.0, &mut counts, &mut flags),
            -1
        );
        assert_eq!(call(&points, &planes, -1.0, &mut counts, &mut flags), -1);
        assert_eq!(
            call(&points, &planes, f64::NAN, &mut counts, &mut flags),
            -1
        );
        assert_eq!(
            call(&points, &planes, 1.0, &mut counts[..0], &mut flags),
            -1
        );
        assert_eq!(
            call(
                &[f64::INFINITY, 0.0, 0.0],
                &planes,
                1.0,
                &mut counts,
                &mut flags
            ),
            -1
        );
        assert_eq!(
            call(
                &[f64::MAX, 0.0, 0.0],
                &[1.0, 1.0, 1.0, 0.0],
                1.0,
                &mut counts,
                &mut flags,
            ),
            0
        );
        assert_eq!(flags, [1]);
        assert_eq!(
            call(
                &[f64::MAX * 0.75, 0.0, 0.0],
                &[1.0, 0.0, 0.0, 0.0],
                1.0,
                &mut counts,
                &mut flags,
            ),
            0
        );
        assert_eq!(flags, [1]);
    }

    #[test]
    fn stl_area_validation_checks_lengths_status_and_priority() {
        let mut face = [0u8; 50];
        for (index, value) in [
            0.0f32, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0,
        ]
        .iter()
        .enumerate()
        {
            face[index * 4..index * 4 + 4].copy_from_slice(&value.to_le_bytes());
        }
        let mut faces = [face, face].concat();
        let mut areas = [0.0; 2];
        let run = |data: &[u8], output: &mut [f64]| unsafe {
            s2c_rust_stl_areas(data.as_ptr(), data.len(), output.as_mut_ptr(), output.len())
        };
        assert_eq!(run(&faces, &mut areas), 0);
        assert_eq!(areas, [0.5, 0.5]);
        assert_eq!(run(&faces[..99], &mut areas), -1);
        assert_eq!(run(&faces, &mut areas[..1]), -1);
        assert_eq!(
            unsafe { s2c_rust_stl_areas(std::ptr::null(), 100, areas.as_mut_ptr(), 2) },
            -1
        );
        faces[8..12].copy_from_slice(&(-1.0f32).to_le_bytes());
        assert_eq!(run(&faces, &mut areas), 3);
        faces[62..66].copy_from_slice(&f32::NAN.to_le_bytes());
        assert_eq!(run(&faces, &mut areas), 1);
        faces[62..66].copy_from_slice(&0.0f32.to_le_bytes());
        faces[58..62].copy_from_slice(&f32::INFINITY.to_le_bytes());
        assert_eq!(run(&faces, &mut areas), 2);
    }

    #[test]
    fn fixture_alignment_candidate_screen_preserves_python_order_and_threshold_fallback() {
        let sample = [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0];
        let target = [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 2.0, 2.0, 2.0];
        let source_triplets = [0, 1, 2, 0, 1, 3];
        let target_triplets = [0, 1, 2, 0, 1, 3];
        assert_eq!(
            fixture_alignment_candidate_indices(
                &sample,
                &target,
                &source_triplets,
                &target_triplets,
                0.01,
            ),
            Some(vec![0])
        );

        let threshold_target = [0.0, 0.0, 0.0, 1.03, 0.0, 0.0, 0.0, 1.0, 0.0];
        assert_eq!(
            fixture_alignment_candidate_indices(
                &sample,
                &threshold_target,
                &[0, 1, 2],
                &[0, 1, 2],
                0.01,
            ),
            None
        );
    }

    #[test]
    fn pocket_pair_candidates_preserve_first_match_and_facet_rules() {
        let normals = [
            0.0, 0.0, 1.0, // floor 0
            0.0, 0.0, 1.0, // first top 1
            0.0, 0.0, 1.0, // later top 2
            0.0, 0.0, -1.0, // rejected opposing top 3
        ];
        let distances = [0.0, 5.0, 9.0, 12.0];
        let has_faces = [1, 1, 1, 1];
        let facets = [
            0.0, 0.0, 1.0, // floor
            0.0, 0.0, 1.0, // aligned top
            0.0, 0.0, 1.0, // aligned later top
            0.0, 0.0, -1.0, // opposing top
        ];
        let facet_valid = [1, 1, 1, 1];
        let top_bounds = [1, 1, 1, 1];
        let pairs = pocket_pair_candidates(
            &normals,
            &distances,
            &has_faces,
            &facets,
            &facet_valid,
            &top_bounds,
        )
        .unwrap();
        assert_eq!(pairs, vec![(0, 1, 5.0), (1, 2, 4.0)]);
    }

    #[test]
    fn pocket_pair_candidates_reject_invalid_array_lengths() {
        assert!(
            pocket_pair_candidates(&[0.0; 3], &[0.0; 2], &[1, 1], &[0.0; 6], &[0, 0], &[0, 0])
                .is_none()
        );
    }

    #[test]
    fn pocket_pair_candidates_c_abi_writes_pairs_and_depths() {
        let normals = [0.0, 0.0, 1.0, 0.0, 0.0, 1.0];
        let distances = [0.0, 5.0];
        let has_faces = [1, 1];
        let facets = [0.0; 6];
        let facet_valid = [0, 0];
        let top_bounds = [0, 0];
        let mut pairs = [0; 4];
        let mut depths = [0.0; 2];
        let result = unsafe {
            s2c_rust_pocket_pair_candidates(
                normals.as_ptr(),
                distances.as_ptr(),
                has_faces.as_ptr(),
                facets.as_ptr(),
                facet_valid.as_ptr(),
                top_bounds.as_ptr(),
                2,
                pairs.as_mut_ptr(),
                depths.as_mut_ptr(),
            )
        };
        assert_eq!(result, 1);
        assert_eq!(&pairs[..2], &[0, 1]);
        assert_eq!(depths[0], 5.0);
    }

    #[test]
    fn pocket_pair_candidates_send_threshold_ties_to_python_fallback() {
        let normals = [
            0.0,
            0.0,
            1.0,
            0.0,
            (1.0_f64 - 0.98_f64.powi(2)).sqrt(),
            0.98,
        ];
        assert!(pocket_pair_candidates(
            &normals,
            &[0.0, 5.0],
            &[1, 1],
            &[0.0; 6],
            &[0, 0],
            &[0, 0],
        )
        .is_none());
    }

    #[test]
    fn rasterize_triangle_depth_updates_samples_and_rejects_invalid_depths() {
        let uv = [0.12, 0.08, 0.92, 0.18, 0.24, 0.91];
        let depths = [1.0, 2.0, 3.0];
        let mut buffer = [f64::INFINITY; 30];
        let checks = unsafe {
            s2c_rust_rasterize_triangle_depth(
                uv.as_ptr(),
                depths.as_ptr(),
                17,
                13,
                3,
                buffer.as_mut_ptr(),
                buffer.len(),
            )
        };
        assert!(checks > 0);
        assert!(buffer.iter().any(|value| value.is_finite()));

        let mut cells = [0_i64; 30];
        let mut sample_depths = [0.0; 30];
        let mut sample_checks = 0;
        let count = unsafe {
            s2c_rust_rasterize_triangle_samples(
                uv.as_ptr(),
                depths.as_ptr(),
                17,
                13,
                3,
                cells.as_mut_ptr(),
                sample_depths.as_mut_ptr(),
                cells.len(),
                &mut sample_checks,
            )
        };
        assert_eq!(sample_checks, checks);
        assert!(count > 0);
        let mut reconstructed = [f64::INFINITY; 30];
        for index in 0..count as usize {
            assert!(index == 0 || cells[index - 1] < cells[index]);
            reconstructed[cells[index] as usize] = sample_depths[index];
        }
        assert_eq!(buffer, reconstructed);

        let before = buffer;
        let invalid_depths = [1.0, f64::NAN, 3.0];
        let result = unsafe {
            s2c_rust_rasterize_triangle_depth(
                uv.as_ptr(),
                invalid_depths.as_ptr(),
                17,
                13,
                3,
                buffer.as_mut_ptr(),
                buffer.len(),
            )
        };
        assert_eq!(result, -1);
        assert_eq!(buffer, before);
    }

    #[test]
    fn rasterize_triangle_depth_batch_matches_scalar_and_stops_at_budget() {
        let uv = [
            0.12, 0.08, 0.92, 0.18, 0.24, 0.91, 0.12, 0.08, 0.92, 0.18, 0.24, 0.91,
        ];
        let depths = [1.0, 2.0, 3.0, 1.0, 2.0, 3.0];
        let mut expected = [f64::INFINITY; 30];
        let mut total = 0;
        for index in 0..2 {
            total += unsafe {
                s2c_rust_rasterize_triangle_depth(
                    uv.as_ptr().add(index * 6),
                    depths.as_ptr().add(index * 3),
                    17,
                    13,
                    3,
                    expected.as_mut_ptr(),
                    expected.len(),
                )
            };
        }

        let mut actual = [f64::INFINITY; 30];
        let checks = unsafe {
            s2c_rust_rasterize_triangles_depth(
                uv.as_ptr(),
                depths.as_ptr(),
                2,
                17,
                13,
                3,
                i32::MAX,
                actual.as_mut_ptr(),
                actual.len(),
            )
        };
        assert_eq!(checks, total);
        assert_eq!(actual, expected);

        let mut first_reference = [f64::INFINITY; 30];
        let first_checks = unsafe {
            s2c_rust_rasterize_triangle_depth(
                uv.as_ptr(),
                depths.as_ptr(),
                17,
                13,
                3,
                first_reference.as_mut_ptr(),
                first_reference.len(),
            )
        };
        let mut second_reference = first_reference;
        let second_checks = unsafe {
            s2c_rust_rasterize_triangle_depth(
                uv.as_ptr().add(6),
                depths.as_ptr().add(3),
                17,
                13,
                3,
                second_reference.as_mut_ptr(),
                second_reference.len(),
            )
        };
        let mut budget_limited = [f64::INFINITY; 30];
        let limited_checks = unsafe {
            s2c_rust_rasterize_triangles_depth(
                uv.as_ptr(),
                depths.as_ptr(),
                2,
                17,
                13,
                3,
                first_checks,
                budget_limited.as_mut_ptr(),
                budget_limited.len(),
            )
        };
        assert!(first_checks > 0);
        assert!(second_checks > 0);
        assert_eq!(limited_checks, first_checks + second_checks);
        assert_eq!(budget_limited, second_reference);
    }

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
    fn qef_dual_contouring_faces_keep_axis_winding_and_filter_missing_cells() {
        let ids: Vec<c_int> = (0..8).collect();
        let faces =
            qef_dual_contouring_faces(&[1, 1, 1, 1, 1, 1], &[0, 1], &[1, 0], &ids, 3).unwrap();
        assert_eq!(faces, vec![4, 6, 7, 4, 7, 5, 2, 7, 3, 2, 6, 7]);

        let mut missing = ids;
        missing[4] = -1;
        assert!(
            qef_dual_contouring_faces(&[1, 1, 1], &[0], &[1], &missing, 3)
                .unwrap()
                .is_empty()
        );
        assert_eq!(
            qef_dual_contouring_faces(&[1, 1, 1], &[3], &[1], &missing, 3),
            None
        );
    }

    #[test]
    fn grouped_qef_matches_packed_solver_input_order() {
        let points: Vec<f64> = (0..36).map(|value| value as f64 / 7.0).collect();
        let normals: Vec<f64> = (0..36).map(|value| (value as f64 - 9.0) / 13.0).collect();
        let cell_keys = [0, 17, 25];
        let offsets = [0, 3, 6, 8];
        let edge_ids = [0, 2, 5, 1, 3, 4, 7, 9];
        let origin = [-1.0, 2.0, -3.0];
        let size = [0.2, 0.3, 0.4];
        let margin = [0.004, 0.006, 0.008];
        let actual = solve_grouped_cell_qefs(
            &points, &normals, &cell_keys, &offsets, &edge_ids, origin, size, margin, 4,
        )
        .unwrap();
        let mut expected = Vec::new();
        for group in 0..cell_keys.len() {
            let ids = &edge_ids[offsets[group] as usize..offsets[group + 1] as usize];
            let mut grouped_points = Vec::new();
            let mut grouped_normals = Vec::new();
            for &edge in ids {
                let start = edge as usize * 3;
                grouped_points.extend_from_slice(&points[start..start + 3]);
                grouped_normals.extend_from_slice(&normals[start..start + 3]);
            }
            let key = cell_keys[group] as usize;
            let width = 3;
            let cell = [key / 9, key / width % width, key % width];
            let min = std::array::from_fn(|axis| {
                origin[axis] + cell[axis] as f64 * size[axis] + margin[axis]
            });
            let max = std::array::from_fn(|axis| min[axis] + size[axis] - 2.0 * margin[axis]);
            expected.extend_from_slice(&solve_cell_qef(
                &grouped_points,
                &grouped_normals,
                min,
                max,
            ));
        }
        assert!(actual
            .iter()
            .zip(expected)
            .all(|(a, b)| (a - b).abs() < 1e-12));
        assert_eq!(
            solve_grouped_cell_qefs(
                &points,
                &normals,
                &cell_keys,
                &[0, 3, 6, 7],
                &edge_ids,
                origin,
                size,
                margin,
                4,
            ),
            None
        );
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
    }

    #[test]
    fn voxel_first_indices_keep_first_duplicate_and_lexicographic_order() {
        let coords = vec![1, 0, 0, -1, 0, 0, 1, 0, 0, 0, -2, 1, 0, -2, 1];
        assert_eq!(unique_voxel_first_indices(&coords), Some(vec![1, 3, 0]));
    }

    #[test]
    fn nearest_indices_detect_ambiguous_equidistant_points() {
        let references = [0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 5.0, 0.0, 0.0];
        let queries = [1.0, 0.0, 0.0, 4.9, 0.0, 0.0];
        let mut indices = [0; 2];
        let mut distances = [0.0; 2];
        let mut ambiguous = [0u8; 2];
        assert!(compute_batch_nearest_indices_with_ties(
            &queries,
            &references,
            &mut indices,
            &mut distances,
            &mut ambiguous
        )
        .is_some());
        assert_eq!(ambiguous, [1, 0]);
        assert_eq!(indices[1], 2);

        let refs: Vec<f64> = (-3..=3)
            .flat_map(|x| {
                (-3..=3).flat_map(move |y| {
                    [-1.0, 0.0, 1.0]
                        .into_iter()
                        .flat_map(move |z| [x as f64, y as f64, z])
                })
            })
            .collect();
        let queries: Vec<f64> = (-5..=5)
            .flat_map(|x| (-5..=5).flat_map(move |y| [x as f64 / 2.0, y as f64 / 2.0, 0.5]))
            .collect();
        let mut indices = vec![0; queries.len() / 3];
        let mut distances = vec![0.0; indices.len()];
        let mut flags = vec![0; indices.len()];
        assert!(compute_batch_nearest_indices_with_ties(
            &queries,
            &refs,
            &mut indices,
            &mut distances,
            &mut flags
        )
        .is_some());
        for (i, q) in queries.as_chunks::<3>().0.iter().enumerate() {
            let mut ds: Vec<f64> = refs
                .as_chunks::<3>()
                .0
                .iter()
                .map(|p| {
                    ((q[0] - p[0]).powi(2) + (q[1] - p[1]).powi(2) + (q[2] - p[2]).powi(2)).sqrt()
                })
                .collect();
            ds.sort_by(|a, b| a.total_cmp(b));
            assert!((distances[i] - ds[0]).abs() < 1e-12);
            assert_eq!(flags[i], u8::from(ds[1] - ds[0] <= 1e-12 * (1.0 + ds[0])));
        }
    }

    #[test]
    fn nearest_with_ties_abi_rejects_bad_inputs_and_flags_near_ties() {
        let query = [0.0, 0.0, 0.0];
        let refs = [1.0, 0.0, 0.0, -1.0 - 1e-13, 0.0, 0.0];
        let mut index = [0usize];
        let mut distance = [0.0];
        let mut flag = [0u8];
        let rc = unsafe {
            s2c_rust_batch_nearest_with_ties(
                query.as_ptr(),
                3,
                refs.as_ptr(),
                6,
                index.as_mut_ptr(),
                distance.as_mut_ptr(),
                flag.as_mut_ptr(),
            )
        };
        assert_eq!(rc, 0);
        assert_eq!(index, [0]);
        assert_eq!(flag, [1]);
        let invalid = unsafe {
            s2c_rust_batch_nearest_with_ties(
                query.as_ptr(),
                2,
                refs.as_ptr(),
                6,
                index.as_mut_ptr(),
                distance.as_mut_ptr(),
                flag.as_mut_ptr(),
            )
        };
        assert_eq!(invalid, -1);
        let null = unsafe {
            s2c_rust_batch_nearest_with_ties(
                query.as_ptr(),
                3,
                refs.as_ptr(),
                6,
                index.as_mut_ptr(),
                distance.as_mut_ptr(),
                std::ptr::null_mut(),
            )
        };
        assert_eq!(null, -1);
    }

    #[test]
    fn batch_nearest_indices_c_abi_returns_exact_indices_and_distances() {
        let queries = [0.0, 0.0, 1.0, 10.0, 2.0, 0.0, 5.0, 0.0, 0.0];
        let references = [
            0.0, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 10.0, 0.0, -10.0, 0.0, 0.0,
        ];
        let mut indices = [usize::MAX; 3];
        let mut distances = [f64::NAN; 3];
        let rc = unsafe {
            s2c_rust_batch_nearest_indices(
                queries.as_ptr(),
                queries.len() as c_int,
                references.as_ptr(),
                references.len() as c_int,
                indices.as_mut_ptr(),
                distances.as_mut_ptr(),
            )
        };
        assert_eq!(rc, 0);
        assert_eq!(indices, [0, 1, 0]);
        assert_eq!(distances, [1.0, 2.0, 5.0]);

        let query = [5.0, 0.0, 0.0];
        let references = [0.0, 0.0, 0.0, 10.0, 0.0, 0.0];
        let mut index = [usize::MAX; 1];
        let mut distance = [f64::NAN; 1];
        let rc = unsafe {
            s2c_rust_batch_nearest_indices(
                query.as_ptr(),
                query.len() as c_int,
                references.as_ptr(),
                references.len() as c_int,
                index.as_mut_ptr(),
                distance.as_mut_ptr(),
            )
        };
        assert_eq!(rc, 0);
        assert_eq!(index, [0]);
        assert_eq!(distance, [5.0]);
    }

    #[test]
    fn sensor_ray_voxels_c_abi_keeps_unique_voxels_in_ray_order() {
        let points = [0.0f32, 0.0, 4.0];
        let origin = [0.0f32, 0.0, -4.0];
        let mut output = [0; 6000];
        let mut counts = [0usize; 1];
        let rc = unsafe {
            s2c_rust_sensor_ray_voxels(
                points.as_ptr(),
                1,
                origin.as_ptr(),
                1.0,
                1.0,
                output.as_mut_ptr(),
                output.len() as c_int,
                counts.as_mut_ptr(),
            )
        };
        assert_eq!(rc, 0);
        assert_eq!(counts, [6]);
        assert_eq!(
            &output[..18],
            &[0, 0, -3, 0, 0, -2, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 0, 2]
        );
    }

    #[test]
    fn sensor_ray_voxels_c_abi_rejects_clipped_rays_and_short_buffers() {
        let points = [0.0f32, 0.0, 2000.0];
        let origin = [0.0f32, 0.0, 0.0];
        let mut output = vec![0; 6000];
        let mut counts = [0usize; 1];
        let rc = unsafe {
            s2c_rust_sensor_ray_voxels(
                points.as_ptr(),
                1,
                origin.as_ptr(),
                1.0,
                1.0,
                output.as_mut_ptr(),
                output.len() as c_int,
                counts.as_mut_ptr(),
            )
        };
        assert_eq!(rc, -2);
        let rc = unsafe {
            s2c_rust_sensor_ray_voxels(
                points.as_ptr(),
                1,
                origin.as_ptr(),
                1.0,
                1.0,
                output.as_mut_ptr(),
                3,
                counts.as_mut_ptr(),
            )
        };
        assert_eq!(rc, -1);

        let origin = [2_200_000_000.0f32, 0.0, 0.0];
        let points = [2_200_000_512.0f32, 0.0, 0.0];
        let rc = unsafe {
            s2c_rust_sensor_ray_voxels(
                points.as_ptr(),
                1,
                origin.as_ptr(),
                1.0,
                1.0,
                output.as_mut_ptr(),
                output.len() as c_int,
                counts.as_mut_ptr(),
            )
        };
        assert_eq!(rc, -3);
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

    #[test]
    fn test_point_segment_distances_2d_exact_and_validated() {
        let points = [1.0, 0.0, 3.0, 4.0, 10.0, 0.0];
        let segments = [
            0.0, 0.0, 2.0, 0.0, // First query projects onto this segment.
            3.0, 4.0, 3.0, 4.0, // Degenerate segment is treated as a point.
            9.0, 0.0, 9.0, 3.0,
        ];
        let distances = point_segment_distances_2d(&points, &segments).unwrap();
        assert!((distances[0] - 0.0).abs() < 1e-12);
        assert!((distances[1] - 0.0).abs() < 1e-12);
        assert!((distances[2] - 1.0).abs() < 1e-12);
        assert!(point_segment_distances_2d(&points[..5], &segments).is_none());
        assert!(point_segment_distances_2d(&points, &segments[..11]).is_none());
    }

    #[test]
    fn test_point_segment_distances_2d_parallel_chunks_match_single_worker() {
        let points: Vec<f64> = (0..512)
            .flat_map(|index| {
                let x = index as f64 * 0.125;
                [x, (index % 17) as f64 * -0.25]
            })
            .collect();
        let segments: Vec<f64> = (0..128)
            .flat_map(|index| {
                let x = index as f64 * 0.5;
                [x, -2.0, x + 0.25, 3.0]
            })
            .collect();
        let queries = points.as_chunks::<2>().0;
        let lines = segments.as_chunks::<4>().0;
        let serial = point_segment_distances_2d_with_workers(queries, lines, 1).unwrap();
        let parallel = point_segment_distances_2d_with_workers(queries, lines, 4).unwrap();
        assert_eq!(parallel, serial);
    }

    #[test]
    fn test_section_segments_matches_plane_edge_and_coplanar_rules() {
        let vertices = [
            0.0, 0.0, -1.0, 2.0, 0.0, 1.0, 0.0, 2.0, 1.0, // crossing
            0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, // coplanar
            2.0, 0.0, -1.0, 2.0, 1.0, 1.0,
        ];
        let faces = [0, 1, 2, 3, 4, 5, 1, 6, 7];
        let (segments, coplanar, ambiguous) =
            section_segments(&vertices, &faces, [0.0; 3], [0.0, 0.0, 1.0], 1e-9).unwrap();
        assert_eq!(segments.len(), 12);
        assert_eq!(coplanar, 1);
        assert_eq!(ambiguous, 0);
        assert!(section_segments(&vertices, &[0, 1], [0.0; 3], [0.0, 0.0, 1.0], 1e-9).is_none());
    }

    #[test]
    fn projected_polygon_clipping_bounds_uv_and_preserves_positive_depth() {
        let uv = [-0.4, 0.2, 0.6, 0.1, 0.7, 0.9, -0.1, 0.8];
        let depths = [2.0, 4.0, 6.0, 3.0];
        let counts = [4];
        let mut out_uv = [0.0; 16];
        let mut out_depths = [0.0; 8];
        let mut out_counts = [0];
        let result = unsafe {
            s2c_rust_clip_polygons_to_image(
                uv.as_ptr(),
                depths.as_ptr(),
                counts.as_ptr(),
                1,
                out_uv.as_mut_ptr(),
                out_depths.as_mut_ptr(),
                out_counts.as_mut_ptr(),
            )
        };
        assert_eq!(result, 0);
        assert!(out_counts[0] >= 3 && out_counts[0] <= 8);
        for index in 0..out_counts[0] as usize {
            assert!((0.0..=1.0).contains(&out_uv[index * 2]));
            assert!((0.0..=1.0).contains(&out_uv[index * 2 + 1]));
            assert!(out_depths[index].is_finite() && out_depths[index] > 0.0);
        }
        let invalid_counts = [5];
        assert_eq!(
            unsafe {
                s2c_rust_clip_polygons_to_image(
                    uv.as_ptr(),
                    depths.as_ptr(),
                    invalid_counts.as_ptr(),
                    1,
                    out_uv.as_mut_ptr(),
                    out_depths.as_mut_ptr(),
                    out_counts.as_mut_ptr(),
                )
            },
            -1
        );
    }

    #[test]
    fn test_point_triangle_distances_match_regions_and_degeneracy() {
        let points = [
            0.5, 0.5, 3.0, 2.0, 2.0, 0.0, -1.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0,
        ];
        let triangles = [
            0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 2.0,
            0.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 2.0,
            0.0, 0.0, 1e-9, 0.0, 0.0, 0.0, 1e-9, 0.0, 0.0, 0.0, 1e-9,
        ];
        let distances = point_triangle_distances(&points, &triangles).unwrap();
        assert!((distances[0] - 3.0).abs() < 1e-12);
        assert!((distances[1] - 2.0_f64.sqrt()).abs() < 1e-12);
        assert!((distances[2] - 1.0).abs() < 1e-12);
        assert!((distances[3] - 1.0).abs() < 1e-12);
        assert!((distances[4] - 1e-9 / 3.0_f64.sqrt()).abs() < 1e-20);
        assert!(point_triangle_distances(&points[..12], &triangles).is_none());
    }

    #[test]
    fn test_point_triangle_sensitivity_mask_matches_distance_threshold() {
        let points = [0.2, 0.2, 1.0, 0.8, 0.4e-9, 1e-12, 0.5, 0.5, 1.0];
        let triangles = [
            0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 1e-9,
            0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 2.0, 0.0, 0.0,
        ];
        let (distances, sensitive) =
            point_triangle_distances_with_sensitivity(&points, &triangles).unwrap();
        assert_eq!(
            distances,
            point_triangle_distances(&points, &triangles).unwrap()
        );
        assert_eq!(sensitive, [0, 1, 1]);
    }
}
