"""Local-only settings and guest camera regression tests, no robot or real key."""
import asyncio
import tempfile
import threading
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from greeter.field_desk import ASSETS, HOST, ORIGIN, camera_port, make_app, save_key
from greeter.config import load_dotenv
from greeter.camera_access import CameraAccess
from greeter.server import make_app as scanner_app

FAKE_KEY = "sk-proj-test-only-not-a-real-key"
JPEG = b"\xff\xd8test\xff\xd9"


class FieldDeskTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.env = self.root / ".env"
        self.env.write_text("# keep\nEVENT_NAME=Demo\nOPENAI_API_KEY=old\n")
        self.client = TestClient(TestServer(make_app(self.root)))
        await self.client.start_server()
        self.headers = {"Host": HOST}

    async def asyncTearDown(self):
        await self.client.close()
        self.tmp.cleanup()

    async def test_key_write_only_and_preserves_settings(self):
        response = await self.client.get("/api/settings", headers=self.headers)
        state = await response.json()
        self.assertTrue(state["configured"])
        self.assertNotIn("old", str(state))
        headers = {**self.headers, "Origin": ORIGIN, "X-Reachy-Token": state["token"]}
        response = await self.client.post("/api/settings/key", headers=headers, json={"key": FAKE_KEY})
        self.assertEqual(response.status, 200)
        self.assertEqual(await response.json(), {"configured": True})
        self.assertEqual(self.env.read_text(), f"# keep\nEVENT_NAME=Demo\nOPENAI_API_KEY={FAKE_KEY}\n")
        response = await self.client.get("/api/settings", headers=self.headers)
        self.assertNotIn(FAKE_KEY, await response.text())

    async def test_reject_cross_origin_missing_token_and_invalid_key(self):
        state = await (await self.client.get("/api/settings", headers=self.headers)).json()
        for headers in (
            {**self.headers, "Origin": "https://other.example", "X-Reachy-Token": state["token"]},
            {**self.headers, "Origin": ORIGIN},
            {"Host": "evil.example", "Origin": ORIGIN, "X-Reachy-Token": state["token"]},
        ):
            response = await self.client.post("/api/settings/key", headers=headers, json={"key": FAKE_KEY})
            self.assertEqual(response.status, 403)
        response = await self.client.post("/api/settings/key",
            headers={**self.headers, "Origin": ORIGIN, "X-Reachy-Token": state["token"]},
            json={"key": FAKE_KEY + "\nEVENT_NAME=Injected"})
        self.assertEqual(response.status, 400)
        self.assertIn("OPENAI_API_KEY=old", self.env.read_text())
        self.assertEqual((await self.client.get("/.env", headers=self.headers)).status, 404)

    async def test_proxy_protected_and_unavailable(self):
        async with TestServer(scanner_app(asyncio.Queue(), self.root / "debug.log",
                                          preview_frame=lambda: JPEG)) as scanner:
            with patch.dict("os.environ", {"GREETER_PORT": str(scanner.port)}):
                response = await self.client.get("/api/camera", headers=self.headers)
                self.assertEqual(response.status, 200)
                self.assertEqual(await response.read(), JPEG)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual((await self.client.get("/api/camera",
                    headers={**self.headers, "Origin": "https://other.example"})).status, 403)
            async with TestClient(scanner) as direct:
                self.assertEqual((await direct.get("/camera-frame")).status, 403)
        async with TestServer(scanner_app(asyncio.Queue(), self.root / "debug.log")) as scanner:
            with patch.dict("os.environ", {"GREETER_PORT": str(scanner.port)}):
                self.assertEqual((await self.client.get("/api/camera", headers=self.headers)).status, 503)

    async def test_static_assets_and_private_files(self):
        assets = Path(__file__).resolve().parent.parent / "field-desk"
        shutil.copytree(assets, self.root / "field-desk")
        for name in sorted(ASSETS):
            response = await self.client.get("/" + name, headers=self.headers)
            self.assertEqual(response.status, 200, name)
            self.assertEqual(response.headers.get("Cache-Control"), "no-store")
            self.assertTrue(await response.read(), name)
        homepage = await self.client.get("/", headers=self.headers)
        self.assertIn("Guest camera", await homepage.text())
        for path in ("/.env", "/requirements.txt", "/greeter/main.py", "/logs"):
            self.assertEqual((await self.client.get(path, headers=self.headers)).status, 404)

    def test_shared_env_parser_and_port(self):
        self.env.write_text('export OPENAI_API_KEY="saved"\n GREETER_PORT = "8875"\n', encoding="utf-8-sig")
        self.assertEqual(load_dotenv(self.env, {"OPENAI_API_KEY": "expired"})["OPENAI_API_KEY"], "saved")
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(camera_port(self.env), 8875)
        with patch.dict("os.environ", {"GREETER_PORT": "9000"}):
            self.assertEqual(camera_port(self.env), 9000)
        with patch.dict("os.environ", {"GREETER_PORT": "8766"}):
            with self.assertRaises(ValueError):
                camera_port(self.env)

    async def test_camera_failure_does_not_break_checkin(self):
        queue = asyncio.Queue()
        def fail():
            raise RuntimeError("Camera disconnected")
        async with TestClient(TestServer(scanner_app(queue, self.root / "debug.log", preview_frame=fail))) as scanner:
            response = await scanner.get("/camera-frame", headers={"X-Reachy-Preview": "1"})
            self.assertEqual(response.status, 503)
            response = await scanner.post("/scan", json={"kind": "success", "name": "Test Guest"})
            self.assertEqual(response.status, 200)
            self.assertEqual(queue.get_nowait().name, "Test Guest")
            self.assertEqual((await scanner.get("/health")).status, 200)

    def test_preview_does_not_compete_for_camera(self):
        started = threading.Event()
        release = threading.Event()
        calls = []
        def capture():
            calls.append("read")
            started.set()
            release.wait(2)
            return JPEG
        access = CameraAccess(capture)
        thread = threading.Thread(target=access.read)
        thread.start()
        try:
            self.assertTrue(started.wait(1))
            self.assertIsNone(access.try_read())
            self.assertEqual(calls, ["read"])
        finally:
            release.set()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(access.try_read(), JPEG)

    def test_duplicate_keys_removed(self):
        self.env.write_text("OPENAI_API_KEY=old\nX=1\nOPENAI_API_KEY=older\n")
        save_key(self.env, FAKE_KEY)
        self.assertEqual(self.env.read_text(), f"OPENAI_API_KEY={FAKE_KEY}\nX=1\n")


if __name__ == "__main__":
    unittest.main()
