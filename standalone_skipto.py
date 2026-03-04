"""
Standalone Tool für das SkipTo OctoPrint Plugin.
Erlaubt das Modifizieren von G-Code Dateien, um Layer zu überspringen
und bietet eine 3D-Vorschau.
"""
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import re
import os
import threading
import logging
import sys
import subprocess
import webbrowser

def install_dependencies():
    """Prüft und installiert fehlende 3D-Bibliotheken automatisch."""
    required = {
        "numpy": "numpy",
        "stl": "numpy-stl",
        "pyvista": "pyvista"
    }

    missing = []
    for module, package in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(package)

    if missing:
        print(f"Fehlende Bibliotheken gefunden: {missing}. Starte Installation...")
        try:
            # Installiert die Pakete über den aktuellen Python-Interpreter
            subprocess.check_call([sys.executable, "-m", "pip", "install", *missing],
                                  stdout=subprocess.DEVNULL)
            print("Installation erfolgreich abgeschlossen.")
            return True
        except subprocess.SubprocessError as e:
            print(f"Fehler bei der automatischen Installation: {e}")
            return False
    return True

# Führe Installation aus, bevor die eigentlichen 3D-Imports erfolgen
install_dependencies()

# Optional dependencies for 3D Viewer
try:
    import numpy as np
    import pyvista as pv
    HAS_3D_LIBS = True
except ImportError:
    HAS_3D_LIBS = False

class ProcessingState:  # pylint: disable=too-many-instance-attributes,too-few-public-methods
    """Hält den aktuellen Status während der G-Code Verarbeitung."""
    def __init__(self, skip_mode, target, disable_z_homing, drop_to_bed):
        self.skip_mode = skip_mode
        self.target = target
        self.disable_z_homing = disable_z_homing
        self.drop_to_bed = drop_to_bed

        self.current_layer = 0
        self.layer_z = 0.0
        self.current_z = 0.0
        self.skip_ref_point = 0.0
        self.z_drop_offset = 0.0
        self.output_lines = []
        self.skip_block = []
        self.comments = []
        self.rel_pos_lines = []
        self.first_marker_idx = None
        self.first_extrusion_found = False

        self.tracked_state = {
            "tool_change": [],
            "layer_init": [],
            "bed_temp": None,
            "extrusion_mode": None,
            "last_extrusion": 0.0,
            "fan_speed": None,
            "layer_height": 0.0,
        }

class SkipToLogic:
    """Logik-Klasse für die G-Code Manipulation."""

    # Pre-compiled regex patterns for performance
    RE_TOOLCHANGE_START = re.compile(r"^;(TIME|TYPE)|; CP TOOLCHANGE END")
    RE_TOOLCHANGE_NONMESH = re.compile(r";MESH:NONMESH|; CP TOOLCHANGE START")
    RE_EXTRUSION_MODE = re.compile(r"M82|M83")
    RE_E_MATCH = re.compile(r"\bE(-?\d*\.?\d+)")
    RE_Z_MATCH = re.compile(r"\bZ(\d*\.?\d+)")
    RE_BED_TEMP = re.compile(r"M140|M190")
    RE_FAN_SPEED = re.compile(r"M106")
    RE_LAYER_HEIGHT = re.compile(
        r";LAYER[\s_-]?HEIGHT:\s*(\d+\.?\d*([eE][+-]?\d+)?)", re.IGNORECASE
    )
    RE_TOOL_PATTERN = re.compile(r"^\s*(T\d+|; CP TOOLCHANGE START)", re.IGNORECASE)
    RE_Z_PATTERN = re.compile(r"^\s*G[01].*Z[-+]?\d*\.?\d+", re.IGNORECASE)
    RE_LAYER_CHANGE_PATTERNS = [
        re.compile(r";\s*LAYER[\-_\:\s]*(\d+|CHANGE)", re.IGNORECASE),
        re.compile(r";\s*(BEGIN|BEFORE)_LAYER_(OBJECT|CHANGE)", re.IGNORECASE),
    ]
    RE_EXCL_PATTERN = re.compile(r"(M117|G92)")
    RE_G28 = re.compile(r"^\s*G28")
    RE_G28_AXES = re.compile(r"^\s*G28(?:\s*([XYZ0\s]*))?")
    RE_Z_CLEAN = re.compile(r"Z0?\s*")
    RE_G91 = re.compile(r"\s*G91")

    def __init__(self, logger_callback=None):
        self._logger = logging.getLogger("SkipToStandalone")
        self.logger_callback = logger_callback

        # Default settings
        self.settings = {
            "use_tempfile": False,
            "temp_filename": "skipTo_temp.gcode",
            "appending_string": "_skipTo_{mode}{value}.gcode",
            "z_offset": 5.0,
            "drop_to_bed": False,
            "ignore_init_gcodes": r"""G0|G1
T\d+
M84
P0
G29""",
        }

        # State variables that were on 'self' in the plugin
        self.in_block = False
        self.temp_block = []

    def log(self, message, level="info"):
        """Loggt Nachrichten über den Callback oder die Konsole."""
        if self.logger_callback:
            self.logger_callback(f"[{level.upper()}] {message}")
        else:
            print(f"[{level.upper()}] {message}")

    def update_settings(self, new_settings):
        """Aktualisiert die internen Einstellungen."""
        self.settings.update(new_settings)

    def _reset_block_state(self):
        """Setzt den Block-Status zurück."""
        self.in_block = False
        self.temp_block = []

    def process(self, filepath, skip_mode, target, disable_z_homing, drop_to_bed=False):
        """Hauptmethode zum Verarbeiten einer G-Code Datei."""
        try:
            self._reset_block_state()
            layer_value = int(target) if skip_mode == "L" else 0
            z_value = float(target) if skip_mode == "Z" else 0.0

            if layer_value > 0:
                return self._process_skip_to_gcode("L", layer_value, filepath,
                                                   disable_z_homing, drop_to_bed)
            if z_value > 0.0:
                return self._process_skip_to_gcode("Z", z_value, filepath,
                                                   disable_z_homing, drop_to_bed)

            self.log("Invalid layer or Z value", "error")
            return None
        except ValueError as ve:
            self.log(f"Value error: {str(ve)}", "error")
            return None
        except Exception as e:  # pylint: disable=broad-except
            self.log(f"Unexpected error: {str(e)}", "error")
            return None

    def _skip_mode_description(self, skip_mode):
        """Gibt eine Beschreibung des Skip-Modus zurück."""
        if skip_mode == "L":
            return "layers"
        if skip_mode == "Z":
            return "z-height"
        return "Unknown"

    def _process_skip_to_gcode(self, skip_mode, target, src_file_path,
                               disable_z_homing, drop_to_bed=False):
        """Verarbeitet den G-Code und schreibt die neue Datei."""
        target_val = self._convert_target(skip_mode, target)
        state = ProcessingState(skip_mode, target_val, disable_z_homing, drop_to_bed)
        current_layer_buffer = []

        self.log(f"Processing skipto: [{self._skip_mode_description(skip_mode)}] "
                 f"to [{target_val}] on file: {src_file_path} (Drop to bed: {drop_to_bed})")

        new_file_path = self._generate_new_file_path(
            src_file_path, skip_mode, target,
            self.settings["use_tempfile"],
            self.settings["temp_filename"],
            self.settings["appending_string"]
        )

        with open(src_file_path, "r", encoding="utf-8") as in_file, \
             open(new_file_path, "w", encoding="utf-8") as out_file:
            comparison_value = 0

            for line_count, line in enumerate(in_file, start=1):
                (
                    state.current_layer,
                    state.layer_z,
                    state.current_z,
                    layer_change_detected,
                    state.first_marker_idx,
                    state.first_extrusion_found
                ) = self._detect_z_height_and_layers(
                    line,
                    state.current_layer,
                    state.layer_z,
                    state.current_z,
                    state.first_marker_idx,
                    state.first_extrusion_found
                )

                if layer_change_detected:
                    self._evaluate_and_process_layer(current_layer_buffer, state,
                                                     comparison_value, state.current_layer - 1,
                                                     out_file=out_file)
                    current_layer_buffer = []
                else:
                    if state.current_layer == 0:
                        if "M82" in line or "M83" in line:
                            self._track_print_state(line, state.tracked_state)
                    elif state.current_layer > 0:
                        comparison_value = (state.current_layer if state.skip_mode == "L"
                                            else state.layer_z)
                        if comparison_value < state.target:
                            self._track_print_state(line, state.tracked_state)
                        self._check_relative_positioning(state.rel_pos_lines, line, line_count)

                current_layer_buffer.append(line)

            if current_layer_buffer:
                state.current_layer += 1
                self._evaluate_and_process_layer(current_layer_buffer, state,
                                                 comparison_value, state.current_layer,
                                                 out_file=out_file)

        if state.rel_pos_lines:
            state.comments.append(f"Relative positioning (G91) detected "
                                  f"(lines: {state.rel_pos_lines}).")

        if state.skip_ref_point == 0:
            self._handle_skipping_failure(state.target, state.current_layer, state.current_z)
            return None

        self.log(f"Done! File saved to: {new_file_path}")
        return new_file_path

    def _track_print_state(self, line, tracked_state):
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
                            tracked_state["tool_change"] = self.temp_block
                        elif block_type == "LAYERINIT":
                            tracked_state["layer_init"] = self.temp_block
                        else:
                            self.log(f"Unknown block type {block_type}", "error")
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

    def _analyse_block(self, block):
        """Analysiert einen G-Code Block (Toolchange oder Layer-Init)."""
        for line in block:
            if self.RE_TOOL_PATTERN.search(line):
                return "TOOLCHANGE"

        for line in block:
            if self.RE_Z_PATTERN.search(line):
                return "LAYERINIT"

        raise ValueError("Block cannot be classified as TOOLCHANGE or LAYERINIT.")

    def _evaluate_and_process_layer(self, layer_buffer, state, comparison_value,
                                    layer_number, out_file=None):
        """Bewertet einen Layer und entscheidet, ob er übersprungen oder ausgegeben wird."""
        if layer_number == 0:
            lines = self._process_initialization_block(
                layer_buffer, state.skip_mode, state.target, state.disable_z_homing)
            if out_file:
                out_file.writelines(lines)
            else:
                state.output_lines.extend(lines)

            if state.tracked_state["extrusion_mode"] is None:
                self.log("No extrusion mode default found in the first layer.", "warning")

        elif comparison_value >= state.target:
            if state.skip_ref_point == 0.0:
                if state.drop_to_bed:
                    state.z_drop_offset = state.current_z
                    self.log(f"Drop to bed enabled. Offset: {state.z_drop_offset}mm")
                    state.comments.append(f"DROP TO BED ENABLED - OFFSET: {state.z_drop_offset}mm")

                resume_lines = self._prepare_resume_state(state.tracked_state,
                                                         state.current_z,
                                                         state.z_drop_offset)

                if out_file:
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
                self.log(f"Found skipto {state.skip_mode}{state.skip_ref_point}")
                state.comments.append(f"REF {self._skip_mode_description(state.skip_mode)} "
                                      f"- {state.skip_ref_point}")

                if not out_file:
                    state.output_lines.extend(state.skip_block)

            if state.z_drop_offset > 0:
                shifted = [self._shift_z_in_line(line, state.z_drop_offset)
                           for line in layer_buffer]
                if out_file:
                    out_file.writelines(shifted)
                else:
                    state.output_lines.extend(shifted)
            else:
                if out_file:
                    out_file.writelines(layer_buffer)
                else:
                    state.output_lines.extend(layer_buffer)

        else:
            layer_skip_output = []
            for line in layer_buffer:
                stripped_line = line.strip()
                if self.RE_EXCL_PATTERN.search(stripped_line):
                    continue

                if stripped_line.startswith(';'):
                    line = re.sub(r"LAYER", "<<SKIPPED>>LAYER", line, flags=re.IGNORECASE)
                    layer_skip_output.append(line)
                else:
                    break

            layer_skip_output.append(f"    ; SKIPLAYER ({layer_number}) \n")
            layer_skip_output.append("G4 P0  ; Dwell - do nothing in skipped layer\n")
            state.skip_block.extend(layer_skip_output)

    def _shift_z_in_line(self, line, offset):
        """Verschiebt Z-Koordinaten in einer G-Code Zeile um den angegebenen Offset."""
        if offset == 0:
            return line

        def replace_z(match):
            z_val = float(match.group(1))
            new_z = max(0.0, z_val - offset)
            return f"Z{new_z:.3f}"

        return self.RE_Z_MATCH.sub(replace_z, line)

    def _process_initialization_block(self, src_lines, skip_mode, target, disable_z_homing):
        """Verarbeitet den Initialisierungsblock am Anfang der Datei."""
        ignore_init = (self.settings["ignore_init_gcodes"] or "").split("\n")
        output_lines = []
        header_lines = []
        header_done = False

        def filter_homing_command(line):
            if self.RE_G28.match(line):
                cmd_part, _, comment_part = line.partition(";")
                cmd_part = cmd_part.strip()

                if disable_z_homing:
                    match = self.RE_G28_AXES.match(cmd_part)
                    if match:
                        axes = match.group(1)
                        if not axes or not axes.strip():
                            cmd_part = "G28 X Y"
                        else:
                            axes = self.RE_Z_CLEAN.sub("", axes)
                            axes = " ".join(axes.split())
                            if not axes:
                                return ""
                            cmd_part = f"G28 {axes}"
                        return f"{cmd_part}   ;SKIPTO REMOVED Z HOMING    {comment_part}"
            return line

        def filter_general_commands(line):
            cmd_part, _, comment_part = line.partition(";")
            cmd_part = cmd_part.strip()
            comment_part = comment_part.strip() if comment_part else ""

            if any(re.match(pattern, cmd_part) for pattern in ignore_init):
                excl_comment = f"    ;SKIPTO EXCLUSION -- {cmd_part}"
                if comment_part:
                    excl_comment += f" ; {comment_part}"
                return excl_comment
            return line

        filters = [filter_homing_command, filter_general_commands]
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
                output_lines.append(f"; Start at {self._skip_mode_description(skip_mode)} "
                                    f"-> {target}\n")
                header_done = True

            for filter_func in filters:
                line = filter_func(line)
                if line is None:
                    break
            if line:
                if not line.endswith('\n'):
                    line += '\n'
                output_lines.append(line)

        return output_lines

    def _prepare_resume_state(self, tracked_state, current_z, z_drop_offset=0.0):
        """Bereitet G-Code Befehle vor, um den Druckerstatus wiederherzustellen."""
        z_offset = float(self.settings.get("z_offset", 2.0))
        ready_lines = []
        ready_lines.append("\n; --- RESUME STATE ---\n")

        resumed_z = max(0.0, current_z - z_drop_offset)
        ready_lines.append(f"G0 Z{resumed_z + z_offset:.3f} ; Safe Z\n")

        if tracked_state.get("bed_temp"):
            ready_lines.append(f"{tracked_state['bed_temp']}\n")

        if tracked_state.get("fan_speed"):
            ready_lines.append(f"{tracked_state['fan_speed']}\n")

        if tracked_state.get("tool_change"):
            ready_lines.extend(tracked_state["tool_change"])

        if tracked_state.get("layer_init"):
            ready_lines.extend([self._shift_z_in_line(line, z_drop_offset)
                                for line in tracked_state["layer_init"]])

        ready_lines.append("; Restore extrusion status\n")
        ext_mode = tracked_state.get("extrusion_mode", "M82")
        ready_lines.append(f"{ext_mode}\n")

        if "M82" in ext_mode:
            last_e = tracked_state.get("last_extrusion", 0.0)
            ready_lines.append(f"G92 E{last_e:.5f}\n")

        ready_lines.append(f"G1 Z{resumed_z:.3f} F1000 ; Move to target Z\n")
        ready_lines.extend(self._get_resume_gcodes(tracked_state, current_z, z_drop_offset))
        ready_lines.append("; --- END RESUME STATE ---\n\n")

        return ready_lines

    def _get_resume_gcodes(self, tracked_state, current_z, z_drop_offset):
        """Erzeugt zusätzliche Resume-G-Codes basierend auf den Einstellungen."""
        res_z = max(0.0, current_z - z_drop_offset)

        context = {
            "current_z": current_z,
            "res_z": res_z,
            "z_drop_offset": z_drop_offset,
            "last_extrusion": tracked_state.get("last_extrusion", 0.0),
            "layer_height": tracked_state.get("layer_height", 0.0)
        }

        custom_gcodes = self.settings.get("resume_gcodes", "")
        return self._get_custom_resume_gcodes(custom_gcodes, context)

    def _get_custom_resume_gcodes(self, gcode_template, context):
        """Ersetzt Platzhalter in G-Code Templates."""
        if not gcode_template:
            return []

        lines = gcode_template.split("\n")
        processed = []
        for line in lines:
            line = line.strip()
            if not line:
                continue

            for key, val in context.items():
                line = line.replace(f"{{{{{key}}}}}", str(val))

            processed.append(line + "\n")
        return processed

    def _detect_z_height_and_layers(self, line, current_layer, layer_z, current_z,
                                     marker_index, extrusion_found):
        """Erkennt Layer-Wechsel und Z-Höhen aus einer G-Code Zeile."""
        layer_detected = False

        if marker_index is None:
            for idx, pattern in enumerate(self.RE_LAYER_CHANGE_PATTERNS):
                if pattern.match(line):
                    marker_index = idx
                    layer_detected = True
                    break
        else:
            if self.RE_LAYER_CHANGE_PATTERNS[marker_index].match(line):
                layer_detected = True

        if layer_detected:
            current_layer += 1
            extrusion_found = False

        command, _, _ = line.strip().partition(';')
        if command:
            z_match = self.RE_Z_MATCH.search(command)
            if z_match:
                current_z = float(z_match.group(1))

            if not extrusion_found:
                e_match = self.RE_E_MATCH.search(command)
                if e_match:
                    new_e = float(e_match.group(1))
                    if new_e > 0.0:
                        extrusion_found = True
                        layer_z = current_z

        return current_layer, layer_z, current_z, layer_detected, marker_index, extrusion_found

    def _convert_target(self, skip_mode, target):
        """Konvertiert den Zielwert in den passenden Datentyp."""
        return int(target) if skip_mode == "L" else float(target)

    def _check_relative_positioning(self, relative_lines, line, line_count):
        """Prüft auf relative Positionierung (G91)."""
        if self.RE_G91.match(line):
            relative_lines.append(line_count)

    def _handle_skipping_failure(self, target, current_layer, current_z):
        """Loggt einen Fehler, wenn der Zielwert nicht erreicht wurde."""
        self.log(
            f"Skipping failed: Target {target} not reached. "
            f"Last: L{current_layer}, Z{current_z}.",
            "warning"
        )

    def _generate_new_file_path(self, src_path, mode_desc, target, use_temp, temp_name, suffix_tpl):
        """Erzeugt den Zielpfad für die modifizierte Datei."""
        if use_temp:
            directory = os.path.dirname(src_path)
            new_path = os.path.join(directory, temp_name)
        else:
            base, _ = os.path.splitext(src_path)
            suffix = suffix_tpl.replace("{mode}", str(mode_desc)).replace("{value}", str(target))
            new_path = base + suffix

        if not new_path.lower().endswith(".gcode"):
            new_path += ".gcode"

        return new_path

    def parse_gcode_for_3d(self, filepath):
        """Extrahiert 3D-Pfadpunkte aus einer G-Code Datei (nur Extrusion)."""
        if not (HAS_3D_LIBS and os.path.exists(filepath)):
            return None

        points = []
        cur_x, cur_y, cur_z = 0.0, 0.0, 0.0
        last_was_extrusion = False

        def get_val(line, char):
            start = line.find(char)
            if start == -1:
                return None
            start += 1
            end = start
            while end < len(line) and (line[end].isdigit() or line[end] in ".-+"):
                end += 1
            try:
                return float(line[start:end])
            except ValueError:
                return None

        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.partition(";")[0].strip()
                if not line or not line.startswith(("G0", "G1")):
                    continue

                # Merke Startposition vor dem aktuellen Befehl
                prev_x, prev_y, prev_z = cur_x, cur_y, cur_z

                new_x = get_val(line, "X")
                new_y = get_val(line, "Y")
                new_z = get_val(line, "Z")
                new_e = get_val(line, "E")

                if new_x is not None:
                    cur_x = new_x
                if new_y is not None:
                    cur_y = new_y
                if new_z is not None:
                    cur_z = new_z

                is_extrusion = new_e is not None and line.startswith("G1")

                if is_extrusion:
                    if not last_was_extrusion:
                        if points:
                            points.append((np.nan, np.nan, np.nan))
                        # Füge den Startpunkt der Extrusionssequenz hinzu
                        points.append((prev_x, prev_y, prev_z))

                    points.append((cur_x, cur_y, cur_z))
                    last_was_extrusion = True
                else:
                    last_was_extrusion = False

        return np.array(points, dtype=np.float32) if points else None

class SkipToApp(tk.Tk):  # pylint: disable=too-many-instance-attributes
    """Hauptanwendung für den SkipTo G-Code Modifier."""

    def __init__(self):
        super().__init__()
        self.title("SkipTo GCode Modifier & Viewer")
        self.geometry("900x800")

        self.logic = SkipToLogic(logger_callback=self.log_message)

        # UI State
        self.filepath_var = tk.StringVar()
        self.stl_path_var = tk.StringVar()
        self.last_output_path = None
        self.skip_mode_var = tk.StringVar(value="L")
        self.target_var = tk.StringVar(value="0")
        self.z_offset_var = tk.DoubleVar(value=self.logic.settings["z_offset"])
        self.disable_z_homing_var = tk.BooleanVar(value=True)
        self.drop_to_bed_var = tk.BooleanVar(value=self.logic.settings["drop_to_bed"])
        self.suffix_var = tk.StringVar(value=self.logic.settings["appending_string"])
        self.klipper_ip_var = tk.StringVar(value="")
        self.upload_only_var = tk.BooleanVar(value=False)
        self.upload_and_print_var = tk.BooleanVar(value=False)

        # UI Components
        self.ignore_codes_text = None
        self.log_text = None

        self._setup_ui()

    def _setup_ui(self):
        """Initialisiert die Benutzeroberfläche."""
        style = ttk.Style(self)
        style.theme_use('clam')

        self._setup_main_tab()

    def _setup_main_tab(self):
        """Konfiguriert das Hauptfenster."""
        tab = ttk.Frame(self, padding="10")
        tab.pack(fill=tk.BOTH, expand=True)

        # Dateiauswahl
        f_frame = ttk.Labelframe(tab, text="Dateiauswahl", padding="5")
        f_frame.pack(fill=tk.X, pady=5)

        row1 = ttk.Frame(f_frame)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="G-Code:").pack(side=tk.LEFT)
        ttk.Entry(row1, textvariable=self.filepath_var).pack(side=tk.LEFT, fill=tk.X,
                                                             expand=True, padx=5)
        ttk.Button(row1, text="G-Code laden...", command=self.browse_file).pack(side=tk.LEFT)

        row2 = ttk.Frame(f_frame)
        row2.pack(fill=tk.X, pady=2)
        ttk.Label(row2, text="STL (optional):").pack(side=tk.LEFT)
        ttk.Entry(row2, textvariable=self.stl_path_var).pack(side=tk.LEFT, fill=tk.X,
                                                             expand=True, padx=5)
        ttk.Button(row2, text="STL laden...", command=self.browse_stl).pack(side=tk.LEFT)

        # Skip Konfiguration
        m_frame = ttk.Labelframe(tab, text="Skip Konfiguration", padding="5")
        m_frame.pack(fill=tk.X, pady=5)

        ttk.Radiobutton(m_frame, text="Layer Nummer", variable=self.skip_mode_var,
                        value="L").grid(row=0, column=0, sticky=tk.W, padx=5)
        ttk.Radiobutton(m_frame, text="Z-Höhe (mm)", variable=self.skip_mode_var,
                        value="Z").grid(row=0, column=1, sticky=tk.W, padx=5)
        ttk.Label(m_frame, text="Zielwert:").grid(row=0, column=2, sticky=tk.E, padx=5)
        ttk.Entry(m_frame, textvariable=self.target_var, width=10).grid(row=0, column=3,
                                                                        sticky=tk.W)

        # Einstellungen
        s_frame = ttk.Labelframe(tab, text="Einstellungen", padding="5")
        s_frame.pack(fill=tk.X, pady=5)

        ttk.Label(s_frame, text="Z-Offset (mm):").grid(row=0, column=0, sticky=tk.W, padx=5)
        ttk.Entry(s_frame, textvariable=self.z_offset_var, width=10).grid(row=0, column=1,
                                                                          sticky=tk.W)
        ttk.Checkbutton(s_frame, text="Disable Z Homing (G28)",
                        variable=self.disable_z_homing_var).grid(row=1, column=0, sticky=tk.W,
                                                                 padx=5, pady=5)
        ttk.Checkbutton(s_frame, text="Drop to bed",
                        variable=self.drop_to_bed_var).grid(row=1, column=1, sticky=tk.W,
                                                             padx=5, pady=5)

        ttk.Label(s_frame, text="Ignore Init (Regex):").grid(row=2, column=0, sticky=tk.NW, padx=5)
        self.ignore_codes_text = scrolledtext.ScrolledText(s_frame, height=4, width=40)
        self.ignore_codes_text.grid(row=2, column=1, columnspan=2, sticky=tk.W)
        self.ignore_codes_text.insert(tk.END, self.logic.settings["ignore_init_gcodes"])

        suffix_f = ttk.Frame(s_frame)
        suffix_f.grid(row=3, column=0, columnspan=3, sticky=tk.W, pady=5)
        ttk.Label(suffix_f, text="Suffix Muster:").pack(side=tk.LEFT, padx=5)
        ttk.Entry(suffix_f, textvariable=self.suffix_var, width=30).pack(side=tk.LEFT)

        # Klipper Upload
        k_frame = ttk.Labelframe(tab, text="Klipper Integration", padding="5")
        k_frame.pack(fill=tk.X, pady=5)

        ttk.Label(k_frame, text="Klipper IP:").grid(row=0, column=0, sticky=tk.W, padx=5)
        ttk.Entry(k_frame, textvariable=self.klipper_ip_var, width=20).grid(row=0, column=1,
                                                                            sticky=tk.W, padx=5)

        ttk.Checkbutton(k_frame, text="Hochladen (Klipper)",
                        variable=self.upload_only_var,
                        command=lambda: self._toggle_klipper_opts("upload")).grid(row=1, column=0,
                                                                                sticky=tk.W, padx=5)
        ttk.Checkbutton(k_frame, text="Hochladen und drucken (Klipper)",
                        variable=self.upload_and_print_var,
                        command=lambda: self._toggle_klipper_opts("print")).grid(row=1, column=1,
                                                                               sticky=tk.W, padx=5)

        # Action
        ttk.Button(tab, text="G-Code verarbeiten",
                   command=self.start_processing).pack(fill=tk.X, pady=10, ipady=5)

        # Logs & Actions
        l_frame = ttk.Labelframe(tab, text="Logs & Aktionen", padding="5")
        l_frame.pack(fill=tk.BOTH, expand=True, pady=5)

        btn_row = ttk.Frame(l_frame)
        btn_row.pack(fill=tk.X, pady=5)

        ttk.Button(btn_row, text="3D Vorschau: Original",
                   command=self.open_3d_viewer).pack(side=tk.LEFT, padx=5)

        ttk.Button(btn_row, text="3D Vorschau: Ergebnis",
                   command=self.open_output_preview).pack(side=tk.LEFT, padx=5)

        self.log_text = scrolledtext.ScrolledText(l_frame, state='disabled', height=10)
        self.log_text.pack(fill=tk.BOTH, expand=True)

        # Attribution Footer
        footer = ttk.Frame(tab)
        footer.pack(fill=tk.X, side=tk.BOTTOM, pady=5)

        ttk.Label(footer, text="Grundidee von ").pack(side=tk.LEFT)
        link = ttk.Label(footer, text="AWE-SOURCE", foreground="blue", cursor="hand2")
        link.pack(side=tk.LEFT)
        link.bind("<Button-1>", lambda e: webbrowser.open(
            "https://github.com/awe-source/OctoPrint-SkipTo"))
        ttk.Label(footer, text=" - Vielen Dank!").pack(side=tk.LEFT)

    def _toggle_klipper_opts(self, source):
        """Stellt sicher, dass nur eine Klipper-Option aktiv ist."""
        if source == "upload" and self.upload_only_var.get():
            self.upload_and_print_var.set(False)
        elif source == "print" and self.upload_and_print_var.get():
            self.upload_only_var.set(False)

    def _upload_to_klipper(self, file_path):
        """Lädt die Datei zu Klipper/Moonraker hoch."""
        ip = self.klipper_ip_var.get().strip()
        if not ip:
            self.log_message("Klipper Upload fehlgeschlagen: Keine IP angegeben.")
            return

        start_print = self.upload_and_print_var.get()
        self.log_message(f"Starte Upload zu {ip} (Start: {start_print})...")

        try:
            cmd = ["curl", "-X", "POST", f"http://{ip}/server/files/upload",
                   "-F", f"file=@{file_path}"]
            if start_print:
                cmd.extend(["-F", "start=true"])

            # Unter Windows shell=True für curl verwenden falls nötig,
            # aber besser als Liste übergeben
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)

            if result.returncode == 0:
                self.log_message("Upload erfolgreich.")
            else:
                self.log_message(f"Upload fehlgeschlagen: {result.stderr}")
        except Exception as e:
            self.log_message(f"Upload Fehler: {str(e)}")

    def open_3d_viewer(self, gcode_path=None):
        """Öffnet einen hardware-beschleunigten Viewer mit PyVista."""
        if not HAS_3D_LIBS:
            messagebox.showwarning("Fehler", "3D-Bibliotheken (PyVista) fehlen.")
            return

        stl_path = self.stl_path_var.get()
        if gcode_path is None:
            gcode_path = self.filepath_var.get()

        if not (stl_path and os.path.exists(stl_path)) and \
           not (gcode_path and os.path.exists(gcode_path)):
            messagebox.showwarning("Fehler", "Bitte G-Code oder STL laden.")
            return

        msg = f"Öffne 3D Viewer für: {os.path.basename(gcode_path) if gcode_path else 'STL'}"
        self.log_message(msg)

        try:
            plotter = pv.Plotter(title="SkipTo 3D Viewer")

            if stl_path and os.path.exists(stl_path):
                mesh_data = pv.read(stl_path)
                plotter.add_mesh(mesh_data, color="silver", opacity=0.6,
                                 label="STL Modell", smooth_shading=True)

            if gcode_path and os.path.exists(gcode_path):
                raw_pts = self.logic.parse_gcode_for_3d(gcode_path)
                if raw_pts is not None:
                    # Filter NaNs (Travel moves) and build connectivity array
                    mask = np.isnan(raw_pts).any(axis=1)
                    pts = raw_pts[~mask]

                    if len(pts) > 1:
                        valid_indices = np.where(~mask)[0]
                        diff = np.diff(valid_indices)
                        gaps = np.where(diff > 1)[0]

                        starts = np.concatenate([[0], gaps + 1])
                        ends = np.concatenate([gaps, [len(pts) - 1]])

                        lines = []
                        for s, e in zip(starts, ends):
                            if e > s:
                                lines.append(e - s + 1)
                                lines.extend(range(s, e + 1))

                        poly = pv.PolyData(pts)
                        poly.lines = np.array(lines, dtype=np.int32)

                        # Färbe nach Z-Höhe für bessere Konturen
                        poly["Z-Höhe"] = pts[:, 2]

                        plotter.add_mesh(
                            poly,
                            scalars="Z-Höhe",
                            cmap="turbo",
                            line_width=2,
                            label="G-Code Pfad",
                            render_lines_as_tubes=True
                        )

            # Boden-Gitter (Druckbett) hinzufügen
            bounds = plotter.bounds
            x_min, x_max, y_min, y_max, _, _ = bounds

            # Standardgröße falls nichts geladen wurde
            if x_min == 0 and x_max == 0:
                x_min, x_max, y_min, y_max = 0, 220, 0, 220

            width = max(200, (x_max - x_min) * 1.2)
            height = max(200, (y_max - y_min) * 1.2)
            cx, cy = (x_min + x_max) / 2, (y_min + y_max) / 2

            grid = pv.Plane(center=(cx, cy, 0), i_size=width, j_size=height)
            plotter.add_mesh(grid, color="gray", opacity=0.2, show_edges=True, label="Druckbett")

            plotter.add_axes()
            plotter.add_legend()
            plotter.show()
        except Exception as e:  # pylint: disable=broad-except
            self.log_message(f"Fehler im 3D Viewer: {e}")

    def open_output_preview(self):
        """Öffnet die 3D-Vorschau für die zuletzt generierte Datei."""
        if not self.last_output_path or not os.path.exists(self.last_output_path):
            messagebox.showinfo("Info", "Keine Ergebnisdatei vorhanden. "
                                        "Bitte zuerst G-Code verarbeiten.")
            return
        self.open_3d_viewer(gcode_path=self.last_output_path)

    def browse_stl(self):
        """Öffnet einen Dateidialog zur Auswahl einer STL-Datei."""
        fn = filedialog.askopenfilename(filetypes=[("STL Files", "*.stl"), ("All Files", "*.*")])
        if fn:
            self.stl_path_var.set(fn)

    def browse_file(self):
        """Öffnet einen Dateidialog zur Auswahl einer G-Code Datei."""
        fn = filedialog.askopenfilename(
            filetypes=[("GCode Files", "*.gcode;*.gco"), ("All Files", "*.*")]
        )
        if fn:
            self.filepath_var.set(fn)

    def log_message(self, message):
        """Fügt eine Nachricht zum Log-Fenster hinzu."""
        self.log_text.config(state='normal')
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state='disabled')
        self.update_idletasks()

    def start_processing(self):
        """Startet die G-Code Verarbeitung."""
        filepath = self.filepath_var.get()
        if not filepath or not os.path.exists(filepath):
            messagebox.showerror("Fehler", "Bitte eine gültige Datei wählen.")
            return

        target_str = self.target_var.get()
        if not target_str:
            messagebox.showerror("Fehler", "Bitte einen Zielwert eingeben.")
            return

        self.logic.settings["z_offset"] = self.z_offset_var.get()
        self.logic.settings["ignore_init_gcodes"] = \
            self.ignore_codes_text.get("1.0", tk.END).strip()
        self.logic.settings["appending_string"] = self.suffix_var.get()

        threading.Thread(target=self._process_thread, args=(filepath, target_str),
                         daemon=True).start()

    def _process_thread(self, filepath, target_str):
        """Hintergrund-Thread für die G-Code Verarbeitung."""
        self.log_message("Verarbeitung gestartet...")
        skip_mode = self.skip_mode_var.get()
        disable_z_homing = self.disable_z_homing_var.get()
        drop_to_bed = self.drop_to_bed_var.get()

        result_path = self.logic.process(
            filepath, skip_mode, target_str,
            disable_z_homing=disable_z_homing,
            drop_to_bed=drop_to_bed
        )

        if result_path:
            self.last_output_path = result_path
            self.log_message("Verarbeitung erfolgreich abgeschlossen.")

            # Klipper Upload falls gewünscht
            if self.upload_only_var.get() or self.upload_and_print_var.get():
                self._upload_to_klipper(result_path)

            msg = f"Datei erfolgreich verarbeitet!\nGespeichert unter: {result_path}"
            messagebox.showinfo("Erfolg", msg)
        else:
            self.log_message("Verarbeitung fehlgeschlagen.")
            messagebox.showerror("Fehler", "Verarbeitung fehlgeschlagen. Siehe Logs.")

if __name__ == "__main__":
    app = SkipToApp()
    app.mainloop()
