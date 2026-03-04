# Changelog - SkipTo G-Code Modifier & Viewer

Alle wichtigen Änderungen und Entwicklungsschritte dieses Projekts.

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
