"""Local-only Field Desk static host, write-only API-key settings and guest camera proxy."""
from __future__ import annotations

import os
import re
import secrets
import tempfile
import sys
import webbrowser
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

from greeter.config import load_dotenv
from greeter.live_control import LiveControl

ROOT = Path(__file__).resolve().parent.parent
PORT = 8766
HOST = f"127.0.0.1:{PORT}"
ORIGIN = f"http://{HOST}"
ASSETS = {
    "index.html", "guest.html", "guest.js", "operator-settings.js",
    "portrait-motion.js", "reachy-face-logo.png", "reachy-full-robot.png",
}
KEY_LINE = re.compile(r"^\s*(?:export\s+)?OPENAI_API_KEY\s*=")
KEY_VALUE = re.compile(r"sk-[A-Za-z0-9_-]{8,500}\Z")


def read_env(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def configured(path: Path) -> bool:
    return any(line.split("=", 1)[1].strip().strip('"\'') for line in read_env(path).splitlines()
               if KEY_LINE.match(line))


def save_key(path: Path, key: str) -> None:
    if not isinstance(key, str) or not KEY_VALUE.fullmatch(key):
        raise ValueError("Invalid key format")
    lines = read_env(path).splitlines()
    result = []
    replaced = False
    for line in lines:
        if KEY_LINE.match(line):
            if not replaced:
                result.append("OPENAI_API_KEY=" + key)
                replaced = True
        else:
            result.append(line)
    if not replaced:
        result.append("OPENAI_API_KEY=" + key)
    # Replace atomically; the temporary credential file is Git-ignored.
    fd, name = tempfile.mkstemp(prefix=".env.", suffix=".tmp", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write("\n".join(result) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def camera_port(path: Path) -> int:
    value = load_dotenv(path).get("GREETER_PORT")
    port = int(value or 8765)
    if not 1 <= port <= 65535 or port == PORT:
        raise ValueError("GREETER_PORT must be a valid separate port")
    return port


def make_app(root: Path = ROOT, live: LiveControl | None = None) -> web.Application:
    env_path = root / ".env"
    token = secrets.token_urlsafe(32)
    live = live if live is not None else LiveControl(root)

    @web.middleware
    async def local_only(request, handler):
        if request.host != HOST:
            return web.Response(status=403)
        # Reject cross-origin requests rather than expose settings or camera to websites.
        if request.headers.get("Origin") not in (None, ORIGIN):
            return web.Response(status=403)
        if request.headers.get("Sec-Fetch-Site") == "cross-site" and request.path.startswith("/api/"):
            return web.Response(status=403)
        response = await handler(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    async def asset(request):
        name = request.match_info.get("name", "index.html")
        if name not in ASSETS:
            raise web.HTTPNotFound()
        return web.FileResponse(root / "field-desk" / name)

    async def settings(request):
        return web.json_response({"configured": configured(env_path), "token": token})

    async def update_key(request):
        if (request.headers.get("Origin") != ORIGIN
                or not secrets.compare_digest(request.headers.get("X-Reachy-Token", ""), token)):
            return web.json_response({"error": "Request not authorised"}, status=403)
        if request.content_type != "application/json":
            return web.json_response({"error": "JSON required"}, status=415)
        try:
            body = await request.json()
            key = body.get("key") if isinstance(body, dict) else None
            save_key(env_path, key)
        except (ValueError, TypeError):
            return web.json_response({"error": "Enter a valid OpenAI API key."}, status=400)
        except OSError:
            return web.json_response({"error": "Could not write .env. Check folder permissions."}, status=500)
        return web.json_response({"configured": True})

    async def live_status(request):
        return web.json_response(live.status())

    async def live_action(request):
        if (request.headers.get("Origin") != ORIGIN
                or not secrets.compare_digest(request.headers.get("X-Reachy-Token", ""), token)):
            return web.json_response({"error": "Request not authorised"}, status=403)
        if request.content_type != "application/json":
            return web.json_response({"error": "JSON required"}, status=415)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("Invalid live request.")
            if request.match_info["action"] == "start":
                mode, port = body.get("mode"), body.get("serialPort", "")
                if not isinstance(mode, str) or not isinstance(port, str):
                    raise ValueError("Select one valid mode and COM port.")
                live.start(mode, port.strip().upper())
            else:
                live.stop()
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except RuntimeError as exc:
            return web.json_response({"error": str(exc)}, status=409)
        return web.json_response(live.status(), status=202)

    async def cleanup(_app):
        await live.close()

    async def camera(request):
        try:
            async with ClientSession(timeout=ClientTimeout(total=2), trust_env=False) as session:
                async with session.get(
                    f"http://127.0.0.1:{camera_port(env_path)}/camera-frame",
                    headers={"X-Reachy-Preview": "1"}, allow_redirects=False,
                ) as response:
                    if response.status == 200 and response.content_type == "image/jpeg":
                        data = bytearray()
                        async for chunk in response.content.iter_chunked(65536):
                            data.extend(chunk)
                            if len(data) > 2_000_000:
                                return web.Response(status=503)
                        if data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"):
                            return web.Response(body=bytes(data), content_type="image/jpeg")
        except Exception:
            pass
        return web.Response(status=503)

    app = web.Application(middlewares=[local_only], client_max_size=2048)
    app.on_cleanup.append(cleanup)
    app.router.add_get("/api/live", live_status)
    app.router.add_post("/api/live/{action:start|stop}", live_action)
    app.router.add_get("/api/settings", settings)
    app.router.add_post("/api/settings/key", update_key)
    app.router.add_get("/api/camera", camera)
    app.router.add_get("/", asset)
    app.router.add_get("/{name}", asset)
    return app


if __name__ == "__main__":
    print(f"Reachy Field Desk: {ORIGIN}", flush=True)
    def ready(message):
        print(message, flush=True)
        if "--open-browser" in sys.argv:
            try:
                webbrowser.open(ORIGIN)
            except Exception:
                print(f"Open {ORIGIN} manually in your browser.", flush=True)
    web.run_app(make_app(), host="127.0.0.1", port=PORT, access_log=None, print=ready)
