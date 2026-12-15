"""Pomocniki Docker Compose, SSE i zapisu dowodu dla przebiegu live-local."""

from __future__ import annotations

import hashlib
import json
import os
import queue
import socket
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SSE_CLIENT_SCRIPT = (
    "import json, urllib.request\n"
    "with urllib.request.urlopen('http://127.0.0.1:8000/api/events', timeout=120) as resp:\n"
    "    ev = None\n"
    "    data = []\n"
    "    while True:\n"
    "        raw = resp.readline()\n"
    "        if not raw:\n"
    "            break\n"
    "        line = raw.decode('utf-8', errors='replace').rstrip('\\r\\n')\n"
    "        if line.startswith('event:'):\n"
    "            ev = line[6:].strip()\n"
    "        elif line.startswith('data:'):\n"
    "            data.append(line[5:].lstrip())\n"
    "        elif line == '' and (ev is not None or data):\n"
    "            print(json.dumps({'event': ev, 'data': '\\n'.join(data)}, ensure_ascii=False), flush=True)\n"
    "            ev = None\n"
    "            data = []\n"
)

HTTP_POST_SCRIPT = (
    "import json, sys, urllib.error, urllib.request\n"
    "url, body = sys.argv[1], sys.argv[2].encode('utf-8')\n"
    "req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'}, method='POST')\n"
    "try:\n"
    "    with urllib.request.urlopen(req, timeout=10) as r:\n"
    "        print(json.dumps({'status': r.status, 'body': r.read().decode('utf-8', errors='replace')}))\n"
    "except urllib.error.HTTPError as exc:\n"
    "    print(json.dumps({'status': exc.code, 'body': exc.read().decode('utf-8', errors='replace')}))\n"
)


@dataclass(frozen=True)
class ComposeContext:
    """Parametry pojedynczego przebiegu izolowanego projektu Docker Compose."""

    repo_root: Path
    project: str
    env_file: Path
    panel_port: int
    passwords: tuple[str, ...]

    def base_cmd(self) -> list[str]:
        return [
            "docker",
            "compose",
            "-f",
            str(self.repo_root / "docker-compose.yml"),
            "-p",
            self.project,
            "--env-file",
            str(self.env_file),
            "--profile",
            "dev",
        ]

    def run(self, args: list[str], *, check: bool = True, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*self.base_cmd(), *args],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            check=check,
            timeout=timeout,
        )

    def post_panel(self, path: str, payload: dict[str, Any]) -> tuple[int, str]:
        body = json.dumps(payload, ensure_ascii=False)
        proc = self.run(
            ["exec", "-T", "panel", "python", "-c", HTTP_POST_SCRIPT, f"http://127.0.0.1:8000{path}", body],
            timeout=30.0,
        )
        parsed = json.loads(proc.stdout.strip())
        return int(parsed["status"]), str(parsed["body"])


class LineReader:
    """Bezpieczne czytanie strumienia stdout procesu w tle przez kolejkę bez buforowania select."""

    def __init__(self, proc: subprocess.Popen[str]) -> None:
        self._proc = proc
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            self._queue.put(line)
        self._queue.put(None)

    def get_line(self, timeout: float) -> str | None:
        try:
            return self._queue.get(timeout=max(0.01, timeout))
        except queue.Empty:
            return ""

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=5)
        self._thread.join(timeout=2)


class SseStream:
    """Równoległy proces czytający zdarzenia SSE z kontenera panelu."""

    def __init__(self, ctx: ComposeContext) -> None:
        proc = subprocess.Popen(
            [*ctx.base_cmd(), "exec", "-T", "panel", "python", "-u", "-c", SSE_CLIENT_SCRIPT],
            cwd=ctx.repo_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self._reader = LineReader(proc)
        self.events: list[dict[str, Any]] = []

    def wait_for(self, predicate: Any, timeout: float = 20.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            line = self._reader.get_line(remaining)
            if line is None:
                break
            if not line:
                continue
            parsed = _decode_sse_line(line)
            self.events.append(parsed)
            if predicate(parsed):
                return parsed
        raise TimeoutError(f"Upłynął czas oczekiwania na zdarzenie SSE ({timeout}s); odebrano {len(self.events)}.")

    def close(self) -> None:
        self._reader.close()


def _decode_sse_line(line: str) -> dict[str, Any]:
    raw_obj = json.loads(line)
    payload_str = raw_obj.get("data", "")
    try:
        data_parsed: Any = json.loads(payload_str)
    except json.JSONDecodeError:
        data_parsed = payload_str
    return {"event": raw_obj.get("event"), "data": data_parsed}


def pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def create_temp_env(panel_port: int, passwords: tuple[str, str, str]) -> Path:
    panel_pw, sim_pw, admin_pw = passwords
    fd, raw_path = tempfile.mkstemp(prefix="mqtt-panel-live-", suffix=".env")
    os.chmod(raw_path, 0o600)
    content = (
        f"MQTT_HOST=broker\n"
        f"MQTT_PORT=1883\n"
        f"MQTT_USERNAME=panel\n"
        f"MQTT_PASSWORD={panel_pw}\n"
        f"DEVICE_ID=sim-01\n"
        f"SIM_MQTT_PASSWORD={sim_pw}\n"
        f"MQTT_ADMIN_PASSWORD={admin_pw}\n"
        f"PANEL_PORT={panel_port}\n"
    )
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    return Path(raw_path)


def collect_versions(repo_root: Path) -> dict[str, Any]:
    git_head = _cmd_out(["git", "rev-parse", "HEAD"], repo_root)
    git_dirty = bool(_cmd_out(["git", "status", "--porcelain"], repo_root))
    docker_ver = _cmd_out(["docker", "version", "--format", "{{.Server.Version}}"], repo_root)
    compose_ver = _cmd_out(["docker", "compose", "version", "--short"], repo_root)
    app_ver = (repo_root / "VERSION").read_text(encoding="utf-8").strip()
    return {
        "VERSION": app_ver,
        "git_head": git_head,
        "git_dirty": git_dirty,
        "docker_version": docker_ver,
        "compose_version": compose_ver,
        "image_ids": {},
    }


def collect_image_ids(ctx: ComposeContext) -> dict[str, str]:
    image_ids: dict[str, str] = {}
    for service in ("panel", "sim-device", "broker"):
        cid = ctx.run(["ps", "-q", service]).stdout.strip()
        if cid:
            image_ids[service] = _cmd_out(["docker", "inspect", "--format", "{{.Image}}", cid], ctx.repo_root)
    return image_ids


def poll_until(check_fn: Any, timeout: float = 10.0, interval: float = 0.2) -> Any:
    """Sonduje warunek bez stałych opóźnień (zdarzenie czasowe jako czekanie warunkowe)."""
    deadline = time.monotonic() + timeout
    waiter = threading.Event()
    while True:
        outcome = check_fn()
        if outcome:
            return outcome
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"Warunek niespełniony w ciągu {timeout}s.")
        waiter.wait(min(interval, remaining))


def write_evidence(out_path: Path, payload: dict[str, Any], passwords: tuple[str, ...]) -> None:
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    for secret in passwords:
        if secret and secret in serialized:
            raise ValueError("Wykryto wygenerowane hasło w treści dowodu — przerwano zapis.")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_json = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp_json.write_text(serialized, encoding="utf-8", newline="\n")
    os.replace(tmp_json, out_path)

    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    sha_path = Path(f"{out_path}.sha256")
    tmp_sha = Path(f"{out_path}.sha256.tmp")
    tmp_sha.write_text(f"{digest}  {out_path.name}\n", encoding="utf-8", newline="\n")
    os.replace(tmp_sha, sha_path)


def _cmd_out(cmd: list[str], cwd: Path) -> str:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True, timeout=30.0)
    return proc.stdout.strip()
