// Prevents additional console window on Windows in release
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::process::{Child, Command};
use std::sync::Mutex;
use tauri::Manager;

struct BackendState {
    process: Mutex<Option<Child>>,
    port: u16,
    token: String,
}

fn generate_token() -> String {
    use std::time::{SystemTime, UNIX_EPOCH};
    let now = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    format!("s2c-{:x}", now)
}

fn main() {
    let port = 8765;
    let token = generate_token();

    tauri::Builder::default()
        .manage(BackendState {
            process: Mutex::new(None),
            port,
            token: token.clone(),
        })
        .setup(move |app| {
            let window = app.get_window("main").unwrap();
            
            // In release mode, spawn frozen CadQuery/FastAPI backend sidecar
            #[cfg(not(debug_assertions))]
            {
                let sidecar = Command::new("Scan2CAD_Studio.exe")
                    .args(&["--port", &port.to_string(), "--token", &token])
                    .spawn();
                if let Ok(child) = sidecar {
                    let state = app.state::<BackendState>();
                    *state.process.lock().unwrap() = Some(child);
                }
            }

            #[cfg(debug_assertions)]
            window.open_devtools();

            Ok(())
        })
        .on_window_event(|event| {
            if let tauri::WindowEvent::Destroyed = event.event() {
                let state = event.window().state::<BackendState>();
                if let Ok(mut guard) = state.process.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Scan2CAD Studio desktop application");
}
