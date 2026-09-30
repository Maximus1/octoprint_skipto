"""Typdefinitionen fuer das SkipTo Tool."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal, TypedDict, cast

from .constants import (
    SKIP_MODE_LAYER,
    SKIP_MODE_Z,
    SECTION_BODY,
    SECTION_FOOTER,
    SECTION_HEADER,
)

SkipMode = Literal["L", "Z"]
SectionName = Literal["header", "body", "footer"]
LogLevel = Literal["info", "warning", "error", "debug"]
MacroAction = Literal["keep", "remove", "start", "end", "edit"]

# Sektionen, die fuer die Makro-Klassifizierung in Frage kommen.
SECTION_TYPES: tuple[SectionName, ...] = cast(
    tuple[SectionName, ...],
    (SECTION_HEADER, SECTION_BODY, SECTION_FOOTER),
)

# Skip-Modi als vollstaendiger Literal-Type.
SKIP_MODE_VALUES: tuple[SkipMode, ...] = cast(
    tuple[SkipMode, ...], (SKIP_MODE_LAYER, SKIP_MODE_Z)
)


class SkipToSettings(TypedDict, total=False):
    """Einstellungs-Dict fuer die SkipTo-Logik."""

    use_tempfile: bool
    temp_filename: str
    appending_string: str
    z_offset: float
    z_homing_lift: float
    drop_to_bed: bool
    ignore_init_gcodes: str
    macro_whitelist: str
    macro_blacklist: str
    resume_gcodes: str
    general_print_prep: str


class TrackedPrintState(TypedDict):
    """Zustand, der waehrend der G-Code-Verarbeitung mitgetrackt wird.

    Hinweis: Bewusst ``total=True`` (nicht optional), damit der direkte
    Key-Access in der Verarbeitungslogik nicht zu TypedDict-NotRequired-
    Warnungen fuehrt. Alle Felder werden im ``ProcessingState.__init__``
    explizit initialisiert.
    """

    tool_change: list[str]
    layer_init: list[str]
    bed_temp: str | None
    extrusion_mode: str | None
    last_extrusion: float
    fan_speed: str | None
    layer_height: float
    start_macro_params: dict[str, str]
    removed_start_macro: str | None


# Praktische Settings-Datenklasse als Alternative zu SkipToSettings,
# da der TypedDict-Zugriff fuer mutable Run-Time-Updates zu streng ist.
SettingsDict = dict[str, object]

DEFAULT_SETTINGS: SettingsDict = {
    "use_tempfile": False,
    "temp_filename": "skipTo_temp.gcode",
    "appending_string": "_skipTo_{mode}{value}.gcode",
    "z_offset": 5.0,
    "z_homing_lift": 10.0,
    "drop_to_bed": False,
    "ignore_init_gcodes": "G0|G1\nT\\d+\nM84\nP0\nG29",
    "macro_whitelist": "",
    "macro_blacklist": "",
    "resume_gcodes": "",
    "general_print_prep": "",
}


# Callback-Typen.
LoggerCallback = Callable[[str], None]
LogMethod = Callable[[str, LogLevel], None]


# Sonstige typisierte Aliase.
TargetValue = int | float
MacroSelectionMap = dict[str, MacroAction]
MacroEditMap = dict[str, str]
MacroMatchDict = dict[str, Any]


@dataclass
class MacroDialogResult:
    """Ergebnis des Makro-Auswahl-Dialogs.

    Attributes:
        selection: Mapping {short_id: Aktion} fuer alle gefundenen Makros.
        edits: Mapping {short_id: bearbeiteter G-Code} nur fuer Makros mit
            Aktion ``edit``. Makros, die nicht editiert wurden, sind nicht
            enthalten (oder enthalten ``None`` als Wert).
    """

    selection: MacroSelectionMap
    edits: MacroEditMap
