"""Test kontraktowy tematów MQTT (contracts/topics.json + topics.schema.json).

Wyrocznią jest specyfikacja MQTT 3.1.1 / 5.0 (symbole wieloznaczne `+` i `#`, limit długości tematu 65535 B),
reguła ACL serwera `pattern readwrite iot/%u/#` (server-infra INF-011) oraz decyzje z profilu projektu (D-05).
"""

from __future__ import annotations

import copy
import json
import pathlib
import re
from collections.abc import Callable
from typing import Any

import jsonschema
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONTRACT_PATH = ROOT / "contracts" / "topics.json"
SCHEMA_PATH = ROOT / "contracts" / "topics.schema.json"

MQTT_MAX_TOPIC_BYTES = 65535
SAMPLE_DEVICE_ID = "sim-01"


@pytest.fixture(scope="module")
def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def contract() -> dict[str, Any]:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def _is_valid_mqtt_filter(levels: list[str]) -> bool:
    """Sprawdza poprawność poziomów filtra MQTT (+ wyłącznie jako cały poziom, # tylko na końcu)."""
    last_index = len(levels) - 1
    for idx, level in enumerate(levels):
        if "#" in level and (level != "#" or idx != last_index):
            return False
        if "+" in level and level != "+":
            return False
    return True


def _mqtt_filter_matches(topic_filter: str, topic: str) -> bool:
    """Dopasowuje temat MQTT do filtra wg reguł MQTT 3.1.1 / 5.0."""
    filter_levels = topic_filter.split("/")
    if not topic_filter or not topic or not _is_valid_mqtt_filter(filter_levels):
        return False
    topic_levels = topic.split("/")
    for idx, f_level in enumerate(filter_levels):
        if f_level == "#":
            return True
        if idx >= len(topic_levels) or f_level not in ("+", topic_levels[idx]):
            return False
    return len(filter_levels) == len(topic_levels)


def test_i_contract_validates_against_schema(
    contract: dict[str, Any],
    schema: dict[str, Any],
) -> None:
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(instance=contract, schema=schema)


def test_ii_topic_ids_and_patterns_are_unique(contract: dict[str, Any]) -> None:
    topics = contract["topics"]
    ids = [topic["id"] for topic in topics]
    patterns = [topic["pattern"] for topic in topics]
    assert len(ids) == len(set(ids)), "identyfikatory tematów muszą być unikalne"
    assert len(patterns) == len(set(patterns)), "wzorce tematów muszą być unikalne"


def test_iii_producer_is_not_in_consumers(contract: dict[str, Any]) -> None:
    for topic in contract["topics"]:
        assert topic["producer"] not in topic["consumers"], (
            f"temat {topic['id']}: producent '{topic['producer']}' nie może być własnym konsumentem"
        )


def test_iv_last_will_rules(contract: dict[str, Any]) -> None:
    topics_with_lwt = [topic for topic in contract["topics"] if "last_will" in topic]
    assert topics_with_lwt, "kontrakt musi definiować temat obecności z polem last_will"
    for topic in topics_with_lwt:
        assert topic["producer"] == "device", f"temat {topic['id']}: last_will dotyczy wyłącznie urządzenia"
        assert topic["retain"] is True, f"temat {topic['id']}: last_will wymaga retain=true"
        assert topic["last_will"] in topic["payload"]["values"], (
            f"temat {topic['id']}: last_will '{topic['last_will']}' spoza payload.values"
        )


@pytest.mark.parametrize(
    ("device_id", "expected_valid"),
    [
        ("sim-01", True),
        ("a", True),
        ("a" * 32, True),
        ("a" * 33, False),
        ("", False),
        ("Sim-01", False),
        ("sim/01", False),
        ("sim+", False),
        ("sim#", False),
        ("-sim", False),
        ("sim 01", False),
    ],
)
def test_v_device_id_pattern_acl_compatibility(
    contract: dict[str, Any],
    device_id: str,
    expected_valid: bool,
) -> None:
    pattern = re.compile(contract["device_id_pattern"])
    is_match = pattern.fullmatch(device_id) is not None
    assert is_match is expected_valid, (
        f"device_id={device_id!r}: oczekiwano valid={expected_valid}, otrzymano {is_match}"
    )


def test_vi_panel_subscription_covers_all_topics(contract: dict[str, Any]) -> None:
    subscription = contract["panel_subscription"]
    for topic in contract["topics"]:
        concrete_topic = topic["pattern"].replace("{device_id}", SAMPLE_DEVICE_ID)
        assert len(concrete_topic.encode("utf-8")) <= MQTT_MAX_TOPIC_BYTES
        assert _mqtt_filter_matches(subscription, concrete_topic), (
            f"subskrypcja panelu '{subscription}' nie pokrywa tematu '{concrete_topic}'"
        )


def test_vii_free_publish_constraints(contract: dict[str, Any]) -> None:
    free_publish = contract["free_publish"]
    expected_prefix = f"{contract['namespace']}/"
    assert free_publish["topic_prefix"] == expected_prefix
    assert "+" in free_publish["forbidden_topic_chars"]
    assert "#" in free_publish["forbidden_topic_chars"]
    assert free_publish["retain"] is False
    assert 0 < free_publish["max_topic_length"] <= MQTT_MAX_TOPIC_BYTES
    assert free_publish["max_payload_bytes"] > 0


@pytest.mark.parametrize(
    "mutator",
    [
        lambda data: data.pop("deviations", None),
        lambda data: data.__setitem__("extra_key", True),
    ],
    ids=["missing_deviations", "extra_top_level_key"],
)
def test_viii_schema_rejects_missing_deviations_and_extra_key(
    contract: dict[str, Any],
    schema: dict[str, Any],
    mutator: Callable[[dict[str, Any]], object],
) -> None:
    invalid_contract = copy.deepcopy(contract)
    mutator(invalid_contract)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=invalid_contract, schema=schema)
