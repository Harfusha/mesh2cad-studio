// Prevents additional console window on Windows in release
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use sha2::{Digest, Sha256};
use std::collections::VecDeque;
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{mpsc, Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};
use tauri::Manager;

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct SidecarManifest {
    schema_version: u32,
    sidecar: SidecarRecord,
}

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct SidecarRecord {
    file: String,
    size_bytes: u64,
    sha256: String,
}

struct BackendState {
    process: Arc<Mutex<Option<Child>>>,
    generation: Arc<AtomicU64>,
    token: String,
}

fn sidecar_port(stdout: impl Read + Send + 'static) -> mpsc::Receiver<u16> {
    let (ready_tx, ready_rx) = mpsc::sync_channel(1);
    thread::spawn(move || {
        let reader = BufReader::new(stdout);
        let mut sent_ready = false;
        for line in reader.lines() {
            let Ok(line) = line else { break };
            if sent_ready {
                // Drain sidecar output so its pipe cannot fill and block startup.
                continue;
            }
            let Ok(message) = serde_json::from_str::<serde_json::Value>(&line) else {
                continue;
            };
            if message.get("status").and_then(|value| value.as_str()) != Some("LISTEN_SOCKET_BOUND")
                || message
                    .get("listening_host")
                    .and_then(|value| value.as_str())
                    != Some("127.0.0.1")
            {
                continue;
            }
            let Some(port) = message
                .get("port")
                .and_then(|value| value.as_u64())
                .filter(|port| (1..=u16::MAX as u64).contains(port))
            else {
                continue;
            };
            if ready_tx.send(port as u16).is_err() {
                break;
            }
            sent_ready = true;
        }
    });
    ready_rx
}

fn verify_sidecar_integrity(manifest_path: &Path, sidecar_path: &Path) -> Result<(), String> {
    let manifest_text =
        fs::read_to_string(manifest_path).map_err(|_| "PAYLOAD_MANIFEST_NOT_FOUND".to_string())?;
    let manifest: SidecarManifest =
        serde_json::from_str(&manifest_text).map_err(|_| "PAYLOAD_MANIFEST_INVALID".to_string())?;
    if manifest.schema_version != 1
        || manifest.sidecar.file != "scan2cad-server.exe"
        || manifest.sidecar.size_bytes == 0
        || manifest.sidecar.sha256.len() != 64
        || !manifest
            .sidecar
            .sha256
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit())
    {
        return Err("PAYLOAD_MANIFEST_INVALID".to_string());
    }

    let metadata = fs::metadata(sidecar_path).map_err(|_| "SIDECAR_PAYLOAD_MISSING".to_string())?;
    if metadata.len() != manifest.sidecar.size_bytes {
        return Err("PAYLOAD_SIZE_MISMATCH".to_string());
    }
    let mut sidecar =
        File::open(sidecar_path).map_err(|_| "SIDECAR_PAYLOAD_UNREADABLE".to_string())?;
    let mut hasher = Sha256::new();
    let mut buffer = [0u8; 64 * 1024];
    loop {
        let count = sidecar
            .read(&mut buffer)
            .map_err(|_| "SIDECAR_PAYLOAD_UNREADABLE".to_string())?;
        if count == 0 {
            break;
        }
        hasher.update(&buffer[..count]);
    }
    let actual_hash = format!("{:x}", hasher.finalize());
    if actual_hash != manifest.sidecar.sha256.to_ascii_lowercase() {
        return Err("PAYLOAD_HASH_MISMATCH".to_string());
    }
    Ok(())
}

fn http_get(port: u16, path: &str, token: Option<&str>) -> Option<String> {
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_millis(300)) else {
        return None;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
    let authorization = token
        .map(|value| format!("Authorization: Bearer {value}\r\n"))
        .unwrap_or_default();
    let request = format!(
        "GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{authorization}Connection: close\r\n\r\n"
    );
    if stream.write_all(request.as_bytes()).is_err() {
        return None;
    }
    let mut response = String::new();
    if stream.read_to_string(&mut response).is_err() {
        return None;
    }
    if response.starts_with("HTTP/1.1 200") || response.starts_with("HTTP/1.0 200") {
        Some(response)
    } else {
        None
    }
}

fn health_check(port: u16, token: &str) -> bool {
    let health = http_get(port, "/health", None);
    let authenticated = http_get(port, "/api/v1/version", Some(token));
    matches!(health.as_deref(), Some(response) if response.contains("\"status\":\"ok\""))
        && matches!(
            authenticated.as_deref(),
            Some(response)
                if response.contains("\"product_status\":\"SOURCE_PREVIEW_NOT_RELEASED\"")
                    || response.contains("\"product_status\":\"BETA_NON_CERTIFIED\"")
                    || response.contains("\"product_status\":\"METROLOGY_CERTIFIED\"")
        )
}

fn wait_for_health(
    child: &mut Child,
    port: u16,
    token: &str,
    timeout: Duration,
) -> Result<(), String> {
    let deadline = Instant::now() + timeout;
    loop {
        if let Some(status) = child.try_wait().map_err(|error| error.to_string())? {
            return Err(format!("backend exited before health check: {status}"));
        }
        if health_check(port, token) {
            return Ok(());
        }
        if Instant::now() >= deadline {
            return Err("backend health check timed out".to_string());
        }
        thread::sleep(Duration::from_millis(100));
    }
}

fn start_backend(token: &str) -> Result<(Child, u16), String> {
    let sidecar_command = tauri::api::process::Command::new_sidecar("scan2cad-server")
        .map_err(|error| format!("sidecar command unavailable: {error}"))?
        .args(["--port", "0"]);
    let mut sidecar = Command::from(sidecar_command)
        .env("SCAN2CAD_SESSION_TOKEN", token)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("sidecar launch failed: {error}"))?;

    let diagnostics = Arc::new(Mutex::new(VecDeque::<String>::new()));
    let mut stderr_reader = None;
    if let Some(stderr) = sidecar.stderr.take() {
        // Keep a short redacted tail for the startup error view; never log the session token.
        let lines = Arc::clone(&diagnostics);
        let session_token = token.to_string();
        stderr_reader = Some(thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                let safe_line = sanitize_diagnostic_line(&line, &session_token);
                if let Ok(mut lines) = lines.lock() {
                    lines.push_back(safe_line);
                    while lines.len() > 8 {
                        lines.pop_front();
                    }
                }
            }
        }));
    }

    let stdout = sidecar.stdout.take().ok_or_else(|| {
        let _ = sidecar.kill();
        "sidecar stdout unavailable".to_string()
    })?;
    let port_rx = sidecar_port(stdout);
    let port = match port_rx.recv_timeout(Duration::from_secs(20)) {
        Ok(port) => port,
        Err(error) => {
            let _ = sidecar.kill();
            let _ = sidecar.wait();
            if let Some(reader) = stderr_reader {
                let _ = reader.join();
            }
            return Err(format!(
                "backend did not report a loopback port: {error}\n{}",
                diagnostic_tail(&diagnostics)
            ));
        }
    };
    if let Err(error) = wait_for_health(&mut sidecar, port, token, Duration::from_secs(20)) {
        let _ = sidecar.kill();
        let _ = sidecar.wait();
        if let Some(reader) = stderr_reader {
            let _ = reader.join();
        }
        return Err(format!("{error}\n{}", diagnostic_tail(&diagnostics)));
    }
    Ok((sidecar, port))
}

fn sanitize_diagnostic_line(line: &str, token: &str) -> String {
    line.replace(token, "[redacted]")
        .chars()
        .take(500)
        .collect()
}

fn diagnostic_tail(lines: &Arc<Mutex<VecDeque<String>>>) -> String {
    match lines.lock() {
        Ok(lines) if !lines.is_empty() => lines.iter().cloned().collect::<Vec<_>>().join("\n"),
        _ => "Backend neposkytl další diagnostiku.".to_string(),
    }
}

fn startup_error_script(message: &str) -> Result<String, serde_json::Error> {
    let message = serde_json::to_string(message)?;
    Ok(format!(
        "document.body.replaceChildren();document.body.className='startup-error';const title=document.createElement('h1');title.textContent='Backend se nepodařilo spustit';const detail=document.createElement('p');detail.textContent={message};const label=document.createElement('p');label.textContent='Stav diagnostiky';const status=document.createElement('pre');status.textContent={message};const retry=document.createElement('button');retry.className='startup-error-retry';retry.textContent='Zkusit znovu';retry.addEventListener('click',async()=>{{retry.disabled=true;status.textContent='Spouštím backend…';try{{await window.__TAURI__.tauri.invoke('restart_backend')}}catch(error){{status.textContent=String(error);retry.disabled=false}}}});document.body.append(title,detail,label,status,retry);",
        message = message
    ))
}

#[tauri::command]
fn restart_backend(window: tauri::Window, state: tauri::State<BackendState>) -> Result<(), String> {
    let app = window.app_handle();
    let manifest_path = app
        .path_resolver()
        .resolve_resource("sidecar-manifest.json")
        .ok_or_else(|| "PAYLOAD_MANIFEST_NOT_FOUND".to_string())?;
    let executable = std::env::current_exe().map_err(|_| "APPLICATION_PATH_UNAVAILABLE")?;
    let sidecar_path = executable
        .parent()
        .ok_or_else(|| "APPLICATION_PATH_UNAVAILABLE".to_string())?
        .join("scan2cad-server.exe");
    verify_sidecar_integrity(&manifest_path, &sidecar_path)?;

    let generation = state.generation.fetch_add(1, Ordering::SeqCst) + 1;
    let mut process = state
        .process
        .lock()
        .map_err(|_| "backend state lock failed")?;
    if let Some(mut child) = process.take() {
        let _ = child.kill();
        let _ = child.wait();
    }
    let (child, port) = start_backend(&state.token)?;
    *process = Some(child);
    drop(process);
    monitor_backend(
        window.clone(),
        Arc::clone(&state.process),
        Arc::clone(&state.generation),
        generation,
    );
    let studio_url = format!("http://127.0.0.1:{port}/studio/");
    let redirect = format!(
        "window.location.replace({})",
        serde_json::to_string(&studio_url).map_err(|error| error.to_string())?
    );
    window.eval(&redirect).map_err(|error| error.to_string())
}

fn monitor_backend(
    window: tauri::Window,
    process: Arc<Mutex<Option<Child>>>,
    generation: Arc<AtomicU64>,
    expected_generation: u64,
) {
    thread::spawn(move || loop {
        if generation.load(Ordering::SeqCst) != expected_generation {
            break;
        }
        let exit_status = match process.lock() {
            Ok(mut guard) => {
                let state = guard.as_mut().map(Child::try_wait);
                match state {
                    Some(Ok(Some(status))) => {
                        guard.take();
                        Some(status.to_string())
                    }
                    Some(Ok(None)) => None,
                    Some(Err(error)) => {
                        guard.take();
                        Some(format!("backend process status unavailable: {error}"))
                    }
                    None => break,
                }
            }
            Err(_) => Some("backend state lock failed".to_string()),
        };
        if let Some(reason) = exit_status {
            if generation.load(Ordering::SeqCst) == expected_generation {
                if let Ok(script) = startup_error_script(&format!(
                    "Backend se zastavil. Restartujte jej tlačítkem.\n{reason}"
                )) {
                    let _ = window.eval(&script);
                }
            }
            break;
        }
        thread::sleep(Duration::from_millis(500));
    });
}

fn generate_token() -> String {
    use std::fmt::Write as _;

    let mut bytes = [0u8; 32];
    getrandom::getrandom(&mut bytes).expect("operating system CSPRNG unavailable");
    let mut token = String::with_capacity(68);
    token.push_str("s2c-");
    for byte in bytes {
        write!(&mut token, "{byte:02x}").expect("writing token to String cannot fail");
    }
    token
}

fn main() {
    let token = generate_token();
    tauri::Builder::default()
        .manage(BackendState {
            process: Arc::new(Mutex::new(None)),
            generation: Arc::new(AtomicU64::new(0)),
            token: token.clone(),
        })
        .invoke_handler(tauri::generate_handler![restart_backend])
        .setup(move |app| {
            let window = app.get_window("main").ok_or("main window unavailable")?;

            // In release mode, spawn frozen CadQuery/FastAPI backend sidecar
            #[cfg(not(debug_assertions))]
            {
                let payload_result = (|| {
                    let manifest_path = app
                        .path_resolver()
                        .resolve_resource("sidecar-manifest.json")
                        .ok_or_else(|| "PAYLOAD_MANIFEST_NOT_FOUND".to_string())?;
                    let executable = std::env::current_exe()
                        .map_err(|_| "APPLICATION_PATH_UNAVAILABLE".to_string())?;
                    let sidecar_path = executable
                        .parent()
                        .ok_or_else(|| "APPLICATION_PATH_UNAVAILABLE".to_string())?
                        .join("scan2cad-server.exe");
                    verify_sidecar_integrity(&manifest_path, &sidecar_path)
                })();
                match payload_result.and_then(|()| start_backend(&token)) {
                    Ok((sidecar, port)) => {
                        let state = app.state::<BackendState>();
                        *state
                            .process
                            .lock()
                            .map_err(|_| "backend state lock failed")? = Some(sidecar);
                        monitor_backend(
                            window.clone(),
                            Arc::clone(&state.process),
                            Arc::clone(&state.generation),
                            state.generation.load(Ordering::SeqCst),
                        );
                        let studio_url = format!("http://127.0.0.1:{port}/studio/");
                        let redirect = format!(
                            "window.location.replace({})",
                            serde_json::to_string(&studio_url)?
                        );
                        window.eval(&redirect)?;
                    }
                    Err(error) => window.eval(&startup_error_script(&error)?)?,
                }
            }

            #[cfg(debug_assertions)]
            window.open_devtools();

            window.show()?;

            Ok(())
        })
        .on_window_event(|event| {
            if let tauri::WindowEvent::Destroyed = event.event() {
                let state = event.window().state::<BackendState>();
                let mut guard = state.process.lock();
                if let Ok(ref mut guard) = guard {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Scan2CAD Studio desktop application");
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;
    use std::net::TcpListener;

    #[test]
    fn accepts_only_explicit_loopback_port_handshake() {
        let output = Cursor::new(
            b"starting\n{\"status\":\"LISTEN_SOCKET_BOUND\",\"listening_host\":\"127.0.0.1\",\"port\":43127}\n",
        );
        assert_eq!(
            sidecar_port(output).recv_timeout(Duration::from_secs(1)),
            Ok(43127)
        );
    }

    #[test]
    fn startup_check_requires_health_and_authenticated_api() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let server = thread::spawn(move || {
            for (body, expected_auth) in [
                ("{\"status\":\"ok\"}", false),
                ("{\"product_status\":\"SOURCE_PREVIEW_NOT_RELEASED\"}", true),
            ] {
                let (mut stream, _) = listener.accept().unwrap();
                let mut request = [0u8; 512];
                let bytes = stream.read(&mut request).unwrap();
                let request = String::from_utf8_lossy(&request[..bytes]);
                assert_eq!(
                    request.contains("Authorization: Bearer test-token"),
                    expected_auth
                );
                write!(
                    stream,
                    "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                    body.len(),
                    body
                )
                .unwrap();
            }
        });
        assert!(health_check(port, "test-token"));
        server.join().unwrap();
    }

    #[test]
    fn startup_error_ui_uses_text_nodes_and_offers_restart() {
        let script = startup_error_script("<img src=x onerror=alert(1)>").unwrap();
        assert!(script.contains("detail.textContent="));
        assert!(script.contains("status.textContent="));
        assert!(script.contains("invoke('restart_backend')"));
        assert!(!script.contains("detail.innerHTML"));
    }

    #[test]
    fn diagnostics_redact_session_token_and_limit_line_length() {
        let line = format!("failure token={}", "secret-session-token");
        let sanitized = sanitize_diagnostic_line(&line, "secret-session-token");
        assert!(!sanitized.contains("secret-session-token"));
        assert!(sanitized.contains("[redacted]"));
        assert!(sanitize_diagnostic_line(&"x".repeat(700), "token").len() <= 500);
    }

    #[test]
    fn payload_integrity_requires_exact_size_and_sha256() {
        use std::time::{SystemTime, UNIX_EPOCH};

        let unique = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let directory = std::env::temp_dir().join(format!("scan2cad-payload-test-{unique}"));
        fs::create_dir_all(&directory).unwrap();
        let sidecar = directory.join("scan2cad-server.exe");
        let manifest = directory.join("sidecar-manifest.json");
        let payload = b"verified sidecar payload";
        fs::write(&sidecar, payload).unwrap();
        let digest = format!("{:x}", Sha256::digest(payload));
        fs::write(&manifest, format!(
            "{{\"schema_version\":1,\"sidecar\":{{\"file\":\"scan2cad-server.exe\",\"size_bytes\":{},\"sha256\":\"{}\"}}}}",
            payload.len(), digest
        )).unwrap();
        assert!(verify_sidecar_integrity(&manifest, &sidecar).is_ok());

        fs::write(&sidecar, b"modified sidecar payload").unwrap();
        assert_eq!(
            verify_sidecar_integrity(&manifest, &sidecar),
            Err("PAYLOAD_HASH_MISMATCH".to_string())
        );
        fs::write(&sidecar, b"short payload").unwrap();
        assert_eq!(
            verify_sidecar_integrity(&manifest, &sidecar),
            Err("PAYLOAD_SIZE_MISMATCH".to_string())
        );
        fs::remove_dir_all(directory).unwrap();
    }
}
