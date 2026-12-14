# Inwentarz skilli Second Brain (Biblioteka Złotych Skilli)

Każdy katalog `skills-library/src/skills/<nazwa>/SKILL.md` ma tu wiersz i odwrotnie — sprawdza `selftest.sh`; kolumna „Wersja” = `metadata.version` skilla.

| Skill | Cel | Wersja |
|---|---|---|
| `agentpulse-manual-qa` | Zastępcza weryfikacja QA karty `<TICKET>-qa` w AgentPulse (audyt 4 kryteriów D-09, zapis werdyktu PASS/FAIL, zamknięcie karty i weryfikacja demona) | `1.0.0` |
| `bsp-driver-rules` | Zasady pisania warstwy BSP i sterowników niskopoziomowych C/C++ (izolacja domenowa, nieblokujące I/O, atrapy na hosta) | `1.0.1` |
| `firmware-review` | wiedza do przeglądu firmware: checklista P0–P3 (volatile, sekcje krytyczne, ISR, RTOS, DMA/cache, stos, sterta, UB) | `1.0.1` |
| `hil-testing-rules` | Zasady budowy testów kontraktowych (pr-safe bez time.sleep) oraz testów sprzętowych HIL (live-bench, mutacja, wyrocznia) | `1.0.1` |
| `hw-pinout-rules` | Zasady projektowania schematów, PCB i kontraktu pinoutu (Pinout Gate, parzystość KiCad <-> BSP) | `1.0.1` |
| `kb-note-authoring` | Tworzenie i redagowanie notatek wiedzy AI-Ready (zasada 1 problem = 1 plik, 5 nagłówków H2, taksonomia, samowystarczalność sekcji) | `1.0.1` |
| `planner-plan` | Praca Planisty w Second Brain na planie projektu ze skryptami `plan_ctx.py` i `fence_lint.py` (przegląd planu, triage, szkic płotu, triage skrzynki) | `1.0.0` |
| `review-firmware` | `/review-firmware [ścieżki \| --diff]` — uruchamia przegląd w subagencie `firmware-reviewer` (`context: fork`) | `1.0.1` |
| `stm32cube-cli` | Obsługa STM32CubeCLI (`cube`, `cube bundle`, `cube cmake`, `cube mx` dla `.ioc2`) oraz STM32CubeMX CLI (`-q -s` dla `.ioc`) | `1.0.1` |
| `three-layers-planning` | planowanie w 3 warstwach (DLACZEGO -> CO -> JAK) generujące profil, kontrakty i płoty zadań | `1.0.3` |
