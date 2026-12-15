# Historia zmian — mqtt-panel

Wpis przy każdej zmianie kodu produkcyjnego (bramka pre-commit). Najnowsze na górze, sekcja per komponent
i wersja. Pisane dla czytelnika, który nie widział kodu: co zmieniło się w **zachowaniu** i dlaczego.
Kategorie: Dodano / Zmieniono / Naprawiono / Usunięto. Każdy punkt z ticketem.

## mqtt-panel 0.3.0 — 2026-12-15

### Dodano
- Backend panelu `panel/app/` (`python -m panel.app`) w architekturze warstw (`ports`, `domain`, `adapters`, `api`): jedno połączenie z brokerem MQTT (`paho-mqtt==2.2.0`), API HTTP (`POST /api/led`, `POST /api/publish`, `GET /api/events` przez `fastapi.sse`) oraz warunkowe serwowanie `panel/static/`, czytające tematy, ładunki, QoS, `retain` i limity wyłącznie z `contracts/topics.json` (`D-03`, `D-05`, `D-06`). (MQP-004)
- Przypięte listy zależności `panel/requirements.txt` i `docker/test-requirements.txt`, skrypt uruchamiający `scripts/test-panel.sh` z pamięcią podręczną poza repozytorium, dokumentacja `panel/README.md` oraz zestaw 118 testów `pr-safe` (`panel/tests/`) bez sieci i bez `sleep`. (MQP-004)

### Zmieniono
- Obraz testowy `docker/test.Dockerfile` (instalacja z `docker/test-requirements.txt`), `Makefile` (cel `test-panel` w `test-pr-safe`), bramki `scripts/hooks/gates.conf` (`TEST@@panel`, `VERSION@@mqtt-panel` dla `DZ-02`, `FORBID@@sleep-w-testach`), regułę `.claude/rules/tests.md` (`1.1.1`, `DZ-01`) oraz opisy w `tests/README.md` i `contracts/README.md`. (MQP-004)

## mqtt-panel 0.2.0 — 2026-12-14

### Dodano
- Symulator urządzenia LED `sim_device/` (`python -m sim_device`) w architekturze warstw (`ports`, `domain`, `adapters`, `api`) czytający tematy, ładunki, QoS, `retain` i Last Will z `contracts/topics.json` (`D-05`, `D-07`), wraz z `sim_device/requirements.txt` (`paho-mqtt==2.2.0`), dokumentacją `sim_device/README.md` oraz zestawem 38 testów `pr-safe` na atrapie klienta MQTT bez `paho-mqtt` (`sim_device/tests/`). (MQP-003)

### Zmieniono
- Bramka testów `scripts/hooks/gates.conf` (`TEST@@symulator` dla `contracts/` i `sim_device/`), `Makefile` (nowy cel `test-sim` włączony do `test-pr-safe`) oraz opis konsumentów kontraktu w `contracts/README.md`. (MQP-003)

## mqtt-panel 0.1.0 — 2026-12-14

### Dodano
- Maszynowy kontrakt tematów MQTT `contracts/topics.json` (1.0.0) ze schematem `contracts/topics.schema.json` dla panelu, symulatora urządzenia i przyszłego firmware (D-05). (MQP-002)
- Test kontraktowy `tests/contract/test_topics_contract.py` sprawdzający schemat, spójność tematów, reguły Last Will, zgodność identyfikatora urządzenia z ACL `iot/%u/#`, pokrycie przez subskrypcję panelu oraz ograniczenia `free_publish`. (MQP-002)
- Plik `VERSION` z wersją początkową `0.1.0` oraz zaktualizowaną dokumentację `contracts/README.md` i `tests/README.md`. (MQP-002)

### Usunięto
- Przykład starter-kitu (`contracts/example-fields.json`, `contracts/example-fields.schema.json`, `contracts/example/`, `tests/contract/test_example_fields_parity.py`). (MQP-002)
