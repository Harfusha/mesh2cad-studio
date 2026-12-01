use std::collections::HashMap;

// Benchmark-only ABI; callers provide valid, non-overlapping arrays.
#[no_mangle]
pub unsafe extern "C" fn edge_groups(faces: *const i64, n: usize, output: *mut i64) -> usize {
    let faces = std::slice::from_raw_parts(faces, n * 3);
    let mut lookup = HashMap::<(i64, i64), usize>::with_capacity(n * 3);
    let mut rows = Vec::<[i64; 5]>::with_capacity(n * 3);
    for (face_index, face) in faces.chunks_exact(3).enumerate() {
        for (a, b) in [(0, 1), (1, 2), (2, 0)] {
            let key = (face[a].min(face[b]), face[a].max(face[b]));
            if let Some(&index) = lookup.get(&key) {
                let row = &mut rows[index];
                if row[4] == 1 { row[3] = face_index as i64; }
                row[4] += 1;
            } else {
                lookup.insert(key, rows.len());
                rows.push([key.0, key.1, face_index as i64, -1, 1]);
            }
        }
    }
    std::ptr::copy_nonoverlapping(rows.as_ptr().cast::<i64>(), output, rows.len() * 5);
    rows.len()
}
