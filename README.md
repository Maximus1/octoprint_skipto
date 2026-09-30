# SkipTo G-Code Modifier & Viewer (Standalone)

Dieses Tool ist eine eigenständige (Standalone) Version des SkipTo-Prinzips, inspiriert durch das großartige [OctoPrint-SkipTo](https://github.com/awe-source/OctoPrint-SkipTo) Plugin von **AWE-SOURCE**.

Ein herzliches Dankeschön an **AWE-SOURCE** für die Grundidee und die Pionierarbeit an diesem nützlichen Feature für die 3D-Druck-Community!

---

## Funktionen

Das Tool erlaubt es, G-Code Dateien so zu modifizieren, dass der Druck erst ab einer bestimmten Ebene (Layer) oder Höhe (Z) beginnt. Dies ist besonders hilfreich, wenn ein Druck abgebrochen wurde und man den Rest des Modells retten möchte.

- **Layer- & Z-Skipping**: Springe präzise zu einer Layer-Nummer oder einer Z-Höhe.
- **Drop to Bed**: Senkt das Modell automatisch auf das Druckbett ab, sodass der Druck "neu" von unten beginnt (ideal zum Retten von abgebrochenen Drucken, die man dann separat druckt und aufklebt).
- **Klipper-Makro-Erkennung & -Filterung**: Automatische Erkennung von Klipper-Makro-Aufrufen (`START_PRINT`, `END_PRINT`, `_PRINT_START`, benutzerdefinierte Makros). Wähle interaktiv pro Makro: behalten, anpassen, entfernen, als Start- oder End-Makro markieren.
- **Automatische Parameter-Extraktion**: Parameter aus dem Start-Makro (`BED_TEMP`, `EXTRUDER_TEMP`, `CHAMBER_TEMP`) werden geparst und in der Resume-Sequenz als `M140`/`M104`/`M141`-Befehle wiederverwendet.
- **Allgemeine Druckvorbereitung**: Definiere benutzerdefinierten G-Code (z.B. `M106 S255`), der in der Resume-Sequenz nach `G90` eingefügt wird.
- **Suffix-Muster**: Formatstring für den Namen der Ausgabedatei (z.B. `_skipTo_{mode}{value}.gcode` ersetzt `{mode}` durch `L`/`Z` und `{value}` durch den Zielwert).
- **High-Performance 3D-Vorschau**: Nutzt PyVista (Hardware-beschleunigt) für eine flüssige Darstellung.
- **Vergleichsansicht**: Vorschau des Original-G-Codes und des modifizierten Ergebnisses.
- **STL-Overlay**: Lade zusätzlich das Original-Modell (STL), um den G-Code-Pfad damit abzugleichen.
- **Mehrsprachigkeit**: UI in Deutsch und Englisch (automatische Spracherkennung).
- **Automatische Abhängigkeiten**: Fehlende Bibliotheken (PyVista, NumPy, numpy-stl) werden beim ersten Start automatisch installiert.
- **Speichereffizient**: Verarbeitet auch riesige G-Code Dateien flüssig durch Stream-Processing.

---

## Installation

1. Stelle sicher, dass [Python 3.10+](https://www.python.org/) installiert ist.
2. Lade das Skript `standalone_skipto.py` herunter.
3. Starte das Script:
   ```bash
   python standalone_skipto.py
   ```
   *Hinweis: Beim ersten Start werden benötigte Bibliotheken automatisch via pip nachinstalliert.*

### Virtuelle Umgebung (empfohlen)

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate      # Linux/macOS
python standalone_skipto.py
```

---

## Benutzung

### Grundablauf

1. **G-Code laden**: Wähle deine Quelldatei (`.gcode`) aus.
2. **STL laden (Optional)**: Wähle das passende 3D-Modell für eine bessere Orientierung in der Vorschau.
3. **Skip-Modus wählen**: Entscheide, ob du zu einem bestimmten **Layer** oder einer **Z-Höhe** springen willst.
4. **Zielwert eingeben**: Gib an, ab wo gedruckt werden soll (Layer-Nummer oder Z-Wert in mm).
5. **Drop to Bed (Optional)**: Aktiviere diese Option, wenn das Bauteil auf dem Druckbett "liegen" soll (Z-Koordinaten werden entsprechend verschoben).
6. **Klipper-Makros (Optional)**:
   - Aktiviere "Bei gefundenen Makros Auswahl-Dialog anzeigen", um bei Makros eine interaktive Auswahl zu treffen.
   - Verwende die **Whitelist** (komma-separiert) für zusätzliche Klipper-native Befehle, die NICHT als Makro behandelt werden sollen.
   - Verwende die **Blacklist** (komma-separiert) für Namen, die IMMER als Makro behandelt werden sollen.
7. **Allgemeine Druckvorbereitung (Optional)**: Gib hier G-Code ein (z.B. `M106 S255` für den Lüfter), der in der Resume-Sequenz eingefügt wird.
8. **Verarbeiten**: Klicke auf **"G-Code verarbeiten"**.
9. **Prüfen**: Nutze die Buttons **"3D Vorschau: Original"** und **"3D Vorschau: Ergebnis"**, um die Pfade zu kontrollieren.

### Resume-Sequenz

Die Resume-Sequenz wird in dieser Reihenfolge generiert:

1. `G90` (absolutes Positionieren)
2. Benutzerdefinierte Druckvorbereitung (aus dem "Allgemeine Druckvorbereitung"-Feld)
3. Temperaturbefehle aus dem entfernten Start-Makro (`M140`, `M104`, `M141`)
4. Lüfter (`/M106 S0/` → bei Bedarf)
5. Sicherheitsheben auf `Z + z_offset`
6. Luftfahrt zur Startposition der Ziel-Schicht
7. Senken auf Druckhöhe
8. Fortsetzen des Extruders (`E`-Wert)

---

## UI-Layout

Das Fenster ist in folgende Bereiche unterteilt:

| Bereich | Beschreibung |
|---|---|
| **Dateiauswahl** | G-Code-Datei und optionales STL-Modell laden |
| **Skip-Konfiguration** | Layer- oder Z-Modus, Zielwert, Z-Offset |
| **Grundeinstellungen** (Tab) | Z-Offset, Homing-Deaktivierung, Drop-to-Bed, Druckvorbereitung, Suffix-Muster |
| **Erweitert** (Tab) | Ignorierte Init-GCodes, Makro-Whitelist/Blacklist, Makro-Dialog-Option |
| **Klipper-Integration** | IP-Adresse, Upload-Only-Checkbox, Upload+Print-Checkbox |
| **Logs** | Verarbeitungs-Logs und Vorschau-Buttons (resize-fähig per Drag) |
| **Footer** | Credits, GitHub-Link, Sprachauswahl |

Das **vertikale PanedWindow** trennt die Eingabesteuerelemente (oben) von den Logs (unten) — die Trennlinie kann per Drag verschoben werden.

---

## Klipper-Makro-Filter

### Problem

Klipper-Start-Makros wie `START_PRINT` enthalten Homing, Temperaturreglerung und andere Initialisierungsbefehle. Bei einem Skip-To-Druck würde das ursprüngliche `START_PRINT` erneut ausgeführt werden, was zu Folgen führen kann:

- Unnötiger Homing → Kollision mit dem bereits gedruckten Bauteil
- Temperatur wird nicht korrekt gesetzt
- Drucker-Status wird zurückgesetzt

### Lösung

Der `MacroScanner` erkennt Makro-Aufrufe und der `MacroSelectionDialog` bietet folgende Aktionen:

| Aktion | Effekt |
|---|---|
| **Behalten** | Makro bleibt im G-Code unverändert |
| **Anpassen** | G-Code-Zeile wird editiert (z.B. andere Temperatur) |
| **Entfernen** | Makro wird aus dem G-Code gelöscht |
| **Als Start-Makro** | Parameter werden extrahiert, Resume-Sequenz übernimmt die Aufrufe |
| **Als End-Makro** | Makro wird entfernt (wie "Entfernen") |

Die extrahierten Parameter (`BED_TEMP`, `EXTRUDER_TEMP`, `CHAMBER_TEMP`) werden automatisch in der Resume-Sequenz als entsprechende `M`-Befehle wiederverwendet.

---

## Einstellungen

### Standard-Einstellungen (`DEFAULT_SETTINGS`)

| Einstellung | Standard | Beschreibung |
|---|---|---|
| `use_tempfile` | `false` | Temporäre Datei statt direkte Ausgabe verwenden |
| `temp_filename` | `skipTo_temp.gcode` | Name der temporären Ausgabedatei |
| `appending_string` | `_skipTo_{mode}{value}.gcode` | Formatstring für den Ausgabedateinamen (`{mode}` → `L`/`Z`, `{value}` → Zielwert) |
| `z_offset` | `5.0` | Sicherheitsabstand zum Bauteil beim Homing (mm) |
| `z_homing_lift` | `10.0` | Hebe-Z-Höhe nach Homing (mm) |
| `drop_to_bed` | `false` | Bauteil auf das Druckbett legen |
| `ignore_init_gcodes` | `G0\|G1\nT\d+\nM84\nP0\nG29` | Regex-Muster für zu ignorierende Init-GCodes |
| `macro_whitelist` | `""` | Zusätzliche Klipper-native Befehle, die NICHT als Makro behandelt werden (kommagetrennt) |
| `macro_blacklist` | `""` | Namen, die IMMER als Makro behandelt werden (kommagetrennt) |
| `resume_gcodes` | `""` | Benutzerdefinierte G-Codes für die Resume-Sequenz |
| `general_print_prep` | `""` | Benutzerdefinierter G-Code, der in der Resume-Sequenz nach `G90` eingefügt wird |

### UI-Einstellungen (Runtime, nicht persistent)

Diese Einstellungen werden im UI verwaltet und nicht in `DEFAULT_SETTINGS` als Defaults definiert:

| Einstellung | Standard | Beschreibung |
|---|---|---|
| `disable_z_homing` | `true` | Z-Homing (`G28 Z`) in der Resume-Sequenz deaktivieren |
| `ask_macro` | `true` | Dialog bei gefundenen Makros anzeigen |

---

## Abhängigkeiten

### Drittanbieter-Bibliotheken

Diese Bibliotheken sind in `requirements.txt` aufgeführt. Beim ersten Start werden fehlende Pakete automatisch via `pip` nachinstalliert (siehe `deps.py`):

| Bibliothek | Zweck |
|---|---|
| `numpy` | Numerische Verarbeitung von Punktwolken (3D-Vorschau) |
| `numpy-stl` | STL-Datei-Parsing für 3D-Modell-Overlay |
| `pyvista` | Hardware-beschleunigte 3D-Mesh-Rendering-Engine |

Ohne diese Bibliotheken startet die Anwendung weiterhin, die 3D-Vorschau-Buttons verbleiben aber deaktiviert (`HAS_3D_LIBS` Check in `constants.py`).

### Standardbibliothek (keine Installation nötig)

- `tkinter` — GUI-Framework (wird mit Python ausgeliefert)

---

## Danksagung

Die Logik und der Workflow basieren auf der Arbeit von:
**AWE-SOURCE** - [GitHub Repository](https://github.com/awe-source/OctoPrint-SkipTo)

Vielen Dank für die Bereitstellung der Kernidee unter Open-Source-Lizenz!

---

*Entwickelt als Standalone-Erweiterung für eine verbesserte Visualisierung und Offline-Nutzung.*
