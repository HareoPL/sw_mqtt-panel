---
title: "Architektura Projektu mqtt-panel (MQP)"
domain: system-architecture
type: reference
status: draft
tags:
  - dip
  - srp
  - concurrency
mcu: []
source: "Kanon Second Brain — Standard 1.8.5"
last-reviewed: "2026-12-14"
---

# Architektura Projektu mqtt-panel (MQP)

## Kontekst

Projekt mqtt-panel (identyfikator ticketów: `MQP`) realizuje zadania inżynierskie w reżimie architektonicznym 3 Warstw (DLACZEGO → CO → JAK). Niniejszy dokument opisuje strukturę warstwową, granice modułów, przepływ danych oraz zasady współbieżności.

Opis projektu: Projekt mqtt-panel (MQP)

## Architektura 3 Warstw

System zorganizowany jest wokół kanonicznego podziału odpowiedzialności:
- **Warstwa 1 (DLACZEGO):** Profil projektu (`docs/PROJECT_PROFILE.md`), cele biznesowe oraz rejestr kluczowych decyzji (`docs/decisions.md` w formacie D-NN).
- **Warstwa 2 (CO):** Formalne, maszynowe kontrakty granic komponentów (`contracts/*.json` i `.schema.json`).
- **Warstwa 3 (JAK):** Implementacja kodu źródłowego, testy weryfikujące parzystość oraz Płoty Zadań (`docs/tasks/MQP-NNN.md`).

## Struktura Katalogów i Granice Komponentów

Kluczowe katalogi projektu i przypisane do nich role inżynierskie:
- `contracts/` — definicje kontraktów maszynowych JSON i schematów JSON Schema (właściciel: `architect-planner` / `contract-fence-reviewer`).
- `docs/tasks/` — Płoty Zadań wyznaczające dozwolone ścieżki i kryteria wyroczni dla agentów wykonawczych.
- `docs/ai/` — mózg projektu konsumowany przez narzędzia serwera MCP `mcp_srv`.
- `tests/` — testy automatyczne: kontraktowe (`tests/contract/`), jednostkowe oraz integracyjne (weryfikacja `Wyrocznia:`).
- `scripts/hooks/` — lokalne bramki Git hooks (`gates.conf`, `commit-msg`, `pre-commit`, `selftest.sh`).

## Przepływ Danych i Współbieżność

1. **Jedno źródło prawdy:** Dane wymieniane między komponentami muszą być zdefiniowane w kontraktach maszynowych `contracts/`.
2. **Odwrócenie zależności (DIP):** Moduły wyższego poziomu nie zależą bezpośrednio od implementacji niskopoziomowych, lecz od abstrakcji (interfejsy `Protocol` / porty C).
3. **Izolacja współbieżności:** Procesy i wątki komunikują się poprzez asynchroniczne kolejki zdarzeń lub transakcyjne bazy danych w trybie WAL. Zakaz współdzielenia mutowalnego stanu bez mechanizmów synchronizacji.
4. **Niezawodność i odporność:** Wszelkie operacje zapisu stanu realizowane są atomowo (`.tmp` + flush + rename).

## Źródła

- Standard Prowadzenia Projektu (wersja w `scripts/hooks/STANDARD_VERSION`): `docs/standard-prowadzenia-projektu.md`
- Profil projektu: `docs/PROJECT_PROFILE.md`
- Rejestr decyzji: `docs/decisions.md`
