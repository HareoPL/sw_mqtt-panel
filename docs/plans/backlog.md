# Backlog — tickety odstępstw i długu z kryterium zamknięcia (mqtt-panel)

Każde odstępstwo zarejestrowane w `contracts/*.json` (sekcja `deviations`), każde pominięcie testu i każdy znacznik `TODO(MQP-NNN)` wskazuje ticket z tej listy.

| Ticket | Temat | Zakres zmiany | Kryterium zamknięcia |
|---|---|---|---|
| MQP-001 | Przykładowe odstępstwo skali paliwa ze starter-kitu | `contracts/example/consumer.py`, `contracts/example-fields.json` | Poprawa skali w konsumencie na 0.1, usunięcie wpisu z `deviations`, zielony `pytest tests/contract` |
