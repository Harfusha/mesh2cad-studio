import ast
from pathlib import Path
import pytest
pytestmark = pytest.mark.unit


def test_terminal_websocket_rejects_non_loopback_host_before_authentication():
    source = Path("scan2cad_recovery/routes/terminal.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    function = next(
        node for node in ast.walk(module)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "terminal_websocket"
    )
    body = ast.unparse(function)
    guard = "websocket.url.hostname not in ('127.0.0.1', 'localhost')"
    assert guard in body
    assert "'testserver'" not in body
    assert body.index(guard) < body.index("websocket.cookies.get")


def test_http_middleware_checks_loopback_host_and_origin_before_routing():
    source = Path("scan2cad_recovery/api.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    function = next(
        node for node in ast.walk(module)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "origin_guard"
    )
    body = ast.unparse(function)
    host_guard = "request.url.hostname not in ('127.0.0.1', 'localhost')"
    origin_guard = "origin and origin != expected_origin"
    csrf_guard = "request.method not in {'GET', 'HEAD', 'OPTIONS'} and request.cookies.get('scan2cad_session') and (not origin)"

    assert host_guard in body
    assert "'testserver'" not in body
    assert origin_guard in body
    assert csrf_guard in body
    assert body.index(host_guard) < body.index("await call_next(request)")
    assert body.index(origin_guard) < body.index("await call_next(request)")
    assert body.index(csrf_guard) < body.index("await call_next(request)")


def test_studio_auth_cookie_is_http_only_secure_and_strict_same_site():
    source = Path("scan2cad_recovery/api.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    function = next(
        node for node in ast.walk(module)
        if isinstance(node, ast.FunctionDef) and node.name == "studio_entry"
    )
    body = ast.unparse(function)

    assert "httponly=True" in body
    assert "secure=request.url.scheme == 'https'" in body
    assert "samesite='strict'" in body
    assert "path='/api/v1'" in body


def test_websocket_origin_and_session_auth_run_before_accept():
    source = Path("scan2cad_recovery/routes/terminal.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    function = next(
        node for node in ast.walk(module)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "terminal_websocket"
    )
    body = ast.unparse(function)
    origin_check = "origin and origin != expected_origin"
    cookie_auth = "websocket.cookies.get('scan2cad_session', '')"

    assert origin_check in body
    assert cookie_auth in body
    assert body.index(origin_check) < body.index(cookie_auth) < body.index("websocket.accept()")


def test_terminal_is_opt_in_and_tauri_sidecar_does_not_enable_it():
    api_source = Path("scan2cad_recovery/api.py").read_text(encoding="utf-8")
    server_source = Path("scan2cad_recovery/server.py").read_text(encoding="utf-8")
    tauri_source = Path("src-tauri/src/main.rs").read_text(encoding="utf-8")

    api_module = ast.parse(api_source)
    create_app = next(node for node in ast.walk(api_module) if isinstance(node, ast.FunctionDef) and node.name == "create_app")
    assert "enable_terminal: bool=False" in ast.unparse(create_app)
    assert '"--enable-terminal"' in server_source
    assert '.args(sidecar_args())' in tauri_source
    assert 'fn sidecar_args() -> [&\'static str; 3]' in tauri_source
    assert '["server", "--port", "0"]' in tauri_source
    assert '"--enable-terminal"' not in tauri_source
