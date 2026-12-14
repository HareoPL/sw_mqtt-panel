---
title: "Biała Lista Komend Projektu mqtt-panel (MQP)"
domain: devops-tooling
type: reference
status: draft
tags:
  - git-hooks
  - docker
  - test-harness
mcu: []
source: "Kanon Second Brain — Standard 1.8.5"
last-reviewed: "2026-12-14"
---

# Biała Lista Komend Projektu mqtt-panel (MQP)

## Kontekst

Dokument definiuje jawną, autoryzowaną białą listę komend deweloperskich (`build`, `test`, `lint`) dla projektu mqtt-panel (`MQP`).
Narzędzie serwera MCP `run_project_command(name)` zezwala agentom AI na uruchamianie **wyłącznie** poleceń zarejestrowanych w tym dokumencie, uniemożliwiając wykonanie samowolnych poleceń w powłoce systemowej.

Opis środowiska: Projekt mqtt-panel (MQP)

## Biała Lista Poleceń Deweloperskich

Poniższe komendy są zarejestrowane dla narzędzia `run_project_command()`:

| Nazwa polecenia | Dokładna komenda powłoki | Opis działania | Tryb wykonania |
|---|---|---|---|
| `test` | `pytest tests/ -v` | Uruchomienie pełnego zestawu testów jednostkowych i integracyjnych | Bezpieczny (lokalny) |
| `test-contract` | `pytest tests/contract -v` | Weryfikacja zgodności kodu z kontraktami maszynowymi | Bezpieczny (lokalny) |
| `test-pr-safe` | `make test-pr-safe` | Szybki przebieg testów kwalifikujących kod przed commitem | Bezpieczny (lokalny) |
| `lint` | `scripts/hooks/pre-commit` | Weryfikacja bramek jakościowych i reguł kanonu | Tylko odczyt / walidacja |
| `selftest` | `bash scripts/hooks/selftest.sh` | Samotest spójności bramek i dokumentów standardu | Walidacja środowiska |

## Zasady Bezpieczeństwa Wykonywania Poleceń

1. **Izolacja środowiska:** Polecenia wykonywane przez narzędzie `run_project_command()` działają w kontekście katalogu roboczego projektu lub kontenera deweloperskiego.
2. **Zakaz komend niszczących:** Zabrania się dodawania do białej listy poleceń modyfikujących historię Gita (`git reset --hard`, `git push --force`), usuwających gałęzie lub kasujących dane poza katalogami tymczasowymi.
3. **Determinizm:** Komendy testowe muszą być powtarzalne i niezależne od zewnętrznych usług sieciowych (zakaz odwołań do sieci publicznej w trybie pr-safe).

## Procedura Dodawania Nowych Poleceń

Rozszerzenie białej listy komend w projekcie mqtt-panel wymaga:
1. Zdefiniowania celu technicznego komendy w Płocie Zadania architektonicznego (`docs/tasks/MQP-NNN.md`).
2. Uzgodnienia parametrów i środowiska uruchomieniowego z Właścicielem.
3. Wprowadzenia wpisu do powyższej tabeli w sekcji `## Biała Lista Poleceń Deweloperskich`.

## Źródła

- Plan AI-Readiness i serwera MCP: `01_Projects/secound-brain/AI_Readiness_MCP_Plan.md` (sekcja 12, usterka G11)
- Konfiguracja bramek lokalnych: `scripts/hooks/gates.conf`
- Standard Prowadzenia Projektu (wersja w `scripts/hooks/STANDARD_VERSION`): `docs/standard-prowadzenia-projektu.md`
