# mqtt-panel

Panel testowy MQTT z przeglądarkowym interfejsem sterowania diodą LED, dziennikiem wiadomości na żywo (Server-Sent Events) oraz symulatorem urządzenia (`sim-device`). Wszystkie tematy, ładunki, poziomy QoS, flagi `retain`, Last Will i limity dowolnej publikacji wynikają z jednego kontraktu [`contracts/topics.json`](contracts/topics.json) (`D-05`).

## Szybki start (lokalnie)

Wymagany jest Docker Engine z wtyczką Docker Compose.

```bash
git clone <adres-repozytorium> mqtt-panel
cd mqtt-panel
cp env.example .env
# Otwórz .env i zastąp wszystkie przykładowe hasła (`zmien-haslo-...`) własnymi.
docker compose --profile dev up --build
```

Po starcie panel jest dostępny w przeglądarce pod adresem `http://127.0.0.1:<PANEL_PORT>` (domyślnie `http://127.0.0.1:8000`). Zatrzymanie i posprzątanie kontenerów:

```bash
docker compose --profile dev down -v
```

> **Uwaga o hasłach:** wartości `zmien-haslo-…` w `env.example` są wyłącznie przykładowymi wypełniaczami. Trzeba je zmienić przed uruchomieniem aplikacji, a zwłaszcza przy wdrożeniu na serwerze.

## Profil `dev` i wdrożenie na serwerze (`D-04`)

- **Profil `dev` (`--profile dev`)** uruchamia dodatkową usługę `broker` — jednorazowy broker deweloperski Mosquitto dostępny wyłącznie wewnątrz sieci Compose (bez publikacji portu na hosta), z kontami `admin`, `MQTT_USERNAME` i `DEVICE_ID` tworzonymi przy starcie na podstawie `.env`.
- **Bez profilu `dev`** (`docker compose up`) uruchamiane są wyłącznie usługi `panel` i `sim-device`, łączące się z zewnętrznym brokerem wskazanym przez `MQTT_HOST` i `MQTT_PORT`.
- **Wdrożenie na serwerze** realizuje osobna nakładka Compose z repozytorium `server-infra` (dokłada sieci serwera, znosi publikację portu `panel` przez `ports: !override []` i przekazuje zmienne środowiskowe), bez żadnych zmian w niniejszym repozytorium i bez trzymania tu adresów, nazw hostów ani kluczy.
- **Różnice między brokerem deweloperskim a serwerowym:** konto panelu musi mieć na brokerze serwera uprawnienie `readwrite iot/#` (panel subskrybuje cały prefiks `iot/#`, a ogólny wzorzec `iot/%u/#` wystarcza tylko urządzeniom). Broker deweloperski nie zapamiętuje wiadomości pomiędzy restartami (`persistence false`), natomiast broker serwerowy zachowuje stan (`persistence true`).

## Bezpieczeństwo (`D-06`) i znane ograniczenie (`R1`)

- **Brak logowania w v1 (`D-06`):** panel nie posiada uwierzytelniania użytkowników ani TLS do brokera. Domyślnie publikuje port wyłącznie na pętli zwrotnej `127.0.0.1`, a na serwerze jest udostępniany wyłącznie przez VPN za centralnym reverse proxy TLS. Nie wolno wystawiać panelu bezpośrednio w sieci lokalnej ani w Internecie.
- **Okno `keepalive` przy cichym zerwaniu sieci (`R1`):** po cichym zerwaniu połączenia TCP (bez pakietu FIN/RST) klient MQTT zauważa utratę łączności dopiero po upływie okna `keepalive`, więc polecenia `QoS 1` przyjęte w tym oknie mogą dotrzeć do urządzenia z opóźnieniem po wznowieniu łączności. Przed podłączeniem prawdziwego urządzenia wykonawczego wymagane są termin ważności polecenia oraz uwierzytelnianie użytkowników.

## Testy

- **Zestaw `pr-safe`** (bez sieci i bez brokera, ten sam obraz u autora, recenzenta i w CI):
  ```bash
  sh docker/run-tests.sh
  ```
  Lokalnie (z Pythonem 3.12 i Node 18): `make test-pr-safe`.
- **Przebieg end-to-end `live-local`** (buduje obrazy, uruchamia stos z profilem `dev`, weryfikuje sterowanie LED, dowolną publikację, restart i zatrzymanie brokera, ACL, utwardzenie kontenerów, czyste zatrzymanie oraz sprzątanie, a następnie zapisuje dowód z sumą SHA-256):
  ```bash
  python3 tests/external/live_local.py
  ```
  Szczegóły formatu dowodu i opcji CLI: [`tests/external/README.md`](tests/external/README.md) oraz [`tests/README.md`](tests/README.md).

## Układ katalogów

| Ścieżka | Zawartość |
|---|---|
| `contracts/` | Kontrakt maszynowy tematów MQTT (`topics.json`, `topics.schema.json`). |
| `panel/` | Backend FastAPI (`panel/app/`), strona HTML/CSS/JS (`panel/static/`), `Dockerfile` i testy `panel/tests/`. |
| `sim_device/` | Symulator urządzenia LED (`sim_device/`), `Dockerfile` i testy `sim_device/tests/`. |
| `docker/` | Obrazy narzędziowe (`test.Dockerfile`, `run-tests.sh`) oraz broker deweloperski (`docker/broker/`). |
| `docker-compose.yml`, `env.example` | Definicja usług (`panel`, `sim-device`, profil `dev`: `broker`) i szablon zmiennych środowiskowych. |
| `tests/` | Testy kontraktowe (`tests/contract/`) oraz skrypt i dowody `live-local` (`tests/external/`). |
| `docs/` | Profil projektu, decyzje architektoniczne (`D-NN`), historia zmian (`CHANGELOG.md`), backlog i płoty zadań. |
| `scripts/hooks/` | Lokalne bramki Git (`pre-commit`, `commit-msg`, `gates.conf`, `check_quality.py`). |
