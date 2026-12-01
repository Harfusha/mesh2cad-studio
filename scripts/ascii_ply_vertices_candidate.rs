//! Experimental ASCII PLY floating-token syntax validator.

fn is_float(token: &[u8]) -> bool {
    let mut i = 0;
    if matches!(token.first(), Some(b'+' | b'-')) { i += 1; }
    let start = i;
    while i < token.len() && token[i].is_ascii_digit() { i += 1; }
    let mut digits = i - start;
    if token.get(i) == Some(&b'.') {
        i += 1;
        let start = i;
        while i < token.len() && token[i].is_ascii_digit() { i += 1; }
        digits += i - start;
    }
    if digits == 0 { return false; }
    if matches!(token.get(i), Some(b'e' | b'E')) {
        i += 1;
        if matches!(token.get(i), Some(b'+' | b'-')) { i += 1; }
        let start = i;
        while i < token.len() && token[i].is_ascii_digit() { i += 1; }
        if i == start { return false; }
    }
    i == token.len()
}

fn validate(bytes: &[u8], expected: usize, columns: usize) -> bool {
    let mut rows = 0;
    for line in bytes.split_inclusive(|&byte| byte == b'\n') {
        if line.len() > 2048 { return false; }
        let mut count = 0;
        for field in line.split(|byte| matches!(*byte, b' ' | 9..=13)).filter(|field| !field.is_empty()) {
            if !is_float(field) { return false; }
            count += 1;
        }
        if count != columns { return false; }
        rows += 1;
    }
    rows == expected
}

#[no_mangle]
pub unsafe extern "C" fn s2c_ascii_ply_vertices_candidate(data: *const u8, len: usize, rows: usize, columns: usize) -> i32 {
    if data.is_null() || len > isize::MAX as usize { return 0; }
    i32::from(validate(std::slice::from_raw_parts(data, len), rows, columns))
}

#[cfg(test)]
mod tests {
    use super::{is_float, validate};
    #[test]
    fn canonical_and_invalid_tokens() {
        for token in [&b"1"[..], b"-1.", b"+.3", b"1e-3", b".2E+9"] { assert!(is_float(token)); }
        for token in [&b""[..], b"+", b".", b"1e", b"nan", b"1_2", b"1e-", b"1.2.3"] { assert!(!is_float(token)); }
        assert!(validate(b"1 2 3\n-1 .2 +3E4\n", 2, 3));
        assert!(!validate(b"1 2 3\n1 2\n", 2, 3));
    }
}
