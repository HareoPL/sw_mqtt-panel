# sim_device — symulator urządzenia LED (MQTT)

Symulowane urządzenie LED realizujące kontrakt tematów `contracts/topics.json` (`D-05`, `D-07`).
Wszystkie tematy, dopuszczalne ładunki, poziomy QoS, flagi `retain` i wartość Last Will są odczytywane z kontraktu,
dzięki czemu przyszłe urządzenie embedded zastąpi symulator bez zmian w panelu.

## Uruchomienie

Zależność klienta MQTT (`paho-mqtt==2.2.0`) jest wymagana wyłącznie do uruchomienia symulatora (testy `pr-safe` działają bez niej):

```bash
pip install -r sim_device/requirements.txt
```

Zmienne środowiskowe:

| Zmienna | Wymagana | Domyślnie | Opis |
|---|---|---|---|
| `DEVICE_ID` | nie | `sim-01` | Identyfikator urządzenia (zgodny z `device_id_pattern` z kontraktu); używany jednocześnie jako konto MQTT i `client_id` dla ACL `iot/%u/#`. |
| `MQTT_HOST` | nie | `localhost` | Adres brokera MQTT. |
| `MQTT_PORT` | nie | `1883` | Port TCP brokera MQTT (`1..65535`). |
| `MQTT_PASSWORD` | tak | brak | Hasło konta MQTT (nigdy nie trafia do logów). |
| `TOPICS_CONTRACT` | nie | `contracts/topics.json` | Ścieżka do pliku kontraktu tematów. |

Uruchomienie z korzenia repozytorium:

```bash
MQTT_PASSWORD="<haslo-konta-sim-01>" python -m sim_device
```

Brak lub pusta wartość `MQTT_PASSWORD`, niepoprawny `DEVICE_ID`, błędny `MQTT_PORT` albo brak pliku kontraktu kończą proces kodem wyjścia `2` z wpisem `ERROR` w logu, bez tworzenia klienta MQTT.

## Zachowanie

- **Połączenie (`on_connect`):** przy każdym udanym połączeniu (także po restarcie brokera) symulator subskrybuje temat `led_set`, publikuje obecność (`status` = `online`, `retain=true`) oraz bieżący stan diody (`led_state`, początkowo `OFF`, `retain=true`). Przy odmowie połączenia (`reason_code.is_failure`) loguje `ERROR` i nie wysyła ogłoszeń.
- **Polecenie `led/set`:** ładunek UTF-8 zgodny z wartościami kontraktu (`ON` lub `OFF`) aktualizuje stan, loguje zmianę na poziomie `INFO` (`OFF -> ON`) i publikuje potwierdzenie na `led/state` (także przy powtórzeniu tego samego polecenia).
- **Odrzucenie niepoprawnego ładunku:** ładunek spoza kontraktu (w tym niepoprawny UTF-8, małe litery, białe znaki, JSON) jest odrzucany z logiem `WARNING` (temat + najwyżej 64 bajty ładunku), bez zmiany stanu i bez publikacji. Wiadomości z innych tematów są ignorowane.
- **Zatrzymanie i zerwanie połączenia:** przy nagłym zerwaniu gniazda obecność `offline` publikuje broker na podstawie Last Will skonfigurowanego przed `connect_async`. Przy kontrolowanym zatrzymaniu sygnałem `SIGTERM` lub `SIGINT` symulator sam publikuje `status` = `offline` (`retain=true`), czeka na potwierdzenie (`wait_for_publish`), po czym wywołuje `disconnect()` i `loop_stop()` (kod wyjścia `0`).
- **Uwaga o duplikacie `DEVICE_ID`:** dwa jednocześnie uruchomione symulatory z tym samym `DEVICE_ID` mają ten sam `client_id` — broker wyrzuca wcześniejszego klienta (wywołując Last Will `offline`), a automatyczne ponawianie połączeń powoduje naprzemienne wyrzucanie się i miganie obecności (pomiar P8). Każdy równoległy symulator musi mieć własny `DEVICE_ID` i odpowiadające mu konto MQTT.

## Testy i kontrola mutacyjna

Testy `pr-safe` działają na atrapie klienta MQTT bez sieci, bez `sleep` i bez zainstalowanego `paho-mqtt`:

```bash
python3 -m pytest sim_device/tests -q
make test-pr-safe
```

Wynik prób mutacyjnych (`m1`–`m7`, każda wprowadzona w drzewie roboczym i cofnięta po sprawdzeniu):

| Mutacja | Celowa usterka | Złapane przez testy |
|---|---|---|
| `m1` | `LedDevice.on_connect` nie publikuje `led_state` | `test_device.py::test_on_connect_subscribes_and_announces_status_and_initial_state`, `test_device.py::test_reconnect_announces_current_led_state`, `test_paho_client.py::test_on_connect_success_twice_announces_twice` (3 failed) |
| `m2` | Domena przyjmuje dowolny poprawny łańcuch UTF-8 zamiast wartości kontraktu | `test_device.py::test_on_message_rejects_payload_outside_contract_without_state_change` — wszystkie 6 wariantów UTF-8 (6 failed) |
| `m3` | Brak wywołania `will_set` w `PahoMqttAdapter.start()` | `test_paho_client.py::test_start_sets_credentials_and_will_before_connect_async` (1 failed) |
| `m4` | `_handle_connect` ignoruje `reason_code.is_failure` | `test_paho_client.py::test_on_connect_failure_logs_error_and_does_not_announce` (1 failed) |
| `m5` | `contract_file.py` składa tematy z napisów w kodzie zamiast z `pattern` | `test_contract_file.py::test_load_device_topics_parity_reflects_modified_contract_patterns` (1 failed) |
| `m6` | `api/main.py` nie wywołuje `device.on_shutdown()` przed `adapter.stop()` | `test_main.py::test_run_full_lifecycle_uses_device_id_as_account_and_publishes_last_will_on_stop` (1 failed) |
| `m7` | `contract_file.py` nie sprawdza `device_id_pattern` | `test_contract_file.py::test_load_device_topics_rejects_device_id_outside_pattern` (7 przypadków) + `test_main.py::test_run_returns_exit_code_2_without_creating_client_on_bad_config[bad_env2]` (8 failed) |
