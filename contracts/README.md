# contracts/ — artefakty maszynowe czytane przez testy i bramki

Pliki w tym katalogu opisują kontrakt kodu produkcyjnego na granicach między komponentami i **zawsze jadą
z produktem**, bo czytają je testy parzystości, bramki pre-commit i generatory dokumentacji. To odróżnia je
od `docs/`, gdzie leży materiał dla człowieka, który nie bramkuje commita.

Zasada rozstrzygająca: czyta go bramka, test albo build → `contracts/`; czyta go wyłącznie człowiek → `docs/`.

## Kontrakty

| Plik | Co opisuje | Kto czyta (test) |
|---|---|---|
| `topics.json` | tematy, ładunki, QoS, `retain`, Last Will i ograniczenia dowolnej publikacji między panelem, symulatorem urządzenia i przyszłym firmware (D-05) | `tests/contract/test_topics_contract.py` — walidacja schematu i spójności kontraktu; `sim_device/tests/test_contract_file.py` — parzystość symulatora urządzenia; `panel/tests/test_contract_file.py` — parzystość backendu panelu |

Każdy kontrakt ma schemat (`<nazwa>.schema.json`), pola `version` i `updated` oraz sekcję `deviations`
(wpis = znany rozjazd z ticketem `MQP-NNN`). Zmiana niekompatybilna podnosi wersję główną.

## Reguła parzystości

Zmiana kodu produkcyjnego dotykająca granicy (nowe pole, zmiana jednostki lub skali, nowa komenda, nowy klucz
konfiguracji) **bez zmiany kontraktu** daje czerwony test. Test czyta kod każdej strony, nie kopię wartości.
Szkic kontraktu można wygenerować z kodu (`tests/contract/gen_<nazwa>_contract.py --write`), ale po przyjęciu
kontrakt jest źródłem prawdy, a rozjazd jest wadą kodu albo jawnym odstępstwem.
