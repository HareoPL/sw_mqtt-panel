# Charakterystyka projektu — mqtt-panel

Wypełnione przez Planistę z wywiadu 3 warstw z Właścicielem (2026-12-14). Źródła: `właściciel` (odpowiedź w wywiadzie),
`propozycja Planisty (zatwierdzona)` (propozycja przyjęta przez Właściciela słowem „zgoda”), `kanon SB`
(reguła Second Brain), `server-infra` (decyzja w repozytorium serwera). Do akceptacji planu profil żyje w
`secound-brain/work/mqtt-panel/`; `scripts/create_project.py` przenosi go do `docs/PROJECT_PROFILE.md`.

---

## A. Identyfikacja

| Pole | Wartość | Źródło |
|---|---|---|
| ⛔ Nazwa projektu | mqtt-panel | właściciel |
| ⛔ Prefiks ticketów | MQP | właściciel |
| ⛔ Właściciel decyzji | Właściciel (jedyny opiekun) | właściciel |
| Zespół (osoby, role) | Właściciel (odbiór, test na żywo); Planista (Second Brain); agenci wykonawczy AgentPulse wg płotów (`python-backend-developer`, `ui-developer`, `devops-docker-engineer`, `qa-hil-engineer`) | kanon SB |
| ⛔ Repozytoria `[repo]` | Jedno repozytorium `mqtt-panel` (produkt jednorepozytoriowy, SB D-12). Poza zakresem: `server-infra` — wystawienie aplikacji na serwerze robi tam ticket `INF-012` (nakładka `apps/mqtt-panel/`, `panel.home.arpa`, konta MQTT i ACL) | właściciel, server-infra |
| ⛔ Remote i gospodarz `[repo]` | `origin` → prywatne repozytorium GitHub `HareoPL/mqtt-panel`; lokalna Gitea opcjonalnie później | właściciel |
| Tracker zadań | `docs/plans/backlog.md` + płoty `docs/tasks/MQP-NNN.md`; plan w `secound-brain/01_Projects/mqtt-panel/` (`ROADMAP.md`, `product.json`) | kanon SB |
| Język dokumentacji i komentarzy | polski; identyfikatory, tematy MQTT i nazwy pól w oryginale (angielskie) | kanon SB |

## B. Komponenty (jeden wiersz na komponent)

| Komponent | Katalog `[repo]` | Typ | Język i stos z wersjami | Build | Testy | Testowalny na hoście bez sprzętu/sieci? | Plik i wzorzec wersji | Artefakt i miejsce wdrożenia |
|---|---|---|---|---|---|---|---|---|
| Panel (backend + strona) | `panel/` (kod `panel/app/`, strona statyczna `panel/static/`) | backend + frontend | Python 3.12, FastAPI, `paho-mqtt` 2.x, Server-Sent Events; strona: HTML5 + CSS + JavaScript bez frameworka i bez kroku budowania | `docker compose build panel` | `pytest` (jednostkowe z atrapą klienta MQTT, kontraktowe) — do utworzenia | tak (atrapa klienta MQTT, `TestClient` FastAPI) | `VERSION` w korzeniu (`X.Y.Z`, wspólny dla repozytorium) | obraz Dockera budowany lokalnie; na serwerze kontener uruchamiany nakładką `server-infra/apps/mqtt-panel/` (`INF-012`) |
| Symulator urządzenia | `sim_device/` | narzędzie (symulowane urządzenie IoT) | Python 3.12, `paho-mqtt` 2.x | `docker compose build sim-device` | `pytest` z atrapą klienta MQTT — do utworzenia | tak | `VERSION` w korzeniu | obraz Dockera; kontener obok panelu (później zastąpiony prawdziwym urządzeniem embedded) |
| Broker deweloperski | `docker-compose.yml` (usługa `broker`, profil `dev`) | infra (tylko lokalnie) | obraz `eclipse-mosquitto` przypięty digestem (ten sam co w `server-infra` `INF-011`) | — | test na żywo `live-local` | n/d | brak (obraz przypięty) | tylko laptop / stanowisko; na serwerze wyłączony, aplikacja łączy się z Mosquitto z `server-infra` |

Odbiór poza kontenerem: przebieg `live-local` (`docker compose --profile dev up`) z dowodem w `tests/external/` oraz po
`INF-012` przebieg `live-host` na serwerze (Właściciel, przez VPN).

Pułapki znane z `server-infra` `INF-011`: publikacja poza ACL kończy się kodem 0, a wiadomość cicho znika — testy
negatywne sprawdzają subskrybenta, nie kod wyjścia publikującego; brak pliku `passwd` zatrzymuje broker.

## C. Granice między komponentami — kandydaci na kontrakty

| Granica | Producent → konsument(y) | Gdzie dziś zdefiniowana | Czy rozjazd już się zdarzył? | Kontrakt? `[decyzja]` |
|---|---|---|---|---|
| Tematy i ładunki MQTT (LED, stan, obecność urządzenia, dowolna publikacja) | panel ↔ symulator ↔ przyszły firmware urządzenia | nigdzie (nowy projekt) | nie | **tak** — `contracts/topics.json` + `contracts/topics.schema.json`, jedno źródło dla panelu, symulatora i firmware (D-05) |
| Ograniczenia dowolnej publikacji z panelu (prefiks tematu, długość, rozmiar ładunku) | strona → backend → broker | nigdzie | nie | **tak** — sekcja `free_publish` w `contracts/topics.json` |
| Konta MQTT i ACL (nazwa urządzenia = nazwa konta, `iot/%u/#`) | `server-infra` `infra/mqtt/acl` → aplikacja | `server-infra` (`INF-011`) | nie | nie w tym repozytorium — wzorzec identyfikatora urządzenia w `topics.json` zgodny z ACL `server-infra`; konta zakłada `INF-012` |
| API HTTP strona ↔ backend (`/api/...`, SSE) | backend → strona (ten sam komponent `panel/`) | nigdzie | nie | nie — jeden komponent testowany razem; wraca do decyzji, gdy pojawi się drugi klient (np. aplikacja mobilna) |
| Zmienne środowiskowe (`MQTT_HOST`, `MQTT_PORT`, `MQTT_USERNAME`, `MQTT_PASSWORD`, `DEVICE_ID`) | `.env` / nakładka `server-infra` → panel, symulator | nigdzie | nie | opis w `env.example` (bez prawdziwych wartości) |

## D. Środowiska i tryby testów

| Pole | Wartość |
|---|---|
| ⛔ Czy można uruchamiać Docker na stanowiskach? | tak (host Linux, Docker Engine; kontener `agentpulse-appliance` dla workerów) |
| ⛔ Czy jest CI? | nie (jak `server-infra`); bramki lokalne `pre-commit` + przebieg recenzenta w kontenerze |
| Tryb `pr-safe` | testy jednostkowe panelu i symulatora z atrapą klienta MQTT, testy kontraktowe `tests/contract/` (parzystość `topics.json` z kodem), bez sieci i bez `sleep` |
| Tryby `live-*` | `live-local`: `docker compose --profile dev up` (broker deweloperski + panel + symulator) i skrypt end-to-end w `tests/external/`; `live-host`: na serwerze po `INF-012`, przez VPN `https://panel.home.arpa` — wykonuje Właściciel |
| Narzędzia, które muszą zostać lokalne | brak |
| Sekrety potrzebne do testów | hasła MQTT wyłącznie w ignorowanym `.env` (lokalnie) i w pliku `passwd` brokera; w `pr-safe` brak sekretów; broker deweloperski z kontami testowymi tworzonymi przy starcie (hasła z `.env`, nie z repozytorium) |

## E. Wydania i wersje

| Pole | Wartość |
|---|---|
| Schemat wersji | SemVer `X.Y.Z`, jeden plik `VERSION` w korzeniu (panel i symulator wydawane razem) |
| ⛔ Starsze linie wymagające poprawek? | nie (nowy projekt) |
| Kto i jak wdraża artefakt | Właściciel ręcznie na serwerze: `git pull` + `server-infra/apps/mqtt-panel/up.sh` (`INF-012`) |
| Czy artefakt da się odtworzyć z commita? | tak — obrazy budowane z repozytorium, zależności przypięte (`requirements.txt` z wersjami, obraz bazowy z digestem) |
| Rollback | `git checkout <tag>` + ponowne `up.sh`; broker i jego dane należą do `server-infra` i nie są ruszane |

## F. Git — stan zastany `[repo]`

Nowe repozytorium z generatora: gałąź `main`, scalanie przez rebase (domyślne), progi życia gałęzi domyślne
(14 / 90 dni), tagi `vX.Y.Z`, Conventional Commits wg kanonu, bez stopek narzędzi, bez historii do skanowania.

## G. Dokumentacja

| Pole | Wartość |
|---|---|
| Gdzie żyje dokumentacja | `README.md` (korzeń i katalogi najwyższego poziomu), `docs/` (decyzje, backlog, płoty, CHANGELOG) |
| Confluence | brak |
| Odbiorcy spoza zespołu | brak |
| Rejestr decyzji | `docs/decisions.md` (D-NN, startowe niżej) |

## H. Polityka pracy AI `[decyzja]`

| Pole | Wybór |
|---|---|
| ⛔ Integracja wyłącznie przez PR (`BLOCK_DIRECT_PUSH`) | **nie** (`BLOCK_DIRECT_PUSH=0`, jeden opiekun, odbiór w AgentPulse jak w `server-infra`) — D-01 |
| ⛔ Operacje git wykonywane przez AI | **A** — AI commituje lokalnie; push na GitHub robi Właściciel |
| Stopki narzędzi w commitach | **zakazane** (`NO_TOOL_TRAILERS=1`) |
| Stopka `Refs: KLUCZ-NNN` | **wymagana** (`REQUIRE_REFS=1`) |
| ⛔ Cztery nawyki seniora | `REQUIRE_ORACLE=1`, `REQUIRE_BASE=1`, `FENCE_REQUIRED=1`; `BENCH_PATHS` puste do czasu firmware w tym repozytorium — D-02 |
| Wersja w artefakcie = tag | `mqtt-panel` → `VERSION` (tag `vX.Y.Z`) |
| ⛔ Środowiska i urządzenia, których AI nie może dotykać | żywy serwer i jego Mosquitto (`server-infra`), prawdziwe urządzenia IoT, router, profile WireGuard |
| Tryby `live-*` dla AI | `live-local` dozwolony w jednorazowym kontenerze lub na stanowisku po zgodzie; `live-host` wyłącznie Właściciel |
| Publikacja | tylko na polecenie Właściciela (push na GitHub także) |
| Baza wiedzy współdzielona (`.claude-notes/`) | nie (Second Brain) |
| Dane wrażliwe, których AI nie może czytać / wysyłać | prawdziwe `.env`, plik `passwd` brokera, hasła MQTT, klucze WireGuard |

## J. Biblioteki wiedzy (skille) `[decyzja]`

| Pole | Wartość |
|---|---|
| Plugin `standard` | tak (domyślnie) |
| Dozwolone biblioteki zewnętrzne | brak |
| Zestaw początkowy skilli | z biblioteki Second Brain wg profilu kanonu; bez importu zewnętrznego |
| Specjalistyczni agenci | `contract-fence-reviewer` (płoty, kontrakt tematów) |
| Profil kanonu | `python-web` |

## I. Rejestr decyzji właściciela

| ID | Pytanie | Decyzja | Data |
|---|---|---|---|
| D-01 | Integracja przez PR czy bezpośredni push? | Bezpośrednio na `main` po odbiorze w AgentPulse (`BLOCK_DIRECT_PUSH=0`), wariant A; jeden opiekun, jak w `server-infra` | 2026-12-14 |
| D-02 | Nawyki seniora i płoty | `REQUIRE_ORACLE=1`, `REQUIRE_BASE=1`, `REQUIRE_REFS=1`, `FENCE_REQUIRED=1`; `BENCH_PATHS` puste do czasu firmware | 2026-12-14 |
| D-03 | Stos technologiczny | Python 3.12 + FastAPI + `paho-mqtt` 2.x; aktualizacje na stronie przez Server-Sent Events; strona w czystym HTML/CSS/JS bez frameworka i bez kroku budowania; przeglądarka nigdy nie łączy się z brokerem (hasła MQTT tylko w backendzie), broker bez listenera WebSocket | 2026-12-14 |
| D-04 | Przenośność i wystawienie na serwerze | Repozytorium bez specyfiki serwera (`server-infra` D-02): `docker compose --profile dev up` na dowolnym komputerze uruchamia panel, symulator i broker deweloperski; konfiguracja wyłącznie przez zmienne środowiskowe (`env.example` bez prawdziwych wartości); na serwerze nakładka `server-infra/apps/mqtt-panel/` (`INF-012`) wyłącza broker deweloperski i łączy aplikację z Mosquitto z `server-infra` | 2026-12-14 |
| D-05 | Kontrakt tematów MQTT | `contracts/topics.json` (+ `topics.schema.json`) jest jedynym źródłem tematów, ładunków, QoS, `retain` i ograniczeń dowolnej publikacji dla panelu, symulatora i przyszłego firmware; parzystość sprawdzają testy kontraktowe obu komponentów | 2026-12-14 |
| D-06 | Bezpieczeństwo pierwszej wersji (wyjątek od „transport szyfrowany, komendy z uwierzytelnieniem”) | v1 bez logowania do panelu i bez TLS do brokera: panel dostępny wyłącznie przez VPN (profil `admin`, `https://panel.home.arpa` z TLS centralnego Caddy), ruch MQTT tylko w sieci `mqtt_net` / tunelu WireGuard. Termin wyjątku: przed sterowaniem prawdziwym urządzeniem wykonawczym albo wystawieniem panelu poza VPN — wtedy logowanie (osobny ticket) | 2026-12-14 |
| D-07 | Symulator urządzenia | Osobna usługa `sim-device` w tym samym repozytorium i `docker-compose.yml`, realizuje ten sam kontrakt co przyszłe urządzenie embedded (odbiera `led/set`, loguje, publikuje `led/state`, obecność przez Last Will) | 2026-12-14 |
