"""Konsistente Konstanten fuer das SkipTo Tool."""
from importlib import util as _importlib_util


def _module_available(name: str) -> bool:
    """Prueft, ob ein Modul installiert ist, ohne es zu importieren."""
    return _importlib_util.find_spec(name) is not None


# --- 3D-Library-Verfuegbarkeit (per find_spec, kein Import) ---
HAS_3D_LIBS: bool = (
    _module_available("numpy") and _module_available("pyvista")
)


# --- Skip-Modi ---
SKIP_MODE_LAYER: str = "L"
SKIP_MODE_Z: str = "Z"
SKIP_MODES: tuple[str, ...] = (SKIP_MODE_LAYER, SKIP_MODE_Z)


# --- Makro-Aktionen ---
MACRO_ACTION_KEEP: str = "keep"
MACRO_ACTION_REMOVE: str = "remove"
MACRO_ACTION_START: str = "start"
MACRO_ACTION_END: str = "end"
MACRO_ACTION_EDIT: str = "edit"
MACRO_ACTIONS: tuple[str, ...] = (
    MACRO_ACTION_KEEP,
    MACRO_ACTION_REMOVE,
    MACRO_ACTION_START,
    MACRO_ACTION_END,
    MACRO_ACTION_EDIT,
)
MACRO_ACTION_LABELS: dict[str, str] = {
    MACRO_ACTION_KEEP: "macro.action.keep",
    MACRO_ACTION_REMOVE: "macro.action.remove",
    MACRO_ACTION_START: "macro.action.start",
    MACRO_ACTION_END: "macro.action.end",
    MACRO_ACTION_EDIT: "macro.action.edit",
}


# --- Sektionen (fuer Makro-Scan) ---
SECTION_HEADER: str = "header"
SECTION_BODY: str = "body"
SECTION_FOOTER: str = "footer"


# --- Log-Level ---
LOG_LEVEL_INFO: str = "info"
LOG_LEVEL_WARNING: str = "warning"
LOG_LEVEL_ERROR: str = "error"
LOG_LEVEL_DEBUG: str = "debug"
LOG_LEVELS: tuple[str, ...] = (
    LOG_LEVEL_INFO,
    LOG_LEVEL_WARNING,
    LOG_LEVEL_ERROR,
    LOG_LEVEL_DEBUG,
)
