"""Testy kontraktowe plików wdrożeniowych: Dockerfile, docker-compose.yml, env.example, .dockerignore."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_PATH = ROOT / "docker-compose.yml"
ENV_EXAMPLE_PATH = ROOT / "env.example"
DOCKERIGNORE_PATH = ROOT / ".dockerignore"
PANEL_DOCKERFILE = ROOT / "panel" / "Dockerfile"
SIM_DOCKERFILE = ROOT / "sim_device" / "Dockerfile"
BROKER_DOCKERFILE = ROOT / "docker" / "broker" / "Dockerfile"
BROKER_CONF = ROOT / "docker" / "broker" / "mosquitto.conf"
BROKER_ENTRYPOINT = ROOT / "docker" / "broker" / "entrypoint.sh"
TEST_DOCKERFILE = ROOT / "docker" / "test.Dockerfile"

EXPECTED_BROKER_FROM = (
    "eclipse-mosquitto:2.1.4-alpine"
    "@sha256:fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4"
)
PRIVATE_IP_RE = re.compile(
    r"\b(10\.[0-9]+|192\.168|172\.(1[6-9]|2[0-9]|3[01]))\.[0-9]+\.[0-9]+\b"
)
VAR_REF_RE = re.compile(r"\$\{([A-Z0-9_]+)(?:(:[-?])([^}]*))?\}")
INLINE_LIST_RE = re.compile(r"^\[(.*)\]$")


def _strip_quotes(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    return text


def _parse_inline_list(raw: str) -> list[str]:
    match = INLINE_LIST_RE.match(raw.strip())
    if not match:
        return []
    inner = match.group(1).strip()
    if not inner:
        return []
    return [_strip_quotes(part) for part in inner.split(",")]


def _parse_yaml_mapping(lines: list[str], base_indent: int) -> dict[str, object]:
    """Prosty parser podzbioru YAML używanego w docker-compose.yml (bez PyYAML)."""
    result: dict[str, object] = {}
    idx = 0
    while idx < len(lines):
        raw = lines[idx]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent < base_indent:
            break
        key, _, rest = stripped.partition(":")
        key = key.strip()
        val_text = rest.strip()
        idx += 1
        if val_text:
            result[key] = _parse_inline_list(val_text) if val_text.startswith("[") else _strip_quotes(val_text)
            continue
        child_lines, idx = _collect_indented(lines, idx, base_indent)
        result[key] = _parse_block_children(child_lines, base_indent + 2)
    return result


def _collect_indented(lines: list[str], start: int, parent_indent: int) -> tuple[list[str], int]:
    collected: list[str] = []
    idx = start
    while idx < len(lines):
        stripped = lines[idx].strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        indent = len(lines[idx]) - len(lines[idx].lstrip(" "))
        if indent <= parent_indent:
            break
        collected.append(lines[idx])
        idx += 1
    return collected, idx


def _parse_block_children(child_lines: list[str], child_indent: int) -> object:
    if not child_lines:
        return {}
    if child_lines[0].strip().startswith("- "):
        return [_strip_quotes(line.strip()[2:]) for line in child_lines]
    return _parse_yaml_mapping(child_lines, child_indent)


def _parse_compose(path: Path) -> tuple[dict[str, object], str | None]:
    raw_lines = path.read_text(encoding="utf-8").splitlines()
    anchor_name: str | None = None
    cleaned: list[str] = []
    for line in raw_lines:
        match = re.match(r"^(x-hardening):\s*&([A-Za-z0-9_-]+)\s*$", line)
        if match:
            anchor_name = match.group(2)
            cleaned.append(f"{match.group(1)}:")
        else:
            cleaned.append(line)
    return _parse_yaml_mapping(cleaned, 0), anchor_name


def _extract_from_line(dockerfile: Path) -> str:
    for line in dockerfile.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("FROM "):
            return stripped.split(None, 1)[1].strip()
    raise AssertionError(f"Brak instrukcji FROM w {dockerfile}")


def _parse_env_example(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, sep, value = stripped.partition("=")
        assert sep == "=", f"Niepoprawna linia w env.example: {line!r}"
        entries[key.strip()] = value.strip()
    return entries


def _parse_readme_env_vars(path: Path) -> set[str]:
    found: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\|\s*`([A-Z][A-Z0-9_]+)`\s*\|", line)
        if match:
            found.add(match.group(1))
    return found


def test_dockerfiles_pin_digests_use_numeric_user_and_no_broad_copy() -> None:
    expected_python_from = _extract_from_line(TEST_DOCKERFILE)
    assert "@sha256:" in expected_python_from

    assert _extract_from_line(PANEL_DOCKERFILE) == expected_python_from
    assert _extract_from_line(SIM_DOCKERFILE) == expected_python_from
    assert _extract_from_line(BROKER_DOCKERFILE) == EXPECTED_BROKER_FROM

    for df in (PANEL_DOCKERFILE, SIM_DOCKERFILE, BROKER_DOCKERFILE):
        text = df.read_text(encoding="utf-8")
        assert "latest" not in text.lower(), f"Zakazany tag latest w {df}"
        assert not re.search(r"^\s*ADD\s+", text, re.MULTILINE), f"Zakazane ADD w {df}"
        assert not re.search(r"^\s*COPY\s+\.\s", text, re.MULTILINE), f"Zakazane COPY . w {df}"

    for app_df in (PANEL_DOCKERFILE, SIM_DOCKERFILE):
        text = app_df.read_text(encoding="utf-8")
        assert re.search(r"^\s*USER\s+10001:10001\s*$", text, re.MULTILINE), (
            f"Wymagany użytkownik liczbowy 10001:10001 w {app_df}"
        )

    panel_text = PANEL_DOCKERFILE.read_text(encoding="utf-8")
    assert re.search(r"PANEL_HOST=0\.0\.0\.0\b", panel_text), "panel/Dockerfile musi ustawiać PANEL_HOST=0.0.0.0"
    assert "HEALTHCHECK" in panel_text and "urllib" in panel_text and "curl" not in panel_text
    assert "HEALTHCHECK" not in SIM_DOCKERFILE.read_text(encoding="utf-8")


def test_compose_hardening_applied_to_all_services() -> None:
    compose, anchor_name = _parse_compose(COMPOSE_PATH)
    assert compose.get("name") == "mqtt-panel"
    assert anchor_name, "Brak kotwicy YAML na bloku x-hardening"

    hardening = compose.get("x-hardening")
    assert isinstance(hardening, dict)
    assert hardening.get("read_only") == "true"
    assert hardening.get("cap_drop") == ["ALL"]
    assert hardening.get("security_opt") == ["no-new-privileges:true"]
    assert hardening.get("restart") == "unless-stopped"

    services = compose.get("services")
    assert isinstance(services, dict)
    assert set(services.keys()) == {"panel", "sim-device", "broker"}
    for name, svc in services.items():
        assert isinstance(svc, dict), f"Usługa {name} musi być mapą"
        assert svc.get("<<") == f"*{anchor_name}", f"Usługa {name} musi używać x-hardening"
        for forbidden in ("image", "container_name", "depends_on", "volumes"):
            assert forbidden not in svc, f"Zakazane pole {forbidden} w usłudze {name}"

    assert "networks" not in compose
    assert "volumes" not in compose
    assert "latest" not in COMPOSE_PATH.read_text(encoding="utf-8").lower()


def test_compose_profiles_and_broker_runtime() -> None:
    compose, _ = _parse_compose(COMPOSE_PATH)
    services = compose["services"]
    assert isinstance(services, dict)

    assert "profiles" not in services["panel"]
    assert "profiles" not in services["sim-device"]
    assert services["broker"].get("profiles") == ["dev"]
    assert services["broker"].get("user") == "1883:1883"
    assert services["broker"].get("tmpfs") == [
        "/run/broker:uid=1883,gid=1883,mode=0700",
        "/tmp:uid=1883,gid=1883,mode=0700",
    ]


def test_compose_ports_loopback_only_on_panel() -> None:
    compose, _ = _parse_compose(COMPOSE_PATH)
    services = compose["services"]
    assert isinstance(services, dict)

    assert services["panel"].get("ports") == ["127.0.0.1:${PANEL_PORT:-8000}:8000"]
    assert "ports" not in services["sim-device"]
    assert "ports" not in services["broker"]


def test_compose_vars_match_env_example_and_required_rules() -> None:
    compose_text = COMPOSE_PATH.read_text(encoding="utf-8")
    env_entries = _parse_env_example(ENV_EXAMPLE_PATH)

    referenced: set[str] = set()
    required_vars: set[str] = set()
    admin_ops: set[tuple[str, str]] = set()
    for var_name, op, default in VAR_REF_RE.findall(compose_text):
        referenced.add(var_name)
        if op == ":?":
            required_vars.add(var_name)
        if var_name == "MQTT_ADMIN_PASSWORD":
            admin_ops.add((op, default))

    assert referenced == set(env_entries.keys())
    assert required_vars == {"MQTT_HOST", "MQTT_PASSWORD", "SIM_MQTT_PASSWORD"}
    assert admin_ops == {(":-", "")}


def test_env_example_passwords_are_placeholders() -> None:
    env_entries = _parse_env_example(ENV_EXAMPLE_PATH)
    expected_keys = {
        "MQTT_HOST",
        "MQTT_PORT",
        "MQTT_USERNAME",
        "MQTT_PASSWORD",
        "DEVICE_ID",
        "SIM_MQTT_PASSWORD",
        "MQTT_ADMIN_PASSWORD",
        "PANEL_PORT",
    }
    assert set(env_entries.keys()) == expected_keys
    assert env_entries["MQTT_HOST"] == "broker"

    password_keys = [key for key in env_entries if "PASSWORD" in key]
    assert password_keys == ["MQTT_PASSWORD", "SIM_MQTT_PASSWORD", "MQTT_ADMIN_PASSWORD"]
    for key in password_keys:
        assert env_entries[key].startswith("zmien-"), (
            f"Hasło {key} w env.example musi być wypełniaczem 'zmien-...'"
        )


def test_compose_service_env_subset_of_component_readmes() -> None:
    compose, _ = _parse_compose(COMPOSE_PATH)
    services = compose["services"]
    assert isinstance(services, dict)

    panel_env = set(services["panel"]["environment"].keys())
    sim_env = set(services["sim-device"]["environment"].keys())

    panel_readme_vars = _parse_readme_env_vars(ROOT / "panel" / "README.md")
    sim_readme_vars = _parse_readme_env_vars(ROOT / "sim_device" / "README.md")

    assert panel_env <= panel_readme_vars
    assert sim_env <= sim_readme_vars


def test_dockerignore_excludes_secrets_and_repo_artifacts() -> None:
    entries = {
        line.strip()
        for line in DOCKERIGNORE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    required = {
        ".git",
        ".github",
        ".claude",
        ".env",
        ".env.*",
        "work",
        "docs",
        "tests",
        "**/tests",
        "**/__pycache__",
        ".pytest_cache",
    }
    assert required <= entries


def test_deploy_files_contain_no_private_network_addresses() -> None:
    targets = [
        ROOT / "README.md",
        ENV_EXAMPLE_PATH,
        COMPOSE_PATH,
        DOCKERIGNORE_PATH,
        PANEL_DOCKERFILE,
        SIM_DOCKERFILE,
        *sorted((ROOT / "docker" / "broker").rglob("*")),
    ]
    for target in targets:
        if target.is_dir():
            continue
        text = target.read_text(encoding="utf-8")
        assert not PRIVATE_IP_RE.search(text), f"Wykryto adres sieci prywatnej w {target}"


def test_broker_config_and_entrypoint_enforce_acl_and_safety() -> None:
    conf_lines = {
        line.strip()
        for line in BROKER_CONF.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    for required_line in (
        "listener 1883",
        "allow_anonymous false",
        "password_file /run/broker/passwd",
        "acl_file /run/broker/acl",
        "persistence false",
        "log_dest stdout",
    ):
        assert required_line in conf_lines

    entry_text = BROKER_ENTRYPOINT.read_text(encoding="utf-8")
    assert "set -eu" in entry_text
    assert "umask 077" in entry_text
    assert "{{" not in entry_text
    assert "pattern readwrite iot/%u/#" in entry_text
    assert "topic readwrite iot/#" in entry_text
