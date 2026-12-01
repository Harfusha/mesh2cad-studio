//! Experimental bounded validator for canonical ASCII PLY triangle rows.

fn validate(bytes: &[u8], expected: usize, limit: u64) -> bool {
    let mut rows = 0usize;
    for line in bytes.split_inclusive(|&byte| byte == b'\n') {
        if line.len() > 2048 {
            return false;
        }
        let mut fields = line.split(|byte| matches!(*byte, b' ' | 9..=13)).filter(|field| !field.is_empty());
        if fields.next() != Some(&b"3"[..]) {
            return false;
        }
        for _ in 0..3 {
            let Some(field) = fields.next() else { return false; };
            if field.is_empty() || field.len() > 9 || !field.iter().all(u8::is_ascii_digit) {
                return false;
            }
            let value = field.iter().fold(0u64, |value, byte| value * 10 + u64::from(byte - b'0'));
            if value > limit {
                return false;
            }
        }
        if fields.next().is_some() {
            return false;
        }
        rows += 1;
    }
    rows == expected
}

#[no_mangle]
pub unsafe extern "C" fn s2c_ascii_ply_faces_candidate(data: *const u8, len: usize, rows: usize, limit: u64) -> i32 {
    if data.is_null() || len > isize::MAX as usize {
        return 0;
    }
    i32::from(validate(std::slice::from_raw_parts(data, len), rows, limit))
}

#[cfg(test)]
mod tests {
    use super::validate;
    #[test]
    fn canonical_and_fallback_cases() {
        assert!(validate(b"3 0 1 2\r\n3\t2 1 0", 2, 2));
        for input in [&b"3 0 1 3\n"[..], b"3 0 -1 2\n", b"03 0 1 2\n", b"3 0 1 2 extra\n", b"3 0 1 2\n\n"] {
            assert!(!validate(input, 1, 2));
        }
        assert!(!validate(b"3 0 1 2\n", 2, 2));
    }
}
