"""Windows Field Desk supervisor. Only manages processes it starts itself."""
from __future__ import annotations

import asyncio
import importlib.metadata
import re
import signal
import socket
import subprocess
import sys
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout

from greeter.config import MODES, load_dotenv, load_settings

DAEMON = "http://127.0.0.1:8000"


def usb_ports() -> list[str]:
    try:
        from serial.tools.list_ports import comports
    except ImportError:
        raise ValueError("USB detection needs pyserial. Install requirements.txt in the project environment.") from None
    return sorted({p.device.upper() for p in comports()
                   if p.vid is not None and re.fullmatch(r"COM\d+", p.device.upper())})


def choose_port(ports: list[str], requested: str) -> str:
    if requested:
        if requested not in ports:
            raise ValueError("The selected USB COM port is not connected.")
        return requested
    if not ports:
        raise ValueError("No USB serial device detected. Connect and power on Reachy.")
    if len(ports) != 1:
        raise ValueError("Multiple USB serial devices: " + ", ".join(ports) +
                         ". Enter Reachy's COM port and retry.")
    return ports[0]


def port_busy(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def tail(path: Path) -> str:
    if not path.exists():
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 65536))
        return stream.read().decode("utf-8", errors="replace")


def last_voice_state(log: str, previous: bool = False) -> bool:
    connected = log.rfind("realtime connected (")
    dropped = max(log.rfind("realtime session closed;"), log.rfind("realtime session dropped;"))
    if connected < 0 and dropped < 0:
        return previous
    return connected > dropped


class LiveControl:
    def __init__(self, root: Path):
        self.root = root
        self.supported = sys.platform == "win32"
        self.state = "idle"
        self.message = "Connect and power on Reachy."
        self.mode = None
        self.serial_port = None
        self.daemon_ready = False
        self.voice_ready = False
        self.task = None
        self.stop_event = asyncio.Event()
        self.daemon = None
        self.app = None

    def status(self) -> dict:
        return dict(supported=self.supported, state=self.state, message=self.message,
                    mode=self.mode, serialPort=self.serial_port,
                    daemonReady=self.daemon_ready, voiceReady=self.voice_ready)

    def start(self, mode: str, port: str = "") -> None:
        if not self.supported:
            raise ValueError("Live launch is currently supported on Windows only.")
        if ((self.task is not None and not self.task.done()) or
                any(p is not None and p.poll() is None for p in (self.daemon, self.app))):
            raise RuntimeError("A live session is already active. Stop it first.")
        if mode not in MODES or not isinstance(port, str) or (port and not re.fullmatch(r"COM\d+", port)):
            raise ValueError("Select one mode and a valid COM port (or leave it blank).")
        self.mode, self.serial_port = mode, None
        self.state, self.message = "starting", "Checking USB and configuration…"
        self.daemon_ready = self.voice_ready = False
        self.stop_event = asyncio.Event()
        self.task = asyncio.create_task(self._run(mode, port))

    def stop(self) -> None:
        if self.task is not None and not self.task.done():
            self.state, self.message = "stopping", "Stopping Reachy…"
            self.stop_event.set()
        elif any(p is not None and p.poll() is None for p in (self.daemon, self.app)):
            self.state, self.message = "stopping", "Retrying shutdown…"
            self.task = asyncio.create_task(self._cleanup(None))

    async def close(self) -> None:
        self.stop()
        if self.task is not None:
            await self.task

    def _spawn(self, args, logfile, env):
        # A fresh process group permits Ctrl+Break without stopping Field Desk.
        with logfile.open("w", encoding="utf-8") as stream:
            return subprocess.Popen(args, cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                                    stdout=stream, stderr=subprocess.STDOUT,
                                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)

    async def _pause(self, seconds=0.5):
        try:
            await asyncio.wait_for(self.stop_event.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    async def _wait(self, predicate, process, timeout, failure):
        deadline = asyncio.get_running_loop().time() + timeout
        while not self.stop_event.is_set():
            if process.poll() is not None:
                raise ValueError(failure)
            if predicate():
                return True
            if asyncio.get_running_loop().time() >= deadline:
                raise ValueError(failure)
            await self._pause()
        return False

    async def _terminate(self, process) -> bool:
        if process is None or process.poll() is not None:
            return True
        try:
            process.send_signal(signal.CTRL_BREAK_EVENT)
            await asyncio.to_thread(process.wait, timeout=12)
            return True
        except (OSError, subprocess.TimeoutExpired):
            # Never kill arbitrary processes by name or port.
            try:
                process.kill()
                await asyncio.to_thread(process.wait, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
            return False

    async def _post(self, path, **kwargs) -> bool:
        try:
            async with ClientSession(timeout=ClientTimeout(total=3), trust_env=False) as session:
                async with session.post(DAEMON + path, allow_redirects=False, **kwargs) as response:
                    return response.status < 300
        except Exception:
            return False

    async def _run(self, mode, port):
        error = None
        try:
            env = load_dotenv(self.root / ".env")
            env["REACHY_MODE"] = mode
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            try:
                settings = load_settings(env)
            except ValueError:
                raise ValueError("Set an API key and check the local .env settings.") from None
            if settings.daemon_url.rstrip("/") not in (DAEMON, "http://localhost:8000"):
                raise ValueError("Live control requires the local Reachy daemon on port 8000.")
            if not 1 <= settings.server_port <= 65535 or settings.server_port in (8000, 8766):
                raise ValueError("Choose a separate valid GREETER_PORT in .env.")
            try:
                volume = int(env.get("REACHY_VOLUME", "60"))
                if not 0 <= volume <= 100:
                    raise ValueError()
            except ValueError:
                raise ValueError("REACHY_VOLUME must be between 0 and 100.") from None
            if not importlib.metadata.entry_points(group="console_scripts", name="reachy-mini-daemon"):
                raise ValueError("Reachy SDK daemon is not installed in this Python environment.")
            self.serial_port = choose_port(await asyncio.to_thread(usb_ports), port)
            for check in (8000, settings.server_port) if mode == "greeter" else (8000,):
                if await asyncio.to_thread(port_busy, check):
                    raise ValueError(f"Port {check} is already in use. Stop the other Reachy session first.")
            if self.stop_event.is_set():
                return
            logs = self.root / "logs"
            logs.mkdir(exist_ok=True)
            daemon_log, app_log = logs / "live-daemon.log", logs / "live-app.log"
            daemon_log.write_text("")
            self.message = f"Starting robot software on {self.serial_port} (up to 5 minutes)…"
            # Call the installed SDK entry point in Python directly, not a Windows
            # .exe launcher that could leave a separate child process behind.
            entry = ("import signal; from importlib.metadata import entry_points; "
                     "signal.signal(signal.SIGBREAK, lambda *_: signal.raise_signal(signal.SIGINT)); "
                     "raise SystemExit(entry_points(group='console_scripts', "
                     "name='reachy-mini-daemon')[0].load()())")
            self.daemon = self._spawn([sys.executable, "-c", entry, "-p", self.serial_port,
                                      "--headless", "--log-file", str(daemon_log)],
                                     logs / "live-daemon-output.log", env)
            if not await self._wait(lambda: "Daemon started successfully" in
                                    (tail(daemon_log) + tail(logs / "live-daemon-output.log"))
                                    and port_busy(8000), self.daemon, 300,
                                    "Robot software did not start. Check power/USB and logs/live-daemon.log."):
                return
            self.daemon_ready = True
            await self._post("/api/volume/set", json={"volume": volume})
            if self.stop_event.is_set():
                return
            self.message = "Connecting voice service (up to 60 seconds)…"
            self.app = self._spawn([sys.executable, "-m", "greeter.main"], app_log, env)
            if not await self._wait(lambda: last_voice_state(tail(app_log)) or self.daemon.poll() is not None,
                                    self.app, 60,
                                    "Voice did not connect. Check API key, network and logs/live-app.log."):
                return
            if self.daemon.poll() is not None:
                raise ValueError("Robot software exited. Check logs/live-daemon.log.")
            self.voice_ready = True
            while not self.stop_event.is_set():
                if self.app.poll() is not None or self.daemon.poll() is not None:
                    raise ValueError("A Reachy process exited. Check the logs/live-*.log files.")
                self.voice_ready = last_voice_state(tail(app_log), self.voice_ready)
                self.state = "running" if self.voice_ready else "reconnecting"
                self.message = ("Live voice connected. Test camera, microphone and speaker."
                                if self.voice_ready else "Voice disconnected; reconnecting…")
                await self._pause(1)
        except ValueError as exc:
            error = str(exc)
        except Exception:
            error = "Live startup failed. Check the USB connection, Python environment and logs."
        finally:
            await self._cleanup(error)

    async def _cleanup(self, error):
        self.state, self.message = "stopping", "Stopping Reachy…"
        cleanup_ok = await self._terminate(self.app)
        if self.daemon is not None and self.daemon.poll() is None:
            # Only contact the daemon after our own readiness marker.
            if self.daemon_ready:
                await self._post("/api/media/tracking/disable")
        cleanup_ok = await self._terminate(self.daemon) and cleanup_ok
        self.daemon_ready = self.voice_ready = False
        alive = any(p is not None and p.poll() is None for p in (self.daemon, self.app))
        if alive:
            self.state, self.message = "shutdown_failed", "A process is still running. Retry Stop Reachy; do not unplug yet."
        elif cleanup_ok:
            self.app = self.daemon = None
            self.state, self.message = ("error", error) if error else ("idle", "Live session stopped.")
        else:
            self.app = self.daemon = None
            self.state, self.message = "error", "Shutdown needed force. Verify Reachy is still and ports are free before unplugging."
