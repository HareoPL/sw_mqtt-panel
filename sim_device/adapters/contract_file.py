"""Odczyt kontraktu tematów MQTT z pliku JSON."""

from __future__ import annotations

import json
import re
from pathlib import Path

from sim_device.ports.mqtt import DeviceTopics, TopicSpec

DEVICE_ID_PLACEHOLDER = "{device_id}"
REQUIRED_TOPIC_IDS = ("led_set", "led_state", "status")


def _build_topic_spec(entry: dict[str, object], device_id: str) -> TopicSpec:
    """Buduje niemutowalną specyfikację tematu na podstawie wpisu kontraktu."""
    pattern = entry.get("pattern")
    payload = entry.get("payload")
    qos = entry.get("qos")
    retain = entry.get("retain")

    if not isinstance(pattern, str) or DEVICE_ID_PLACEHOLDER not in pattern:
        raise ValueError("Wpis tematu w kontrakcie musi zawierać poprawny wzorzec z {device_id}.")
    if not isinstance(payload, dict):
        raise ValueError("Wpis tematu w kontrakcie musi zawierać słownik payload.")

    raw_values = payload.get("values")
    if (
        not isinstance(raw_values, list)
        or not raw_values
        or not all(isinstance(item, str) for item in raw_values)
    ):
        raise ValueError("Pole payload.values musi być niepustą listą napisów.")
    if not isinstance(qos, int) or isinstance(qos, bool):
        raise ValueError("Pole qos w kontrakcie musi być liczbą całkowitą.")
    if not isinstance(retain, bool):
        raise ValueError("Pole retain w kontrakcie musi być wartością logiczną.")

    concrete_topic = pattern.replace(DEVICE_ID_PLACEHOLDER, device_id)
    return TopicSpec(
        topic=concrete_topic,
        values=tuple(raw_values),
        qos=qos,
        retain=retain,
    )


def _index_topics(raw_topics: object) -> dict[str, dict[str, object]]:
    """Indeksuje wpisy tematów z kontraktu po polu id."""
    if not isinstance(raw_topics, list):
        raise ValueError("Pole topics w kontrakcie musi być listą.")

    indexed: dict[str, dict[str, object]] = {}
    for entry in raw_topics:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise ValueError("Każdy wpis w polu topics musi być obiektem z tekstowym id.")
        topic_id = entry["id"]
        indexed[topic_id] = entry
    return indexed


def load_device_topics(contract_path: Path, device_id: str) -> DeviceTopics:
    """Wczytuje tematy urządzenia z pliku kontraktu i waliduje identyfikator urządzenia."""
    raw_text = contract_path.read_text(encoding="utf-8")
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Plik kontraktu musi zawierać obiekt JSON.")

    device_id_pattern = data.get("device_id_pattern")
    if not isinstance(device_id_pattern, str) or not device_id_pattern:
        raise ValueError("Kontrakt musi definiować wzorzec device_id_pattern.")

    if re.fullmatch(device_id_pattern, device_id) is None:
        raise ValueError(
            f"Identyfikator urządzenia {device_id!r} nie pasuje do wzorca {device_id_pattern!r}."
        )

    indexed = _index_topics(data.get("topics"))
    missing = [topic_id for topic_id in REQUIRED_TOPIC_IDS if topic_id not in indexed]
    if missing:
        raise ValueError(f"Brak wymaganych tematów w kontrakcie: {', '.join(missing)}.")

    status_entry = indexed["status"]
    last_will = status_entry.get("last_will")
    if not isinstance(last_will, str) or not last_will:
        raise ValueError("Temat status w kontrakcie musi definiować niepuste pole last_will.")

    led_set_spec = _build_topic_spec(indexed["led_set"], device_id)
    led_state_spec = _build_topic_spec(indexed["led_state"], device_id)
    status_spec = _build_topic_spec(status_entry, device_id)

    if last_will not in status_spec.values:
        raise ValueError("Wartość last_will tematu status nie należy do payload.values.")

    return DeviceTopics(
        led_set=led_set_spec,
        led_state=led_state_spec,
        status=status_spec,
        last_will=last_will,
    )
