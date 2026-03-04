# SkipTo G-Code Modifier & Viewer (Standalone)

Dieses Tool ist eine eigenständige (Standalone) Version des SkipTo-Prinzips, inspiriert durch das großartige [OctoPrint-SkipTo](https://github.com/awe-source/OctoPrint-SkipTo) Plugin von **AWE-SOURCE**. 

Ein herzliches Dankeschön an **AWE-SOURCE** für die Grundidee und die Pionierarbeit an diesem nützlichen Feature für die 3D-Druck-Community!

---

## Funktionen

Das Tool erlaubt es, G-Code Dateien so zu modifizieren, dass der Druck erst ab einer bestimmten Ebene (Layer) oder Höhe (Z) beginnt. Dies ist besonders hilfreich, wenn ein Druck abgebrochen wurde und man den Rest des Modells retten möchte.

- **Layer- & Z-Skipping**: Springe präzise zu einer Layer-Nummer oder einer Z-Höhe.
- **Drop to Bed**: Senkt das Modell automatisch auf das Druckbett ab, sodass der Druck "neu" von unten beginnt (ideal zum Retten von abgebrochenen Drucken, die man dann separat druckt und aufklebt).
- **High-Performance 3D-Vorschau**: Nutzt PyVista (Hardware-beschleunigt) für eine flüssige Darstellung.
- **Vergleichsansicht**: Vorschau des Original-G-Codes und des modifizierten Ergebnisses.
- **STL-Overlay**: Lade zusätzlich das Original-Modell (STL), um den G-Code-Pfad damit abzugleichen.
- **Automatische Abhängigkeiten**: Fehlende Bibliotheken (PyVista, NumPy, numpy-stl) werden beim ersten Start automatisch installiert.
- **Speichereffizient**: Verarbeitet auch riesige G-Code Dateien flüssig durch Stream-Processing.

## Installation

1. Stelle sicher, dass [Python 3](https://www.python.org/) installiert ist.
2. Lade die `standalone_skipto.py` herunter.
3. Starte das Script:
   ```bash
   python standalone_skipto.py
   ```
   *Hinweis: Beim ersten Start werden benötigte Bibliotheken automatisch via pip nachinstalliert.*

## Benutzung

1. **G-Code laden**: Wähle deine Quelldatei aus.
2. **STL laden (Optional)**: Wähle das passende 3D-Modell für eine bessere Orientierung in der Vorschau.
3. **Skip-Modus wählen**: Entscheide, ob du zu einem bestimmten Layer oder einer Z-Höhe springen willst.
4. **Zielwert eingeben**: Gib an, ab wo gedruckt werden soll.
5. **Drop to Bed (Optional)**: Aktiviere diese Option, wenn das Bauteil auf dem Druckbett "liegen" soll (Z-Koordinaten werden entsprechend verschoben).
6. **Verarbeiten**: Klicke auf "G-Code verarbeiten".
7. **Prüfen**: Nutze die Buttons "3D Vorschau: Original" und "3D Vorschau: Ergebnis", um die Pfade zu kontrollieren.

## Danksagung

Die Logik und der Workflow basieren auf der Arbeit von:
**AWE-SOURCE** - [GitHub Repository](https://github.com/awe-source/OctoPrint-SkipTo)

Vielen Dank für die Bereitstellung der Kernidee unter Open-Source Lizenz!

---
*Entwickelt als Standalone-Erweiterung für eine verbesserte Visualisierung und Offline-Nutzung.*
