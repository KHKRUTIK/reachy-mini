"""Local HTTP server that receives Luma scanner results from the Chrome extension."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from aiohttp import web

from greeter.checkin import ScanResult

_KINDS = {"success", "failure", "wrong_code", "already", "express_off"}


def make_app(
    queue: asyncio.Queue[ScanResult],
    debug_log_path: Path,
    clock: Callable[[], float] = time.monotonic,
    preview_frame: Callable[[], bytes | None] | None = None,
) -> web.Application:
    async def scan(request: web.Request) -> web.Response:
        if request.content_type != "application/json":  # blocks simple cross-site form/text posts
            return web.json_response({"ok": False, "error": "json only"}, status=415)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"ok": False, "error": "bad json"}, status=400)
        kind = body.get("kind") if isinstance(body, dict) else None
        name = body.get("name") if isinstance(body, dict) else None
        if kind not in _KINDS or not (name is None or isinstance(name, str)):
            return web.json_response({"ok": False, "error": "bad scan"}, status=400)
        queue.put_nowait(ScanResult(kind, name, clock()))
        return web.json_response({"ok": True})

    async def debug(request: web.Request) -> web.Response:
        if request.content_type != "application/json":
            return web.json_response({"ok": False, "error": "json only"}, status=415)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"ok": False}, status=400)
        text = str(body.get("text", "")) if isinstance(body, dict) else ""
        debug_log_path.parent.mkdir(parents=True, exist_ok=True)
        with debug_log_path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='milliseconds')} {text}\n")
        return web.json_response({"ok": True})

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"ok": True})

    preview_lock = asyncio.Lock()

    async def camera_frame(request: web.Request) -> web.Response:
        # The local Field Desk proxy is the only intended caller. No CORS or caching.
        headers = {"Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin"}
        if request.headers.get("X-Reachy-Preview") != "1":
            return web.Response(status=403, headers=headers)
        if preview_frame is None or preview_lock.locked():
            return web.Response(status=503, headers=headers)
        async with preview_lock:
            try:
                jpeg = await asyncio.to_thread(preview_frame)
            except Exception:
                jpeg = None
        if not jpeg:
            return web.Response(status=503, headers=headers)
        return web.Response(body=jpeg, content_type="image/jpeg", headers=headers)

    app = web.Application()
    app.router.add_get("/camera-frame", camera_frame)
    app.router.add_post("/scan", scan)
    app.router.add_post("/debug", debug)
    app.router.add_get("/health", health)
    return app


async def start_server(app: web.Application, port: int) -> web.AppRunner:
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    return runner
