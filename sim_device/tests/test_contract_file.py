"""Testy odczytu i parzystości kontraktu tematów MQTT (sim_device/adapters/contract_file.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_device.adapters.contract_file import load_device_topics
from sim_device.tests.fakes import CONTRACT_PATH


def test_load_device_topics_for_sim_01_matches_contract_oracle() -> None:
    topics = load_device_topics(CONTRACT_PATH, "sim-01")

    assert topics.led_set.topic == "iot/sim-01/led/set"
    assert topics.led_set.values == ("ON", "OFF")
    assert topics.led_set.qos == 1
    assert topics.led_set.retain is False

    assert topics.led_state.topic == "iot/sim-01/led/state"
    assert topics.led_state.values == ("ON", "OFF")
    assert topics.led_state.qos == 1
    assert topics.led_state.retain is True

    assert topics.status.topic == "iot/sim-01/status"
    assert topics.status.values == ("online", "offline")
    assert topics.status.qos == 1
    assert topics.status.retain is True
    assert topics.last_will == "offline"


@pytest.mark.parametrize(
    "invalid_device_id",
    [
        "sim/01",
        "Sim-01",
        "",
        "sim+",
        "sim#",
        "-sim",
        "a" * 33,
    ],
)
def test_load_device_topics_rejects_device_id_outside_pattern(invalid_device_id: str) -> None:
    with pytest.raises(ValueError):
        load_device_topics(CONTRACT_PATH, invalid_device_id)


def test_load_device_topics_parity_reflects_modified_contract_patterns(tmp_path: Path) -> None:
    raw = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    custom_patterns = {
        "led_set": "iot/{device_id}/custom/cmd",
        "led_state": "iot/{device_id}/custom/report",
        "status": "iot/{device_id}/presence",
    }
    for entry in raw["topics"]:
        entry["pattern"] = custom_patterns[entry["id"]]

    modified_contract = tmp_path / "topics.json"
    modified_contract.write_text(json.dumps(raw), encoding="utf-8")

    topics = load_device_topics(modified_contract, "sim-01")

    assert topics.led_set.topic == "iot/sim-01/custom/cmd"
    assert topics.led_state.topic == "iot/sim-01/custom/report"
    assert topics.status.topic == "iot/sim-01/presence"


def test_load_device_topics_rejects_status_without_last_will(tmp_path: Path) -> None:
    raw = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    for entry in raw["topics"]:
        if entry["id"] == "status":
            entry.pop("last_will", None)

    broken_contract = tmp_path / "topics.json"
    broken_contract.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(ValueError):
        load_device_topics(broken_contract, "sim-01")


def test_load_device_topics_rejects_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.json"
    with pytest.raises(FileNotFoundError):
        load_device_topics(missing, "sim-01")
