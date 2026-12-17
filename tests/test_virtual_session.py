"""Exercise the actual HTTP control API with synthetic subprocesses and camera.

Windows signal delivery and the SDK are deliberately replaced by test doubles;
this does not emulate the physical robot or use a real OpenAI/Luma account.
"""
import asyncio
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from greeter.field_desk import HOST, ORIGIN, make_app
from greeter.live_control import LiveControl
from greeter.server import make_app as scanner_app


class VirtualSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_modes_through_http_start_stop_and_guest_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            live = LiveControl(root)
            live.supported = True
            calls, processes, launch_modes = [], [], []
            queue = asyncio.Queue()
            jpeg = b"\xff\xd8synthetic-test-frame\xff\xd9"

            async def volume(request):
                calls.append(("volume", (await request.json())["volume"]))
                return web.json_response({"ok": True})

            async def disable(_request):
                calls.append(("disable", None))
                return web.json_response({"ok": True})

            dummy = web.Application()
            dummy.router.add_post("/api/volume/set", volume)
            dummy.router.add_post("/api/media/tracking/disable", disable)

            def synthetic_spawn(args, logfile, env):
                app = "-m" in args
                if app:
                    launch_modes.append(env["REACHY_MODE"])
                marker = "realtime connected (synthetic)" if app else "Daemon started successfully"
                with logfile.open("w", encoding="utf-8") as stream:
                    proc = subprocess.Popen(
                        [sys.executable, "-u", "-c", f"import time; print({marker!r},flush=True); time.sleep(120)"],
                        stdout=stream, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
                processes.append(proc)
                return proc

            async def synthetic_stop(proc):
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    await asyncio.to_thread(proc.wait, timeout=5)
                return True

            try:
                async with TestServer(dummy) as daemon, TestServer(scanner_app(
                        queue, root / "scanner.log", preview_frame=lambda: jpeg)) as scanner:
                    daemon_url = str(daemon.make_url("")).rstrip("/")
                    (root / ".env").write_text(
                        f"OPENAI_API_KEY=sk-synthetic-test-only\nDAEMON_URL={daemon_url}\nGREETER_PORT={scanner.port}\nREACHY_VOLUME=60\n")
                    # Only simulate hardware/dependency discovery and process creation;
                    # actual lifecycle state, HTTP auth and daemon POST requests are used.
                    with patch("greeter.live_control.DAEMON", daemon_url), \
                            patch("greeter.live_control.importlib.metadata.entry_points", return_value=[1]), \
                            patch("greeter.live_control.usb_ports", return_value=["COM5"]), \
                            patch("greeter.live_control.port_busy", side_effect=lambda p: live.daemon is not None and live.daemon.poll() is None), \
                            patch.object(live, "_spawn", side_effect=synthetic_spawn), \
                            patch.object(live, "_terminate", side_effect=synthetic_stop):
                        async with TestClient(TestServer(make_app(root, live))) as client:
                            base = {"Host": HOST}
                            token = (await (await client.get("/api/settings", headers=base)).json())["token"]
                            headers = {**base, "Origin": ORIGIN, "X-Reachy-Token": token}

                            async def wait_for(state):
                                for _ in range(250):
                                    status = await (await client.get("/api/live", headers=base)).json()
                                    if status["state"] == state:
                                        return status
                                    if status["state"] == "error":
                                        self.fail(status["message"])
                                    await asyncio.sleep(.02)
                                self.fail(f"Expected {state}, got {status}")

                            for mode in ("greeter", "translator", "compliment"):
                                response = await client.post("/api/live/start", headers=headers, json={"mode": mode})
                                self.assertEqual(response.status, 202)
                                current = await wait_for("running")
                                self.assertEqual(current["mode"], mode)
                                self.assertTrue(current["voiceReady"])
                                self.assertTrue(current["daemonReady"])
                                if mode == "greeter":
                                    frame = await client.get("/api/camera", headers=base)
                                    self.assertEqual(frame.status, 200)
                                    self.assertEqual(await frame.read(), jpeg)
                                    async with TestClient(scanner) as luma:
                                        result = await luma.post("/scan", json={"kind":"success","name":"Virtual Guest"})
                                        self.assertEqual(result.status, 200)
                                    self.assertEqual(queue.get_nowait().name, "Virtual Guest")
                                response = await client.post("/api/live/stop", headers=headers, json={})
                                self.assertEqual(response.status, 202)
                                await wait_for("idle")
                                self.assertTrue(all(proc.poll() is not None for proc in processes))
                            self.assertEqual(launch_modes, ["greeter", "translator", "compliment"])
                            self.assertEqual(calls, [("volume", 60), ("disable", None)] * 3)
            finally:
                for proc in processes:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=5)
