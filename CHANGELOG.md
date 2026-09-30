# Changelog - SkipTo G-Code Modifier & Viewer

Alle wichtigen Änderungen und Entwicklungsschritte dieses Projekts.

## [1.1.0] - Klipper-Makro-Behandlung (IMPLEMENTIERT)
### Hinzugefügt
- **Klipper-Makro-Erkennung:** Neue `MacroScanner`-Klasse erkennt potentielle Klipper-Makro-Aufrufe (z.B. `START_PRINT`, `END_PRINT`, `_PRINT_START`, benutzerdefinierte User-Makros) und filtert dabei zuverlässig native Klipper-Befehle wie `SET_PRESSURE_ADVANCE`, `EXCLUDE_OBJECT_START`, `M117`, etc. über eine integrierte Whitelist.
- **Auswahl-Dialog:** Neuer modaler Dialog (`MacroSelectionDialog`) zeigt alle gefundenen Makros mit Kontext-Vorschau (3 Zeilen davor, 3 Zeilen danach, geparste Parameter) und lässt den User explizit wählen:
  - **Behalten** (im G-Code belassen)
  - **Anpassen** (G-Code-Zeile direkt bearbeiten)
  - **Entfernen** (aus dem G-Code entfernen, Parameter verwerfen)
  - **Als Start-Makro** (nur 1x pro Datei - Parameter werden für die Resume-Logik verwendet)
  - **Als End-Makro** (entfernen, ähnlich wie "Entfernen")
- **Makro-Anpassung:** Neue "edit"-Aktion im Dialog erlaubt es, Makro-Aufrufe individuell anzupassen (z.B. andere Temperaturwerte, Parameter ändern). Die bearbeitete Zeile ersetzt das Original im Ausgabedatei.
- **Allgemeine Druckvorbereitung:** Neues Eingabefeld im UI für benutzerdefinierten G-Code, der in der Resume-Sequenz nach `G90` eingefügt wird (z.B. `M106 S255` für Lüfter, benutzerdefinierte Makros).
- **Automatische Parameter-Extraktion:** Die Parameter des Start-Makros (`BED_TEMP`, `EXTRUDER_TEMP`, `CHAMBER_TEMP`) werden geparst und im Resume-Block als `M140`/`M104`/`M141`-Befehle wiederverwendet. Damit wird der Drucker korrekt auf Zieltemperatur gebracht, *bevor* der Druck fortgesetzt wird.
- **UI-Konfiguration:** Neuer Bereich "Klipper-Makro-Filter" mit:
  - Checkbox "Bei gefundenen Makros Auswahl-Dialog anzeigen" (Default: an)
  - Whitelist-Feld für zusätzliche Klipper-native Namen
  - Blacklist-Feld für Namen, die immer als Makro behandelt werden sollen
- **Kompakte GUI:** Das Fenster wurde von 900x800 auf 800x600 reduziert. Die Einstellungen sind jetzt in einem Notebook mit Tabs ("Grundeinstellungen" / "Erweitert") organisiert, sodass nicht alle Optionen gleichzeitig sichtbar sein müssen.
- **Schutz vor Crash durch Makros:** Ohne diese Funktion würde `START_PRINT` beim Skip-Druck erneut ausgeführt und ein (zweiter) Homing-Vorgang den Druckkopf in das bereits gedruckte Bauteil krachen lassen. Mit dem Filter wird das Start-Makro aus dem G-Code entfernt und die Resume-Sequenz übernimmt die notwendigen Aufrufe (Homing, Heizen, etc.) in kontrollierter Reihenfolge.

### Geändert
- **UI-Layout optimiert:** Kompakte Anordnung der Klipper-Integration (IP-Feld, Upload- und Upload+Print-Checkboxen auf einer Zeile).
- **Whitelisting/Blacklisting UI:** Eingabefelder für Whitelist und Blacklist sind jetzt kompakte `ttk.Entry`-Widgets statt `ScrolledText` (zeilenseparierte Eingabe, kommagetrennt).
- **Suffix-Muster Layout:** "Suffix Muster"-Eingabefeld platziert rechts neben dem "Allgemeinen Druckvorbereitung"-Textfeld, nicht darüber.
- **Tooltip-Verhalten:** ToolTip-Klasse überarbeitet mit 500ms Anzeigeverzögerung, 100ms Ausblendeverzögerung und `<Enter>`/`<Leave>`-Binding auf dem Tooltip-Fenster zur Vermeidung von Flackern.
- **Dynamische Übersetzung:** Alle Label, Radiobuttons, Checkbuttons und Footer-Texte nutzen jetzt `textvariable=self._sv("key")` für Live-Updates bei Sprachwechsel. `Labelframe`-Titel und Notebook-Tabs werden über `_i18n_labels`-Dict und `_update_translations()` aktualisiert.
- **Fenstergröße:** Auf 800x680 angepasst für bessere Skalierung auf 1920×1080-Displays.
- `SkipToLogic.process()` akzeptiert einen neuen optionalen Parameter `macro_edits` (Default: `None`) für bearbeitete Makro-Zeilen.
- `MacroSelectionDialog.show()` gibt jetzt `MacroDialogResult` zurück (enthält sowohl `selection` als auch `edits`), ersetzt `MacroSelectionMap`.
- `ProcessingState.tracked_state` enthält jetzt zusätzlich `start_macro_params` und `removed_start_macro`.
- `_prepare_resume_state` ergänzt vor den Bett-/Lüfter-Temperaturen einen Block mit Heizbefehlen aus dem entfernten Start-Makro und einen "generelle Druckvorbereitung"-Block.
- `MacroFilterEntry`-Tuple erweitert um optionale `edit_text`-Komponente.

## [1.0.1] - Bugfix
### Behoben
- **Kritischer Sicherheits-Bug: Kollision beim Resume.** Die Resume-Sequenz hat den Druckkopf nach G28 direkt an der Home-Position (typisch X=0/Y=0) auf die Druckhöhe des Ziel-Layers abgesenkt und *erst danach* in X/Y über die Startposition der Schicht gefahren. Bei Teilen, deren Druckbereich über X=0/Y=0 liegt oder deren Geometrie das ursprüngliche Home überdeckt, führte das zum Einstechen des Drukkopfs in das bereits gedruckte Bauteil.
  - **Fix in `_prepare_resume_state`:** Neue Reihenfolge erzwingt `G90` (absolut), hebt Z zuerst auf Sicherheitshöhe (`Druckhöhe + z_offset`), fährt dann in der Luft zur Startposition der Ziel-Schicht und senkt Z *erst danach* auf die Druckhöhe ab.
  - **Robustheit:** Wenn der Drucker nach G28 in `G91` (relativ) verbleibt, würden die XY-Koordinaten sonst relativ zur Home-Position interpretiert - das `G90` schließt diese Lücke.
  - **Debug-Hilfe:** Falls `_find_first_xy_move` keinen Startpunkt findet, wird eine ausdrückliche `SKIPTO WARNING` als G-Code-Kommentar in den Output geschrieben, damit der Bediener weiß, dass die Kollisionsvermeidung in diesem Spezialfall nicht greift.

### Geändert
- Die Resume-Sequenz wird jetzt sauber nummeriert dokumentiert (Schritte 1-8), damit zukünftige Änderungen die Reihenfolge nicht versehentlich wieder zerstören.

## [1.0.0] - Aktueller Stand
### Hinzugefügt
- **PyVista 3D Engine**: Migration von Matplotlib auf PyVista für hardware-beschleunigte 3D-Vorschau.
- **Druckbett-Visualisierung**: Hinzufügen eines Z=0 Gitters und Koordinatenachsen zur besseren Orientierung.
- **Ergebnis-Vorschau**: Neuer Button "3D Vorschau: Ergebnis" zur direkten Kontrolle der modifizierten Datei.
- **Attribution**: Footer mit Link zum Original-Projekt von AWE-SOURCE hinzugefügt.
- **AGENTS.MD Update**: Dokumentation technischer Best Practices (Streaming, GPU-Rendering).
- **README.md**: Vollständige Dokumentation für GitHub erstellt.

### Optimiert
- **G-Code Parsing Bugfix**: Startpunkte von Extrusionssequenzen werden nun korrekt erfasst (keine Lücken mehr im Bodenlayer).
- **Performance**: Umstellung auf manuelles String-Parsing (`find`/`slice`) statt Regex für die 3D-Punkt-Extraktion (massiver Geschwindigkeitsvorteil).
- **STL-Darstellung**: Optimierte Opazität und "Smooth Shading" für bessere Sichtbarkeit von Modellen.
- **Pylint Score**: Code-Qualität auf 9.61/10 gesteigert.

## [0.9.0]
### Hinzugefügt
- **"Drop to Bed" Logik**: Z-Koordinaten-Verschiebung implementiert, um Bauteile auf das Druckbett abzusinken.
- **Auto-Installer**: Automatisches Prüfen und Installieren fehlender Python-Bibliotheken beim Start.
- **Z-Farbkodierung**: Implementierung der "turbo" Color-Map für G-Code Pfade zur besseren Tiefenwahrnehmung.

## [0.8.0]
### Hinzugefügt
- **Stream-Processing**: Komplette Überarbeitung der Verarbeitungslogik. Dateien werden zeilenweise gestreamt statt komplett in den RAM geladen.
- **Regex-Optimierung**: Pre-Compilation aller Muster für maximale CPU-Effizienz.
- **STL-Overlay**: Möglichkeit zum Laden von STL-Dateien in die 3D-Ansicht.

## [0.5.0] - Initialer Release
### Hinzugefügt
- **Grundlogik**: Portierung der Skip-Logik (Layer/Z-Höhe) vom OctoPrint-Plugin in ein Standalone-Script.
- **Tkinter GUI**: Basis-Oberfläche zur Dateiauswahl und Parametersteuerung.
- **Matplotlib Viewer**: Erste (statische) 3D-Vorschau der Pfade.
- **Resume-G-Code**: Generierung von Status-Wiederherstellungs-Befehlen (Temperatur, Lüfter, E-Position).

---
*Inspiriert durch AWE-SOURCE/OctoPrint-SkipTo*
