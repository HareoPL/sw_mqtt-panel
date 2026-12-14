"""Punkt wejścia dla uruchomienia `python -m sim_device`."""

from __future__ import annotations

import sys

from sim_device.api.main import main

if __name__ == "__main__":
    sys.exit(main())
