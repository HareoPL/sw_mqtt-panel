# Rejestr decyzji — mqtt-panel

Decyzje właściciela, które zmieniają sposób działania produktu, kontraktu lub procesu.
Numeracja ciągła (D-01, D-02, …), bez ponownego użycia. Decyzji nie usuwamy — zastąpioną oznaczamy „zastąpiona przez D-NN”.

| ID | Data | Kontekst (pytanie, fakty) | Decyzja | Skutki (co zmienia, czego nie robimy) | Status |
|---|---|---|---|---|---|
| D-01 | 2026-12-14 | Inicjalizacja projektu ze Standardem v1.9.3 i Orkiestrą Agentów Second Brain | Włączono FENCE_REQUIRED=1, REQUIRE_ORACLE=1, REQUIRE_BASE=1 oraz autoryzowano bibliotekę skilli Second Brain | Każdy commit produkcyjny agenta wymaga płotu w `docs/tasks/MQP-NNN.md` | obowiązuje |
