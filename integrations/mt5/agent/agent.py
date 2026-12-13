"""NEXUS MT5 Agent — self-contained broker bridge for end users.

Runs on the Windows PC where MetaTrader 5 is installed and logged into the
user's trading account. It:

  1. Logs into the NEXUS API with the user's email/password.
  2. Ensures a matching MT5 trading account exists on their profile
     (creates one if needed — the MT5 password stays local and is never
     sent to NEXUS).
  3. Starts the local bridge (services bridge.py) in-process on
     127.0.0.1:<local_port>.
  4. Opens a Cloudflare quick tunnel so the NEXUS cloud API can reach the
     bridge (free, no Cloudflare account required).
  5. Registers the public tunnel URL + bridge token on the account via
     PUT /accounts/{id}/bridge, then verifies the connection.
  6. Keeps everything alive — restarts the bridge/tunnel and re-registers
     automatically if either dies or the tunnel URL changes.

Setup:
    pip install -r requirements.txt
    copy agent.json.example agent.json   # fill in your details
    python agent.py

Requirements: Windows, MetaTrader 5 terminal installed and logged into the
trading account (master/trade password, not investor), Python 3.10+.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import getpass
import httpx

AGENT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = AGENT_DIR / "agent.json"
BRIDGE_DIR = AGENT_DIR.parent / "python_bridge"
CLOUDFLARED_PATH = AGENT_DIR / "cloudflared.exe"
QUICK_TUNNEL_CONFIG = AGENT_DIR / "quick-tunnel.yml"

log = logging.getLogger("nexus-agent")

DEFAULT_CONFIG = {
    "nexus_api": "https://api.nexusautotrading.online/api/v1",
    "nexus_email": "",
    "nexus_password": "",
    "mt5_login": "",
    "mt5_password": "",
    "mt5_server": "",
    "mt5_path": r"C:\Program Files\MetaTrader 5\terminal64.exe",
    "local_port": 18765,
    "environment": "demo",
    "bridge_token": "",
}

TUNNEL_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


# ------------------------------------------------------------------ config
def _prompt(label: str, secret: bool = False) -> str:
    try:
        if secret:
            return getpass.getpass(f"{label}: ").strip()
        return input(f"{label}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(1)


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        cfg.update(json.loads(CONFIG_PATH.read_text()))

    # Interactive setup — only ask for what's missing, so re-runs are silent.
    prompts = [
        ("nexus_email", "NEXUS account email", False),
        ("nexus_password", "NEXUS account password", True),
        ("mt5_login", "MT5 account number (login)", False),
        ("mt5_server", "MT5 broker server (e.g. MetaQuotes-Demo)", False),
        ("mt5_password", "MT5 trade/master password (blank if terminal already logged in)", True),
    ]
    asked = False
    for key, label, secret in prompts:
        if not cfg.get(key):
            if not asked:
                print("\n=== NEXUS MT5 Agent setup ===")
                asked = True
            cfg[key] = _prompt(label, secret)

    missing = [k for k in ("nexus_email", "nexus_password", "mt5_login", "mt5_server") if not cfg.get(k)]
    if missing:
        log.error("Still missing required fields: %s", ", ".join(missing))
        log.error("Fill them in agent.json or re-run and answer the prompts.")
        sys.exit(1)
    if not cfg.get("bridge_token"):
        cfg["bridge_token"] = secrets.token_hex(24)
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2))
    return cfg


# ------------------------------------------------------------- nexus client
class Nexus:
    def __init__(self, api_base: str, email: str, password: str):
        self.api_base = api_base.rstrip("/")
        self.email = email
        self.password = password
        self._token: str | None = None
        self._client = httpx.Client(timeout=20)

    def _login(self) -> None:
        resp = self._client.post(
            f"{self.api_base}/auth/login",
            json={"email": self.email, "password": self.password},
        )
        resp.raise_for_status()
        self._token = resp.json()["access_token"]
        log.info("Logged into NEXUS as %s", self.email)

    def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        if not self._token:
            self._login()
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {self._token}"
        resp = self._client.request(method, f"{self.api_base}{path}", headers=headers, **kwargs)
        if resp.status_code == 401:
            self._token = None
            self._login()
            headers["Authorization"] = f"Bearer {self._token}"
            resp = self._client.request(method, f"{self.api_base}{path}", headers=headers, **kwargs)
        resp.raise_for_status()
        return resp

    def get_json(self, path: str):
        return self.request("GET", path).json()

    def find_mt5_account(self, login: str) -> dict | None:
        for acc in self.get_json("/accounts"):
            if acc.get("platform") == "mt5" and str(acc.get("account_reference") or "") == str(login):
                return acc
        return None

    def ensure_account(self, cfg: dict) -> str:
        acc = self.find_mt5_account(cfg["mt5_login"])
        if acc:
            return acc["id"]
        resp = self.request(
            "POST",
            "/accounts/connect",
            json={
                "platform": "mt5",
                "broker_name": "MetaTrader 5",
                "account_reference": str(cfg["mt5_login"]),
                "environment": cfg.get("environment", "demo"),
                # MT5 password intentionally NOT sent — the local bridge uses
                # it directly; NEXUS only needs enough to verify the login.
                "credentials": {
                    "account_number": str(cfg["mt5_login"]),
                    "server": cfg["mt5_server"],
                },
            },
        )
        acc = resp.json()
        log.info("Registered MT5 account %s on NEXUS", cfg["mt5_login"])
        return acc["id"]

    def register_bridge(self, account_id: str, bridge_url: str, bridge_token: str) -> None:
        self.request(
            "PUT",
            f"/accounts/{account_id}/bridge",
            json={"bridge_url": bridge_url, "bridge_token": bridge_token},
        )

    def verify(self, account_id: str) -> dict:
        return self.request("POST", f"/accounts/{account_id}/verify").json()


# ------------------------------------------------------------- bridge host
def start_bridge(cfg: dict) -> threading.Thread:
    """Run the sibling python_bridge FastAPI app in-process on a thread."""
    os.environ["BRIDGE_HOST"] = "127.0.0.1"
    os.environ["BRIDGE_PORT"] = str(int(cfg["local_port"]))
    os.environ["BRIDGE_TOKEN"] = cfg["bridge_token"]
    os.environ["MT5_BRIDGE_TOKEN"] = cfg["bridge_token"]
    os.environ["MT5_LOGIN"] = str(cfg["mt5_login"])
    os.environ["MT5_PASSWORD"] = cfg["mt5_password"]
    os.environ["MT5_SERVER"] = cfg["mt5_server"]
    os.environ["MT5_PATH"] = cfg["mt5_path"]

    if str(BRIDGE_DIR) not in sys.path:
        sys.path.insert(0, str(BRIDGE_DIR))
    import uvicorn  # noqa: E402
    import bridge as mt5_bridge_app  # noqa: E402  (reads env at import time)

    config = uvicorn.Config(
        mt5_bridge_app.app, host="127.0.0.1", port=int(cfg["local_port"]), log_level="warning"
    )
    server = uvicorn.Server(config)

    def _run():
        asyncio.run(server.serve())

    t = threading.Thread(target=_run, daemon=True, name="nexus-bridge")
    t.start()
    return t


def wait_bridge_ready(port: int, timeout: float = 45.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(1)
    return False


# ----------------------------------------------------------------- tunnel
def ensure_cloudflared() -> str:
    found = shutil.which("cloudflared")
    if found:
        return found
    if CLOUDFLARED_PATH.exists():
        return str(CLOUDFLARED_PATH)
    log.info("cloudflared not found — downloading official release...")
    try:
        with httpx.Client(timeout=30, follow_redirects=True) as c:
            tag = c.get("https://api.github.com/repos/cloudflare/cloudflared/releases/latest").json()["tag_name"]
            url = f"https://github.com/cloudflare/cloudflared/releases/download/{tag}/cloudflared-windows-amd64.exe"
            tmp = CLOUDFLARED_PATH.with_suffix(".part")
            with c.stream("GET", url) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        f.write(chunk)
            tmp.replace(CLOUDFLARED_PATH)
    except Exception as exc:
        log.error("Could not download cloudflared: %s", exc)
        log.error("Install it manually from https://developers.cloudflare.com/cloudflared/install/ ")
        log.error("or place cloudflared.exe next to agent.py, then re-run.")
        sys.exit(1)
    return str(CLOUDFLARED_PATH)


class Tunnel:
    """Manages a `cloudflared tunnel --url` quick tunnel process."""

    def __init__(self, local_port: int):
        self.local_port = local_port
        self.proc: subprocess.Popen | None = None
        self.url: str | None = None
        self._lines: queue.Queue[str] = queue.Queue()
        self._reader: threading.Thread | None = None

    def start(self) -> None:
        self.stop()
        exe = ensure_cloudflared()
        # A dedicated empty config is required: if the user also runs a named
        # tunnel, cloudflared picks up ~/.cloudflared/config.yml and its
        # ingress rules hijack quick tunnels (every hostname -> 404).
        if not QUICK_TUNNEL_CONFIG.exists():
            # ASCII-only: cloudflared's YAML parser rejects non-UTF8 bytes.
            QUICK_TUNNEL_CONFIG.write_text("# empty config - isolates quick tunnels\n", encoding="utf-8")
        self.proc = subprocess.Popen(
            [
                exe, "tunnel",
                "--config", str(QUICK_TUNNEL_CONFIG),
                "--url", f"http://127.0.0.1:{self.local_port}",
                "--no-autoupdate",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        self._lines = queue.Queue()
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()
        deadline = time.time() + 45
        while time.time() < deadline:
            try:
                line = self._lines.get(timeout=1)
            except queue.Empty:
                if self.proc.poll() is not None:
                    raise RuntimeError("cloudflared exited before the tunnel URL was ready")
                continue
            m = TUNNEL_URL_RE.search(line)
            if m:
                self.url = m.group(0)
                log.info("Tunnel live: %s", self.url)
                return
        raise RuntimeError("Timed out waiting for the tunnel URL")

    def _pump(self) -> None:
        assert self.proc and self.proc.stderr
        for line in self.proc.stderr:
            self._lines.put(line)

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        self.url = None


def wait_tunnel_ready(url: str, local_port: int, timeout: float = 90.0) -> None:
    """Poll the public tunnel URL until it actually serves the bridge.

    cloudflared prints the trycloudflare URL before edge routing is fully
    established, and quick tunnels can briefly return Cloudflare error
    pages — registering/verifying during that window fails spuriously.
    """
    deadline = time.time() + timeout
    last_err = ""
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=10) as r:
                if r.status == 200:
                    return
                last_err = f"HTTP {r.status}"
        except Exception as exc:
            last_err = str(exc)[:120]
        time.sleep(2)
    raise RuntimeError(f"Tunnel {url} did not become reachable ({last_err})")


# ------------------------------------------------------------------- main
def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    cfg = load_config()
    nexus = Nexus(cfg["nexus_api"], cfg["nexus_email"], cfg["nexus_password"])

    log.info("Authenticating with NEXUS...")
    account_id = nexus.ensure_account(cfg)

    log.info("Starting local MT5 bridge on port %s...", cfg["local_port"])
    start_bridge(cfg)
    if not wait_bridge_ready(int(cfg["local_port"])):
        log.error(
            "Bridge failed to start. Is the MetaTrader 5 terminal installed at\n"
            "  %s\n"
            "  and logged into account %s on %s?\n"
            "  (Use the MASTER/trade password, not the investor password.)",
            cfg["mt5_path"], cfg["mt5_login"], cfg["mt5_server"],
        )
        sys.exit(1)
    log.info("Bridge healthy — MT5 terminal connected.")

    tunnel = Tunnel(int(cfg["local_port"]))
    registered_url: str | None = None

    def register_and_verify() -> None:
        nonlocal registered_url
        if not tunnel.alive() or not tunnel.url:
            tunnel.start()
        assert tunnel.url
        # The URL is live locally before edge routing propagates — wait for
        # the public URL to actually serve the bridge before registering.
        wait_tunnel_ready(tunnel.url, int(cfg["local_port"]))
        nexus.register_bridge(account_id, tunnel.url, cfg["bridge_token"])
        info = nexus.verify(account_id)
        registered_url = tunnel.url
        log.info(
            "NEXUS account connected — equity %s %s (login %s). Trading is live.",
            info.get("equity"), (info.get("server") or "").upper(), info.get("login"),
        )

    try:
        register_and_verify()
    except Exception as exc:
        log.error("Initial registration failed: %s", exc)
        log.error("Will keep retrying in the background.")

    log.info("Agent running — keep this window open. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(10)
            try:
                # Only restart the tunnel when the process actually died —
                # re-registration reuses the live tunnel and its URL.
                if not tunnel.alive():
                    log.warning("Tunnel process died — re-registering...")
                    register_and_verify()
                elif tunnel.url != registered_url:
                    log.warning("Bridge endpoint changed — re-registering...")
                    register_and_verify()
            except Exception as exc:
                log.error("Re-registration failed: %s — retrying in 30s", exc)
                time.sleep(30)
    finally:
        tunnel.stop()


if __name__ == "__main__":
    main()
