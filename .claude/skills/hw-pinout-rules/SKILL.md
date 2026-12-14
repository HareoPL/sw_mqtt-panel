---
name: hw-pinout-rules
description: >-
  Zasady projektowania schematów, PCB i kontraktu pinoutu (Pinout Gate).
  Aktywuj przy edycji schematów KiCad, skryptów SKiDL oraz pliku contracts/pinout.json.
metadata:
  version: "1.0.1"
  last-reviewed: "2026-12-04"
  ssot: "02_Areas/Hardware_KiCad/README.md"
  ssot-sha256: "1f21ee5eb61a407d2178cfc0b7233dd5c2ca6f96cd5fc416ee70c4160a7ec703"
  triggers: kicad, schematic, pcb, pinout, erc, drc, skidl
  role: specialist
  scope: review-and-design
---
# Zasady Inżynierii Sprzętowej i Bramki Pinout (P0–P3)

1. **Jedno źródło prawdy o pinach:** Każde połączenie MCU <-> Peryferium musi być najpierw zadeklarowane w `contracts/pinout.json`.
2. **Weryfikacja parzystości:** Nazwa netu na schemacie KiCad musi odpowiadać nazwie makra w warstwie BSP (`#define PIN_<NAZWA>_PORT`, `#define PIN_<NAZWA>_NUM`).
3. **Zasilanie i odsprzęganie (P0):** Każdy pin VDD/VDDA mikrokontrolera posiada kondensator odsprzęgający blisko wyprowadzenia; linie analogowe odseparowane od sekcji impulsowych.
4. **Linie komunikacyjne (P1):** Magistrala CAN posiada terminację i ochronę ESD; linie I2C mają jawnie dobrane rezystory podciągające; linie SWD/JTAG wyprowadzone na złącze debugowania.
5. **Kryterium odbioru:** Raport ERC = 0 błędów, raport DRC = 0 błędów, test `tests/contract/test_pinout_parity.py` zielony.
