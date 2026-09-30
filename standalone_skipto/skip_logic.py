"""SkipTo G-Code Verarbeitungs-Logik."""
from __future__ import annotations

import logging
import os
import re
from typing import IO, Callable, Literal

from .constants import (
    MACRO_ACTION_END,
    MACRO_ACTION_KEEP,
    MACRO_ACTION_REMOVE,
    MACRO_ACTION_START,
    MACRO_ACTION_EDIT,
    SKIP_MODE_LAYER,
    SKIP_MODE_Z,
)
from .deps import install_dependencies
from .gcode_scanner import (
    MacroFilterMap,
    MacroMatch,
    MacroScanner,
)
from .i18n import tr
from .type_defs import (
    DEFAULT_SETTINGS,
    LogLevel,
    LoggerCallback,
    MacroEditMap,
    MacroSelectionMap,
    SettingsDict,
    SkipMode,
    TargetValue,
    TrackedPrintState,
)

# Fuehre Installation aus, bevor die eigentlichen 3D-Imports erfolgen
install_dependencies()


class ProcessingState:  # pylint: disable=too-many-instance-attributes
    """Haelt den aktuellen Status waehrend der G-Code Verarbeitung."""

    def __init__(
        self,
        skip_mode: SkipMode,
        target: TargetValue,
        disable_z_homing: bool,
        drop_to_bed: bool,
    ) -> None:
        self.skip_mode: SkipMode = skip_mode
        self.target: TargetValue = target
        self.disable_z_homing: bool = disable_z_homing
        self.drop_to_bed: bool = drop_to_bed

        self.current_layer: int = 0
        self.layer_z: float = 0.0
        self.current_z: float = 0.0
        self.skip_ref_point: float = 0.0
        self.z_drop_offset: float = 0.0
        self.output_lines: list[str] = []
        self.skip_block: list[str] = []
        self.comments: list[str] = []
        self.rel_pos_lines: list[int] = []
        self.first_marker_idx: int | None = None
        self.first_extrusion_found: bool = False

        self.tracked_state: TrackedPrintState = {
            "tool_change": [],
            "layer_init": [],
            "bed_temp": None,
            "extrusion_mode": None,
            "last_extrusion": 0.0,
            "fan_speed": None,
            "layer_height": 0.0,
            "start_macro_params": {},
            "removed_start_macro": None,
        }


class SkipToLogic:
    """Logik-Klasse fuer die G-Code Manipulation."""

    # Pre-compiled regex patterns for performance
    RE_TOOLCHANGE_START: re.Pattern[str] = re.compile(r"^;(TIME|TYPE)|; CP TOOLCHANGE END")
    RE_TOOLCHANGE_NONMESH: re.Pattern[str] = re.compile(r";MESH:NONMESH|; CP TOOLCHANGE START")
    RE_EXTRUSION_MODE: re.Pattern[str] = re.compile(r"M82|M83")
    RE_E_MATCH: re.Pattern[str] = re.compile(r"\bE(-?\d*\.?\d+)")
    RE_Z_MATCH: re.Pattern[str] = re.compile(r"\bZ(\d*\.?\d+)")
    RE_X_MATCH: re.Pattern[str] = re.compile(r"\bX(-?\d*\.?\d+)")
    RE_Y_MATCH: re.Pattern[str] = re.compile(r"\bY(-?\d*\.?\d+)")
    RE_MOVE_CMD: re.Pattern[str] = re.compile(r"^\s*G[01]\b")
    RE_BED_TEMP: re.Pattern[str] = re.compile(r"M140|M190")
    RE_FAN_SPEED: re.Pattern[str] = re.compile(r"M106")
    RE_LAYER_HEIGHT: re.Pattern[str] = re.compile(
        r";LAYER[\s_-]?HEIGHT:\s*(\d+\.?\d*([eE][+-]?\d+)?)", re.IGNORECASE
    )
    RE_TOOL_PATTERN: re.Pattern[str] = re.compile(
        r"^\s*(T\d+|; CP TOOLCHANGE START)", re.IGNORECASE
    )
    RE_Z_PATTERN: re.Pattern[str] = re.compile(
        r"^\s*G[01].*Z[-+]?\d*\.?\d+", re.IGNORECASE
    )
    RE_LAYER_CHANGE_PATTERNS: list[re.Pattern[str]] = [
        re.compile(r";\s*LAYER[\-_\:\s]*(\d+|CHANGE)", re.IGNORECASE),
        re.compile(r";\s*(BEGIN|BEFORE)_LAYER_(OBJECT|CHANGE)", re.IGNORECASE),
    ]
    RE_EXCL_PATTERN: re.Pattern[str] = re.compile(r"(M117|G92)")
    RE_G28: re.Pattern[str] = re.compile(r"^\s*G28")
    RE_G28_AXES: re.Pattern[str] = re.compile(r"^\s*G28(?:\s*([XYZ0\s]*))?")
    RE_Z_CLEAN: re.Pattern[str] = re.compile(r"Z0?\s*")
    RE_G91: re.Pattern[str] = re.compile(r"\s*G91")

    def __init__(self, logger_callback: LoggerCallback | None = None) -> None:
        self._logger: logging.Logger = logging.getLogger("SkipToStandalone")
        self.logger_callback: LoggerCallback | None = logger_callback

        # Default settings (Mutable Mapping, da Settings zur Laufzeit aktualisiert werden)
        self.settings: SettingsDict = dict(DEFAULT_SETTINGS)

        # State variables that were on 'self' in the plugin
        self.in_block: bool = False
        self.temp_block: list[str] = []

    def log(self, message: str, level: LogLevel = "info") -> None:
        """Loggt Nachrichten ueber den Callback oder die Konsole."""
        if self.logger_callback is not None:
            self.logger_callback(f"[{level.upper()}] {message}")
        else:
            print(f"[{level.upper()}] {message}")

    def update_settings(self, new_settings: dict[str, object]) -> None:
        """Aktualisiert die internen Einstellungen."""
        self.settings.update(new_settings)

    def _reset_block_state(self) -> None:
        """Setzt den Block-Status zurueck."""
        self.in_block = False
        self.temp_block = []

    @staticmethod
    def parse_name_list(text: str) -> list[str]:
        """Parst eine kommaseparierte Liste von Makro-Namen."""
        if not text:
            return []
        return [s.strip() for s in text.split(",") if s.strip()]

    def process(
        self,
        filepath: str,
        skip_mode: SkipMode,
        target: str,
        disable_z_homing: bool,
        drop_to_bed: bool = False,
        macro_selection: MacroSelectionMap | None = None,
        macro_edits: MacroEditMap | None = None,
    ) -> str | None:
        """Hauptmethode zum Verarbeiten einer G-Code Datei.

        Args:
            filepath: Pfad zur Eingabedatei
            skip_mode: "L" (Layer) oder "Z" (Z-Hoehe)
            target: Ziel-Layer bzw. Ziel-Z
            disable_z_homing: Z-Homing deaktivieren
            drop_to_bed: Bauteil aufs Druckbett absenken
            macro_selection: Dict {short_id: action} aus dem MacroSelectionDialog.
                None bedeutet: keine Makros filtern.
            macro_edits: Dict {short_id: bearbeiteter G-Code} fuer Makros mit
                Aktion ``edit``. None = keine Edits.
        """
        try:
            self._reset_block_state()
            layer_value: int = int(target) if skip_mode == SKIP_MODE_LAYER else 0
            z_value: float = float(target) if skip_mode == SKIP_MODE_Z else 0.0

            # Vorab scannen, falls eine Auswahl getroffen wurde
            macro_matches: list[MacroMatch] = []
            if macro_selection is not None:
                macro_matches = MacroScanner.scan_file(
                    filepath,
                    extra_whitelist=self.parse_name_list(
                        str(self.settings.get("macro_whitelist", ""))
                    ),
                    extra_blacklist=self.parse_name_list(
                        str(self.settings.get("macro_blacklist", ""))
                    ),
                )

            if layer_value > 0:
                return self._process_skip_to_gcode(
                    "L", layer_value, filepath,
                    disable_z_homing, drop_to_bed,
                    macro_selection, macro_matches,
                    macro_edits,
                )
            if z_value > 0.0:
                return self._process_skip_to_gcode(
                    "Z", z_value, filepath,
                    disable_z_homing, drop_to_bed,
                    macro_selection, macro_matches,
                    macro_edits,
                )

            self.log(tr("log.invalid_target"), "error")
            return None
        except ValueError as ve:
            self.log(tr("log.value_error").format(error=str(ve)), "error")
            return None
        except (OSError, IOError) as e:
            self.log(tr("log.io_error").format(error=str(e)), "error")
            return None
        except Exception as e:  # pylint: disable=broad-except
            self.log(tr("log.unexpected_error").format(error=str(e)), "error")
            return None

    @staticmethod
    def _skip_mode_description(skip_mode: SkipMode) -> Literal["layers", "z-height"]:
        """Gibt eine Beschreibung des Skip-Modus zurueck."""
        if skip_mode == SKIP_MODE_LAYER:
            return "layers"
        return "z-height"

    def _process_skip_to_gcode(
        self,
        skip_mode: SkipMode,
        target: TargetValue,
        src_file_path: str,
        disable_z_homing: bool,
        drop_to_bed: bool = False,
        macro_selection: MacroSelectionMap | None = None,
        macro_matches: list[MacroMatch] | None = None,
        macro_edits: MacroEditMap | None = None,
    ) -> str | None:
        """Verarbeitet den G-Code und schreibt die neue Datei."""
        target_val: TargetValue = self._convert_target(skip_mode, target)
        state = ProcessingState(skip_mode, target_val, disable_z_homing, drop_to_bed)
        current_layer_buffer: list[str] = []

        macro_filter: MacroFilterMap = self._build_macro_filter(
            macro_matches or [], macro_selection, macro_edits
        )
        if macro_filter:
            start_count = sum(
                1 for v in macro_filter.values() if v[0] == MACRO_ACTION_START
            )
            remove_count = sum(
                1 for v in macro_filter.values()
                if v[0] in (MACRO_ACTION_REMOVE, MACRO_ACTION_START, MACRO_ACTION_END)
            )
            edit_count = sum(
                1 for v in macro_filter.values() if v[0] == MACRO_ACTION_EDIT
            )
            self.log(
                tr("log.macro_filter_active").format(
                    count=len(macro_filter),
                    start=start_count,
                    remove=remove_count,
                )
                + f", {edit_count} bearbeitet"
            )

        self.log(
            tr("log.processing_skipto").format(
                mode=self._skip_mode_description(skip_mode)
            )
            + f" to [{target_val}] on file: {src_file_path} "
            f"(Drop to bed: {drop_to_bed})"
        )

        new_file_path: str = self._generate_new_file_path(
            src_file_path, skip_mode, target,
            bool(self.settings.get("use_tempfile", False)),
            str(self.settings.get("temp_filename", "skipTo_temp.gcode")),
            str(self.settings.get(
                "appending_string", "_skipTo_{mode}{value}.gcode"
            )),
        )

        with open(src_file_path, "r", encoding="utf-8") as in_file, \
                open(new_file_path, "w", encoding="utf-8") as out_file:
            comparison_value: float = 0.0

            for line_count, line in enumerate(in_file, start=1):
                # Makro-Filter anwenden (falls aktiv)
                if macro_filter and line_count in macro_filter:
                    new_line, was_removed = self._apply_macro_filter(
                        line, line_count, macro_filter, state
                    )
                    if was_removed:
                        out_file.write(new_line)
                        continue
                    line = new_line

                layer_change_detected: bool
                new_first_marker_idx: int | None
                new_first_extrusion: bool
                (
                    state.current_layer,
                    state.layer_z,
                    state.current_z,
                    layer_change_detected,
                    new_first_marker_idx,
                    new_first_extrusion,
                ) = self._detect_z_height_and_layers(
                    line,
                    state.current_layer,
                    state.layer_z,
                    state.current_z,
                    state.first_marker_idx,
                    state.first_extrusion_found,
                )
                state.first_marker_idx = new_first_marker_idx
                state.first_extrusion_found = new_first_extrusion

                if layer_change_detected:
                    self._evaluate_and_process_layer(
                        current_layer_buffer, state,
                        comparison_value, state.current_layer - 1,
                        out_file=out_file,
                    )
                    current_layer_buffer = []
                else:
                    if state.current_layer == 0:
                        if "M82" in line or "M83" in line:
                            self._track_print_state(line, state.tracked_state)
                    elif state.current_layer > 0:
                        comparison_value = (
                            state.current_layer
                            if state.skip_mode == SKIP_MODE_LAYER
                            else state.layer_z
                        )
                        if comparison_value < state.target:
                            self._track_print_state(line, state.tracked_state)
                        self._check_relative_positioning(
                            state.rel_pos_lines, line, line_count
                        )

                current_layer_buffer.append(line)

            if current_layer_buffer:
                state.current_layer += 1
                self._evaluate_and_process_layer(
                    current_layer_buffer, state,
                    comparison_value, state.current_layer,
                    out_file=out_file,
                )

        if state.rel_pos_lines:
            state.comments.append(
                f"Relative positioning (G91) detected "
                f"(lines: {state.rel_pos_lines})."
            )

        if state.skip_ref_point == 0:
            self._handle_skipping_failure(
                state.target, state.current_layer, state.current_z
            )
            return None

        self.log(tr("log.done_saved").format(path=new_file_path))
        return new_file_path

    def _track_print_state(
        self, line: str, tracked_state: TrackedPrintState
    ) -> None:
        """Verfolgt den Status des Druckers (Toolchange, Layer-Init, Temperaturen)."""
        if self.in_block:
            if self.RE_TOOLCHANGE_START.search(line):
                self.in_block = False

                if line.startswith("; CP TOOLCHANGE END"):
                    self.temp_block.append(line)

                if not all(l.strip().startswith(";") for l in self.temp_block):
                    try:
                        block_type = self._analyse_block(self.temp_block)

                        if block_type == "TOOLCHANGE":
                            tracked_state["tool_change"] = list(self.temp_block)
                        elif block_type == "LAYERINIT":
                            tracked_state["layer_init"] = list(self.temp_block)
                        else:
                            self.log(tr("log.unknown_block_type").format(
                                block_type=block_type
                            ), "error")
                    except ValueError:
                        pass

                self.temp_block = []
            else:
                self.temp_block.append(line)
        else:
            if self.RE_TOOLCHANGE_NONMESH.search(line):
                self.temp_block.append(line)
                self.in_block = True
            else:
                cmd, _, _ = line.partition(";")

                if "M82" in line or "M83" in cmd:
                    tracked_state["extrusion_mode"] = line

                e_match = self.RE_E_MATCH.search(line)
                if e_match:
                    tracked_state["last_extrusion"] = float(e_match.group(1))

                if self.RE_BED_TEMP.search(line):
                    tracked_state["bed_temp"] = line

                if self.RE_FAN_SPEED.search(cmd):
                    tracked_state["fan_speed"] = line

                l_match = self.RE_LAYER_HEIGHT.search(line)
                if l_match:
                    tracked_state["layer_height"] = float(l_match.group(1))

    def _analyse_block(self, block: list[str]) -> Literal["TOOLCHANGE", "LAYERINIT"]:
        """Analysiert einen G-Code Block (Toolchange oder Layer-Init)."""
        for line in block:
            if self.RE_TOOL_PATTERN.search(line):
                return "TOOLCHANGE"

        for line in block:
            if self.RE_Z_PATTERN.search(line):
                return "LAYERINIT"

        raise ValueError("Block cannot be classified as TOOLCHANGE or LAYERINIT.")

    @staticmethod
    def _build_macro_filter(
        matches: list[MacroMatch],
        selection: dict[str, str] | None,
        edits: MacroEditMap | None = None,
    ) -> MacroFilterMap:
        """Baut ein Mapping {line_number: (action, MacroMatch, edit_text)} aus.

        Nur Makros mit Aktion != 'keep' landen im Filter.
        Fuer 'edit' wird der bearbeitete Text aus ``edits`` verwendet.
        """
        if not selection:
            return {}

        edits = edits or {}
        result: MacroFilterMap = {}
        for match in matches:
            short_id = match.short_id()
            action: str = selection.get(short_id, MACRO_ACTION_KEEP)
            if action == MACRO_ACTION_KEEP:
                continue

            edit_text: str | None = None
            if action == MACRO_ACTION_EDIT:
                edit_text = edits.get(short_id, match.raw_line)

            result[match.line_number] = (action, match, edit_text)  # type: ignore[assignment]
        return result

    def _apply_macro_filter(
        self,
        line: str,
        line_number: int,
        macro_filter: MacroFilterMap,
        state: ProcessingState,
    ) -> tuple[str, bool]:
        """Wendet den Makro-Filter auf eine einzelne Zeile an.

        Returns:
            (transformierte_zeile, wurde_entfernt)
            - transformierte_zeile: String mit Newline (oder Kommentar-Ersatz)
            - wurde_entfernt: True wenn die Zeile komplett entfernt wurde
        """
        if not macro_filter or line_number not in macro_filter:
            return line, False

        action, match, edit_text = macro_filter[line_number]

        if action == MACRO_ACTION_REMOVE:
            return (f"; SKIPTO MACRO REMOVED: {line.rstrip()}\n"), True

        if action == MACRO_ACTION_END:
            self.log(tr("log.remove_end_macro").format(
                name=match.name, line=line_number
            ))
            return (f"; SKIPTO END_MACRO REMOVED: {line.rstrip()}\n"), True

        if action == MACRO_ACTION_START:
            self.log(
                tr("log.replace_start_macro").format(
                    name=match.name,
                    line=line_number,
                    params=len(match.params),
                )
            )
            state.tracked_state["start_macro_params"] = dict(match.params)
            state.tracked_state["removed_start_macro"] = match.name

            param_summary = ", ".join(f"{k}={v}" for k, v in match.params.items())
            return (f"; SKIPTO START_MACRO REPLACED: {match.name} {param_summary}\n"), True

        if action == MACRO_ACTION_EDIT:
            if edit_text is not None and edit_text.strip():
                self.log(
                    tr("log.edit_macro").format(name=match.name, line=line_number)
                    + f"'{match.raw_line.strip()}' -> '{edit_text.strip()}'"
                )
                edited = edit_text.rstrip("\n") + "\n"
                return edited, True
            self.log(
                tr("log.edit_macro").format(name=match.name, line=line_number)
                + tr("log.edit_no_change"),
                "warning",
            )
            return line, False

        return line, False

    def _evaluate_and_process_layer(
        self,
        layer_buffer: list[str],
        state: ProcessingState,
        comparison_value: float,
        layer_number: int,
        out_file: IO[str] | None = None,
    ) -> None:
        """Bewertet einen Layer und entscheidet, ob er uebersprungen oder ausgegeben wird."""
        if layer_number == 0:
            lines = self._process_initialization_block(
                layer_buffer, state.skip_mode, state.target, state.disable_z_homing
            )
            if out_file is not None:
                out_file.writelines(lines)
            else:
                state.output_lines.extend(lines)

            if state.tracked_state.get("extrusion_mode") is None:
                self.log(
                    tr("log.no_extrusion_mode"),
                    "warning",
                )

        elif comparison_value >= state.target:
            if state.skip_ref_point == 0.0:
                if state.drop_to_bed:
                    state.z_drop_offset = state.current_z
                    self.log(tr("log.drop_to_bed_enabled").format(
                        offset=state.z_drop_offset
                    ))
                    state.comments.append(
                        f"DROP TO BED ENABLED - OFFSET: {state.z_drop_offset}mm"
                    )

                resume_lines = self._prepare_resume_state(
                    state.tracked_state,
                    state.current_z,
                    state.z_drop_offset,
                    first_xy=self._find_first_xy_move(layer_buffer),
                )

                if out_file is not None:
                    if state.comments:
                        for comment in state.comments:
                            out_file.write(f"; {comment}\n")
                        out_file.write("\n")
                        state.comments = []

                    out_file.writelines(state.skip_block)
                    state.skip_block = []
                    out_file.writelines(resume_lines)
                else:
                    state.output_lines.extend(resume_lines)

                state.skip_ref_point = comparison_value
                self.log(tr("log.found_skipto").format(
                    mode=state.skip_mode, ref=state.skip_ref_point
                ))
                state.comments.append(
                    f"REF {self._skip_mode_description(state.skip_mode)} "
                    f"- {state.skip_ref_point}"
                )

                if out_file is None:
                    state.output_lines.extend(state.skip_block)

            if state.z_drop_offset > 0:
                shifted: list[str] = [
                    self._shift_z_in_line(line, state.z_drop_offset)
                    for line in layer_buffer
                ]
                if out_file is not None:
                    out_file.writelines(shifted)
                else:
                    state.output_lines.extend(shifted)
            else:
                if out_file is not None:
                    out_file.writelines(layer_buffer)
                else:
                    state.output_lines.extend(layer_buffer)

        else:
            layer_skip_output: list[str] = []
            for line in layer_buffer:
                stripped_line = line.strip()
                if self.RE_EXCL_PATTERN.search(stripped_line):
                    continue

                if stripped_line.startswith(";"):
                    line = re.sub(r"LAYER", "<<SKIPPED>>LAYER", line, flags=re.IGNORECASE)
                    layer_skip_output.append(line)
                else:
                    break

            layer_skip_output.append(f"    ; SKIPLAYER ({layer_number}) \n")
            layer_skip_output.append("G4 P0  ; Dwell - do nothing in skipped layer\n")
            state.skip_block.extend(layer_skip_output)

    def _find_first_xy_move(
        self, layer_buffer: list[str]
    ) -> tuple[float, float] | None:
        """Sucht die erste G0/G1-Bewegung mit X- UND Y-Koordinate in der Schicht."""
        for line in layer_buffer:
            stripped = line.strip()
            if not stripped or stripped.startswith(";"):
                continue

            cmd, _, _ = line.partition(";")
            if not self.RE_MOVE_CMD.match(cmd):
                continue

            x_match = self.RE_X_MATCH.search(cmd)
            y_match = self.RE_Y_MATCH.search(cmd)
            if x_match and y_match:
                return float(x_match.group(1)), float(y_match.group(1))

        return None

    def _shift_z_in_line(self, line: str, offset: float) -> str:
        """Verschiebt Z-Koordinaten in einer G-Code Zeile um den angegebenen Offset."""
        if offset == 0:
            return line

        def replace_z(match: re.Match[str]) -> str:
            z_val = float(match.group(1))
            new_z = max(0.0, z_val - offset)
            return f"Z{new_z:.3f}"

        return self.RE_Z_MATCH.sub(replace_z, line)

    def _process_initialization_block(
        self,
        src_lines: list[str],
        skip_mode: SkipMode,
        target: TargetValue,
        disable_z_homing: bool,
    ) -> list[str]:
        """Verarbeitet den Initialisierungsblock am Anfang der Datei."""
        ignore_init: list[str] = (
            str(self.settings.get("ignore_init_gcodes", "") or "").split("\n")
        )
        output_lines: list[str] = []
        header_lines: list[str] = []
        header_done = False

        def filter_homing_command(line: str) -> str | None:
            if self.RE_G28.match(line):
                cmd_part, _, comment_part = line.partition(";")
                cmd_part = cmd_part.strip()

                if disable_z_homing:
                    match = self.RE_G28_AXES.match(cmd_part)
                    if match:
                        axes = match.group(1)
                        if not axes or not axes.strip():
                            new_cmd: str | None = "G28 X Y"
                            z_was_targeted = True
                        else:
                            z_was_targeted = "Z" in axes.upper()
                            cleaned_axes = self.RE_Z_CLEAN.sub("", axes)
                            cleaned_axes = " ".join(cleaned_axes.split())
                            new_cmd = f"G28 {cleaned_axes}" if cleaned_axes else None

                        if z_was_targeted:
                            lift: float = float(str(self.settings.get("z_homing_lift", 0.0)))
                            if lift > 0:
                                output_lines.append(
                                    "; SKIPTO: Sicherheits-Lift vor X/Y-Homing "
                                    "(setzt voraus, dass Z bereits gehomt ist)\n"
                                )
                                output_lines.append("G91\n")
                                output_lines.append(
                                    f"G1 Z{lift:.2f} F600   "
                                    ";SKIPTO Z-HOMING SAFETY LIFT\n"
                                )
                                output_lines.append("G90\n")
                            else:
                                self.log(
                                    tr("log.z_homing_skip_no_lift"),
                                    "warning",
                                )

                        if new_cmd is None:
                            return ""
                        return f"{new_cmd}   ;SKIPTO REMOVED Z HOMING    {comment_part}"
            return line

        def filter_general_commands(line: str) -> str:
            cmd_part, _, comment_part = line.partition(";")
            cmd_part = cmd_part.strip()
            comment_part = comment_part.strip() if comment_part else ""

            if any(re.match(pattern, cmd_part) for pattern in ignore_init):
                excl_comment = f"    ;SKIPTO EXCLUSION -- {cmd_part}"
                if comment_part:
                    excl_comment += f" ; {comment_part}"
                return excl_comment
            return line

        filters: list[Callable[[str], str | None]] = [
            filter_homing_command,
            filter_general_commands,
        ]
        has_entry = False
        has_finished = False

        for line in src_lines:
            stripped = line.strip()
            if not header_done:
                if (stripped.startswith(";") or stripped == "") and not has_finished:
                    header_lines.append(line)
                    if stripped.startswith(";"):
                        has_entry = True
                    if has_entry and stripped == "":
                        has_finished = True
                    continue
                output_lines.extend(header_lines)
                output_lines.append("\n;Modified by SKIPTO plugin (Standalone Tool)\n")
                output_lines.append(
                    f"; Start at {self._skip_mode_description(skip_mode)} "
                    f"-> {target}\n"
                )
                header_done = True

            for filter_func in filters:
                line_or_none = filter_func(line)
                if line_or_none is None:
                    break
                line = line_or_none
            if line:
                if not line.endswith("\n"):
                    line += "\n"
                output_lines.append(line)

        return output_lines

    def _prepare_resume_state(
        self,
        tracked_state: TrackedPrintState,
        current_z: float,
        z_drop_offset: float = 0.0,
        first_xy: tuple[float, float] | None = None,
    ) -> list[str]:
        """Bereitet G-Code Befehle vor, um den Druckerstatus wiederherzustellen.

        KRITISCHE Reihenfolge zur Vermeidung von Kollisionen mit bereits
        gedrucktem Material: Zuerst in der Luft auf Sicherheits-Z, dann in
        X/Y ueber die Startposition der Ziel-Schicht, dann Z absenken.
        """
        z_offset: float = float(str(self.settings.get("z_offset", 2.0)))
        ready_lines: list[str] = []
        ready_lines.append("\n; --- RESUME STATE ---\n")

        resumed_z: float = max(0.0, current_z - z_drop_offset)
        safe_z: float = resumed_z + z_offset

        # Schritt 1: Absoluten Mode erzwingen
        ready_lines.append("G90 ; force absolute positioning\n")

        # Schritt 1a: Generelle Druckvorbereitung (benutzerdefinierter G-Code)
        general_prep: str = str(self.settings.get("general_print_prep", ""))
        if general_prep.strip():
            ready_lines.append("\n; --- GENERELLE DRUCKVORBEREITUNG ---\n")
            for gline in general_prep.split("\n"):
                gline = gline.strip()
                if gline:
                    ready_lines.append(gline + "\n")
            ready_lines.append("; --- ENDE DRUCKVORBEREITUNG ---\n")

        # Schritt 1b: Heizbefehle aus dem entfernten Start-Makro uebernehmen
        macro_params: dict[str, str] = tracked_state.get("start_macro_params") or {}
        macro_name: str | None = tracked_state.get("removed_start_macro")
        if macro_params:
            ready_lines.append(
                f"; Heizbefehle uebernommen aus Makro '{macro_name}':\n"
            )
            for key, mcode in (
                ("BED_TEMP", "M140"),
                ("EXTRUDER_TEMP", "M104"),
                ("CHAMBER_TEMP", "M141"),
            ):
                if key in macro_params:
                    try:
                        temp: float = float(macro_params[key])
                        ready_lines.append(f"{mcode} S{temp:.0f}\n")
                    except ValueError:
                        pass

        # Schritt 2: Bett-Temperatur wiederherstellen (Fallback aus Tracking)
        if tracked_state.get("bed_temp"):
            ready_lines.append(f"{tracked_state['bed_temp']}\n")

        # Schritt 3: Luefter wiederherstellen
        if tracked_state.get("fan_speed"):
            ready_lines.append(f"{tracked_state['fan_speed']}\n")

        # Schritt 4: Tool-/Layer-Init-Bloecke
        if tracked_state.get("tool_change"):
            ready_lines.extend(tracked_state["tool_change"])

        if tracked_state.get("layer_init"):
            ready_lines.extend(
                [
                    self._shift_z_in_line(line, z_drop_offset)
                    for line in tracked_state["layer_init"]
                ]
            )

        # Schritt 5: Extrusion-Mode + E-Position wiederherstellen
        ready_lines.append("; Restore extrusion status\n")
        ext_mode: str = tracked_state.get("extrusion_mode") or "M82"
        ready_lines.append(f"{ext_mode}\n")

        if "M82" in ext_mode:
            last_e: float = tracked_state.get("last_extrusion", 0.0)
            ready_lines.append(f"G92 E{last_e:.5f}\n")

        # Schritt 6: ZUERST Z auf Sicherheitshoehe
        ready_lines.append(
            f"G0 Z{safe_z:.3f} F600 ; "
            "Safe Z - lift above part before any XY travel\n"
        )

        # Schritt 7: DANN X/Y ueber die Startposition der Ziel-Schicht
        if first_xy is not None:
            x_val, y_val = first_xy
            ready_lines.append(
                f"G0 X{x_val:.3f} Y{y_val:.3f} F18000 ; "
                "Safe XY - move above target before descending\n"
            )
        else:
            ready_lines.append(
                "; SKIPTO WARNING: Keine Start-XY der Ziel-Schicht "
                "gefunden - der Druckkopf senkt sich an der aktuellen "
                "(Home-)Position ab. Stellen Sie sicher, dass dort kein "
                "Bauteil steht!\n"
            )

        # Schritt 8: Z auf Druckhoehe absenken
        ready_lines.append(
            f"G1 Z{resumed_z:.3f} F1000 ; Move to target Z\n"
        )

        ready_lines.extend(self._get_resume_gcodes(tracked_state, current_z, z_drop_offset))
        ready_lines.append("; --- END RESUME STATE ---\n\n")

        return ready_lines

    def _get_resume_gcodes(
        self,
        tracked_state: TrackedPrintState,
        current_z: float,
        z_drop_offset: float,
    ) -> list[str]:
        """Erzeugt zusaetzliche Resume-G-Codes basierend auf den Einstellungen."""
        res_z: float = max(0.0, current_z - z_drop_offset)

        context: dict[str, float] = {
            "current_z": current_z,
            "res_z": res_z,
            "z_drop_offset": z_drop_offset,
            "last_extrusion": tracked_state.get("last_extrusion", 0.0),
            "layer_height": tracked_state.get("layer_height", 0.0),
        }

        custom_gcodes: str = str(self.settings.get("resume_gcodes", ""))
        return self._get_custom_resume_gcodes(custom_gcodes, context)

    @staticmethod
    def _get_custom_resume_gcodes(
        gcode_template: str, context: dict[str, float]
    ) -> list[str]:
        """Ersetzt Platzhalter in G-Code Templates."""
        if not gcode_template:
            return []

        lines = gcode_template.split("\n")
        processed: list[str] = []
        for line in lines:
            line = line.strip()
            if not line:
                continue

            for key, val in context.items():
                line = line.replace(f"{{{{{key}}}}}", str(val))

            processed.append(line + "\n")
        return processed

    @staticmethod
    def _detect_z_height_and_layers(
        line: str,
        current_layer: int,
        layer_z: float,
        current_z: float,
        marker_index: int | None,
        extrusion_found: bool,
    ) -> tuple[int, float, float, bool, int | None, bool]:
        """Erkennt Layer-Wechsel und Z-Hoehen aus einer G-Code Zeile."""
        layer_detected: bool = False

        if marker_index is None:
            for idx, pattern in enumerate(SkipToLogic.RE_LAYER_CHANGE_PATTERNS):
                if pattern.match(line):
                    marker_index = idx
                    layer_detected = True
                    break
        else:
            if SkipToLogic.RE_LAYER_CHANGE_PATTERNS[marker_index].match(line):
                layer_detected = True

        if layer_detected:
            new_layer: int = current_layer + 1
            extrusion_found = False
        else:
            new_layer = current_layer

        command, _, _ = line.strip().partition(";")
        if command:
            z_match = SkipToLogic.RE_Z_MATCH.search(command)
            if z_match:
                current_z = float(z_match.group(1))

            if not extrusion_found:
                e_match = SkipToLogic.RE_E_MATCH.search(command)
                if e_match:
                    new_e: float = float(e_match.group(1))
                    if new_e > 0.0:
                        extrusion_found = True
                        layer_z = current_z

        return new_layer, layer_z, current_z, layer_detected, marker_index, extrusion_found

    @staticmethod
    def _convert_target(skip_mode: SkipMode, target: TargetValue) -> TargetValue:
        """Konvertiert den Zielwert in den passenden Datentyp."""
        if skip_mode == SKIP_MODE_LAYER:
            return int(target)
        return float(target)

    @staticmethod
    def _check_relative_positioning(
        relative_lines: list[int], line: str, line_count: int
    ) -> None:
        """Prueft auf relative Positionierung (G91)."""
        if SkipToLogic.RE_G91.match(line):
            relative_lines.append(line_count)

    def _handle_skipping_failure(
        self, target: TargetValue, current_layer: int, current_z: float
    ) -> None:
        """Loggt einen Fehler, wenn der Zielwert nicht erreicht wurde."""
        self.log(
            tr("log.skipping_failed").format(
                target=target, layer=current_layer, z=current_z
            ),
            "warning",
        )

    @staticmethod
    def _generate_new_file_path(
        src_path: str,
        mode_desc: SkipMode,
        target: TargetValue,
        use_temp: bool,
        temp_name: str,
        suffix_tpl: str,
    ) -> str:
        """Erzeugt den Zielpfad fuer die modifizierte Datei."""
        if use_temp:
            directory = os.path.dirname(src_path)
            new_path = os.path.join(directory, temp_name)
        else:
            base, _ = os.path.splitext(src_path)
            suffix = suffix_tpl.replace("{mode}", str(mode_desc)).replace(
                "{value}", str(target)
            )
            new_path = base + suffix

        if not new_path.lower().endswith(".gcode"):
            new_path += ".gcode"

        return new_path
