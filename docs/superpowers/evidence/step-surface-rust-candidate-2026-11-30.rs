use std::{
    os::raw::{c_double, c_int},
    slice,
};
#[no_mangle]
pub unsafe extern "C" fn s2c_step_face_pair_deviations(
    src: *const c_double,
    src_values: c_int,
    src_offsets: *const c_int,
    src_faces: c_int,
    imp: *const c_double,
    imp_values: c_int,
    imp_offsets: *const c_int,
    imp_faces: c_int,
    pair_import: *const c_int,
    pair_source: *const c_int,
    pair_count: c_int,
    out: *mut c_double,
) -> c_int {
    if src.is_null()
        || src_offsets.is_null()
        || imp.is_null()
        || imp_offsets.is_null()
        || pair_import.is_null()
        || pair_source.is_null()
        || out.is_null()
        || src_values < 3
        || imp_values < 3
        || src_values % 3 != 0
        || imp_values % 3 != 0
        || src_faces <= 0
        || imp_faces <= 0
        || pair_count < 0
    {
        return -1;
    }
    let s = unsafe { slice::from_raw_parts(src, src_values as usize) };
    let so = unsafe { slice::from_raw_parts(src_offsets, src_faces as usize + 1) };
    let p = unsafe { slice::from_raw_parts(imp, imp_values as usize) };
    let po = unsafe { slice::from_raw_parts(imp_offsets, imp_faces as usize + 1) };
    let pi = unsafe { slice::from_raw_parts(pair_import, pair_count as usize) };
    let ps = unsafe { slice::from_raw_parts(pair_source, pair_count as usize) };
    let result = unsafe { slice::from_raw_parts_mut(out, pair_count as usize) };
    if so[0] != 0
        || po[0] != 0
        || so[src_faces as usize] as usize * 3 != s.len()
        || po[imp_faces as usize] as usize * 3 != p.len()
    {
        return -1;
    }
    for face in 0..src_faces as usize {
        if so[face] < 0 || so[face + 1] <= so[face] {
            return -1;
        }
    }
    for face in 0..imp_faces as usize {
        if po[face] < 0 || po[face + 1] <= po[face] {
            return -1;
        }
    }
    for k in 0..pair_count as usize {
        let i = pi[k];
        let j = ps[k];
        if i < 0 || i >= imp_faces || j < 0 || j >= src_faces {
            return -1;
        }
        let ib = po[i as usize] as usize;
        let ie = po[i as usize + 1] as usize;
        let sb = so[j as usize] as usize;
        let se = so[j as usize + 1] as usize;
        if ie - ib != se - sb {
            return -1;
        }
        let mut max_d2 = 0.0_f64;
        for q in (ib..ie).step_by(3) {
            let mut min_d2 = f64::INFINITY;
            for r in (sb..se).step_by(3) {
                let dx = p[q] - s[r];
                let dy = p[q + 1] - s[r + 1];
                let dz = p[q + 2] - s[r + 2];
                let d2 = dx * dx + dy * dy + dz * dz;
                if d2 < min_d2 {
                    min_d2 = d2;
                }
            }
            if min_d2 > max_d2 {
                max_d2 = min_d2;
            }
        }
        result[k] = max_d2.sqrt();
    }
    0
}
