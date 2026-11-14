fn main() {
    if std::env::var("TAURI_CONFIG").is_err() {
        std::env::set_var(
            "TAURI_CONFIG",
            r#"{"tauri":{"bundle":{"resources":{"resources/sidecar-manifest.json":"sidecar-manifest.json"}}}}"#,
        );
    }
    tauri_build::build();
}
