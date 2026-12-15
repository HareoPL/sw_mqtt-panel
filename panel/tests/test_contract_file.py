"""Testy odczytu i parzystości kontraktu tematów MQTT w panelu."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from panel.app.adapters.contract_file import load_panel_contract
from panel.tests.fakes import CONTRACT_PATH


def test_load_panel_contract_matches_d05_values() -> None:
    contract = load_panel_contract(CONTRACT_PATH, "sim-01")

    assert contract.device_id == "sim-01"
    assert contract.led_set.topic == "iot/sim-01/led/set"
    assert contract.led_set.values == ("ON", "OFF")
    assert contract.led_set.qos == 1
    assert contract.led_set.retain is False

    assert contract.led_state.topic == "iot/sim-01/led/state"
    assert contract.led_state.values == ("ON", "OFF")
    assert contract.led_state.qos == 1
    assert contract.led_state.retain is True

    assert contract.status.topic == "iot/sim-01/status"
    assert contract.status.values == ("online", "offline")
    assert contract.status.qos == 1
    assert contract.status.retain is True

    assert contract.panel_subscription == "iot/#"
    assert contract.subscription_qos == 1

    policy = contract.free_publish
    assert policy.topic_prefix == "iot/"
    assert policy.max_topic_length == 128
    assert policy.forbidden_topic_chars == ("+", "#", "\u0000")
    assert policy.max_payload_bytes == 1024
    assert policy.payload_encoding == "utf-8"
    assert policy.qos == 0
    assert policy.retain is False


def test_load_panel_contract_parity_on_modified_copy(tmp_path: Path) -> None:
    data = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    for topic in data["topics"]:
        if topic["id"] == "led_set":
            topic["pattern"] = "lab/{device_id}/lamp/cmd"
            topic["payload"]["values"] = ["HIGH", "LOW"]
            topic["qos"] = 2
            topic["retain"] = True
        elif topic["id"] == "led_state":
            topic["pattern"] = "lab/{device_id}/lamp/state"
            topic["payload"]["values"] = ["HIGH", "LOW"]
        elif topic["id"] == "status":
            topic["pattern"] = "lab/{device_id}/health"
            topic["payload"]["values"] = ["up", "down"]
            topic["last_will"] = "down"
    data["panel_subscription"] = "lab/#"
    data["free_publish"]["topic_prefix"] = "lab/"
    data["free_publish"]["max_topic_length"] = 64
    data["free_publish"]["max_payload_bytes"] = 256
    data["free_publish"]["qos"] = 1

    copy_path = tmp_path / "topics.json"
    copy_path.write_text(json.dumps(data), encoding="utf-8")

    contract = load_panel_contract(copy_path, "dev-07")

    assert contract.led_set.topic == "lab/dev-07/lamp/cmd"
    assert contract.led_set.values == ("HIGH", "LOW")
    assert contract.led_set.qos == 2
    assert contract.led_set.retain is True
    assert contract.led_state.topic == "lab/dev-07/lamp/state"
    assert contract.status.topic == "lab/dev-07/health"
    assert contract.panel_subscription == "lab/#"
    assert contract.subscription_qos == 2
    assert contract.free_publish.topic_prefix == "lab/"
    assert contract.free_publish.max_topic_length == 64
    assert contract.free_publish.max_payload_bytes == 256
    assert contract.free_publish.qos == 1


@pytest.mark.parametrize(
    "bad_device_id",
    [
        "",
        "SIM-01",
        "-sim",
        "sim_01",
        "sim/01",
        "sim+01",
        "sim#01",
        "a" * 33,
        "sim-01\n",
    ],
)
def test_load_panel_contract_rejects_invalid_device_id(bad_device_id: str) -> None:
    with pytest.raises(ValueError):
        load_panel_contract(CONTRACT_PATH, bad_device_id)


@pytest.mark.parametrize(
    "missing_key",
    ["device_id_pattern", "topics", "panel_subscription", "free_publish"],
)
def test_load_panel_contract_rejects_missing_top_level_key(
    tmp_path: Path,
    missing_key: str,
) -> None:
    data = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    del data[missing_key]
    copy_path = tmp_path / "topics.json"
    copy_path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError):
        load_panel_contract(copy_path, "sim-01")


def test_load_panel_contract_rejects_missing_required_topic(tmp_path: Path) -> None:
    data = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    data["topics"] = [item for item in data["topics"] if item["id"] != "led_set"]
    copy_path = tmp_path / "topics.json"
    copy_path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="led_set"):
        load_panel_contract(copy_path, "sim-01")


@pytest.mark.parametrize(
    "missing_free_key",
    [
        "topic_prefix",
        "max_topic_length",
        "forbidden_topic_chars",
        "max_payload_bytes",
        "payload_encoding",
        "qos",
        "retain",
    ],
)
def test_load_panel_contract_rejects_missing_free_publish_key(
    tmp_path: Path,
    missing_free_key: str,
) -> None:
    data = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    del data["free_publish"][missing_free_key]
    copy_path = tmp_path / "topics.json"
    copy_path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError):
        load_panel_contract(copy_path, "sim-01")
