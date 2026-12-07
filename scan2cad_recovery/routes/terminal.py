"""Opt-in local terminal WebSocket."""

from __future__ import annotations

import asyncio
import hmac
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect


def _parse_terminal_resize_message(message: str) -> tuple[bool, tuple[int, int] | None]:
    try:
        payload = json.loads(message)
    except json.JSONDecodeError:
        return False, None
    if not isinstance(payload, dict) or "resize" not in payload:
        return False, None
    dimensions = payload["resize"]
    if not isinstance(dimensions, dict):
        return True, None
    cols, rows = dimensions.get("cols"), dimensions.get("rows")
    if (
        isinstance(cols, bool)
        or not isinstance(cols, int)
        or isinstance(rows, bool)
        or not isinstance(rows, int)
    ):
        return True, None
    return True, (cols, rows)


def create_terminal_router(token: str, *, enable_terminal: bool) -> APIRouter:
    router = APIRouter()

    @router.websocket("/api/v1/terminal/ws")
    async def terminal_websocket(websocket: WebSocket) -> None:
        if not enable_terminal:
            await websocket.close(code=1008, reason="TERMINAL_DISABLED")
            return
        if websocket.url.hostname not in ("127.0.0.1", "localhost"):
            await websocket.close(code=1008, reason="HOST_DENIED")
            return
        origin = websocket.headers.get("origin")
        origin_scheme = "https" if websocket.url.scheme == "wss" else "http"
        expected_origin = f"{origin_scheme}://{websocket.headers.get('host', '')}"
        if origin and origin != expected_origin:
            await websocket.close(code=1008, reason="ORIGIN_DENIED")
            return
        # Browser sessions use an HttpOnly same-origin cookie; API clients may use a bearer header.
        cookie_token = websocket.cookies.get("scan2cad_session", "")
        auth_header = websocket.headers.get("authorization", "")
        bearer = auth_header[7:] if auth_header.startswith("Bearer ") else ""
        try:
            cookie_valid = hmac.compare_digest(cookie_token, token)
        except Exception:
            cookie_valid = False
        try:
            bearer_valid = hmac.compare_digest(bearer, token)
        except Exception:
            bearer_valid = False
        if not cookie_valid and not bearer_valid:
            await websocket.close(code=1008)
            return
        if not origin and cookie_valid and not bearer_valid:
            await websocket.close(code=1008, reason="ORIGIN_REQUIRED")
            return

        await websocket.accept()
        from ..conpty_terminal import ConPTYSession

        loop = asyncio.get_running_loop()
        session = ConPTYSession()
        started = session.start(loop=loop)
        if not started:
            await websocket.send_text("Failed to spawn ConPTY terminal process\r\n")
            await websocket.close(code=1011)
            return

        async def send_output() -> None:
            while session.is_alive():
                try:
                    if session.queue is None:
                        await asyncio.sleep(0.1)
                        continue
                    data = await asyncio.wait_for(session.queue.get(), timeout=0.5)
                    text = data.decode("utf-8", errors="replace")
                    await websocket.send_text(text)
                except asyncio.TimeoutError:
                    continue
                except Exception:
                    break

        sender_task = asyncio.create_task(send_output())

        try:
            while True:
                msg = await websocket.receive_text()
                is_resize, dimensions = _parse_terminal_resize_message(msg)
                if is_resize:
                    if dimensions is None:
                        continue
                    try:
                        session.resize(*dimensions)
                    except Exception:
                        pass
                else:
                    session.write(msg)
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            sender_task.cancel()
            session.close()

    return router
