"""Central local-first outbound network access policy for Mesh2CAD Studio (§0.1–0.3).

By default, all runtime outbound HTTP/socket traffic is restricted strictly to
verified loopback addresses (127.0.0.1, ::1, localhost). External cloud AI,
telemetry, remote code, and hidden downloads are blocked. Self-hosted LAN
endpoints (e.g. Meta Quest 3 on local Wi-Fi) require explicit opt-in via
`allow_lan=True` and are validated after DNS resolution and across HTTP redirects.
"""

from __future__ import annotations

import contextlib
from http.client import HTTPMessage
from types import TracebackType
import ipaddress
import logging
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import IO, Any, Iterator, cast

logger = logging.getLogger(__name__)

_PROHIBITED_CLOUD_SUFFIXES = (
    "openai.com",
    "anthropic.com",
    "googleapis.com",
    "generativelanguage.googleapis.com",
    "huggingface.co",
    "hf.co",
    "replicate.com",
    "together.ai",
    "together.xyz",
    "cohere.ai",
    "mistral.ai",
    "groq.com",
    "perplexity.ai",
    "jev.ai",
    "sentry.io",
    "posthog.com",
    "mixpanel.com",
)


class NetworkPolicyViolation(PermissionError):
    """Raised when runtime code attempts prohibited outbound network access."""


def enforce_offline_env_defaults() -> None:
    """Lock standard ML/HF hubs into offline mode during normal runtime."""
    if os.environ.get("SCAN2CAD_INSTALLER_MODE") != "1":
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
        os.environ.setdefault("DO_NOT_TRACK", "1")


def _host_is_prohibited_cloud(hostname: str) -> bool:
    host = hostname.strip().lower().rstrip(".")
    for suffix in _PROHIBITED_CLOUD_SUFFIXES:
        if host == suffix or host.endswith("." + suffix):
            return True
    return False


def _validate_resolved_ips(
    hostname: str, port: int | None, *, allow_lan: bool = False
) -> list[str]:
    try:
        addr_infos = socket.getaddrinfo(hostname, port or 80, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise NetworkPolicyViolation(
            f"LOCAL_NETWORK_POLICY_DNS_FAILED: host={hostname!r} ({exc})"
        ) from exc

    if not addr_infos:
        raise NetworkPolicyViolation(
            f"LOCAL_NETWORK_POLICY_NO_ADDRESS: host={hostname!r}"
        )

    resolved: list[str] = []
    for info in addr_infos:
        raw_ip = cast(str, info[4][0])
        # Strip IPv6 zone ID if present (e.g. ::1%lo)
        ip_str = raw_ip.split("%", 1)[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if ip_obj.is_loopback:
            resolved.append(ip_str)
            continue
        if allow_lan and (ip_obj.is_private and not ip_obj.is_unspecified):
            resolved.append(ip_str)
            continue
        raise NetworkPolicyViolation(
            f"OUTBOUND_NETWORK_BLOCKED: host={hostname!r} resolved to non-local IP {ip_str!r}"
        )
    return resolved


def assert_local_url(url: str, *, allow_lan: bool = False) -> urllib.parse.ParseResult:
    """Validate that `url` points strictly to loopback (or approved private LAN)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise NetworkPolicyViolation(f"UNSUPPORTED_URL_SCHEME: {parsed.scheme!r}")
    hostname = parsed.hostname
    if not isinstance(hostname, str) or not hostname:
        raise NetworkPolicyViolation(f"MISSING_URL_HOSTNAME: {url!r}")
    if _host_is_prohibited_cloud(hostname):
        raise NetworkPolicyViolation(f"PROHIBITED_CLOUD_HOST: {hostname!r}")

    # Fast check if literal IP
    try:
        ip_obj = ipaddress.ip_address(hostname.split("%", 1)[0])
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if ip_obj.is_loopback:
            return parsed
        if allow_lan and ip_obj.is_private and not ip_obj.is_unspecified:
            return parsed
        raise NetworkPolicyViolation(
            f"OUTBOUND_NETWORK_BLOCKED: literal IP {hostname!r} outside local policy"
        )

    _validate_resolved_ips(hostname, parsed.port, allow_lan=allow_lan)
    return parsed


def is_local_allowed_url(url: str, *, allow_lan: bool = False) -> bool:
    """Boolean predicate wrapper around `assert_local_url`."""
    try:
        assert_local_url(url, allow_lan=allow_lan)
        return True
    except NetworkPolicyViolation:
        return False


class _LocalPolicyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_lan: bool = False) -> None:
        self.allow_lan = allow_lan

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        assert_local_url(str(newurl), allow_lan=self.allow_lan)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class LocalResponse(tuple[int, bytes]):
    """Tuple of (status: int, data: bytes) supporting HTTPResponse context manager interface."""

    def __new__(cls, status: int, data: bytes) -> LocalResponse:
        return super().__new__(cls, (status, data))

    @property
    def status(self) -> int:
        return self[0]

    @property
    def code(self) -> int:
        return self[0]

    def read(self, amt: int | None = None) -> bytes:
        if amt is None:
            return self[1]
        return self[1][:amt]

    def decode(self, encoding: str = "utf-8", errors: str = "strict") -> str:
        return self[1].decode(encoding, errors)

    def __enter__(self) -> "LocalResponse":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        return None


def safe_local_urlopen(
    request_or_url: str | urllib.request.Request,
    *,
    timeout: float = 2.0,
    max_bytes: int = 2 * 1024 * 1024,
    allow_lan: bool = False,
) -> LocalResponse:
    """Open an HTTP URL strictly within local policy with bounded read."""
    url = request_or_url if isinstance(request_or_url, str) else request_or_url.full_url
    assert_local_url(url, allow_lan=allow_lan)
    opener = urllib.request.build_opener(
        _LocalPolicyRedirectHandler(allow_lan=allow_lan)
    )
    req = (
        urllib.request.Request(request_or_url)
        if isinstance(request_or_url, str)
        else request_or_url
    )
    with opener.open(req, timeout=timeout) as resp:
        status = int(getattr(resp, "status", 200))
        data = resp.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError(f"LOCAL_RESPONSE_EXCEEDS_MAX_BYTES ({max_bytes})")
        return LocalResponse(status, data)


@contextlib.contextmanager
def strict_egress_guard(*, allow_lan: bool = False) -> Iterator[None]:
    """Context manager blocking non-local socket TCP connections at runtime."""
    orig_create_conn = socket.create_connection

    def guarded_create_connection(
        address: tuple[str, int],
        timeout: Any = cast(Any, socket)._GLOBAL_DEFAULT_TIMEOUT,
        source_address: tuple[str, int] | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> socket.socket:
        host, port = address[0], address[1]
        if _host_is_prohibited_cloud(str(host)):
            raise NetworkPolicyViolation(f"EGRESS_BLOCKED_CLOUD_HOST: {host!r}")
        _validate_resolved_ips(
            str(host), int(port) if port else None, allow_lan=allow_lan
        )
        return orig_create_conn(address, timeout, source_address, *args, **kwargs)

    setattr(socket, "create_connection", guarded_create_connection)
    try:
        yield
    finally:
        setattr(socket, "create_connection", orig_create_conn)
