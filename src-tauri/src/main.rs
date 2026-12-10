// Prevents additional console window on Windows in release
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use sha2::{Digest, Sha256};
use std::collections::VecDeque;
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream};
#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU16, AtomicU64, Ordering};
use std::sync::{mpsc, Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};
use tauri::Manager;
#[cfg(windows)]
use windows_sys::Win32::Foundation::{CloseHandle, HANDLE, INVALID_HANDLE_VALUE};
#[cfg(windows)]
use windows_sys::Win32::System::Diagnostics::ToolHelp::{
    CreateToolhelp32Snapshot, Thread32First, Thread32Next, TH32CS_SNAPTHREAD, THREADENTRY32,
};
#[cfg(windows)]
use windows_sys::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
    SetInformationJobObject, TerminateJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
};
#[cfg(windows)]
use windows_sys::Win32::System::Threading::{
    OpenProcess, OpenThread, ResumeThread, CREATE_SUSPENDED, PROCESS_SET_QUOTA, PROCESS_TERMINATE,
    THREAD_SUSPEND_RESUME,
};

const SIDECAR_PORT_STARTUP_TIMEOUT_SECONDS: u64 = 120;
const STUDIO_HOST: &str = "localhost";
const STUDIO_PATH: &str = "/studio/";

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
    process: Arc<Mutex<Option<ManagedSidecar>>>,
    generation: Arc<AtomicU64>,
    port: Arc<AtomicU16>,
    studio_port: AtomicU16,
    token: String,
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
struct PcvrStatus {
    installed: bool,
    running: bool,
}

struct PcvrState(Mutex<Option<ManagedPcvr>>);

struct ManagedPcvr {
    child: Child,
    job: SidecarJob,
}

impl ManagedPcvr {
    fn stop(mut self) {
        self.job.terminate();
        let _ = self.child.kill();
        let _ = wait_for_child_exit(&mut self.child, Duration::from_secs(2));
    }
}

struct ManagedSidecar {
    child: Child,
    job: SidecarJob,
}

impl ManagedSidecar {
    fn stop(mut self) {
        // EOF asks the owned backend to stop accepting work and shut down normally.
        drop(self.child.stdin.take());
        if !wait_for_child_exit(&mut self.child, Duration::from_secs(6)) {
            #[cfg(windows)]
            self.job.terminate();
            let _ = self.child.kill();
            if !wait_for_child_exit(&mut self.child, Duration::from_secs(2)) {
                eprintln!("backend did not exit within the shutdown deadline");
            }
        }
        // Kill any remaining descendants even if the bootstrap process exited first.
        drop(self.job);
    }
}

fn wait_for_child_exit(child: &mut Child, timeout: Duration) -> bool {
    let deadline = Instant::now() + timeout;
    loop {
        match child.try_wait() {
            Ok(Some(_)) => return true,
            Ok(None) => {}
            Err(_) => return false,
        }
        if Instant::now() >= deadline {
            return false;
        }
        thread::sleep(Duration::from_millis(25));
    }
}

#[cfg(windows)]
struct SidecarJob(HANDLE);

#[cfg(windows)]
unsafe impl Send for SidecarJob {}

#[cfg(windows)]
impl SidecarJob {
    fn new() -> Result<Self, String> {
        let handle = unsafe { CreateJobObjectW(std::ptr::null(), std::ptr::null()) };
        if handle.is_null() {
            return Err(format!(
                "sidecar job creation failed: {}",
                std::io::Error::last_os_error()
            ));
        }

        let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        let configured = unsafe {
            SetInformationJobObject(
                handle,
                JobObjectExtendedLimitInformation,
                &limits as *const _ as *const _,
                std::mem::size_of_val(&limits) as u32,
            )
        };
        if configured == 0 {
            let error = std::io::Error::last_os_error();
            unsafe { CloseHandle(handle) };
            return Err(format!("sidecar job configuration failed: {error}"));
        }
        Ok(Self(handle))
    }

    fn assign(&self, process_id: u32) -> Result<(), String> {
        let process = unsafe { OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, 0, process_id) };
        if process.is_null() {
            return Err(format!(
                "sidecar job process open failed: {}",
                std::io::Error::last_os_error()
            ));
        }
        let assigned = unsafe { AssignProcessToJobObject(self.0, process) };
        let error = std::io::Error::last_os_error();
        unsafe { CloseHandle(process) };
        if assigned == 0 {
            return Err(format!("sidecar job assignment failed: {error}"));
        }
        Ok(())
    }

    #[cfg(windows)]
    fn terminate(&self) {
        unsafe { TerminateJobObject(self.0, 1) };
    }
}

#[cfg(windows)]
impl Drop for SidecarJob {
    fn drop(&mut self) {
        unsafe {
            TerminateJobObject(self.0, 1);
            CloseHandle(self.0);
        }
    }
}

#[cfg(not(windows))]
struct SidecarJob;

#[cfg(not(windows))]
impl SidecarJob {
    fn new() -> Result<Self, String> {
        Ok(Self)
    }

    fn assign(&self, _process_id: u32) -> Result<(), String> {
        Ok(())
    }

    fn terminate(&self) {}
}

#[cfg(windows)]
fn resume_suspended_child(pid: u32) -> Result<(), String> {
    let snapshot = unsafe { CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0) };
    if snapshot == INVALID_HANDLE_VALUE {
        return Err(format!(
            "thread snapshot failed: {}",
            std::io::Error::last_os_error()
        ));
    }
    let mut entry = THREADENTRY32 {
        dwSize: std::mem::size_of::<THREADENTRY32>() as u32,
        ..Default::default()
    };
    let result = (|| {
        let mut found = unsafe { Thread32First(snapshot, &mut entry) };
        while found != 0 {
            if entry.th32OwnerProcessID == pid {
                let handle = unsafe { OpenThread(THREAD_SUSPEND_RESUME, 0, entry.th32ThreadID) };
                if !handle.is_null() {
                    let resumed = unsafe { ResumeThread(handle) };
                    unsafe { CloseHandle(handle) };
                    if resumed != u32::MAX {
                        return Ok(());
                    }
                    return Err("failed to resume suspended sidecar thread".to_string());
                }
            }
            entry.dwSize = std::mem::size_of::<THREADENTRY32>() as u32;
            found = unsafe { Thread32Next(snapshot, &mut entry) };
        }
        Err("suspended sidecar thread not found".to_string())
    })();
    unsafe { CloseHandle(snapshot) };
    result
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

fn sidecar_args() -> [&'static str; 4] {
    ["server", "--port", "0", "--shutdown-on-stdin-eof"]
}

fn start_backend(token: &str) -> Result<(ManagedSidecar, u16), String> {
    let job = SidecarJob::new()?;
    let sidecar_command = tauri::api::process::Command::new_sidecar("scan2cad-server")
        .map_err(|error| format!("sidecar command unavailable: {error}"))?
        .args(sidecar_args());
    let mut command = Command::from(sidecar_command);
    command
        .env("SCAN2CAD_SESSION_TOKEN", token)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    // The onefile bootstrap must not create a child before it joins the job.
    #[cfg(windows)]
    command.creation_flags(CREATE_SUSPENDED);
    let mut sidecar = command
        .spawn()
        .map_err(|error| format!("sidecar launch failed: {error}"))?;
    if let Err(error) = job.assign(sidecar.id()) {
        let _ = sidecar.kill();
        let _ = sidecar.wait();
        return Err(error);
    }

    #[cfg(windows)]
    if let Err(error) = resume_suspended_child(sidecar.id()) {
        job.terminate();
        let _ = sidecar.kill();
        let _ = sidecar.wait();
        return Err(error);
    }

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
    let port = match port_rx.recv_timeout(Duration::from_secs(SIDECAR_PORT_STARTUP_TIMEOUT_SECONDS))
    {
        Ok(port) => port,
        Err(error) => {
            #[cfg(windows)]
            job.terminate();
            let _ = sidecar.kill();
            let _ = wait_for_child_exit(&mut sidecar, Duration::from_secs(2));
            if let Some(reader) = stderr_reader {
                if reader.is_finished() {
                    let _ = reader.join();
                }
            }
            return Err(format!(
                "backend did not report a loopback port: {error}\n{}",
                diagnostic_tail(&diagnostics)
            ));
        }
    };
    if let Err(error) = wait_for_health(&mut sidecar, port, token, Duration::from_secs(20)) {
        #[cfg(windows)]
        job.terminate();
        let _ = sidecar.kill();
        let _ = wait_for_child_exit(&mut sidecar, Duration::from_secs(2));
        if let Some(reader) = stderr_reader {
            if reader.is_finished() {
                let _ = reader.join();
            }
        }
        return Err(format!("{error}\n{}", diagnostic_tail(&diagnostics)));
    }
    Ok((
        ManagedSidecar {
            child: sidecar,
            job,
        },
        port,
    ))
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
        _ => "No additional diagnostics were provided by the backend.".to_string(),
    }
}

fn startup_error_script(message: &str, stopped: bool) -> Result<String, serde_json::Error> {
    let message = serde_json::to_string(message)?;
    Ok(format!(
        r#"
        const showStartupError = () => {{
            const cs = document.documentElement.lang === 'cs';
            document.documentElement.lang = cs ? 'cs' : 'en';
            document.body.className = 'startup-error';
            const title = document.createElement('h1');
            title.textContent = {stopped}
                ? (cs ? 'Backend se zastavil' : 'Backend stopped')
                : (cs ? 'Backend se nepodařilo spustit' : 'Backend unavailable');
            const label = document.createElement('p');
            label.textContent = cs ? 'Diagnostika' : 'Diagnostics';
            const status = document.createElement('pre');
            status.setAttribute('role', 'status');
            status.textContent = {message};
            const retry = document.createElement('button');
            retry.className = 'startup-error-retry';
            retry.textContent = cs ? 'Zkusit znovu' : 'Try again';
            retry.addEventListener('click', async () => {{
                retry.disabled = true;
                status.textContent = cs ? 'Spouští se backend…' : 'Starting backend…';
                try {{
                    await window.__TAURI__.tauri.invoke('restart_backend');
                }} catch (error) {{
                    status.textContent = String(error);
                    retry.disabled = false;
                    retry.focus();
                }}
            }});
            document.body.replaceChildren(title, label, status, retry);
            retry.focus();
        }};
        if (document.body) showStartupError();
        else document.addEventListener('DOMContentLoaded', showStartupError, {{once: true}});
        "#,
        message = message
    ))
}

fn studio_url(port: u16) -> String {
    format!("http://{STUDIO_HOST}:{port}{STUDIO_PATH}")
}

fn is_studio_page(url: &tauri::Url, port: u16) -> bool {
    port != 0
        && url.scheme() == "http"
        && url.host_str() == Some(STUDIO_HOST)
        && url.port() == Some(port)
        && url.path() == STUDIO_PATH
        && url.username().is_empty()
        && url.password().is_none()
}

fn is_bundled_page(url: &tauri::Url) -> bool {
    url.port().is_none()
        && url.username().is_empty()
        && url.password().is_none()
        && matches!(
            (url.scheme(), url.host_str()),
            ("https" | "http", Some("tauri.localhost")) | ("tauri", Some("localhost"))
        )
}

#[tauri::command]
fn restart_backend(window: tauri::Window, state: tauri::State<BackendState>) -> Result<(), String> {
    let url = window.url();
    if window.label() != "main"
        || !(is_bundled_page(&url)
            || is_studio_page(&url, state.studio_port.load(Ordering::SeqCst)))
    {
        return Err("Backend restart is only available in Scan2CAD Studio".to_string());
    }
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
    state.port.store(0, Ordering::SeqCst);
    if let Some(pcvr) = window
        .state::<PcvrState>()
        .0
        .lock()
        .map_err(|_| "PCVR state lock failed")?
        .take()
    {
        pcvr.stop();
    }
    let mut process = state
        .process
        .lock()
        .map_err(|_| "backend state lock failed")?;
    if let Some(child) = process.take() {
        child.stop();
    }
    let (child, port) = start_backend(&state.token)?;
    *process = Some(child);
    state.port.store(port, Ordering::SeqCst);
    state.studio_port.store(port, Ordering::SeqCst);
    drop(process);
    monitor_backend(
        window.clone(),
        Arc::clone(&state.process),
        Arc::clone(&state.generation),
        Arc::clone(&state.port),
        generation,
    );
    let studio_url = studio_url(port);
    let redirect = format!(
        "window.location.replace({})",
        serde_json::to_string(&studio_url).map_err(|error| error.to_string())?
    );
    window.eval(&redirect).map_err(|error| error.to_string())
}

#[tauri::command]
fn pcvr_status(
    window: tauri::Window,
    backend: tauri::State<BackendState>,
    state: tauri::State<PcvrState>,
) -> Result<PcvrStatus, String> {
    if window.label() != "main"
        || !is_studio_page(&window.url(), backend.port.load(Ordering::SeqCst))
    {
        return Err("PCVR is only available in the active Scan2CAD Studio".to_string());
    }
    let installed = window
        .app_handle()
        .path_resolver()
        .resolve_resource("pcvr/player/Scan2CAD_VR.exe")
        .is_some_and(|path| path.is_file());
    let mut process = state.0.lock().map_err(|_| "PCVR state lock failed")?;
    let running = match process.as_mut() {
        Some(pcvr) => match pcvr.child.try_wait().map_err(|error| error.to_string())? {
            Some(_) => {
                process.take();
                false
            }
            None => true,
        },
        None => false,
    };
    Ok(PcvrStatus { installed, running })
}

fn is_pcvr_identifier(value: &str, prefix: &str) -> bool {
    value.strip_prefix(prefix).is_some_and(|suffix| {
        suffix.len() == 24
            && suffix
                .bytes()
                .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    })
}

enum PcvrModel {
    Asset(String),
    Candidate(String),
}

struct PcvrHandoff {
    project: String,
    model: PcvrModel,
    revision: u64,
}

fn validate_pcvr_handoff(
    project_id: Option<String>,
    asset_id: Option<String>,
    candidate_id: Option<String>,
    revision: Option<u64>,
) -> Result<Option<PcvrHandoff>, String> {
    let invalid = || "PCVR project handoff is incomplete or invalid".to_string();
    let (project, revision) = match (project_id, revision) {
        (None, None) if asset_id.is_none() && candidate_id.is_none() => return Ok(None),
        (Some(project), Some(revision))
            if is_pcvr_identifier(&project, "project-") && revision <= i32::MAX as u64 =>
        {
            (project, revision)
        }
        _ => return Err(invalid()),
    };
    let model = match (asset_id, candidate_id) {
        (Some(asset), None) if is_pcvr_identifier(&asset, "asset-") => PcvrModel::Asset(asset),
        (None, Some(candidate)) if is_pcvr_identifier(&candidate, "cad-") => {
            PcvrModel::Candidate(candidate)
        }
        _ => return Err(invalid()),
    };
    Ok(Some(PcvrHandoff {
        project,
        model,
        revision,
    }))
}

fn configure_pcvr_environment(
    command: &mut Command,
    token: &str,
    server: &str,
    handoff: Option<PcvrHandoff>,
) {
    command
        .env("SCAN2CAD_SESSION_TOKEN", token)
        .env("SCAN2CAD_PCVR_SERVER", server)
        .env_remove("SCAN2CAD_PCVR_PROJECT")
        .env_remove("SCAN2CAD_PCVR_ASSET")
        .env_remove("SCAN2CAD_PCVR_CANDIDATE")
        .env_remove("SCAN2CAD_PCVR_REVISION");
    if let Some(handoff) = handoff {
        let (key, id) = match handoff.model {
            PcvrModel::Asset(id) => ("SCAN2CAD_PCVR_ASSET", id),
            PcvrModel::Candidate(id) => ("SCAN2CAD_PCVR_CANDIDATE", id),
        };
        command
            .env("SCAN2CAD_PCVR_PROJECT", handoff.project)
            .env(key, id)
            .env("SCAN2CAD_PCVR_REVISION", handoff.revision.to_string());
    }
}

#[tauri::command]
fn launch_pcvr(
    window: tauri::Window,
    backend: tauri::State<BackendState>,
    state: tauri::State<PcvrState>,
    project_id: Option<String>,
    asset_id: Option<String>,
    candidate_id: Option<String>,
    revision: Option<u64>,
) -> Result<PcvrStatus, String> {
    let port = backend.port.load(Ordering::SeqCst);
    if window.label() != "main" || !is_studio_page(&window.url(), port) {
        return Err("PCVR is only available in the active Scan2CAD Studio".to_string());
    }
    let mut process = state.0.lock().map_err(|_| "PCVR state lock failed")?;
    if let Some(pcvr) = process.as_mut() {
        if pcvr
            .child
            .try_wait()
            .map_err(|error| error.to_string())?
            .is_none()
        {
            return Ok(PcvrStatus {
                installed: true,
                running: true,
            });
        }
        process.take();
    }
    let companion = window
        .app_handle()
        .path_resolver()
        .resolve_resource("pcvr/player/Scan2CAD_VR.exe")
        .filter(|path| path.is_file())
        .ok_or_else(|| "PCVR companion is not bundled".to_string())?;
    let handoff = validate_pcvr_handoff(project_id, asset_id, candidate_id, revision)?;
    let job = SidecarJob::new()?;
    let mut command = Command::new(&companion);
    command.current_dir(
        companion
            .parent()
            .ok_or("PCVR companion directory unavailable")?,
    );
    configure_pcvr_environment(
        &mut command,
        &backend.token,
        &format!("http://127.0.0.1:{port}"),
        handoff,
    );
    let child = command
        .spawn()
        .map_err(|error| format!("PCVR companion launch failed: {error}"))?;
    if let Err(error) = job.assign(child.id()) {
        let mut child = child;
        let _ = child.kill();
        let _ = child.wait();
        return Err(error);
    }
    *process = Some(ManagedPcvr { child, job });
    Ok(PcvrStatus {
        installed: true,
        running: true,
    })
}

fn monitor_backend(
    window: tauri::Window,
    process: Arc<Mutex<Option<ManagedSidecar>>>,
    generation: Arc<AtomicU64>,
    port: Arc<AtomicU16>,
    expected_generation: u64,
) {
    thread::spawn(move || loop {
        if generation.load(Ordering::SeqCst) != expected_generation {
            break;
        }
        let exit_status = match process.lock() {
            Ok(mut guard) => {
                let state = guard.as_mut().map(|sidecar| sidecar.child.try_wait());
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
            port.store(0, Ordering::SeqCst);
            if generation.load(Ordering::SeqCst) == expected_generation {
                if let Ok(script) = startup_error_script(&reason, true) {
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
            port: Arc::new(AtomicU16::new(0)),
            studio_port: AtomicU16::new(0),
            token: token.clone(),
        })
        .manage(PcvrState(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![
            restart_backend,
            pcvr_status,
            launch_pcvr
        ])
        .setup(move |app| {
            let window = app.get_window("main").ok_or("main window unavailable")?;

            // In release mode, spawn frozen CadQuery/FastAPI backend sidecar
            #[cfg(not(debug_assertions))]
            {
                app.ipc_scope().configure_remote_access(
                    tauri::scope::ipc::RemoteDomainAccessScope::new(STUDIO_HOST)
                        .allow_on_scheme("http")
                        .add_window("main"),
                );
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
                        state.port.store(port, Ordering::SeqCst);
                        state.studio_port.store(port, Ordering::SeqCst);
                        monitor_backend(
                            window.clone(),
                            Arc::clone(&state.process),
                            Arc::clone(&state.generation),
                            Arc::clone(&state.port),
                            state.generation.load(Ordering::SeqCst),
                        );
                        let studio_url = studio_url(port);
                        let redirect = format!(
                            "window.location.replace({})",
                            serde_json::to_string(&studio_url)?
                        );
                        window.eval(&redirect)?;
                    }
                    Err(error) => window.eval(&startup_error_script(&error, false)?)?,
                }
            }

            #[cfg(debug_assertions)]
            window.open_devtools();

            Ok(())
        })
        .on_window_event(|event| match event.event() {
            tauri::WindowEvent::CloseRequested { .. } | tauri::WindowEvent::Destroyed => {
                let state = event.window().state::<BackendState>();
                state.generation.fetch_add(1, Ordering::SeqCst);
                state.port.store(0, Ordering::SeqCst);
                state.studio_port.store(0, Ordering::SeqCst);
                let pcvr = event
                    .window()
                    .state::<PcvrState>()
                    .0
                    .lock()
                    .ok()
                    .and_then(|mut guard| guard.take());
                if let Some(pcvr) = pcvr {
                    pcvr.stop();
                }
                let child = state.process.lock().ok().and_then(|mut guard| guard.take());
                if let Some(child) = child {
                    // Complete bounded cleanup before the last window can exit.
                    child.stop();
                }
            }
            _ => {}
        })
        .build(tauri::generate_context!())
        .expect("error while building Scan2CAD Studio desktop application")
        .run(|app, event| {
            if matches!(event, tauri::RunEvent::Ready) {
                if let Some(window) = app.get_window("main") {
                    window
                        .show()
                        .expect("could not show Scan2CAD Studio main window");
                }
            }
        });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;
    use std::net::TcpListener;

    #[test]
    fn pcvr_commands_require_the_exact_live_studio_url() {
        let port = 43127;
        let url = tauri::Url::parse(&studio_url(port)).unwrap();
        assert!(is_studio_page(&url, port));
        assert!(!is_studio_page(&url, 0));
        assert!(!is_studio_page(&url, port + 1));
        for other in [
            "https://localhost:43127/studio/",
            "http://127.0.0.1:43127/studio/",
            "http://localhost:43127/",
            "http://localhost:43127/studio/sibling/",
            "http://localhost.example:43127/studio/",
        ] {
            let other = tauri::Url::parse(other).unwrap();
            assert!(!is_studio_page(&other, port), "{other}");
        }
    }

    #[test]
    fn backend_restart_also_accepts_the_bundled_page() {
        assert!(is_bundled_page(
            &tauri::Url::parse("https://tauri.localhost/").unwrap()
        ));
        assert!(!is_bundled_page(
            &tauri::Url::parse("https://tauri.localhost:43127/").unwrap()
        ));
        assert!(!is_bundled_page(
            &tauri::Url::parse("http://localhost:43127/studio/").unwrap()
        ));
    }

    #[test]
    fn pcvr_handoff_requires_a_complete_valid_selection() {
        assert!(validate_pcvr_handoff(None, None, None, None)
            .unwrap()
            .is_none());
        assert!(validate_pcvr_handoff(
            Some("project-0123456789abcdef01234567".to_string()),
            Some("asset-0123456789abcdef01234567".to_string()),
            None,
            Some(4),
        )
        .unwrap()
        .is_some());
        assert!(validate_pcvr_handoff(
            Some("project-invalid".to_string()),
            Some("asset-0123456789abcdef01234567".to_string()),
            None,
            Some(4),
        )
        .is_err());
        assert!(validate_pcvr_handoff(
            Some("project-0123456789abcdef01234567".to_string()),
            None,
            None,
            Some(4),
        )
        .is_err());
        assert!(validate_pcvr_handoff(
            Some("project-0123456789abcdef01234567".to_string()),
            Some("asset-01".to_string()),
            None,
            Some(4),
        )
        .is_err());
        assert!(validate_pcvr_handoff(
            Some("project-0123456789ABCDEF01234567".to_string()),
            Some("asset-0123456789abcdef01234567".to_string()),
            None,
            Some(4),
        )
        .is_err());
        assert!(validate_pcvr_handoff(
            Some("project-0123456789abcdef01234567".to_string()),
            Some("asset-0123456789abcdef01234567".to_string()),
            None,
            Some(i32::MAX as u64 + 1),
        )
        .is_err());
    }

    #[test]
    fn pcvr_environment_removes_unselected_project_handoff() {
        let mut command = Command::new("not-started");
        configure_pcvr_environment(
            &mut command,
            "session-token",
            "http://127.0.0.1:12345",
            None,
        );

        for name in [
            "SCAN2CAD_PCVR_PROJECT",
            "SCAN2CAD_PCVR_ASSET",
            "SCAN2CAD_PCVR_CANDIDATE",
            "SCAN2CAD_PCVR_REVISION",
        ] {
            assert!(command
                .get_envs()
                .any(|(key, value)| key == std::ffi::OsStr::new(name) && value.is_none()));
        }
        assert!(command.get_envs().any(|(key, value)| {
            key == std::ffi::OsStr::new("SCAN2CAD_SESSION_TOKEN")
                && value == Some(std::ffi::OsStr::new("session-token"))
        }));
    }

    #[test]
    fn pcvr_environment_sets_the_validated_project_handoff() {
        let mut command = Command::new("not-started");
        configure_pcvr_environment(
            &mut command,
            "session-token",
            "http://127.0.0.1:12345",
            Some(PcvrHandoff {
                project: "project-0123456789abcdef01234567".to_string(),
                model: PcvrModel::Asset("asset-0123456789abcdef01234567".to_string()),
                revision: 7,
            }),
        );

        for (name, expected) in [
            ("SCAN2CAD_PCVR_PROJECT", "project-0123456789abcdef01234567"),
            ("SCAN2CAD_PCVR_ASSET", "asset-0123456789abcdef01234567"),
            ("SCAN2CAD_PCVR_REVISION", "7"),
        ] {
            assert!(command.get_envs().any(|(key, value)| {
                key == std::ffi::OsStr::new(name) && value == Some(std::ffi::OsStr::new(expected))
            }));
        }
    }

    #[test]
    fn pcvr_handoff_sets_candidate_without_inheriting_source() {
        let project = "project-0123456789abcdef01234567";
        let candidate = "cad-0123456789abcdef01234567";
        let handoff = validate_pcvr_handoff(
            Some(project.to_string()),
            None,
            Some(candidate.to_string()),
            Some(8),
        )
        .unwrap();
        let mut command = Command::new("not-started");
        configure_pcvr_environment(
            &mut command,
            "session-token",
            "http://127.0.0.1:12345",
            handoff,
        );
        assert!(command.get_envs().any(|(key, value)| {
            key == std::ffi::OsStr::new("SCAN2CAD_PCVR_CANDIDATE")
                && value == Some(std::ffi::OsStr::new(candidate))
        }));
        assert!(command.get_envs().any(|(key, value)| {
            key == std::ffi::OsStr::new("SCAN2CAD_PCVR_ASSET") && value.is_none()
        }));
        assert!(validate_pcvr_handoff(
            Some(project.to_string()),
            Some("asset-0123456789abcdef01234567".to_string()),
            Some(candidate.to_string()),
            Some(8),
        )
        .is_err());
    }

    #[cfg(windows)]
    #[test]
    fn child_exit_wait_respects_its_deadline() {
        let mut child = Command::new("cmd.exe")
            .args(["/C", "ping -n 60 127.0.0.1 >NUL"])
            .spawn()
            .unwrap();
        let started = Instant::now();
        assert!(!wait_for_child_exit(&mut child, Duration::from_millis(100)));
        assert!(started.elapsed() < Duration::from_secs(2));
        child.kill().unwrap();
        assert!(wait_for_child_exit(&mut child, Duration::from_secs(2)));
    }

    #[cfg(windows)]
    #[test]
    fn closing_sidecar_job_terminates_assigned_process() {
        let mut child = Command::new("cmd.exe")
            .args(["/C", "ping -n 60 127.0.0.1 >NUL"])
            .spawn()
            .unwrap();
        let job = SidecarJob::new().unwrap();
        job.assign(child.id()).unwrap();
        assert!(child.try_wait().unwrap().is_none());

        drop(job);
        let deadline = Instant::now() + Duration::from_secs(3);
        while child.try_wait().unwrap().is_none() && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(25));
        }
        assert!(child.try_wait().unwrap().is_some());
    }

    #[cfg(windows)]
    #[test]
    fn suspended_child_is_contained_before_execution() {
        let mut command = Command::new("cmd.exe");
        command.args(["/C", "ping -n 60 127.0.0.1 >NUL"]);
        command.creation_flags(CREATE_SUSPENDED);
        let mut child = command.spawn().unwrap();
        let job = SidecarJob::new().unwrap();
        job.assign(child.id()).unwrap();
        resume_suspended_child(child.id()).unwrap();
        drop(job);
        assert!(wait_for_child_exit(&mut child, Duration::from_secs(3)));
    }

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
    fn starts_packaged_server_with_its_cli_subcommand() {
        assert_eq!(
            sidecar_args(),
            ["server", "--port", "0", "--shutdown-on-stdin-eof"]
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
        let script = startup_error_script("<img src=x onerror=alert(1)>", false).unwrap();
        assert!(script.contains("Backend unavailable"));
        assert!(script.contains("document.documentElement.lang"));
        assert!(script.contains("status.setAttribute('role', 'status')"));
        assert!(script.contains("retry.focus()"));
        assert!(script.contains("status.textContent"));
        assert!(script.contains("invoke('restart_backend')"));
        assert!(!script.contains(".innerHTML"));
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
    #[allow(clippy::assertions_on_constants)]
    fn sidecar_startup_budget_covers_cold_onefile_extraction() {
        assert!(SIDECAR_PORT_STARTUP_TIMEOUT_SECONDS >= 90);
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
