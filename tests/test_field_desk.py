"""Local-only settings and guest camera regression tests, no robot or real key."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from greeter.field_desk import HOST, ORIGIN, make_app, save_key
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

    def test_duplicate_keys_removed(self):
        self.env.write_text("OPENAI_API_KEY=old\nX=1\nOPENAI_API_KEY=older\n")
        save_key(self.env, FAKE_KEY)
        self.assertEqual(self.env.read_text(), f"OPENAI_API_KEY={FAKE_KEY}\nX=1\n")


if __name__ == "__main__":
    unittest.main()
