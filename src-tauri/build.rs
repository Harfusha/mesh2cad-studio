use std::path::PathBuf;
use std::process::Command;

fn find_lib_exe() -> Option<PathBuf> {
    if let Some(path) = std::env::var_os("VCToolsInstallDir") {
        let path = PathBuf::from(path).join("bin/Hostx64/x64/lib.exe");
        if path.is_file() {
            return Some(path);
        }
    }

    let vswhere = [
        PathBuf::from(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"),
        PathBuf::from(r"C:\Program Files\Microsoft Visual Studio\Installer\vswhere.exe"),
    ]
    .into_iter()
    .find(|path| path.is_file())?;
    let output = Command::new(vswhere)
        .args([
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ])
        .output()
        .ok()?;
    if !output.status.success() {
        return None;
    }

    let toolsets =
        PathBuf::from(String::from_utf8(output.stdout).ok()?.trim()).join("VC/Tools/MSVC");
    let mut versions = std::fs::read_dir(toolsets)
        .ok()?
        .flatten()
        .map(|entry| entry.path())
        .collect::<Vec<_>>();
    versions.sort();
    versions
        .into_iter()
        .rev()
        .map(|version| version.join("bin/Hostx64/x64/lib.exe"))
        .find(|path| path.is_file())
}

fn locked_windows_msvc_versions() -> Vec<String> {
    let manifest_dir = std::env::var_os("CARGO_MANIFEST_DIR")
        .map(PathBuf::from)
        .expect("CARGO_MANIFEST_DIR is required");
    let lock_path = manifest_dir.join("Cargo.lock");
    println!("cargo:rerun-if-changed={}", lock_path.display());
    std::fs::read_to_string(lock_path)
        .expect("Cargo.lock is required")
        .split("[[package]]")
        .filter(|package| {
            package
                .lines()
                .any(|line| line.trim() == "name = \"windows_x86_64_msvc\"")
        })
        .filter_map(|package| {
            package.lines().find_map(|line| {
                line.trim()
                    .strip_prefix("version = \"")
                    .and_then(|version| version.strip_suffix('\"'))
                    .map(str::to_owned)
            })
        })
        .collect()
}

fn sanitize_windows_lib() {
    if std::env::var("CARGO_CFG_TARGET_ENV").as_deref() != Ok("msvc") {
        return;
    }
    let cargo_home = std::env::var_os("CARGO_HOME")
        .map(PathBuf::from)
        .or_else(|| {
            std::env::var_os("USERPROFILE")
                .or_else(|| std::env::var_os("HOME"))
                .map(PathBuf::from)
                .map(|home| home.join(".cargo"))
        });
    let Some(registry_src) = cargo_home.map(|home| home.join("registry").join("src")) else {
        return;
    };
    if !registry_src.is_dir() {
        return;
    }
    let mut lib_exe = None;
    let out_dir = PathBuf::from(std::env::var_os("OUT_DIR").expect("OUT_DIR is required"));
    if let Ok(entries) = std::fs::read_dir(&registry_src) {
        for index_entry in entries.flatten() {
            let index_path = index_entry.path();
            if index_path.is_dir() {
                for version in locked_windows_msvc_versions() {
                    let crate_path = index_path.join(format!("windows_x86_64_msvc-{version}"));
                    let lib_dir = crate_path.join("lib");
                    let Ok(libraries) = std::fs::read_dir(&lib_dir) else {
                        continue;
                    };
                    for library in libraries.flatten().map(|entry| entry.path()) {
                        if library.extension().and_then(|ext| ext.to_str()) != Some("lib") {
                            continue;
                        }
                        let Ok(bytes) = std::fs::read(&library) else {
                            continue;
                        };
                        if !bytes.windows(11).any(|window| window == b"vertdll.dll") {
                            continue;
                        }

                        let sanitized_dir = out_dir
                            .join("sanitized-windows-libraries")
                            .join(version.replace('.', "_"));
                        std::fs::create_dir_all(&sanitized_dir)
                            .expect("failed to create isolated sanitized library directory");
                        let sanitized_library = sanitized_dir
                            .join(library.file_name().expect("library filename is required"));
                        std::fs::copy(&library, &sanitized_library)
                            .expect("failed to copy Windows import library for sanitization");
                        let tool = lib_exe.get_or_insert_with(|| {
                            find_lib_exe()
                                .expect("VC tools required to remove incompatible vertdll import")
                        });
                        let output = Command::new(&*tool)
                            .args([
                                "/REMOVE:vertdll.dll",
                                sanitized_library.to_str().unwrap_or_default(),
                            ])
                            .output()
                            .expect("failed to run VC library manager");
                        assert!(
                            output.status.success(),
                            "failed to remove vertdll import from {}: {}",
                            sanitized_library.display(),
                            String::from_utf8_lossy(&output.stderr)
                        );
                        let sanitized_bytes = std::fs::read(&sanitized_library)
                            .expect("failed to verify sanitized Windows import library");
                        assert!(
                            !sanitized_bytes
                                .windows(11)
                                .any(|window| window == b"vertdll.dll"),
                            "vertdll import remains in {}",
                            sanitized_library.display()
                        );
                        println!("cargo:rustc-link-search=native={}", sanitized_dir.display());
                        println!("cargo:rerun-if-changed={}", library.display());
                    }
                }
            }
        }
    }
}

fn main() {
    sanitize_windows_lib();
    println!("cargo:rustc-link-arg=/WHOLEARCHIVE:Synchronization.lib");
    tauri_build::build();
}
