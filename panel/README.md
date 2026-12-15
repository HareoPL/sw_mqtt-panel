# panel — backend panelu testowego MQTT

Backend panelu (`python -m panel.app`) w architekturze warstw (`ports`, `domain`, `adapters`, `api`),
utrzymujący jedno połączenie z brokerem MQTT (`paho-mqtt` 2.x), udostępniający API poleceń HTTP
(FastAPI) oraz strumień zdarzeń Server-Sent Events (`fastapi.sse`) dla strony w przeglądarce (`D-03`).
Wszystkie tematy, dopuszczalne ładunki, poziomy QoS, flagi `retain` i limity dowolnej publikacji są
odczytywane wyłącznie z kontraktu `contracts/topics.json` (`D-05`).

## Uruchomienie

Instalacja przypiętych zależności uruchomieniowych:

```bash
pip install -r panel/requirements.txt
```

Zmienne środowiskowe (zmienna ustawiona na pusty napis jest błędem konfiguracji, nie wartością
domyślną):

| Zmienna | Wymagana | Domyślnie | Opis |
|---|---|---|---|
| `DEVICE_ID` | nie | `sim-01` | Identyfikator śledzonego urządzenia (zgodny z `device_id_pattern` z kontraktu). |
| `MQTT_HOST` | nie | `localhost` | Adres brokera MQTT. |
| `MQTT_PORT` | nie | `1883` | Port TCP brokera MQTT (`1..65535`). |
| `MQTT_USERNAME` | nie | `panel` | Nazwa konta MQTT panelu. |
| `MQTT_PASSWORD` | tak | brak | Hasło konta MQTT (nigdy nie trafia do logów ani `repr`). |
| `TOPICS_CONTRACT` | nie | `contracts/topics.json` | Ścieżka do pliku kontraktu tematów. |
| `PANEL_HOST` | nie | `127.0.0.1` | Adres nasłuchu serwera HTTP (domyślnie tylko lokalnie, `D-06`). |
| `PANEL_PORT` | nie | `8000` | Port TCP serwera HTTP (`1..65535`). |

Uruchomienie z korzenia repozytorium:

```bash
MQTT_PASSWORD="<haslo-konta-panel>" python -m panel.app
```

Błędna konfiguracja (brak lub pusta zmienna, zły numer portu, niepoprawny `DEVICE_ID`, brak lub błąd
pliku kontraktu) kończy proces kodem wyjścia `2` z wpisem `ERROR` w logu (bez hasła), zanim wystartuje
serwer HTTP. Niedostępny broker przy starcie nie zatrzymuje serwera HTTP — klient ponawia połączenie w
tle (1–30 s). Zatrzymanie sygnałem zamyka najpierw otwarte strumienie SSE (`PanelServer.handle_exit`,
`timeout_graceful_shutdown=2`), a następnie rozłącza klienta MQTT poza pętlą `asyncio`.

## API HTTP i strumień zdarzeń SSE (źródło dla `MQP-005`)

Serwer nie wystawia `/docs`, `/redoc` ani `/openapi.json` (`404`), nie dodaje nagłówków CORS i wymaga
nagłówka `Content-Type: application/json` (`strict_content_type=True`).

| Trasa | Żądanie | Odpowiedź |
|---|---|---|
| `POST /api/led` | `{"state": "ON"}` lub `{"state": "OFF"}` | `202 {"accepted": true}` — przyjęte do wysłania; wykonanie potwierdza zdarzenie `state` |
| `POST /api/publish` | `{"topic": "iot/...", "payload": "..."}` | `202 {"accepted": true}` — dowolna wiadomość zgodna z sekcją `free_publish` kontraktu |
| `GET /api/events` | — | `text/event-stream` (`Cache-Control: no-cache`, `X-Accel-Buffering: no`, `: ping` co 15 s) |
| `GET /` i pliki | — | `panel/static/` (`html=True`), tylko gdy katalog istnieje; inaczej `404` |

Kody błędów (pole `detail` jest zawsze napisem po polsku, nigdy listą):
- `422 {"detail": "<tekst>"}` — błąd walidacji kontraktu, nadmiarowe pole, zły typ, niepoprawny JSON,
  nieprawidłowe znaki UTF-8 (np. surogaty `\ud800`), znaki sterujące / nie-znaki Unicode w temacie,
  błędny lub brakujący nagłówek `Content-Type`; żadna wiadomość nie trafia do brokera;
- `503 {"detail": "<tekst>"}` — brak aktywnego połączenia z brokerem MQTT; polecenie jest odrzucane
  od razu, bez kolejkowania w kliencie MQTT.

### Zdarzenia SSE (`GET /api/events`)

Kolejka strumienia jest rejestrowana przed pobraniem migawki, aby nie zgubić zmiany pomiędzy nimi
(obowiązuje ostatnie otrzymane zdarzenie `state`). Pierwszym zdarzeniem strumienia jest zawsze `state`
z pełną migawką.

- Zdarzenie `state`:
  ```json
  {
    "device_id": "sim-01",
    "broker_connected": true,
    "status": "online",
    "led_state": "ON"
  }
  ```
  - `status` i `led_state` mają wartość `null`, dopóki nie są znane; rozłączenie z brokerem zeruje oba
    pola i emituje nowe zdarzenie `state`;
  - każdy poprawny ładunek na temacie `status` lub `led_state` śledzonego urządzenia — także równy
    obecnej wartości — generuje zdarzenie `state` (potwierdzenie wykonania polecenia);
  - ładunek spoza kontraktu na temacie stanu nie zmienia stanu (log `WARNING`, podgląd do 64 B), ale
    trafia do dziennika jako zdarzenie `message`.
- Zdarzenie `message` (dla każdej odebranej wiadomości z `panel_subscription`):
  ```json
  {
    "topic": "iot/sim-01/led/state",
    "payload": "ON",
    "truncated": false,
    "retain": true,
    "received_at": "2026-12-15T12:00:00Z"
  }
  ```
  - `payload` zawiera co najwyżej `max_payload_bytes` bajtów zdekodowanych jako UTF-8 z zastąpieniem
    błędnych bajtów; przekroczenie ustawia `truncated: true`;
  - dla pojedynczej wiadomości aktualizującej stan najpierw wysyłane jest zdarzenie `message`, a potem
    `state`;
  - kolejka pojedynczego klienta SSE ma limit `256` zdarzeń — klient, który nie nadąża, ma strumień
    zakończony (po ponownym połączeniu przeglądarka dostaje świeżą migawkę).

## Bezpieczeństwo (D-06) i znane ograniczenia v1

- **Brak logowania w v1 (`D-06`):** panel nie ma uwierzytelniania użytkowników ani TLS do brokera;
  domyślnie nasłuchuje wyłącznie na `127.0.0.1` i jest przeznaczony wyłącznie do pracy za VPN oraz
  centralnym proxy TLS (`https://panel.home.arpa`). Brak CORS i wymuszenie `strict_content_type=True`
  chronią przed prostymi żądaniami z obcych stron.
- **Znane ograniczenie v1 (okno `keepalive`, pomiar B9):** przy cichym zerwaniu sieci (broker
  zatrzymany bez pakietu TCP FIN/RST) klient MQTT z `keepalive=10` s zauważa utratę połączenia dopiero
  po upływie okna keepalive; polecenie przyjęte w tym oknie może zostać dostarczone po wznowieniu
  połączenia. Po zauważeniu zerwania każde kolejne polecenie dostaje od razu `503`.

## Testy i kontrola mutacyjna

Testy `pr-safe` (`panel/tests/`) działają bez sieci, bez `sleep` i bez pominięć:

```bash
sh scripts/test-panel.sh
make test-pr-safe
sh docker/run-tests.sh
```

Wynik prób mutacyjnych (`m1`–`m16`, każda wprowadzona w drzewie roboczym i cofnięta po sprawdzeniu):

| Mutacja | Celowa usterka | Złapane przez testy |
|---|---|---|
| `m1` | Publikacja bez sprawdzenia `is_connected()` | `test_panel.py` (2) + `test_http.py` (2) + `test_main.py` (1) — 5 failed |
| `m2` | Brak kontroli `forbidden_topic_chars` | `test_panel.py` (`+`, `#`) + `test_http.py` (`iot/#`) — 3 failed |
| `m3` | Limit ładunku liczony w znakach zamiast w bajtach UTF-8 | `test_panel.py::test_publish_free_rejects_invalid_payloads[513×ż]` — 1 failed |
| `m4` | `on_disconnect` nie zeruje `status` / `led_state` | `test_panel.py::test_on_disconnect_clears_status_and_led_state_and_emits_state` — 1 failed |
| `m5` | Ładunek stanu spoza kontraktu przyjęty | `test_panel.py::test_on_message_rejects_out_of_contract_state_payload_with_warning_but_keeps_journal` — 1 failed |
| `m6` | Brak subskrypcji przy ponownym połączeniu | `test_paho_client.py::test_on_connect_subscribes_on_every_successful_connection` — 1 failed |
| `m7` | Ignorowanie `reason_code.is_failure` w `_handle_connect` | `test_paho_client.py::test_on_connect_failure_logs_error_and_does_not_subscribe` — 1 failed |
| `m8` | SSE bez początkowej migawki `state` | `test_http.py::test_sse_events_sends_initial_snapshot_first_then_live_events`, `test_sse_client_disconnecting_during_snapshot_unregisters_queue` — 2 failed |
| `m9` | Kolejka SSE bez limitu (`maxsize=0`) | `test_event_hub.py::test_overflow_terminates_slow_stream_without_blocking_fast_stream` — 1 failed |
| `m10` | Temat złożony z napisu w kodzie zamiast z `pattern` | `test_contract_file.py::test_load_panel_contract_parity_on_modified_copy` — 1 failed |
| `m11` | `strict_content_type=False` w `FastAPI` | `test_http.py::test_invalid_requests_return_422_with_string_detail_and_never_publish` (2 przypadki bez `Content-Type`) — 2 failed |
| `m12` | `PanelServer.handle_exit` nie zamyka `EventHub` | `test_main.py::test_panel_server_handle_exit_closes_open_sse_stream_immediately` — 1 failed |
| `m13` | Domyślna fabryka używa `CallbackAPIVersion.VERSION1` | `test_paho_client.py::test_default_client_factory_creates_real_paho_version2_client_without_client_id` — 1 failed |
| `m14` | `EventHub.emit` woła `_dispatch` wprost bez `call_soon_threadsafe` | `test_event_hub.py::test_emit_uses_call_soon_threadsafe_on_bound_loop` — 1 failed |
| `m15` | Brak kontroli znaków sterujących i nie-znaków w temacie | `test_panel.py::test_publish_free_rejects_invalid_topics` (8 przypadków B8) — 8 failed |
| `m16` | Pomijanie zdarzenia `state` przy powtórzonej wartości | `test_panel.py::test_on_message_emits_message_then_state_and_repeats_unchanged_led_state` — 1 failed |
