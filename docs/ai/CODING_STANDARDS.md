---
title: "Standardy Kodowania Projektu mqtt-panel (MQP)"
domain: system-architecture
type: reference
status: draft
tags:
  - clean-code
  - strict-typing
  - atomic-write
mcu: []
source: "Kanon Second Brain — Standard 1.8.5"
last-reviewed: "2026-12-14"
---

# Standardy Kodowania Projektu mqtt-panel (MQP)

## Kontekst

Projekt mqtt-panel (`MQP`) wymaga bezwzględnego przestrzegania standardów inżynierskich ekosystemu Second Brain. Aby uniknąć duplikacji wiedzy i rozbieżności, dokument ten definiuje kluczowe zasady lokalne oraz wskazuje odnośniki do kanonicznych standardów domenowych w repozytorium Second Brain (`02_Areas/`).

Opis projektu: Projekt mqtt-panel (MQP)

## Standardy Domenowe (Odnośniki do Second Brain)

Agenci wykonawczy weryfikują szczegółowe reguły implementacyjne w odpowiednich notatkach wiedzy Second Brain:
- **Backend i Narzędzia Python:**
  - Kanon: `02_Areas/Python_Web/Python_Architecture_Standards.md`
  - Wymogi kluczowe: pojedyncza odpowiedzialność (SRP), granulacja modułów (150–350 linii, próg ostrzegawczy 400 linii), DIP (`typing.Protocol`), zakaz `print()` na rzecz `logging`, wzorzec atomowego zapisu (`atomic-write`).
- **Firmware i Warstwa Wbudowana C/C++:**
  - Kanon: `02_Areas/Firmware_Embedded/Embedded_C_Architecture_Standards.md`
  - Wymogi kluczowe: architektura 4-warstwowa, Pure C Domain testowalna na PC, DIP z portami abstrakcji sprzętowej, deterministyczna alokacja pamięci, wzorzec Event Broker Pub/Sub.
- **Hardware i Schematy KiCad:**
  - Kanon: `02_Areas/Hardware_KiCad/`
  - Wymogi kluczowe: parzystość pinoutu z kontraktem `contracts/pinout.json`, reguły EMC/ESD, separacja mas.
- **Testy i Jakość HIL:**
  - Kanon: `02_Areas/Testing_HIL/`
  - Wymogi kluczowe: harnessy testowe, testy parzystości kontraktów, brak zależności od sieci zewnętrznej w trybie pr-safe.
- **Jakość kodu (wszystkie języki):**
  - Kanon: `02_Areas/Code_Quality/` (`quality-limits.md`, `quality-new-vs-existing.md`)
  - Wymogi kluczowe: progi ostrzeżenia / blokady (złożoność 10 / 15, zagnieżdżenie 3 / 4, parametry 5 / 7, funkcja 50 / 100 linii, plik 400 / 1000 linii, zmiana w commicie 400 linii tylko ostrzeżenie), nowy kod kontra istniejący, lista startowa (`scripts/hooks/quality-baseline.txt`) i stopka `Wyjątek-jakości:`, bramka `QUALITY_GATE` (`scripts/hooks/check_quality.py`).

## Reguły Jakościowe Kodu w Projekcie

1. **Czysty kod i granulacja:** Każdy plik źródłowy realizuje pojedynczą odpowiedzialność. Obowiązują progi ostrzeżenia 400 linii i blokady 1000 linii dla nowego pliku i pliku spoza listy startowej oraz pełna tabela progów w `02_Areas/Code_Quality/`. Moduły przekraczające 400 linii podlegają dekompozycji.
2. **Atomowość operacji I/O:** Każdy zapis plików konfiguracyjnych lub stanu realizowany jest poprzez plik tymczasowy (`.tmp`) z wymuszeniem `fsync` i atomową zamianą `os.replace`.
3. **Ścisłe typowanie:** Bezwzględny wymóg type hints w Pythonie (`from __future__ import annotations`), zakaz nieuzasadnionego `Any`. W języku C — typy o stałej szerokości ze `stdint.h` (`uint8_t`, `uint32_t`).
4. **Higiena POSIX:** Wszystkie pliki tekstowe muszą kończyć się dokładnie jednym znakiem nowej linii (`\n`).

## Kontrola Zmian i Wyrocznia

- Każda modyfikacja kodu produkcyjnego musi być powiązana z zadaniem w płocie (`docs/tasks/MQP-NNN.md`).
- Każdy commit produkcyjny wymaga sprawdzalnej stopki `Wyrocznia:` oraz `Refs: MQP-NNN`.
- Wszelkie nowe testy wymagają przeprowadzenia kontroli mutacyjnej potwierdzonej stopką `Mutacja:`.

## Źródła

- Standard Architektury Python: `02_Areas/Python_Web/Python_Architecture_Standards.md`
- Standard Architektury Embedded C: `02_Areas/Firmware_Embedded/Embedded_C_Architecture_Standards.md`
- Standard Notatki AI-Ready: `00_System/KB_Note_Standard.md`
