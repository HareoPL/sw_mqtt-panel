"""Test spójności przypiętych wersji zależności panelu i obrazu testowego."""

from __future__ import annotations

from pathlib import Path

from panel.tests.fakes import REPO_ROOT


def _parse_pinned_requirements(path: Path) -> dict[str, str]:
    """Parsuje plik requirements.txt z przypiętymi wersjami pkg==ver."""
    parsed: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        assert "==" in line, f"Zależność nie jest przypięta dokładną wersją: {line!r}"
        name, version = line.split("==", 1)
        normalized = name.strip().lower().replace("_", "-")
        parsed[normalized] = version.strip()
    return parsed


def test_panel_and_test_requirements_share_identical_pinned_versions() -> None:
    panel_reqs = _parse_pinned_requirements(REPO_ROOT / "panel" / "requirements.txt")
    test_reqs = _parse_pinned_requirements(REPO_ROOT / "docker" / "test-requirements.txt")

    assert panel_reqs
    assert test_reqs

    common = sorted(set(panel_reqs) & set(test_reqs))
    assert common == sorted(panel_reqs)

    mismatches = {
        pkg: (panel_reqs[pkg], test_reqs[pkg])
        for pkg in common
        if panel_reqs[pkg] != test_reqs[pkg]
    }
    assert mismatches == {}
