"""Control an existing workflow through the local Studio REST API."""

from __future__ import annotations

import argparse
import http.client
import ipaddress
import json
import os
import sys
from typing import IO
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

_MAX_RESPONSE_BYTES = 1024 * 1024
_HTTP_TIMEOUT_SECONDS = 15


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
        newurl: str,
    ) -> None:
        return None


def _endpoint(value: str) -> str:
    try:
        parsed = urlsplit(value)
        address = ipaddress.ip_address(parsed.hostname or "")
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Endpoint must use a literal loopback IP address") from exc
    if port is None:
        raise ValueError("Endpoint must include an explicit port")
    if (
        parsed.scheme != "http"
        or not address.is_loopback
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
        or not 1 <= port <= 65535
    ):
        raise ValueError("Endpoint must be an http loopback origin")
    host = f"[{address.compressed}]" if address.version == 6 else address.compressed
    return urlunsplit(("http", f"{host}:{port}", "", "", ""))


def _request(
    endpoint: str,
    token: str,
    workflow_id: str,
    action: str,
    project_id: str | None = None,
    *,
    method: str = "POST",
) -> tuple[int, object]:
    workflow_path = quote(workflow_id, safe="")
    if method == "GET" and action == "status" and project_id is not None:
        path = (
            f"/api/v1/projects/{quote(project_id, safe='')}/workflows/"
            f"{workflow_path}"
        )
    elif (
        method == "POST"
        and project_id is None
        and action in ("pause", "resume", "cancel")
    ):
        path = f"/api/v1/workflows/{workflow_path}/{action}"
    elif method == "POST" and project_id is not None and action == "resume":
        path = f"/api/v1/projects/{quote(project_id, safe='')}/workflows/{workflow_path}/resume"
    else:
        raise ValueError("Unsupported workflow request")
    url = f"{endpoint}{path}"
    request = Request(
        url,
        data=b"" if method == "POST" else None,
        method=method,
        headers={"Authorization": f"Bearer {token}"},
    )
    opener = build_opener(ProxyHandler({}), _NoRedirect)
    try:
        response = opener.open(request, timeout=_HTTP_TIMEOUT_SECONDS)
    except HTTPError as exc:
        response = exc
    except URLError as exc:
        return 3, {
            "error": "CONNECTION_TIMEOUT"
            if isinstance(exc.reason, TimeoutError)
            else "CONNECTION_ERROR"
        }
    except TimeoutError:
        return 3, {"error": "CONNECTION_TIMEOUT"}
    except (OSError, http.client.HTTPException):
        return 3, {"error": "CONNECTION_ERROR"}
    try:
        declared_length = response.headers.get("Content-Length")
        if declared_length is not None:
            try:
                declared_length = int(declared_length)
            except ValueError:
                return 3, {"error": "CONNECTION_ERROR"}
            if declared_length < 0:
                return 3, {"error": "CONNECTION_ERROR"}
            if declared_length > _MAX_RESPONSE_BYTES:
                return 1, {
                    "http_status": response.status,
                    "error": "RESPONSE_TOO_LARGE",
                    "max_bytes": _MAX_RESPONSE_BYTES,
                }
        try:
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
        except TimeoutError:
            return 3, {"error": "READ_TIMEOUT"}
        except (OSError, http.client.HTTPException):
            return 3, {"error": "CONNECTION_ERROR"}
        status = response.status
        if len(raw) > _MAX_RESPONSE_BYTES:
            return 1, {
                "http_status": status,
                "error": "RESPONSE_TOO_LARGE",
                "max_bytes": _MAX_RESPONSE_BYTES,
            }
        if declared_length is not None and len(raw) != declared_length:
            return 3, {"error": "CONNECTION_ERROR"}
        try:
            body = json.loads(raw) if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = raw.decode("utf-8", errors="replace")
        return (0 if 200 <= status < 300 else 1), {"http_status": status, "body": body}
    finally:
        response.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Control an existing workflow on an authenticated local Studio server.",
        epilog="Set SCAN2CAD_SESSION_TOKEN to the server's session token.",
    )
    parser.add_argument("action", choices=("pause", "resume", "cancel"))
    parser.add_argument("workflow_id", help="ID of the existing workflow")
    parser.add_argument(
        "--endpoint", required=True, help="HTTP loopback IP and port from server startup"
    )
    parser.add_argument(
        "--project", help="project ID for adaptive resume (only with resume)"
    )
    args = parser.parse_args(argv)
    if args.project is not None and args.action != "resume":
        parser.error("--project is only valid with resume")
    if args.project == "":
        parser.error("--project must not be empty")
    try:
        endpoint = _endpoint(args.endpoint)
    except ValueError as exc:
        parser.error(str(exc))
    token = os.environ.get("SCAN2CAD_SESSION_TOKEN")
    if not token:
        print(json.dumps({"error": "SCAN2CAD_SESSION_TOKEN is required"}), file=sys.stderr)
        return 2
    if "\r" in token or "\n" in token:
        print(json.dumps({"error": "SCAN2CAD_SESSION_TOKEN contains invalid line breaks"}), file=sys.stderr)
        return 2
    try:
        token.encode("latin-1")
    except UnicodeEncodeError:
        print(json.dumps({"error": "SCAN2CAD_SESSION_TOKEN has unsupported characters"}), file=sys.stderr)
        return 2
    code, result = _request(endpoint, token, args.workflow_id, args.action, args.project)
    print(json.dumps(_redact(result, token), ensure_ascii=False))
    return code


def _redact(value: object, secret: str) -> object:
    if isinstance(value, str):
        return value.replace(secret, "[REDACTED]")
    if isinstance(value, list):
        return [_redact(item, secret) for item in value]
    if isinstance(value, dict):
        return {
            _redact(key, secret): _redact(item, secret)
            for key, item in value.items()
        }
    return value


if __name__ == "__main__":
    sys.exit(main())
