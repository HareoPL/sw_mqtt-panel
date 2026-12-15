# panel — backend i strona panelu testowego MQTT

Backend panelu (`python -m panel.app`) w architekturze warstw (`ports`, `domain`, `adapters`, `api`),
utrzymujący jedno połączenie z brokerem MQTT (`paho-mqtt` 2.x), udostępniający API poleceń HTTP
(FastAPI), strumień zdarzeń Server-Sent Events (`fastapi.sse`) oraz stronę w przeglądarce
(`panel/static/`, czysty HTML/CSS/JS bez frameworka i kroku budowania, `D-03`).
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

## Strona panelu (`panel/static/`)

Strona jest serwowana bezpośrednio przez backend z katalogu `panel/static/` bez kroku budowania i bez
zależności zewnętrznych (`D-03`, `D-05`):
- `panel/static/index.html` — struktura HTML (`lang="pl"`, `viewport`, ikona `data:,`, brak kodu i stylów w treści);
- `panel/static/style.css` — styl z motywem jasnym i ciemnym systemu (`color-scheme`), zawijaniem długich
  tematów oraz ładunków bez poziomego przewijania przy szerokości 360 px;
- `panel/static/model.js` — czysta logika stanu, przejść, formatowania i stałych (`JOURNAL_LIMIT = 200`,
  `LED_CONFIRM_TIMEOUT_MS = 5000`, `STREAM_RECONNECT_DELAY_MS = 3000`);
- `panel/static/app.js` — `startPanel(env)`: powiązanie DOM, strumienia SSE i żądań `POST /api/led` oraz
  `POST /api/publish` ze wstrzykiwanymi zależnościami przeglądarki;
- `panel/static/main.js` — wyłącznie wywołanie `startPanel` z obiektami `window` opakowanymi w funkcje
  strzałkowe;
- `panel/package.json` (poza `panel/static/`, nieserwowany — `404`) — wyłącznie `"private": true` i
  `"type": "module"` na potrzeby testów `node --test`.

Zachowanie strony:
- **Połączenie:** pasek stanu u góry strony („Łączenie z panelem…”, „Połączono z brokerem”, „Panel działa,
  brak połączenia z brokerem”, „Brak połączenia z panelem, ponawiam…”).
- **Urządzenie:** nagłówek z `device_id` (pustym przy stanie nieznanym), obecność (`online` / `offline` /
  „nieznany”) i dioda („włączona” / „wyłączona” / „nieznany”). Wartości `null` oraz każde zerwanie lub
  ponowne otwieranie strumienia zerują stan do „nieznany”.
- **Sterowanie diodą:** przyciski „Włącz” i „Wyłącz” są aktywne wyłącznie przy połączeniu z brokerem,
  obecności `online` i braku oczekującego polecenia. Po wysłaniu `POST /api/led` strona nie zmienia sama
  stanu diody i czeka na zdarzenie `state` z żądaną wartością `led_state`. Po 5 s bez potwierdzenia
  pokazuje „Brak potwierdzenia od urządzenia.” i odblokowuje przyciski (późniejsze potwierdzenie kasuje
  komunikat). Błąd kończy oczekiwanie i nie jest nadpisywany po 5 s; pasujące `state` kasuje również błąd,
  a spóźniony błąd starszego polecenia nie zmienia nowszego.
- **Dowolna wiadomość:** pola „Temat” i „Treść” wysyłane bez przycinania do `POST /api/publish` przy
  połączeniu z brokerem i braku trwającego wysyłania; `202` pokazuje „Przyjęto do wysłania.” bez
  czyszczenia pól.
- **Błędy poleceń:** treść z pola `detail` odpowiedzi JSON; gdy odpowiedź nie jest JSON-em z napisem
  `detail` — „Błąd HTTP <kod>.”; przy braku odpowiedzi — „Panel nie odpowiada.”.
- **Dziennik i strumień:** każde zdarzenie `message` trafia na górę listy (czas lokalny z `received_at`,
  temat z dopiskiem „zapamiętana” lub „obcięta”, ładunek albo „(pusta)”) wyłącznie przez `textContent`,
  z limitem 200 wpisów. Po błędzie SSE z `readyState` 2 strona sama otwiera nowy strumień po 3 s; powrót
  do karty (`visibilitychange` → `visible`) zamyka stary strumień, kasuje zaplanowane wznowienie i otwiera
  nowy strumień.
- **Nagłówki plików strony (`200` i `304`):** `Cache-Control: no-cache` oraz
  `Content-Security-Policy: default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`.

## Bezpieczeństwo (D-06) i znane ograniczenia v1

- **Brak logowania w v1 (`D-06`):** panel nie ma uwierzytelniania użytkowników ani TLS do brokera;
  domyślnie nasłuchuje wyłącznie na `127.0.0.1` i jest przeznaczony wyłącznie do pracy za VPN oraz
  centralnym proxy TLS (`https://panel.home.arpa`). Brak CORS i wymuszenie `strict_content_type=True`
  chronią przed prostymi żądaniami z obcych stron.
- **Znane ograniczenie v1 (okno `keepalive`, pomiar B9):** przy cichym zerwaniu sieci (broker
  zatrzymany bez pakietu TCP FIN/RST) klient MQTT z `keepalive=10` s zauważa utratę połączenia dopiero
  po upływie okna keepalive; polecenie przyjęte w tym oknie może zostać dostarczone po wznowieniu
  połączenia. Po zauważeniu zerwania każde kolejne polecenie dostaje od razu `503`.
- **Powtórzenie znanego stanu diody:** API nie ma identyfikatora polecenia, więc przy kliknięciu „Włącz”
  na już włączonej diodzie (lub „Wyłącz” na wyłączonej) strona nie odróżni potwierdzenia tego polecenia od
  innego zdarzenia `state` (w tym migawki) z tą samą wartością.
- **Luka w dzienniku podczas przerwy strumienia:** wiadomości opublikowane w czasie przerwy połączenia SSE
  nie trafiają do dziennika po wznowieniu strumienia (migawka odtwarza tylko bieżący stan urządzenia).
- **Brak własnego limitu czasu `fetch` przy wysyłaniu dowolnej wiadomości:** wysłanie bez odpowiedzi ze
  strony panelu trwa do limitu czasu przeglądarki.
- **Limit połączeń HTTP/1.1 przeglądarki:** przeglądarka otwiera najwyżej 6 połączeń równoległych do
  jednego adresu, więc sześć otwartych kart panelu z aktywnym strumieniem SSE blokuje kolejne żądania
  poleceń.

## Testy i kontrola mutacyjna

Testy `pr-safe` (`panel/tests/`) działają bez sieci, bez `sleep` i bez pominięć; skrypt
`sh scripts/test-panel.sh` wymaga Node 18 (uruchamia `node --test panel/tests/*.test.js` przed `pytest`)
albo uruchomienia kontenera `sh docker/run-tests.sh`:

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

### Strona (MQP-005)

Wynik prób mutacyjnych (`m1`–`m20`, każda wprowadzona w drzewie roboczym i cofnięta po sprawdzeniu):

| Mutacja | Celowa usterka | Złapane przez testy |
|---|---|---|
| `m1` | Ładunek wpisu dziennika przez `innerHTML` | `app.test.js` (test dziennika) + `test_static.py::test_static_files_have_no_unsafe_dom_external_urls_or_mqtt_knowledge` — 2 failed |
| `m2` | Dowolne zdarzenie `state` potwierdza polecenie diody | `model.test.js` (test potwierdzenia) + `app.test.js` (test potwierdzenia) — 2 failed |
| `m3` | Przyciski diody aktywne przy `offline` | `model.test.js` (test `state`) + `app.test.js` (test migawki `offline`) — 2 failed |
| `m4` | Stan urządzenia zostaje po zerwaniu strumienia | `model.test.js` (test zerwania) + `app.test.js` (test zerwania strumienia) — 2 failed |
| `m5` | Brak nowego strumienia po `readyState` 2 | `app.test.js` (2 testy wznowienia/powrotu) + `main.test.js` (1) — 3 failed |
| `m6` | Dziennik bez limitu 200 wpisów | `app.test.js` (test dziennika) — 1 failed |
| `m7` | Brak nagłówka `Cache-Control: no-cache` | `test_static.py::test_static_files_return_200_and_304_with_cache_control_and_csp_headers` (6 plików) — 6 failed |
| `m8` | Brak nagłówka `Content-Security-Policy` | `test_static.py::test_static_files_return_200_and_304_with_cache_control_and_csp_headers` (6 plików) — 6 failed |
| `m9` | Limit czasu potwierdzenia inny niż stała (`10000` zamiast `LED_CONFIRM_TIMEOUT_MS`) | `app.test.js` (2 testy potwierdzenia/kolejności) + `main.test.js` (1) — 3 failed |
| `m10` | Literówka w `id` w `index.html` (`led-on-bt`) | `test_static.py::test_index_html_has_no_inline_code_or_styles_and_exact_id_parity_with_app_js` — 1 failed |
| `m11` | Błąd starszego polecenia zmienia nowsze (pominięcie `seq`) | `model.test.js` (test błędów/kolejności) + `app.test.js` (test spóźnionego błędu) — 2 failed |
| `m12` | Brak `event.preventDefault()` w formularzu | `app.test.js` (test formularza) — 1 failed |
| `m13` | Powrót do karty nie otwiera nowego strumienia | `app.test.js` (test powrotu do karty) + `main.test.js` (1) — 2 failed |
| `m14` | Temat MQTT w `index.html` | `test_static.py::test_static_files_have_no_unsafe_dom_external_urls_or_mqtt_knowledge` — 1 failed |
| `m15` | Stary strumień niezamknięty przy ponownym otwarciu | `app.test.js` (test powrotu do karty) — 1 failed |
| `m16` | Pole `detail` odpowiedzi błędu pominięte | `model.test.js` (test błędów HTTP) + `app.test.js` (2 testy błędów) — 3 failed |
| `m17` | Otwarcie strumienia nie kasuje zaplanowanego wznowienia | `app.test.js` (test powrotu w czasie oczekiwania) + `main.test.js` (1) — 2 failed |
| `m18` | `window.setTimeout` jako goła referencja w `main.js` | `main.test.js` (test odbiornika `this`) — 1 failed |
| `m19` | Limit 50 s zamiast 5 s (`LED_CONFIRM_TIMEOUT_MS = 50000`) | `model.test.js` (test limitów) + `app.test.js` (2) + `main.test.js` (1) — 4 failed |
| `m20` | Limit 5 s nadpisuje wcześniejszy błąd | `model.test.js` (test błędów/limitu czasu) — 1 failed |
