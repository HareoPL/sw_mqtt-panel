# tests/ — testy ponad granicami modułów

Testy jednostkowe modułów leżą obok modułów (`panel/tests/` i `sim_device/tests/`). Tutaj są testy, które
spinają kilka komponentów albo wymagają środowiska:

| Podkatalog | Zakres | Tryb |
|---|---|---|
| `contract/` | walidacja i parzystość `contracts/` z kodem każdej strony granicy | `pr-safe` |
| atrapa klienta MQTT (w testach komponentów) | atrapa platformy emulująca broker MQTT na hoście bez sieci | `pr-safe` |
| `external/` | programy testów odbiorczych w rygorze dowodu + skrypty dowodowe | `live-*` |

## Uruchamianie

- Komplet `pr-safe`: `sh docker/run-tests.sh` (kontener z przypiętymi wersjami — ten sam przebieg u autora,
  recenzenta i w CI).
- Komendy lokalne `pr-safe`: `make test-pr-safe`, `sh scripts/test-panel.sh` (pierwszy przebieg pobiera przypięte zależności do pamięci podręcznej poza repozytorium) oraz `python3 -m pytest tests/contract -q`. Skrypt `sh scripts/test-panel.sh` wymaga lokalnie Node 18 albo uruchomienia przez `sh docker/run-tests.sh`.
- Tryb `live-local`: `python3 tests/external/live_local.py` (uruchamia `docker compose --profile dev up` w izolowanym projekcie, weryfikuje 9 kroków scenariusza i zapisuje dowód z sumą SHA-256 w `tests/external/evidence/`; szczegóły w `tests/external/README.md`). Tryb `live-host` (na serwerze przez VPN po `INF-012`) opisuje `docs/PROJECT_PROFILE.md` (sekcja D).

Zasady pisania testów: `.claude/rules/tests.md` (jeden plik na moduł, wyrocznia niezależna, zero pominięć bez
ticketu, kontrola mutacyjna, determinizm, dowód testu zewnętrznego).
