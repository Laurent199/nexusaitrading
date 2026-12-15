"""Hosted MT5 fleet controller for Windows VPS nodes.

One controller reconciles NEXUS hosted-account records with isolated portable
MT5 terminal copies and one Python bridge process per account. A single local
reverse proxy is exposed through one Cloudflare tunnel; per-account paths route
to the correct loopback bridge.

This process must run in an interactive Windows user session. Do not run it as
SYSTEM/session 0: MetaTrader terminals are GUI applications even when no window
is shown.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import psutil
import uvicorn
from fastapi import FastAPI, Request, Response

log = logging.getLogger("nexus-mt5-fleet")

DEFAULT_CONFIG: dict[str, Any] = {
    "api_base": "https://api.nexusautotrading.online/api/v1",
    "node_id": "node-1",
    "provisioning_token": "",
    "public_base_url": "https://mt5fleet.nexusautotrading.online",
    "fleet_dir": r"D:\NexusFleet",
    "mt5_template_path": r"C:\Program Files\MetaTrader 5",
    "bridge_script": r"D:\Nexus\integrations\mt5\python_bridge\bridge.py",
    "python_executable": sys.executable,
    "gateway_host": "127.0.0.1",
    "gateway_port": 19000,
    "first_bridge_port": 19100,
    "max_instances": 20,
    "poll_seconds": 20,
    "startup_timeout_seconds": 90,
    "error_backoff_seconds": 300,
}

RUNNER = '''import os
import sys

bridge_dir = os.environ["NEXUS_BRIDGE_DIR"]
if bridge_dir not in sys.path:
    sys.path.insert(0, bridge_dir)

import uvicorn
from bridge import app

uvicorn.run(
    app,
    host=os.environ.get("BRIDGE_HOST", "127.0.0.1"),
    port=int(os.environ.get("BRIDGE_PORT", "19100")),
    log_level="warning",
)
'''

HOP_HEADERS = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "host", "content-length",
}


def load_config() -> dict[str, Any]:
    config_path = Path(os.environ.get("NEXUS_FLEET_CONFIG", Path(__file__).with_name("fleet_config.json")))
    cfg = dict(DEFAULT_CONFIG)
    if config_path.exists():
        cfg.update(json.loads(config_path.read_text(encoding="utf-8-sig")))
    cfg["provisioning_token"] = os.environ.get(
        "HOSTED_MT5_PROVISIONING_TOKEN", cfg.get("provisioning_token", "")
    )
    if not cfg["provisioning_token"]:
        raise RuntimeError("Set provisioning_token in fleet_config.json or HOSTED_MT5_PROVISIONING_TOKEN")
    if len(str(cfg["provisioning_token"])) < 32:
        raise RuntimeError("provisioning_token must be at least 32 characters; use a random 32-byte hex token")
    cfg["api_base"] = cfg["api_base"].rstrip("/")
    cfg["public_base_url"] = cfg["public_base_url"].rstrip("/")
    for key in ("api_base", "public_base_url"):
        value = str(cfg[key])
        if value.startswith("http://") and not any(host in value for host in ("127.0.0.1", "localhost")):
            raise RuntimeError(f"{key} must use HTTPS outside local development")
    cfg["fleet_dir"] = str(Path(cfg["fleet_dir"]))
    cfg["state_file"] = str(Path(cfg["fleet_dir"]) / "fleet_state.json")
    return cfg


def canonical_account_id(value: str) -> str:
    return str(uuid.UUID(str(value)))


class Fleet:
    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg
        self.fleet_dir = Path(cfg["fleet_dir"])
        self.fleet_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.state = self._load_state()
        self._reported_signatures: dict[str, str] = {}
        self._error_backoff: dict[str, tuple[float, str]] = {}
        self.http = httpx.Client(timeout=25)

    def _load_state(self) -> dict[str, Any]:
        path = Path(self.cfg["state_file"])
        if not path.exists():
            return {"accounts": {}}
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data.get("accounts"), dict):
                return data
        except Exception:
            log.exception("Could not read fleet state; starting with empty state")
        return {"accounts": {}}

    def _save_state(self) -> None:
        path = Path(self.cfg["state_file"])
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2))
        tmp.replace(path)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.cfg['provisioning_token']}"}

    def fetch_desired(self) -> list[dict[str, Any]]:
        resp = self.http.get(
            f"{self.cfg['api_base']}/internal/hosted-mt5/accounts",
            params={"node_id": self.cfg.get("node_id", "node-1")},
            headers=self._headers(),
        )
        resp.raise_for_status()
        return resp.json().get("accounts", [])

    def post_assignments(self, assignments: list[dict[str, Any]]) -> None:
        if not assignments:
            return
        node_id = str(self.cfg.get("node_id", "node-1"))
        for item in assignments:
            item.setdefault("node_id", node_id)
        for offset in range(0, len(assignments), 100):
            resp = self.http.post(
                f"{self.cfg['api_base']}/internal/hosted-mt5/assignments",
                headers=self._headers(),
                json={"assignments": assignments[offset:offset + 100]},
            )
            resp.raise_for_status()

    def slot_dir(self, slot: int) -> Path:
        return self.fleet_dir / "instances" / f"slot-{slot:03d}"

    def allocate_slot(self) -> int:
        used = {
            int(item["slot"])
            for item in self.state.get("accounts", {}).values()
            if str(item.get("slot", "")).isdigit()
        }
        for slot in range(1, int(self.cfg["max_instances"]) + 1):
            if slot not in used:
                return slot
        raise RuntimeError(f"Fleet capacity exhausted ({self.cfg['max_instances']} instances)")

    def bridge_port(self, slot: int) -> int:
        return int(self.cfg["first_bridge_port"]) + slot - 1

    def terminal_exe(self, slot: int) -> Path:
        return self.slot_dir(slot) / "terminal64.exe"

    def runner_py(self, slot: int) -> Path:
        return self.slot_dir(slot) / "run_bridge.py"

    def prepare_slot(self, slot: int) -> None:
        directory = self.slot_dir(slot)
        directory.mkdir(parents=True, exist_ok=True)
        terminal = self.terminal_exe(slot)
        if not terminal.exists():
            template = Path(self.cfg["mt5_template_path"])
            template_exe = template / "terminal64.exe"
            if not template_exe.exists():
                raise RuntimeError(f"MT5 template terminal not found: {template_exe}")
            log.info("Copying MT5 template into slot %s", slot)
            shutil.copytree(
                template,
                directory,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("logs", "MQL5\\Logs", "*.log"),
            )
        self.runner_py(slot).write_text(RUNNER)

    def _creationflags(self) -> int:
        return subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0

    def discover_pids(self, slot: int) -> dict[str, list[int]]:
        directory = str(self.slot_dir(slot)).casefold()
        terminal_exe = str(self.terminal_exe(slot)).casefold()
        runner = str(self.runner_py(slot)).casefold()
        found = {"terminal": [], "bridge": []}
        for proc in psutil.process_iter(["pid", "exe", "cmdline"]):
            try:
                cmdline = " ".join(proc.info.get("cmdline") or []).casefold()
                exe = (proc.info.get("exe") or "").casefold()
                if exe == terminal_exe or (terminal_exe in cmdline and directory in cmdline):
                    found["terminal"].append(proc.pid)
                elif runner in cmdline:
                    found["bridge"].append(proc.pid)
            except (psutil.Error, OSError):
                continue
        return found

    def start_terminal(self, slot: int) -> None:
        if self.discover_pids(slot)["terminal"]:
            return
        exe = self.terminal_exe(slot)
        log.info("Starting portable MT5 terminal for slot %s", slot)
        subprocess.Popen(
            [str(exe), "/portable"],
            cwd=str(self.slot_dir(slot)),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=self._creationflags(),
        )

    def start_bridge(self, slot: int, account: dict[str, Any], token: str) -> None:
        if self.discover_pids(slot)["bridge"]:
            return
        port = self.bridge_port(slot)
        bridge_script = Path(self.cfg["bridge_script"])
        env = os.environ.copy()
        env.update({
            "NEXUS_BRIDGE_DIR": str(bridge_script.parent),
            "BRIDGE_HOST": "127.0.0.1",
            "BRIDGE_PORT": str(port),
            "BRIDGE_TOKEN": token,
            "MT5_BRIDGE_TOKEN": token,
            "MT5_LOGIN": str(account.get("account_number") or ""),
            "MT5_PASSWORD": str(account.get("password") or ""),
            "MT5_SERVER": str(account.get("server") or ""),
            "MT5_PATH": str(self.terminal_exe(slot)),
            "MT5_PORTABLE": "true",
            "MT5_INIT_TIMEOUT_MS": str(int(self.cfg["startup_timeout_seconds"]) * 1000),
        })
        log_dir = self.fleet_dir / "logs"
        log_dir.mkdir(exist_ok=True)
        stdout = open(log_dir / f"slot-{slot:03d}-bridge.log", "a", encoding="utf-8")
        stderr = open(log_dir / f"slot-{slot:03d}-bridge.err.log", "a", encoding="utf-8")
        log.info("Starting MT5 bridge for slot %s on 127.0.0.1:%s", slot, port)
        try:
            subprocess.Popen(
                [str(self.cfg["python_executable"]), "-u", str(self.runner_py(slot))],
                cwd=str(self.slot_dir(slot)),
                env=env,
                stdout=stdout,
                stderr=stderr,
                creationflags=self._creationflags(),
            )
        finally:
            stdout.close()
            stderr.close()

    def retire_slot_dir(self, slot: int) -> None:
        """Move a released slot aside so the next tenant never inherits terminal state."""
        directory = self.slot_dir(slot)
        if not directory.exists():
            return
        retired_root = self.fleet_dir / "retired"
        retired_root.mkdir(exist_ok=True)
        target = retired_root / f"slot-{slot:03d}-{int(time.time())}"
        suffix = 1
        while target.exists():
            suffix += 1
            target = retired_root / f"slot-{slot:03d}-{int(time.time())}-{suffix}"
        shutil.move(str(directory), str(target))
        log.info("Retired slot %s data to %s", slot, target)

    def stop_instance(self, account_id: str) -> None:
        with self.lock:
            item = self.state.get("accounts", {}).get(account_id)
        if not item:
            return
        slot = int(item["slot"])
        pids = self.discover_pids(slot)
        for pid in pids["bridge"] + pids["terminal"]:
            try:
                psutil.Process(pid).terminate()
            except psutil.Error:
                continue
        time.sleep(2)
        for pid in pids["bridge"] + pids["terminal"]:
            try:
                proc = psutil.Process(pid)
                if proc.is_running():
                    proc.kill()
            except psutil.Error:
                pass
        log.info("Stopped fleet instance %s (slot %s)", account_id, slot)

    def stop_bridge(self, slot: int) -> None:
        for pid in self.discover_pids(slot)["bridge"]:
            try:
                psutil.Process(pid).terminate()
            except psutil.Error:
                pass
        time.sleep(1)
        for pid in self.discover_pids(slot)["bridge"]:
            try:
                proc = psutil.Process(pid)
                if proc.is_running():
                    proc.kill()
            except psutil.Error:
                pass

    def health(self, slot: int, token: str) -> dict[str, Any] | None:
        port = self.bridge_port(slot)
        try:
            resp = self.http.get(
                f"http://127.0.0.1:{port}/account",
                headers={"Authorization": f"Bearer {token}"},
                timeout=8,
            )
            if resp.status_code == 200:
                return resp.json()
        except httpx.HTTPError:
            return None
        return None

    def _error_assignment(self, account_id: str, error: str, backoff: bool = True) -> dict[str, Any]:
        if backoff:
            until = time.time() + int(self.cfg.get("error_backoff_seconds", 300))
            self._error_backoff[account_id] = (until, error)
        return {"account_id": account_id, "status": "error", "error": error[:900]}

    def provision(self, account: dict[str, Any]) -> dict[str, Any]:
        account_id = canonical_account_id(account["account_id"])
        backed_off = self._error_backoff.get(account_id)
        if backed_off and backed_off[0] > time.time():
            return {"account_id": account_id, "status": "error", "error": backed_off[1]}
        required = [account.get("account_number"), account.get("password"), account.get("server")]
        if not all(required):
            return self._error_assignment(account_id, "Missing MT5 account number, password or server")

        with self.lock:
            item = self.state.setdefault("accounts", {}).get(account_id)
            if item is None:
                slot = self.allocate_slot()
                item = {"slot": slot, "port": self.bridge_port(slot), "token": secrets.token_hex(32)}
                self.state["accounts"][account_id] = item
                self._save_state()

        slot = int(item["slot"])
        token = item["token"]
        try:
            self.prepare_slot(slot)
            self.start_terminal(slot)
            self.start_bridge(slot, account, token)
        except Exception as exc:
            log.exception("Provisioning failed for account %s", account_id)
            return self._error_assignment(account_id, str(exc))

        timeout = int(self.cfg["startup_timeout_seconds"])
        account_info = None
        for attempt in range(2):
            deadline = time.time() + (timeout if attempt == 0 else min(30, timeout))
            while time.time() < deadline:
                if not self.discover_pids(slot)["bridge"]:
                    self.start_bridge(slot, account, token)
                account_info = self.health(slot, token)
                if account_info:
                    break
                time.sleep(3)
            if account_info or attempt == 1:
                break
            # A bridge already running before this controller started can hold
            # an obsolete token/environment. Restart it once before failing.
            self.stop_bridge(slot)
            self.start_bridge(slot, account, token)

        if not account_info:
            return self._error_assignment(
                account_id,
                "Bridge did not become healthy before the startup timeout; check MT5 login/server/password and terminal logs",
            )

        self._error_backoff.pop(account_id, None)
        return {
            "account_id": account_id,
            "status": "ready",
            "bridge_url": f"{self.cfg['public_base_url']}/a/{account_id}",
            "bridge_token": token,
            "account_login": str(account_info.get("login") or ""),
            "account_server": str(account_info.get("server") or ""),
        }

    def reconcile_once(self) -> None:
        desired = self.fetch_desired()
        desired_by_id = {}
        for account in desired:
            try:
                desired_by_id[canonical_account_id(account["account_id"])] = account
            except Exception:
                log.warning("Ignoring malformed account id from control plane: %r", account.get("account_id"))

        with self.lock:
            current_ids = set(self.state.get("accounts", {}))
        for removed in sorted(current_ids - set(desired_by_id)):
            self.stop_instance(removed)
            with self.lock:
                item = self.state.get("accounts", {}).pop(removed, None)
                self._save_state()
            if item and str(item.get("slot", "")).isdigit():
                self.retire_slot_dir(int(item["slot"]))

        assignments = []
        for account_id, account in desired_by_id.items():
            try:
                assignments.append(self.provision(account))
            except Exception as exc:
                log.exception("Unexpected provisioning failure for %s", account_id)
                assignments.append(self._error_assignment(account_id, str(exc)))
        pending = []
        for item in assignments:
            signature = json.dumps(item, sort_keys=True, default=str)
            if self._reported_signatures.get(str(item.get("account_id"))) != signature:
                pending.append((signature, item))
        if pending:
            self.post_assignments([item for _signature, item in pending])
            for signature, item in pending:
                self._reported_signatures[str(item.get("account_id"))] = signature

    def run(self) -> None:
        while True:
            try:
                self.reconcile_once()
            except Exception:
                log.exception("Fleet reconcile cycle failed")
            time.sleep(int(self.cfg["poll_seconds"]))


def make_gateway(fleet: Fleet) -> FastAPI:
    app = FastAPI(title="NEXUS hosted MT5 fleet gateway", docs_url=None, redoc_url=None)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        with fleet.lock:
            count = len(fleet.state.get("accounts", {}))
        return {"status": "ok", "instances": count}

    @app.api_route("/a/{account_id}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def proxy(account_id: str, path: str, request: Request) -> Response:
        try:
            key = canonical_account_id(account_id)
        except ValueError:
            return Response(status_code=404)
        with fleet.lock:
            item = fleet.state.get("accounts", {}).get(key)
        if not item:
            return Response(status_code=404)
        port = int(item["port"])
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
        body = await request.body()
        url = f"http://127.0.0.1:{port}/{path}"
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                upstream = await client.request(
                    request.method,
                    url,
                    params=request.query_params,
                    content=body if body else None,
                    headers=headers,
                )
        except httpx.HTTPError:
            return Response(status_code=502)
        response_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in HOP_HEADERS}
        return Response(content=upstream.content, status_code=upstream.status_code, headers=response_headers)

    return app


def start_gateway(fleet: Fleet) -> threading.Thread:
    app = make_gateway(fleet)
    config = uvicorn.Config(
        app,
        host=fleet.cfg["gateway_host"],
        port=int(fleet.cfg["gateway_port"]),
        log_level="warning",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="fleet-gateway")
    thread.start()
    return thread


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    fleet = Fleet(cfg)
    start_gateway(fleet)
    log.info(
        "Fleet gateway listening on %s:%s; public base %s",
        cfg["gateway_host"], cfg["gateway_port"], cfg["public_base_url"],
    )
    fleet.run()


if __name__ == "__main__":
    main()
