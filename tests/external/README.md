# tests/external — przebieg odbiorczy `live-local` i dowody

Katalog zawiera skrypt odbiorczy [`live_local.py`](live_local.py) (z modułem pomocniczym [`_live_compose.py`](_live_compose.py)) oraz zapisany dowód przebiegu w `evidence/`.

## Uruchomienie

Skrypt używa wyłącznie biblioteki standardowej Pythona 3.12 oraz `docker compose`:

```bash
python3 tests/external/live_local.py
```

Opcjonalnie można wskazać ścieżkę wyjściową (domyślnie `tests/external/evidence/live-local.json`):

```bash
python3 tests/external/live_local.py --out /tmp/live.json
```

Skrypt generuje losową nazwę projektu (`mqtt-panel-live-<hex>`) i losowe hasła w pliku tymczasowym (`0600`) poza repozytorium, buduje obrazy i uruchamia stos z profilem `dev`, wykonuje 9 kroków scenariusza (stan początkowy, LED `ON`, dowolna publikacja ze znakami spoza ASCII, restart brokera przy otwartym SSE, zatrzymanie brokera → `503` bez spóźnionego `OFF`, ACL i błędne hasło, utwardzenie kontenera/zdrowie/sieć/port, zatrzymanie panelu `< 2 s` bez `Traceback`, weryfikację sprzątania), sprząta zasoby (`down -v --rmi local`) w `finally`, a przed zapisem sprawdza brak wycieku haseł do tekstu dowodu.

## Zapis dowodu i warunek spójności z historią Git

- `evidence/live-local.json` — surowy zapis przebiegu (`result`, `date_utc`, `versions` z `VERSION`, `git_head`, `git_dirty`, wersjami Dockera/Compose i identyfikatorami obrazów, 9 kroków z obserwacjami, kody HTTP, surowe zdarzenia SSE oraz logi `sim-device`; bez haseł i adresów sieci prywatnej).
- `evidence/live-local.json.sha256` — suma SHA-256 w formacie z nazwą względną, weryfikowana poleceniem:
  ```bash
  (cd tests/external/evidence && sha256sum -c live-local.json.sha256)
  ```
- **Warunek czystości dowodu:** dowód powstaje z czystego drzewa roboczego (`git_dirty: false`) po commicie z kodem i trafia do osobnego commitu zmieniającego wyłącznie `tests/external/evidence/`, dzięki czemu `git_head` w dowodzie jest dokładnie rodzicem (`HEAD~1`) commitu z dowodem. Po każdej poprawce kodu przebieg `live_local.py` trzeba powtórzyć.
