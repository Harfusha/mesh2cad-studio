use std::collections::HashMap;
use std::ops::{Add, Div, Mul, Sub};
use std::os::raw::c_int;

pub(crate) trait VoxelFloat:
    Copy + Into<f64> + Add<Output = Self> + Sub<Output = Self> + Mul<Output = Self> + Div<Output = Self>
{
    fn from_count(count: usize) -> Self;
    fn initial_mean(value: Self) -> Self;
}

impl VoxelFloat for f32 {
    fn from_count(count: usize) -> Self {
        count as f32
    }

    fn initial_mean(value: Self) -> Self {
        value
    }
}

impl VoxelFloat for f64 {
    fn from_count(count: usize) -> Self {
        count as f64
    }

    fn initial_mean(value: Self) -> Self {
        // Match the Python update from a positive zero initial mean.
        if value == 0.0 {
            0.0
        } else {
            value
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct VoxelAggregate<T> {
    pub(crate) coord: [i32; 3],
    pub(crate) mean: [T; 3],
    pub(crate) m2: f64,
    pub(crate) count: usize,
}

pub(crate) fn accumulate_voxel_welford<T: VoxelFloat>(
    points: &[T],
    coords: &[i32],
) -> Option<Vec<VoxelAggregate<T>>> {
    if points.is_empty()
        || !points.len().is_multiple_of(3)
        || coords.len() != points.len()
        || points.iter().any(|&point| !point.into().is_finite())
    {
        return None;
    }

    let point_count = points.len() / 3;
    let mut groups: Vec<VoxelAggregate<T>> = Vec::new();
    let mut indices = HashMap::<[i32; 3], usize>::new();
    groups.try_reserve_exact(point_count).ok()?;
    indices.try_reserve(point_count).ok()?;

    for (index, point) in points.as_chunks::<3>().0.iter().enumerate() {
        let coord = [
            coords[index * 3],
            coords[index * 3 + 1],
            coords[index * 3 + 2],
        ];
        if let Some(&group_index) = indices.get(&coord) {
            let group = &mut groups[group_index];
            group.count += 1;
            update_mean_and_m2(&mut group.mean, &mut group.m2, point, group.count);
        } else {
            indices.insert(coord, groups.len());
            groups.push(VoxelAggregate {
                coord,
                mean: point.map(T::initial_mean),
                m2: 0.0,
                count: 1,
            });
        }
    }
    Some(groups)
}

fn update_mean_and_m2<T: VoxelFloat>(
    mean: &mut [T; 3],
    m2: &mut f64,
    point: &[T; 3],
    count: usize,
) {
    let delta = [point[0] - mean[0], point[1] - mean[1], point[2] - mean[2]];
    let weight = T::from_count(count);
    for axis in 0..3 {
        mean[axis] = mean[axis] + delta[axis] / weight;
    }
    if count > 1 {
        let delta2 = [point[0] - mean[0], point[1] - mean[1], point[2] - mean[2]];
        let dot = delta[0] * delta2[0] + delta[1] * delta2[1] + delta[2] * delta2[2];
        *m2 += dot.into();
    }
}

/// Accumulate per-voxel measured positions with sequential Welford updates.
///
/// # Safety
/// Input arrays must be valid and aligned; output arrays must be writable and
/// non-overlapping with inputs and each other for their specified lengths.
#[allow(clippy::too_many_arguments)]
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_voxel_welford(
    points: *const f32,
    points_len: usize,
    coords: *const i32,
    coords_len: usize,
    out_coords: *mut i32,
    out_means: *mut f32,
    out_m2: *mut f64,
    out_counts: *mut usize,
    output_capacity: usize,
    out_count: *mut usize,
) -> c_int {
    unsafe {
        voxel_welford_ffi(
            points,
            points_len,
            coords,
            coords_len,
            out_coords,
            out_means,
            out_m2,
            out_counts,
            output_capacity,
            out_count,
        )
    }
}

/// Accumulate per-voxel measured positions using float64 inputs and sequential Welford updates.
///
/// # Safety
/// Input arrays must be valid and aligned; output arrays must be writable and
/// non-overlapping with inputs and each other for their specified lengths.
#[allow(clippy::too_many_arguments)]
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_voxel_welford_f64(
    points: *const f64,
    points_len: usize,
    coords: *const i32,
    coords_len: usize,
    out_coords: *mut i32,
    out_means: *mut f64,
    out_m2: *mut f64,
    out_counts: *mut usize,
    output_capacity: usize,
    out_count: *mut usize,
) -> c_int {
    unsafe {
        voxel_welford_ffi(
            points,
            points_len,
            coords,
            coords_len,
            out_coords,
            out_means,
            out_m2,
            out_counts,
            output_capacity,
            out_count,
        )
    }
}

#[allow(clippy::too_many_arguments)]
unsafe fn voxel_welford_ffi<T: VoxelFloat>(
    points: *const T,
    points_len: usize,
    coords: *const i32,
    coords_len: usize,
    out_coords: *mut i32,
    out_means: *mut T,
    out_m2: *mut f64,
    out_counts: *mut usize,
    output_capacity: usize,
    out_count: *mut usize,
) -> c_int {
    if points.is_null()
        || coords.is_null()
        || out_coords.is_null()
        || out_means.is_null()
        || out_m2.is_null()
        || out_counts.is_null()
        || out_count.is_null()
        || !(points as usize).is_multiple_of(std::mem::align_of::<T>())
        || !(coords as usize).is_multiple_of(std::mem::align_of::<i32>())
        || !(out_coords as usize).is_multiple_of(std::mem::align_of::<i32>())
        || !(out_means as usize).is_multiple_of(std::mem::align_of::<T>())
        || !(out_m2 as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !(out_counts as usize).is_multiple_of(std::mem::align_of::<usize>())
        || !(out_count as usize).is_multiple_of(std::mem::align_of::<usize>())
        || points_len == 0
        || !points_len.is_multiple_of(3)
        || coords_len != points_len
        || points_len / 3 > 1_000_000
        || output_capacity != points_len / 3
    {
        return -1;
    }
    let Some(output_xyz_len) = output_capacity.checked_mul(3) else {
        return -1;
    };

    let points = unsafe { std::slice::from_raw_parts(points, points_len) };
    let coords = unsafe { std::slice::from_raw_parts(coords, coords_len) };
    let Some(groups) = accumulate_voxel_welford(points, coords) else {
        return -1;
    };
    let out_coords = unsafe { std::slice::from_raw_parts_mut(out_coords, output_xyz_len) };
    let out_means = unsafe { std::slice::from_raw_parts_mut(out_means, output_xyz_len) };
    let out_m2 = unsafe { std::slice::from_raw_parts_mut(out_m2, output_capacity) };
    let out_counts = unsafe { std::slice::from_raw_parts_mut(out_counts, output_capacity) };

    for (index, group) in groups.iter().enumerate() {
        out_coords[index * 3..index * 3 + 3].copy_from_slice(&group.coord);
        out_means[index * 3..index * 3 + 3].copy_from_slice(&group.mean);
        out_m2[index] = group.m2;
        out_counts[index] = group.count;
    }
    unsafe { out_count.write(groups.len()) };
    0
}

/// Continue measured float64 voxel accumulation using compact group indices.
/// Each statistics row contains the centroid, Welford M2, and sensor variance.
///
/// # Safety
/// All buffers must be valid and aligned for the indicated lengths. Output buffers
/// must be writable and must not overlap with inputs or with each other.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_voxel_welford_update_f64(
    points: *const f64,
    groups: *const usize,
    point_count: usize,
    statistics: *mut f64,
    counts: *mut usize,
    group_count: usize,
) -> c_int {
    if points.is_null()
        || groups.is_null()
        || statistics.is_null()
        || counts.is_null()
        || !(points as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !(statistics as usize).is_multiple_of(std::mem::align_of::<f64>())
        || !(groups as usize).is_multiple_of(std::mem::align_of::<usize>())
        || !(counts as usize).is_multiple_of(std::mem::align_of::<usize>())
        || point_count == 0
        || point_count > 1_000_000
        || group_count == 0
        || group_count > point_count
    {
        return -1;
    }

    let points = unsafe { std::slice::from_raw_parts(points, point_count * 3) };
    let groups = unsafe { std::slice::from_raw_parts(groups, point_count) };
    let statistics = unsafe { std::slice::from_raw_parts_mut(statistics, group_count * 5) };
    let counts = unsafe { std::slice::from_raw_parts_mut(counts, group_count) };
    if points.iter().any(|value| !value.is_finite())
        || statistics.iter().any(|value| !value.is_finite())
        || groups.iter().any(|&group| group >= group_count)
        || counts.iter().any(|&count| count > usize::MAX - point_count)
    {
        return -1;
    }

    let statistics = statistics.as_chunks_mut::<5>().0;
    for (point, &group) in points.as_chunks::<3>().0.iter().zip(groups) {
        counts[group] += 1;
        let count = counts[group];
        let [x, y, z, m2, sensor_variance] = &mut statistics[group];
        let mut mean = [*x, *y, *z];
        update_mean_and_m2(&mut mean, m2, point, count);
        [*x, *y, *z] = mean;
        *sensor_variance += (0.0 - *sensor_variance) / (count as f64);
    }
    0
}

#[cfg(test)]
mod tests {
    use super::accumulate_voxel_welford;

    #[test]
    fn welford_accumulation_preserves_first_seen_voxel_order() {
        let points = [
            1.0_f32, 2.0, 3.0, 3.0, 2.0, 3.0, 10.0, 0.0, 1.0, 5.0, 2.0, 3.0,
        ];
        let coords = [2_i32, 0, 0, 2, 0, 0, 1, 0, 0, 2, 0, 0];

        let groups = accumulate_voxel_welford(&points, &coords).unwrap();

        assert_eq!(groups.len(), 2);
        assert_eq!(groups[0].coord, [2, 0, 0]);
        assert_eq!(groups[0].count, 3);
        assert_eq!(groups[0].mean, [3.0, 2.0, 3.0]);
        assert_eq!(groups[0].m2, 8.0);
        assert_eq!(groups[1].coord, [1, 0, 0]);
        assert_eq!(groups[1].count, 1);
        assert_eq!(groups[1].mean, [10.0, 0.0, 1.0]);
        assert_eq!(groups[1].m2, 0.0);
    }

    #[test]
    fn welford_accumulation_rejects_bad_arrays_and_nonfinite_points() {
        assert!(accumulate_voxel_welford(&[1.0, 2.0], &[0, 0, 0]).is_none());
        assert!(accumulate_voxel_welford(&[f32::NAN, 0.0, 0.0], &[0, 0, 0]).is_none());
        assert!(accumulate_voxel_welford::<f32>(&[], &[]).is_none());
    }

    #[test]
    fn f64_welford_retains_submillimeter_offsets_and_positive_zero() {
        let start = [249999.0_f64, -0.0, 0.0];
        let end = [249999.125_f64, -0.0, 0.0];
        let mut points = start.repeat(9000);
        points.extend(end.repeat(9000));
        let coords = [124999, 0, 0].repeat(18000);

        let groups = accumulate_voxel_welford(&points, &coords).unwrap();
        assert_eq!(groups.len(), 1);
        assert_eq!(groups[0].count, 18000);
        assert!((groups[0].mean[0] - 249999.0625).abs() < 1e-8);
        assert_eq!(groups[0].mean[1].to_bits(), 0.0_f64.to_bits());
    }

    #[test]
    fn indexed_update_continues_centroids_and_sensor_variance() {
        let points = [3.0_f64, 0.0, 0.0, 8.0, 0.0, 0.0, 5.0, 0.0, 0.0];
        let groups = [0_usize, 1, 0];
        let mut stats = [1.0_f64, 0.0, 0.0, 0.0, 0.75, 0.0, 0.0, 0.0, 0.0, 0.0];
        let mut counts = [1_usize, 0];
        let status = unsafe {
            super::s2c_rust_voxel_welford_update_f64(
                points.as_ptr(),
                groups.as_ptr(),
                groups.len(),
                stats.as_mut_ptr(),
                counts.as_mut_ptr(),
                counts.len(),
            )
        };
        assert_eq!(status, 0);
        assert_eq!(counts, [3, 1]);
        assert_eq!(stats, [3.0, 0.0, 0.0, 8.0, 0.25, 8.0, 0.0, 0.0, 0.0, 0.0]);
    }

    #[test]
    fn indexed_update_rejects_bad_group_without_changing_buffers() {
        let points = [1.0_f64, 2.0, 3.0, 4.0, 5.0, 6.0];
        let groups = [0_usize, 2];
        let mut stats = [0.0_f64; 10];
        let mut counts = [0_usize; 2];
        let status = unsafe {
            super::s2c_rust_voxel_welford_update_f64(
                points.as_ptr(),
                groups.as_ptr(),
                groups.len(),
                stats.as_mut_ptr(),
                counts.as_mut_ptr(),
                counts.len(),
            )
        };
        assert_eq!(status, -1);
        assert_eq!(counts, [0; 2]);
        assert_eq!(stats, [0.0; 10]);
    }

    #[test]
    fn ffi_rejects_output_capacity_larger_than_the_input_bound() {
        let points = [1.0_f32, 2.0, 3.0];
        let coords = [0_i32, 0, 0];
        let mut out_coords = [0_i32; 6];
        let mut out_means = [0.0_f32; 6];
        let mut out_m2 = [0.0_f64; 2];
        let mut out_counts = [0_usize; 2];
        let mut out_count = 0_usize;
        let status = unsafe {
            super::s2c_rust_voxel_welford(
                points.as_ptr(),
                points.len(),
                coords.as_ptr(),
                coords.len(),
                out_coords.as_mut_ptr(),
                out_means.as_mut_ptr(),
                out_m2.as_mut_ptr(),
                out_counts.as_mut_ptr(),
                2,
                &mut out_count,
            )
        };

        assert_eq!(status, -1);
    }
}
