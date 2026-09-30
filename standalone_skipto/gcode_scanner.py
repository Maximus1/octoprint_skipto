"""Scannt G-Code-Dateien nach potentiellen Klipper-Makro-Aufrufen."""
from __future__ import annotations

import re
from typing import Final, Iterable, Literal, TypedDict, cast

from .constants import (
    SECTION_BODY,
    SECTION_FOOTER,
    SECTION_HEADER,
)
from .i18n import tr
from .type_defs import MacroAction, SectionName

ContextLine = str
MacroParams = dict[str, str]


class MacroMatchDict(TypedDict, total=False):
    """Persistierbare Dictionary-Form eines MacroMatch-Objekts."""

    name: str
    line_number: int
    raw_line: str
    params: MacroParams
    section: SectionName
    context_before: list[ContextLine]
    context_after: list[ContextLine]


MacroFilterEntry = tuple[MacroAction, "MacroMatch", str | None]
MacroFilterMap = dict[int, MacroFilterEntry]


class MacroMatch:  # pylint: disable=too-few-public-methods
    """Repraesentiert einen gefundenen potentiellen Klipper-Makro-Aufruf."""

    def __init__(
        self,
        name: str,
        line_number: int,
        raw_line: str,
        params: MacroParams | None,
        section: SectionName,
        context_before: list[ContextLine] | None = None,
        context_after: list[ContextLine] | None = None,
    ) -> None:
        self.name: str = name
        self.line_number: int = line_number
        self.raw_line: str = raw_line
        self.params: MacroParams = params or {}
        self.section: SectionName = section
        self.context_before: list[ContextLine] = context_before or []
        self.context_after: list[ContextLine] = context_after or []

    def short_id(self) -> str:
        """Stabile ID fuer die UI-Auswahl."""
        return f"L{self.line_number}:{self.name}"

    def params_summary(self) -> str:
        """Komprimierte Parameter-Darstellung fuer die UI."""
        if not self.params:
            return ""
        parts: list[str] = [f"{k}={v}" for k, v in list(self.params.items())[:4]]
        if len(self.params) > 4:
            parts.append("...")
        return " ".join(parts)

    def to_dict(self) -> MacroMatchDict:
        """Serialisiert den Match in ein TypedDict."""
        return {
            "name": self.name,
            "line_number": self.line_number,
            "raw_line": self.raw_line,
            "params": dict(self.params),
            "section": self.section,
            "context_before": list(self.context_before),
            "context_after": list(self.context_after),
        }


class MacroScanner:
    """Scannt eine G-Code-Datei nach potentiellen Klipper-Makro-Aufrufen.

    Strategie: Eine Zeile ist ein potentieller Makro-Aufruf, wenn
      * sie mit einem Grossbuchstaben-Wort beginnt (z.B. START_PRINT, MY_BEGIN)
      * der Bezeichner KEIN Standard-G-Code (G, M, T) ist
      * der Bezeichner NICHT in der Whitelist nativer Klipper-Befehle steht

    So bleiben Klipper-native Befehle wie SET_PRESSURE_ADVANCE,
    EXCLUDE_OBJECT_START etc. unangetastet, waehrend benutzerdefinierte
    Makros aus dem printer.cfg zuverlaessig erkannt werden.
    """

    RE_MACRO_CANDIDATE: Final[re.Pattern[str]] = re.compile(
        r"^\s*([A-Z_][A-Z0-9_]*)\b(.*)$"
    )
    RE_GCODE_CODE: Final[re.Pattern[str]] = re.compile(r"^[GMT]\d*$")

    KLIPPER_NATIVE_WHITELIST: Final[frozenset[str]] = frozenset(
        {
            # Object exclusion
            "EXCLUDE_OBJECT_START", "EXCLUDE_OBJECT_END",
            # Set-Befehle (als exakte Namen - Prefix-Match unten)
            "SET_PRESSURE_ADVANCE", "SET_VELOCITY_LIMIT", "SET_GCODE_OFFSET",
            "SET_PRINT_STATS_INFO", "SET_IDLE_TIMEOUT", "SET_FAN_SPEED",
            "SET_HEATER_TEMPERATURE", "SET_TEMPERATURE_FAN_TARGET",
            "SET_PIN", "SET_SERVO", "SET_STEPPER_ENABLE", "SET_EXTRUDER_STEP_DISTANCE",
            "SET_RETRACTION", "SET_Z_OFFSET", "SET_INPUT_SHAPER",
            # Query/Action
            "QUERY_ENDSTOPS", "QUERY_PROBE", "QUERY_ADC", "QUERY_WHEEL",
            "QUERY_FILAMENT_SENSOR", "QUERY_BED_MESH", "QUERY_HEATERS",
            "ACTIVATE_EXTRUDER", "ACTIVATE_SPOOL", "DEACTIVATE_SPOOL",
            "CANCEL_PRINT",
            # Stepper/Sync
            "MANUAL_STEPPER", "SYNC_EXTRUDER_MOTION", "SYNC_STEPPER_TO_EXTRUDER",
            "DELTA_CALIBRATE", "Z_TILT_ADJUST", "AXIS_TWIST_COMPENSATION_CALIBRATE",
            # Probe/Mesh
            "PROBE", "PROBE_ACCURACY", "BED_MESH_CALIBRATE", "BED_MESH_PROFILE",
            "BED_MESH_OUTPUT", "BED_TILT_CALIBRATE",
            # Calibration
            "CALIBRATE_EXTRUDER", "CALIBRATE_SHAPER", "SHAPER_CALIBRATE",
            "LINEAR_ADJUST", "BELT_TENSION_CALIBRATE",
            # System
            "SAVE_CONFIG", "RESTART", "FIRMWARE_RESTART", "ECHO", "STATUS",
            # Pause/Resume (Fallback - normalerweise werden Makros erwartet)
            "PAUSE", "RESUME",
        }
    )

    KLIPPER_NATIVE_PREFIXES: Final[tuple[str, ...]] = (
        "SET_", "QUERY_", "ACTIVATE_", "DEACTIVATE_", "MANUAL_",
        "SYNC_", "BED_MESH_", "CALIBRATE_", "SHAPER_",
        "DELTA_", "Z_TILT_", "AXIS_TWIST_", "BELT_",
        "EXCLUDE_OBJECT_", "LINEAR_", "FIRMWARE_",
    )

    LAYER_MARKER_PATTERNS: Final[tuple[str, ...]] = (
        ";LAYER_CHANGE",
        ";LAYER:",
        "; LAYER_CHANGE",
        "; LAYER:",
    )

    MAX_SCAN_RESULTS_DEFAULT: Final[int] = 200

    @classmethod
    def is_klipper_native(cls, name: str) -> bool:
        """Prueft, ob ein Bezeichner ein nativer Klipper-Befehl ist."""
        if name in cls.KLIPPER_NATIVE_WHITELIST:
            return True
        return any(name.startswith(p) for p in cls.KLIPPER_NATIVE_PREFIXES)

    @classmethod
    def parse_macro_params(cls, raw_args: str | None) -> MacroParams:
        """Parst die Parameter eines Makro-Aufrufs.

        Unterstuetzte Formate:
          BED_TEMP=65
          EXTRUDER_TEMP=220
          FILAMENT="PLA"
          MY_PARAM="Wert mit Leerzeichen"

        Zurueckgegeben wird ein dict {KEY: value} (Werte sind Strings).
        """
        params: MacroParams = {}
        if not raw_args:
            return params

        for match in re.finditer(
            r'(\w+)\s*=\s*("([^"]*)"|(\S+))', raw_args
        ):
            key = match.group(1)
            value = match.group(3) if match.group(3) is not None else match.group(4)
            params[key] = value
        return params

    @classmethod
    def is_klipper_macro(
        cls,
        line: str,
        extra_whitelist: Iterable[str] | None = None,
        extra_blacklist: Iterable[str] | None = None,
    ) -> tuple[Literal[False], None, None] | tuple[Literal[True], str, str]:
        """Prueft, ob eine Zeile ein zu filternder Klipper-Makro-Aufruf ist.

        Args:
            line: Die zu pruefende Zeile (inkl. moeglicher Leading-Whitespaces)
            extra_whitelist: Liste zusaetzlicher Namen, die als Klipper-nativ gelten
            extra_blacklist: Liste zusaetzlicher Namen, die IMMER als Makro gelten
        """
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            return False, None, None

        # Nur der Befehlsteil vor einem Kommentar zaehlt
        cmd_part, _, _ = stripped.partition(";")
        cmd_part = cmd_part.strip()
        if not cmd_part:
            return False, None, None

        m = cls.RE_MACRO_CANDIDATE.match(cmd_part)
        if not m:
            return False, None, None

        name = m.group(1)
        args = m.group(2).strip()

        # Standard-G-Codes (G, M, T) sind keine Makros.
        # Wir pruefen mit einer Regex, weil "M" als erster Buchstabe
        # z.B. in MY_PRINT_BEGIN nichts mit dem M-Code zu tun hat.
        if cls.RE_GCODE_CODE.match(name):
            return False, None, None

        # Blacklist schlaegt Whitelist
        if extra_blacklist and name in extra_blacklist:
            return True, name, args

        # Whitelist
        if cls.is_klipper_native(name):
            return False, None, None
        if extra_whitelist and name in extra_whitelist:
            return False, None, None

        # Sieht aus wie ein Makro
        return True, name, args

    @classmethod
    def _classify_section(
        cls,
        line_number: int,
        first_layer_change_line: int | None,
        last_layer_change_line: int | None,
    ) -> SectionName:
        """Bestimmt, in welcher Datei-Sektion eine Zeile liegt."""
        if first_layer_change_line is None or line_number < first_layer_change_line:
            return cast(SectionName, SECTION_HEADER)
        if last_layer_change_line is not None and line_number > last_layer_change_line:
            return cast(SectionName, SECTION_FOOTER)
        return cast(SectionName, SECTION_BODY)

    @classmethod
    def scan_file(
        cls,
        filepath: str,
        extra_whitelist: Iterable[str] | None = None,
        extra_blacklist: Iterable[str] | None = None,
        max_results: int = MAX_SCAN_RESULTS_DEFAULT,
    ) -> list[MacroMatch]:
        """Scannt die Datei und liefert alle gefundenen Makro-Vorkommen.

        Args:
            filepath: Pfad zur G-Code-Datei
            extra_whitelist: zusaetzliche Klipper-native Namen
            extra_blacklist: zusaetzliche Makro-Namen
            max_results: Maximale Anzahl Funde (Schutz vor Endlos-Ausgaben)

        Returns:
            Liste von MacroMatch-Objekten mit Sektion (header/body/footer)
        """
        whitelist: set[str] = set(extra_whitelist or ())
        blacklist: set[str] = set(extra_blacklist or ())

        try:
            with open(filepath, "r", encoding="utf-8") as fh:
                all_lines = fh.readlines()
        except OSError as exc:
            raise IOError(tr("log.file_not_readable").format(error=exc)) from exc

        # 1) Layer-Marker-Positionen bestimmen
        first_layer_change_line: int | None = None
        last_layer_change_line: int | None = None
        for idx, line in enumerate(all_lines):
            s = line.strip()
            if any(s.startswith(marker) for marker in cls.LAYER_MARKER_PATTERNS):
                line_number = idx + 1
                if first_layer_change_line is None:
                    first_layer_change_line = line_number
                last_layer_change_line = line_number

        # 2) Makros suchen
        results: list[MacroMatch] = []
        for idx, line in enumerate(all_lines):
            line_number = idx + 1
            result = cls.is_klipper_macro(line, whitelist, blacklist)
            if not result[0]:
                continue

            _, name, args = cast(tuple[Literal[True], str, str], result)
            section = cls._classify_section(
                line_number, first_layer_change_line, last_layer_change_line
            )

            # Kontext (max 3 Zeilen davor, max 3 Zeilen danach)
            ctx_before: list[ContextLine] = [
                l.rstrip("\n") for l in all_lines[max(0, idx - 3):idx]
            ]
            ctx_after: list[ContextLine] = [
                l.rstrip("\n") for l in all_lines[idx + 1:idx + 4]
            ]

            params = cls.parse_macro_params(args)
            results.append(
                MacroMatch(
                    name=name,
                    line_number=line_number,
                    raw_line=line.rstrip("\n"),
                    params=params,
                    section=section,
                    context_before=ctx_before,
                    context_after=ctx_after,
                )
            )

            if len(results) >= max_results:
                break

        return results
