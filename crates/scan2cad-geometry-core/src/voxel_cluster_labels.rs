const MAX_ROWS: usize = 1_000_000;

fn output_overlaps_input(
    input: *const i64,
    input_len: usize,
    output: *mut i64,
    output_len: usize,
) -> bool {
    let Some(input_bytes) = input_len.checked_mul(std::mem::size_of::<i64>()) else {
        return true;
    };
    let Some(output_bytes) = output_len.checked_mul(std::mem::size_of::<i64>()) else {
        return true;
    };
    let Some(input_end) = (input as usize).checked_add(input_bytes) else {
        return true;
    };
    let Some(output_end) = (output as usize).checked_add(output_bytes) else {
        return true;
    };
    (input as usize) < output_end && (output as usize) < input_end
}

/// Assign NumPy-compatible lexicographic unique-row labels to Nx4 signed keys.
///
/// # Safety
/// Pointers must refer to valid arrays of their declared lengths. The output
/// must not overlap the input.
#[no_mangle]
pub unsafe extern "C" fn s2c_rust_voxel_cluster_labels(
    keys: *const i64,
    key_len: usize,
    labels: *mut i64,
    label_len: usize,
) -> i64 {
    if keys.is_null()
        || labels.is_null()
        || !(keys as usize).is_multiple_of(std::mem::align_of::<i64>())
        || !(labels as usize).is_multiple_of(std::mem::align_of::<i64>())
        || key_len == 0
        || !key_len.is_multiple_of(4)
        || label_len != key_len / 4
        || label_len > MAX_ROWS
        || output_overlaps_input(keys, key_len, labels, label_len)
    {
        return -1;
    }

    let keys = unsafe { std::slice::from_raw_parts(keys, key_len) };
    let mut order = Vec::new();
    if order.try_reserve_exact(label_len).is_err() {
        return -1;
    }
    order.extend(0..label_len);
    order.sort_unstable_by_key(|&row| {
        let start = row * 4;
        [
            keys[start],
            keys[start + 1],
            keys[start + 2],
            keys[start + 3],
        ]
    });

    let labels = unsafe { std::slice::from_raw_parts_mut(labels, label_len) };
    let mut group = 0_i64;
    let mut previous = None;
    for row in order {
        let start = row * 4;
        let key = [
            keys[start],
            keys[start + 1],
            keys[start + 2],
            keys[start + 3],
        ];
        if previous.is_some_and(|last| last != key) {
            group += 1;
        }
        labels[row] = group;
        previous = Some(key);
    }
    group + 1
}

#[cfg(test)]
mod tests {
    use super::s2c_rust_voxel_cluster_labels;

    #[test]
    fn labels_match_lexicographic_unique_rows_for_signed_extremes_and_duplicates() {
        let keys = [
            1,
            0,
            0,
            -1,
            i64::MAX,
            0,
            0,
            0,
            -1,
            2,
            0,
            i64::MIN,
            1,
            0,
            0,
            -1,
            -1,
            2,
            0,
            i64::MIN,
        ];
        let mut labels = [-1; 5];
        let count = unsafe {
            s2c_rust_voxel_cluster_labels(
                keys.as_ptr(),
                keys.len(),
                labels.as_mut_ptr(),
                labels.len(),
            )
        };
        assert_eq!(count, 3);
        assert_eq!(labels, [1, 2, 0, 1, 0]);
    }

    #[test]
    fn ffi_rejects_bad_shapes_null_and_overlapping_buffers() {
        let keys = [0_i64; 8];
        let mut labels = [9_i64; 2];
        unsafe {
            assert_eq!(
                s2c_rust_voxel_cluster_labels(keys.as_ptr(), 7, labels.as_mut_ptr(), 2),
                -1
            );
            assert_eq!(
                s2c_rust_voxel_cluster_labels(keys.as_ptr(), 8, labels.as_mut_ptr(), 1),
                -1
            );
            assert_eq!(
                s2c_rust_voxel_cluster_labels(std::ptr::null(), 8, labels.as_mut_ptr(), 2),
                -1
            );
            assert_eq!(
                s2c_rust_voxel_cluster_labels(keys.as_ptr(), 8, std::ptr::null_mut(), 2),
                -1
            );
            assert_eq!(
                s2c_rust_voxel_cluster_labels(keys.as_ptr(), 8, keys.as_ptr() as *mut i64, 2),
                -1
            );
        }
        assert_eq!(labels, [9; 2]);
    }
}
