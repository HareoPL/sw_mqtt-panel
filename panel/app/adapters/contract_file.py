"""Odczyt kontraktu tematów MQTT dla backendu panelu z pliku JSON."""

from __future__ import annotations

import json
import re
from pathlib import Path

from panel.app.ports.broker import FreePublishPolicy, PanelContract, TopicSpec

DEVICE_ID_PLACEHOLDER = "{device_id}"
REQUIRED_TOPIC_IDS = ("led_set", "led_state", "status")
MIN_QOS = 0
MAX_QOS = 2


def _require_non_empty_str(mapping: dict[str, object], key: str, context: str) -> str:
    """Zwraca niepusty napis ze słownika kontraktu albo zgłasza ValueError."""
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"Pole {context}.{key} musi być niepustym napisem.")
    return value


def _require_int(mapping: dict[str, object], key: str, context: str, *, minimum: int) -> int:
    """Zwraca liczbę całkowitą (nie bool) >= minimum albo zgłasza ValueError."""
    value = mapping.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError(f"Pole {context}.{key} musi być liczbą całkowitą >= {minimum}.")
    return value


def _require_qos(mapping: dict[str, object], key: str, context: str) -> int:
    """Zwraca poprawny poziom QoS (0..2) albo zgłasza ValueError."""
    qos = _require_int(mapping, key, context, minimum=MIN_QOS)
    if qos > MAX_QOS:
        raise ValueError(f"Pole {context}.{key} musi mieścić się w zakresie {MIN_QOS}..{MAX_QOS}.")
    return qos


def _require_bool(mapping: dict[str, object], key: str, context: str) -> bool:
    """Zwraca wartość logiczną ze słownika kontraktu albo zgłasza ValueError."""
    value = mapping.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"Pole {context}.{key} musi być wartością logiczną.")
    return value


def _build_topic_spec(entry: dict[str, object], device_id: str) -> TopicSpec:
    """Buduje niemutowalną specyfikację tematu na podstawie wpisu kontraktu."""
    topic_id = str(entry.get("id", "?"))
    pattern = _require_non_empty_str(entry, "pattern", f"topics[{topic_id}]")
    if DEVICE_ID_PLACEHOLDER not in pattern:
        raise ValueError(f"Wzorzec tematu {topic_id} musi zawierać {DEVICE_ID_PLACEHOLDER}.")

    payload = entry.get("payload")
    if not isinstance(payload, dict):
        raise ValueError(f"Wpis tematu {topic_id} musi zawierać słownik payload.")

    raw_values = payload.get("values")
    if (
        not isinstance(raw_values, list)
        or not raw_values
        or not all(isinstance(item, str) for item in raw_values)
    ):
        raise ValueError(f"Pole topics[{topic_id}].payload.values musi być niepustą listą napisów.")

    qos = _require_qos(entry, "qos", f"topics[{topic_id}]")
    retain = _require_bool(entry, "retain", f"topics[{topic_id}]")
    return TopicSpec(
        topic=pattern.replace(DEVICE_ID_PLACEHOLDER, device_id),
        values=tuple(raw_values),
        qos=qos,
        retain=retain,
    )


def _index_topics(raw_topics: object) -> tuple[dict[str, dict[str, object]], int]:
    """Indeksuje wpisy tematów po polu id i wyznacza największe qos w sekcji topics."""
    if not isinstance(raw_topics, list) or not raw_topics:
        raise ValueError("Pole topics w kontrakcie musi być niepustą listą.")

    indexed: dict[str, dict[str, object]] = {}
    max_qos = MIN_QOS
    for entry in raw_topics:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise ValueError("Każdy wpis w polu topics musi być obiektem z tekstowym id.")
        topic_id = entry["id"]
        qos = _require_qos(entry, "qos", f"topics[{topic_id}]")
        if qos > max_qos:
            max_qos = qos
        indexed[topic_id] = entry
    return indexed, max_qos


def _parse_free_publish(raw_policy: object) -> FreePublishPolicy:
    """Parsuje i waliduje sekcję free_publish kontraktu."""
    if not isinstance(raw_policy, dict):
        raise ValueError("Kontrakt musi zawierać słownik free_publish.")

    raw_forbidden = raw_policy.get("forbidden_topic_chars")
    if not isinstance(raw_forbidden, list) or not all(
        isinstance(ch, str) and len(ch) > 0 for ch in raw_forbidden
    ):
        raise ValueError("Pole free_publish.forbidden_topic_chars musi być listą niepustych napisów.")

    return FreePublishPolicy(
        topic_prefix=_require_non_empty_str(raw_policy, "topic_prefix", "free_publish"),
        max_topic_length=_require_int(raw_policy, "max_topic_length", "free_publish", minimum=1),
        forbidden_topic_chars=tuple(raw_forbidden),
        max_payload_bytes=_require_int(raw_policy, "max_payload_bytes", "free_publish", minimum=0),
        payload_encoding=_require_non_empty_str(raw_policy, "payload_encoding", "free_publish"),
        qos=_require_qos(raw_policy, "qos", "free_publish"),
        retain=_require_bool(raw_policy, "retain", "free_publish"),
    )


def load_panel_contract(contract_path: Path, device_id: str) -> PanelContract:
    """Wczytuje pełny kontrakt panelu z pliku JSON i waliduje identyfikator urządzenia."""
    data = json.loads(contract_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Plik kontraktu musi zawierać obiekt JSON.")

    device_id_pattern = _require_non_empty_str(data, "device_id_pattern", "contract")
    if re.fullmatch(device_id_pattern, device_id) is None:
        raise ValueError(
            f"Identyfikator urządzenia {device_id!r} nie pasuje do wzorca {device_id_pattern!r}."
        )

    indexed, subscription_qos = _index_topics(data.get("topics"))
    missing = [topic_id for topic_id in REQUIRED_TOPIC_IDS if topic_id not in indexed]
    if missing:
        raise ValueError(f"Brak wymaganych tematów w kontrakcie: {', '.join(missing)}.")

    panel_subscription = _require_non_empty_str(data, "panel_subscription", "contract")
    free_publish = _parse_free_publish(data.get("free_publish"))

    return PanelContract(
        device_id=device_id,
        led_set=_build_topic_spec(indexed["led_set"], device_id),
        led_state=_build_topic_spec(indexed["led_state"], device_id),
        status=_build_topic_spec(indexed["status"], device_id),
        panel_subscription=panel_subscription,
        subscription_qos=subscription_qos,
        free_publish=free_publish,
    )
