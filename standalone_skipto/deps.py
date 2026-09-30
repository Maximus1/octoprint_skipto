"""Automatische Dependency-Installation fuer das SkipTo Tool."""
from __future__ import annotations

import subprocess
import sys
from typing import Final

REQUIRED_PACKAGES: Final[dict[str, str]] = {
    "numpy": "numpy",
    "stl": "numpy-stl",
    "pyvista": "pyvista",
}


def install_dependencies() -> bool:
    """Prueft und installiert fehlende 3D-Bibliotheken automatisch.

    Returns:
        True, wenn alle Pakete verfuegbar sind (entweder bereits vorhanden
        oder erfolgreich nachinstalliert). False bei Installationsfehlern.
    """
    missing: list[str] = []
    for module, package in REQUIRED_PACKAGES.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(package)

    if not missing:
        return True

    print(f"Fehlende Bibliotheken gefunden: {missing}. Starte Installation...")
    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", *missing],
            stdout=subprocess.DEVNULL,
        )
        print("Installation erfolgreich abgeschlossen.")
        return True
    except subprocess.SubprocessError as exc:
        print(f"Fehler bei der automatischen Installation: {exc}")
        return False
