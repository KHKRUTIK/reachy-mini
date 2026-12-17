"""Supervisor and local HTTP tests. No hardware, API key or child robot processes."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

from greeter.live_control import LiveControl, choose_port, last_voice_state
from greeter.field_desk import make_app, HOST, ORIGIN


class FakeProcess:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code


class LiveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".env").write_text("OPENAI_API_KEY=sk-test-only\n")
        self.live = LiveControl(self.root)
        self.live.supported = True

    async def asyncTearDown(self):
        await self.live.close()
        self.tmp.cleanup()

    def test_port_detection(self):
        self.assertEqual(choose_port(["COM5"], ""), "COM5")
        self.assertEqual(choose_port(["COM5", "COM7"], "COM7"), "COM7")
        for ports, requested in [([], ""), (["COM5", "COM7"], ""), (["COM5"], "COM7")]:
            with self.assertRaises(ValueError):
                choose_port(ports, requested)

    def test_voice_reconnect_markers(self):
        self.assertFalse(last_voice_state(""))
        self.assertTrue(last_voice_state("realtime connected (model)"))
        self.assertFalse(last_voice_state("realtime connected (model)\nrealtime session dropped;"))
        self.assertTrue(last_voice_state("realtime session dropped;\nrealtime connected (model)"))
        self.assertTrue(last_voice_state("normal transcript", True))

    async def test_missing_usb_no_process_spawned(self):
        with patch("greeter.live_control.usb_ports", return_value=[]), \
                patch("greeter.live_control.importlib.metadata.entry_points", return_value=[1]), \
                patch.object(self.live, "_spawn") as spawn:
            self.live.start("greeter")
            await self.live.task
            self.assertEqual(self.live.state, "error")
            self.assertIn("No USB", self.live.message)
            spawn.assert_not_called()

    async def test_occupied_port_no_process_spawned(self):
        with patch("greeter.live_control.usb_ports", return_value=["COM5"]), \
                patch("greeter.live_control.importlib.metadata.entry_points", return_value=[1]), \
                patch("greeter.live_control.port_busy", return_value=True), \
                patch.object(self.live, "_spawn") as spawn:
            self.live.start("greeter")
            await self.live.task
            self.assertIn("8000 is already in use", self.live.message)
            spawn.assert_not_called()

    async def test_start_voice_stop_order_and_duplicate_start(self):
        procs, stopped, launched = [], [], []
        def spawn(args, log, env):
            launched.append((args, env["REACHY_MODE"]))
            proc = FakeProcess()
            procs.append(proc)
            log.write_text("Daemon started successfully" if len(procs) == 1 else "realtime connected (test)")
            return proc
        async def stop(proc):
            if proc:
                stopped.append(proc)
                proc.code = 0
            return True
        with patch("greeter.live_control.usb_ports", return_value=["COM5"]), \
                patch("greeter.live_control.importlib.metadata.entry_points", return_value=[1]), \
                patch("greeter.live_control.port_busy", side_effect=[False, True]), \
                patch.object(self.live, "_spawn", side_effect=spawn), \
                patch.object(self.live, "_terminate", side_effect=stop), \
                patch.object(self.live, "_post", new=AsyncMock(return_value=True)) as post:
            self.live.start("translator")
            with self.assertRaises(RuntimeError):
                self.live.start("greeter")
            for _ in range(100):
                if self.live.state == "running":
                    break
                await asyncio.sleep(.01)
            self.assertEqual(self.live.state, "running")
            self.assertEqual(launched[1][1], "translator")
            self.assertIn("greeter.main", launched[1][0])
            self.live.stop()
            await self.live.task
            self.assertEqual(stopped, [procs[1], procs[0]])
            self.assertEqual(self.live.state, "idle")
            self.assertIn("/api/media/tracking/disable", [x.args[0] for x in post.await_args_list])

    async def test_stop_during_start_does_not_launch_app(self):
        daemon = FakeProcess()
        async def stop(proc):
            if proc:
                proc.code = 0
            return True
        with patch("greeter.live_control.usb_ports", return_value=["COM5"]), \
                patch("greeter.live_control.importlib.metadata.entry_points", return_value=[1]), \
                patch("greeter.live_control.port_busy", return_value=False), \
                patch.object(self.live, "_spawn", return_value=daemon) as spawn, \
                patch.object(self.live, "_terminate", side_effect=stop):
            self.live.start("compliment")
            for _ in range(100):
                if spawn.called:
                    break
                await asyncio.sleep(.01)
            self.live.stop()
            await self.live.task
            self.assertEqual(spawn.call_count, 1)
            self.assertEqual(daemon.code, 0)
            self.assertEqual(self.live.state, "idle")

    async def test_http_permissions_and_validation(self):
        with patch.object(self.live, "start") as start, patch.object(self.live, "stop") as stop:
            async with TestClient(TestServer(make_app(self.root, self.live))) as client:
                headers = {"Host": HOST}
                token = (await (await client.get("/api/settings", headers=headers)).json())["token"]
                valid = {**headers, "Origin": ORIGIN, "X-Reachy-Token": token}
                for path in ("/api/live/start", "/api/live/stop"):
                    response = await client.post(path, headers=headers, json={})
                    self.assertEqual(response.status, 403)
                start.assert_not_called()
                stop.assert_not_called()
                response = await client.post("/api/live/start", headers=valid, json={"mode":["greeter"]})
                self.assertEqual(response.status, 400)
                response = await client.post("/api/live/start", headers=valid, json={"mode":"translator", "serialPort":"com5"})
                self.assertEqual(response.status, 202)
                start.assert_called_once_with("translator", "COM5")
                response = await client.post("/api/live/stop", headers=valid, json={})
                self.assertEqual(response.status, 202)
                response = await client.get("/api/live", headers=headers)
                self.assertNotIn("sk-test-only", await response.text())

    async def test_invalid_mode_and_port(self):
        for mode, port in (("greeter+translator", ""), ("greeter", "COM5 & cmd")):
            with self.assertRaises(ValueError):
                self.live.start(mode, port)
