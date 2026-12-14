---
title: "Mózg Projektu mqtt-panel (MQP) — Indeks Dokumentacji AI"
domain: system-architecture
type: index
status: draft
tags:
  - clean-code
  - git-hooks
mcu: []
source: "Kanon Second Brain — Standard 1.8.5"
last-reviewed: "2026-12-14"
---

# Mózg Projektu mqtt-panel (MQP) — Indeks Dokumentacji AI

## Kontekst

Katalog `docs/ai/` stanowi kanoniczny mózg projektu mqtt-panel (`MQP`), przygotowany do maszynowej konsumpcji przez agentów AI za pośrednictwem serwera MCP `mcp_srv`. Zawiera skondensowaną, ustrukturyzowaną wiedzę architektoniczną, standardy inżynierskie oraz białą listę dopuszczalnych poleceń deweloperskich.

Opis projektu: Projekt mqtt-panel (MQP)

## Indeks Dokumentacji Mózgu Projektu

Poniższa tabela mapuje dokumenty wchodzące w skład mózgu projektu, ich przeznaczenie oraz odpowiadające im narzędzia serwera MCP:

| Dokument | Typ | Rola w ekosystemie | Narzędzie MCP |
|---|---|---|---|
| [`README.md`](README.md) | `type: index` | Spis treści i punkt wejścia do wiedzy o projekcie | `project_ai_docs()` |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | `type: reference` | Warstwy, granice komponentów, przepływ danych i współbieżność | `project_ai_docs()`, `kb_read_section()` |
| [`CODING_STANDARDS.md`](CODING_STANDARDS.md) | `type: reference` | Standardy kodowania i odnośniki do Second Brain (`02_Areas/`) | `kb_read_section()` |
| [`COMMANDS.md`](COMMANDS.md) | `type: reference` | Biała lista dopuszczalnych poleceń (`build`, `test`, `lint`) | `run_project_command()` |

## Protokół Konsumpcji przez Agenta AI

Każdy wyspecjalizowany agent wykonawczy przed przystąpieniem do realizacji zadania postępuje według protokołu:
1. Pobiera definicję i granice płotu zadania: `read_task_fence("MQP-NNN")`.
2. Zapoznaje się ze strukturą dokumentacji mózgu projektu: `project_ai_docs()`.
3. Odczytuje sekcje architektoniczne i standardy kodowania: `kb_read_section("docs/ai/ARCHITECTURE.md", ...)`.
4. Wykonuje operacje weryfikacyjne wyłącznie za pomocą zdefiniowanych komend: `run_project_command(...)`.

## Zasady Aktualizacji

1. Pliki w `docs/ai/` podlegają ścisłej kontroli wersji i ewoluują wraz z projektem.
2. Wprowadzenie nowej komendy dozwolonej dla agentów wymaga dopisania jej do `docs/ai/COMMANDS.md` pod płotem zadania architektonicznego.
3. Treści standardów domenowych nie są duplikowane — `docs/ai/CODING_STANDARDS.md` wskazuje kanoniczne notatki Second Brain.

## Źródła

- Plan AI-Readiness i serwera MCP: `01_Projects/secound-brain/AI_Readiness_MCP_Plan.md`
- Standard Notatki AI-Ready: `00_System/KB_Note_Standard.md`
- Profil projektu: `docs/PROJECT_PROFILE.md`
