#!/usr/bin/env python3
"""Przebieg odbiorczy live-local dla mqtt-panel z zapisem dowodu i sumą SHA-256."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _live_compose import (  # noqa: E402
    ComposeContext,
    LineReader,
    SseStream,
    collect_image_ids,
    collect_versions,
    create_temp_env,
    pick_free_port,
    poll_until,
    write_evidence,
)

DEFAULT_OUT = REPO_ROOT / "tests" / "external" / "evidence" / "live-local.json"
NON_ASCII_PAYLOAD = "żółć-test-π"
HARDENING_PROBE = (
    "import errno, json, os\n"
    "uid, gid = os.getuid(), os.getgid()\n"
    "ro_errno = None\n"
    "try:\n"
    "    with open('/app/.ro-probe', 'w', encoding='utf-8') as f:\n"
    "        f.write('x')\n"
    "except OSError as exc:\n"
    "    ro_errno = exc.errno\n"
    "print(json.dumps({'uid': uid, 'gid': gid, 'ro_errno': ro_errno, 'erofs': errno.EROFS}))\n"
)
NEIGHBOR_PROBE = (
    "import urllib.request\n"
    "with urllib.request.urlopen('http://panel:8000/', timeout=5) as r:\n"
    "    print(r.status)\n"
)


def _step_1_initial_state(stream: SseStream) -> dict[str, Any]:
    expected = {
        "device_id": "sim-01",
        "broker_connected": True,
        "status": "online",
        "led_state": "OFF",
    }
    event = stream.wait_for(lambda ev: ev["event"] == "state" and ev["data"] == expected, timeout=20.0)
    return {"snapshot": event["data"]}


def _step_2_led_on(ctx: ComposeContext, stream: SseStream, http_codes: dict[str, int]) -> dict[str, Any]:
    status, body = ctx.post_panel("/api/led", {"state": "ON"})
    http_codes["post_led_on"] = status
    if status != 202:
        raise AssertionError(f"Oczekiwano 202 dla POST /api/led ON, otrzymano {status}: {body}")
    state_ev = stream.wait_for(
        lambda ev: ev["event"] == "state" and isinstance(ev["data"], dict) and ev["data"].get("led_state") == "ON",
        timeout=15.0,
    )
    sim_log = poll_until(lambda: _find_in_logs(ctx, "sim-device", "OFF -> ON"), timeout=10.0)
    return {"http_status": status, "sse_state": state_ev["data"], "sim_log_match": sim_log}


def _step_3_free_publish(ctx: ComposeContext, stream: SseStream, http_codes: dict[str, int]) -> dict[str, Any]:
    topic = "iot/live-local/x"
    status, body = ctx.post_panel("/api/publish", {"topic": topic, "payload": NON_ASCII_PAYLOAD})
    http_codes["post_publish"] = status
    if status != 202:
        raise AssertionError(f"Oczekiwano 202 dla POST /api/publish, otrzymano {status}: {body}")
    msg_ev = stream.wait_for(
        lambda ev: ev["event"] == "message"
        and isinstance(ev["data"], dict)
        and ev["data"].get("topic") == topic
        and ev["data"].get("payload") == NON_ASCII_PAYLOAD,
        timeout=15.0,
    )
    return {"http_status": status, "sse_message": msg_ev["data"]}


def _step_4_broker_restart(ctx: ComposeContext, stream: SseStream) -> dict[str, Any]:
    ctx.run(["restart", "broker"], timeout=60.0)
    disconnected = stream.wait_for(
        lambda ev: ev["event"] == "state"
        and isinstance(ev["data"], dict)
        and ev["data"].get("broker_connected") is False,
        timeout=20.0,
    )
    recovered = stream.wait_for(
        lambda ev: ev["event"] == "state"
        and isinstance(ev["data"], dict)
        and ev["data"].get("broker_connected") is True
        and ev["data"].get("status") == "online"
        and ev["data"].get("led_state") == "ON",
        timeout=25.0,
    )
    return {"disconnected_state": disconnected["data"], "recovered_state": recovered["data"]}


def _step_5_broker_stop_503(ctx: ComposeContext, stream: SseStream, http_codes: dict[str, int]) -> dict[str, Any]:
    ctx.run(["stop", "broker"], timeout=30.0)
    disconnected = stream.wait_for(
        lambda ev: ev["event"] == "state"
        and isinstance(ev["data"], dict)
        and ev["data"].get("broker_connected") is False,
        timeout=20.0,
    )
    status, body = ctx.post_panel("/api/led", {"state": "OFF"})
    http_codes["post_led_off_disconnected"] = status
    if status != 503:
        raise AssertionError(f"Oczekiwano 503 przy zatrzymanym brokerze, otrzymano {status}: {body}")
    ctx.run(["start", "broker"], timeout=30.0)
    recovered = stream.wait_for(
        lambda ev: ev["event"] == "state"
        and isinstance(ev["data"], dict)
        and ev["data"].get("broker_connected") is True
        and ev["data"].get("status") == "online"
        and ev["data"].get("led_state") == "ON",
        timeout=25.0,
    )
    return {
        "disconnected_state": disconnected["data"],
        "http_status_while_stopped": status,
        "recovered_state": recovered["data"],
    }


def _step_6_acl(ctx: ComposeContext) -> dict[str, Any]:
    sub_cmd = [
        *ctx.base_cmd(),
        "exec",
        "-T",
        "broker",
        "sh",
        "-c",
        'mosquitto_sub -h 127.0.0.1 -p 1883 -u admin -P "$MQTT_ADMIN_PASSWORD" '
        '-t "iot/+/x" -t "iot/live-local/barrier" -v',
    ]
    sub = subprocess.Popen(sub_cmd, cwd=ctx.repo_root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    reader = LineReader(sub)
    observed: list[str] = []
    try:
        _wait_broker_barrier(ctx, reader, observed, "ready")
        pub_denied = _broker_exec(
            ctx,
            'mosquitto_pub -h 127.0.0.1 -p 1883 -u "$DEVICE_ID" -P "$SIM_MQTT_PASSWORD" '
            '-t "iot/inny/x" -m "denied-by-acl"',
        )
        pub_allowed = _broker_exec(
            ctx,
            'mosquitto_pub -h 127.0.0.1 -p 1883 -u "$DEVICE_ID" -P "$SIM_MQTT_PASSWORD" '
            '-t "iot/sim-01/x" -m "allowed-by-acl"',
        )
        _wait_broker_barrier(ctx, reader, observed, "done")
    finally:
        reader.close()

    bad_auth = _broker_exec(
        ctx,
        'mosquitto_pub -h 127.0.0.1 -p 1883 -u "$DEVICE_ID" -P "bledne-haslo" '
        '-t "iot/sim-01/x" -m "nope"',
    )
    if pub_denied.returncode != 0 or pub_allowed.returncode != 0:
        raise AssertionError(f"Kody mosquitto_pub: denied={pub_denied.returncode}, allowed={pub_allowed.returncode}")
    if "iot/sim-01/x allowed-by-acl" not in observed:
        raise AssertionError(f"Admin nie zobaczył iot/sim-01/x: {observed}")
    if any(line.startswith("iot/inny/x ") for line in observed):
        raise AssertionError(f"Admin zobaczył zakazany temat iot/inny/x: {observed}")
    if bad_auth.returncode != 5:
        raise AssertionError(f"Błędne hasło powinno zwrócić kod 5, zwróciło {bad_auth.returncode}")

    return {
        "pub_inny_rc": pub_denied.returncode,
        "pub_own_rc": pub_allowed.returncode,
        "admin_observed": observed,
        "bad_password_rc": bad_auth.returncode,
    }


def _step_7_hardening_and_network(ctx: ComposeContext, http_codes: dict[str, int]) -> dict[str, Any]:
    probe_out = ctx.run(["exec", "-T", "panel", "python", "-c", HARDENING_PROBE]).stdout.strip()
    probe = json.loads(probe_out)
    if probe["uid"] != 10001 or probe["gid"] != 10001:
        raise AssertionError(f"Niepoprawny UID/GID panelu: {probe}")
    if probe["ro_errno"] is None:
        raise AssertionError("Zapis w /app nie został odrzucony.")

    panel_cid = ctx.run(["ps", "-q", "panel"]).stdout.strip()
    health = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.Health.Status}}", panel_cid],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if health != "healthy":
        raise AssertionError(f"Stan zdrowia panelu = {health!r}, oczekiwano 'healthy'.")

    neighbor_status = int(ctx.run(["exec", "-T", "sim-device", "python", "-c", NEIGHBOR_PROBE]).stdout.strip())
    http_codes["sim_device_get_panel_root"] = neighbor_status
    if neighbor_status != 200:
        raise AssertionError(f"GET http://panel:8000/ z sim-device zwrócił {neighbor_status}.")

    mapped_port = ctx.run(["port", "panel", "8000"]).stdout.strip()
    expected_port = f"127.0.0.1:{ctx.panel_port}"
    if mapped_port != expected_port:
        raise AssertionError(f"docker compose port panel 8000 = {mapped_port!r}, oczekiwano {expected_port!r}.")

    return {
        "uid": probe["uid"],
        "gid": probe["gid"],
        "write_app_errno": probe["ro_errno"],
        "health": health,
        "neighbor_http_status": neighbor_status,
        "published_port": mapped_port,
    }


def _step_8_graceful_stop_panel(ctx: ComposeContext) -> dict[str, Any]:
    panel_cid = ctx.run(["ps", "-q", "panel"]).stdout.strip()
    started = time.monotonic()
    ctx.run(["stop", "panel"], timeout=20.0)
    elapsed_s = round(time.monotonic() - started, 3)

    exit_code = int(
        subprocess.run(
            ["docker", "inspect", "--format", "{{.State.ExitCode}}", panel_cid],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    )
    panel_logs = ctx.run(["logs", "--no-color", "panel"]).stdout
    has_traceback = "Traceback" in panel_logs
    if elapsed_s >= 2.0:
        raise AssertionError(f"Zatrzymanie panelu trwało {elapsed_s}s (limit < 2s).")
    if exit_code != 0:
        raise AssertionError(f"Kod wyjścia panelu = {exit_code}, oczekiwano 0.")
    if has_traceback:
        raise AssertionError("W logach panelu znaleziono Traceback.")
    return {"stop_elapsed_s": elapsed_s, "exit_code": exit_code, "traceback_found": has_traceback}


def _step_9_verify_cleanup(project: str) -> dict[str, Any]:
    leftovers = {
        "containers": _docker_lines(["ps", "-a", "--format", "{{.Names}}"], project),
        "networks": _docker_lines(["network", "ls", "--format", "{{.Name}}"], project),
        "volumes": _docker_lines(["volume", "ls", "--format", "{{.Name}}"], project),
        "images": _docker_lines(["images", "--format", "{{.Repository}}:{{.Tag}}"], project),
    }
    if any(leftovers.values()):
        raise AssertionError(f"Pozostały zasoby po sprzątaniu: {leftovers}")
    return leftovers


def _broker_exec(ctx: ComposeContext, command: str) -> subprocess.CompletedProcess[str]:
    return ctx.run(["exec", "-T", "broker", "sh", "-c", command], check=False, timeout=20.0)


def _wait_broker_barrier(
    ctx: ComposeContext,
    reader: LineReader,
    observed: list[str],
    marker: str,
) -> None:
    deadline = time.monotonic() + 10.0
    target = f"iot/live-local/barrier {marker}"
    while time.monotonic() < deadline:
        _broker_exec(
            ctx,
            f'mosquitto_pub -h 127.0.0.1 -p 1883 -u admin -P "$MQTT_ADMIN_PASSWORD" '
            f'-t "iot/live-local/barrier" -m "{marker}"',
        )
        line = reader.get_line(0.3)
        while line:
            clean = line.strip()
            observed.append(clean)
            if clean == target:
                return
            line = reader.get_line(0.05)
    raise TimeoutError(f"Bariera ACL {marker!r} nie dotarła do subskrybenta admin.")


def _find_in_logs(ctx: ComposeContext, service: str, needle: str) -> str | None:
    logs = ctx.run(["logs", "--no-color", service]).stdout
    for line in logs.splitlines():
        if needle in line:
            return line.strip()
    return None


def _docker_lines(args: list[str], needle: str) -> list[str]:
    proc = subprocess.run(["docker", *args], capture_output=True, text=True, check=True, timeout=30.0)
    return [line.strip() for line in proc.stdout.splitlines() if needle in line]


def _run_step(steps: list[dict[str, Any]], step_id: int, name: str, fn: Any) -> bool:
    try:
        obs = fn()
        steps.append({"id": step_id, "name": name, "ok": True, "observation": obs})
        return True
    except Exception as exc:  # noqa: BLE001 — zapisujemy dokładny powód w dowodzie
        steps.append({"id": step_id, "name": name, "ok": False, "error": str(exc)})
        return False


def _execute_scenario(ctx: ComposeContext, versions: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, dict[str, int]]:
    steps: list[dict[str, Any]] = []
    http_codes: dict[str, int] = {}
    sim_logs = ""
    stream: SseStream | None = None
    try:
        ctx.run(["up", "-d", "--build", "--wait"], timeout=240.0)
        versions["image_ids"] = collect_image_ids(ctx)
        stream = SseStream(ctx)
        sse_plan = [
            (1, "initial_state", lambda: _step_1_initial_state(stream)),
            (2, "led_on", lambda: _step_2_led_on(ctx, stream, http_codes)),
            (3, "free_publish_non_ascii", lambda: _step_3_free_publish(ctx, stream, http_codes)),
            (4, "broker_restart_recovery", lambda: _step_4_broker_restart(ctx, stream)),
            (5, "broker_stop_503_and_no_late_off", lambda: _step_5_broker_stop_503(ctx, stream, http_codes)),
        ]
        for step_id, name, fn in sse_plan:
            if not _run_step(steps, step_id, name, fn):
                break
        independent_plan = [
            (6, "broker_acl_and_bad_password", lambda: _step_6_acl(ctx)),
            (7, "hardening_health_network_port", lambda: _step_7_hardening_and_network(ctx, http_codes)),
            (8, "graceful_stop_panel", lambda: _step_8_graceful_stop_panel(ctx)),
        ]
        for step_id, name, fn in independent_plan:
            _run_step(steps, step_id, name, fn)
        sim_logs = ctx.run(["logs", "--no-color", "sim-device"], check=False).stdout
    finally:
        if stream is not None:
            stream.close()
        down_res = ctx.run(["down", "-v", "--rmi", "local"], check=False, timeout=120.0)
        if down_res.returncode != 0:
            print(f"down stderr: {down_res.stderr}", file=sys.stderr)
        if ctx.env_file.exists():
            ctx.env_file.unlink()
    _run_step(steps, 9, "cleanup_verification", lambda: _step_9_verify_cleanup(ctx.project))
    raw_sse = stream.events if stream is not None else []
    return steps, raw_sse, sim_logs, http_codes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Przebieg odbiorczy live-local dla mqtt-panel.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Ścieżka wyjściowa pliku JSON dowodu.")
    args = parser.parse_args(argv)

    versions = collect_versions(REPO_ROOT)
    project = f"mqtt-panel-live-{secrets.token_hex(4)}"
    passwords = (secrets.token_urlsafe(18), secrets.token_urlsafe(18), secrets.token_urlsafe(18))
    panel_port = pick_free_port()
    env_file = create_temp_env(panel_port, passwords)
    ctx = ComposeContext(
        repo_root=REPO_ROOT,
        project=project,
        env_file=env_file,
        panel_port=panel_port,
        passwords=passwords,
    )

    steps, raw_sse, sim_logs, http_codes = _execute_scenario(ctx, versions)
    all_ok = len(steps) == 9 and all(step["ok"] for step in steps)
    evidence = {
        "result": "PASS" if all_ok else "FAIL",
        "date_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "project": project,
        "versions": versions,
        "steps": steps,
        "http_codes": http_codes,
        "raw_sse_events": raw_sse,
        "sim_device_logs": sim_logs.splitlines(),
    }

    try:
        write_evidence(args.out.resolve(), evidence, passwords)
    except ValueError as exc:
        print(f"BŁĄD: {exc}", file=sys.stderr)
        return 1

    print(f"live-local: {evidence['result']} ({sum(1 for s in steps if s['ok'])}/9 kroków) -> {args.out}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
