"""3D-Viewer, G-Code-3D-Parsing und Klipper-Upload-Helfer."""
# pylint: disable=import-outside-toplevel
# Schwergewichtige 3D-Bibliotheken (numpy, pyvista) werden absichtlich lokal
# innerhalb der jeweiligen Funktionen importiert, damit das Modul auch ohne
# installierte 3D-Dependencies geladen werden kann (siehe HAS_3D_LIBS-Guard).
from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING, Any, Callable, Optional, cast

from .constants import HAS_3D_LIBS
from .i18n import tr
from .type_defs import LoggerCallback

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt
    import pyvista as pv


def parse_gcode_for_3d(filepath: str) -> Optional["npt.NDArray[np.float32]"]:
    """Extrahiert 3D-Pfadpunkte aus einer G-Code Datei (nur Extrusion).

    Returns:
        numpy-Array mit (N, 3) Punkten oder None wenn:
        - 3D-Bibliotheken fehlen
        - Datei nicht existiert
        - keine extrudierten Punkte gefunden wurden
    """
    if not HAS_3D_LIBS:
        return None
    if not os.path.exists(filepath):
        return None

    # Import innerhalb der Funktion, damit HAS_3D_LIBS-Fallback funktioniert
    import numpy as np  # type: ignore[import-not-found]

    points: list[tuple[float, float, float]] = []
    cur_x: float = 0.0
    cur_y: float = 0.0
    cur_z: float = 0.0
    last_was_extrusion: bool = False

    def get_val(line: str, char: str) -> float | None:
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

    with open(filepath, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.partition(";")[0].strip()
            if not line or not line.startswith(("G0", "G1")):
                continue

            prev_x, prev_y, prev_z = cur_x, cur_y, cur_z

            new_x: float | None = get_val(line, "X")
            new_y: float | None = get_val(line, "Y")
            new_z: float | None = get_val(line, "Z")
            new_e: float | None = get_val(line, "E")

            if new_x is not None:
                cur_x = new_x
            if new_y is not None:
                cur_y = new_y
            if new_z is not None:
                cur_z = new_z

            is_extrusion: bool = new_e is not None and line.startswith("G1")

            if is_extrusion:
                if not last_was_extrusion:
                    if points:
                        points.append((np.nan, np.nan, np.nan))
                    points.append((prev_x, prev_y, prev_z))
                points.append((cur_x, cur_y, cur_z))
                last_was_extrusion = True
            else:
                last_was_extrusion = False

    if not points:
        return None
    return np.array(points, dtype=np.float32)


def upload_to_klipper(
    file_path: str,
    klipper_ip: str,
    start_print: bool,
    log: LoggerCallback,
) -> None:
    """Laedt die Datei zu Klipper/Moonraker hoch.

    Args:
        file_path: Lokaler Pfad zur hochzuladenden Datei
        klipper_ip: IP/Hostname des Moonraker-Endpunkts
        start_print: True, wenn der Druck nach dem Upload starten soll
        log: Callback zum Loggen von Statusmeldungen
    """
    ip = klipper_ip.strip()
    if not ip:
        log(tr("log.upload_no_ip"))
        return

    log(tr("log.upload_start").format(ip=ip, start_print=start_print))

    try:
        cmd: list[str] = [
            "curl", "-X", "POST", f"http://{ip}/server/files/upload",
            "-F", f"file=@{file_path}",
        ]
        if start_print:
            cmd.extend(["-F", "start=true"])

        result = subprocess.run(cmd, capture_output=True, text=True, check=False)

        if result.returncode == 0:
            log(tr("log.upload_success"))
        else:
            log(tr("log.upload_failed").format(error=result.stderr))
    except (OSError, subprocess.SubprocessError) as exc:
        log(tr("log.upload_failed").format(error=str(exc)))


def _build_grid(plotter: "pv.Plotter", x_min: float, x_max: float,
                y_min: float, y_max: float) -> None:
    """Erzeugt das Druckbett-Grid im Plotter."""
    import pyvista as pv  # type: ignore[import-not-found]

    if x_min == 0 and x_max == 0:
        x_min, x_max, y_min, y_max = 0.0, 220.0, 0.0, 220.0

    width: float = max(200.0, (x_max - x_min) * 1.2)
    height: float = max(200.0, (y_max - y_min) * 1.2)
    cx: float = (x_min + x_max) / 2
    cy: float = (y_min + y_max) / 2

    # typeshed stuft pv.Plane und plotter.add_mesh nur als "teilweise
    # bekannt" ein, weil die Parametertypen Union aus Unknown-ndarray
    # enthalten. Cast auf pv.PolyData / Callable[..., Any] dokumentiert
    # die tatsaechliche Laufzeit-Schnittstelle, die hier verwendet wird.
    grid = cast(
        "pv.PolyData",
        pv.Plane(  # type: ignore[reportUnknownMemberType]
            center=(cx, cy, 0), i_size=width, j_size=height
        ),
    )
    add_mesh: Callable[..., Any] = cast(  # type: ignore[reportUnknownMemberType]
        Callable[..., Any], plotter.add_mesh
    )
    add_mesh(
        grid, color="gray", opacity=0.2, show_edges=True, label="Druckbett"
    )


def _add_gcode_path(plotter: "pv.Plotter", gcode_path: str) -> None:
    """Laedt und rendert einen G-Code-Pfad im Plotter."""
    import numpy as np  # type: ignore[import-not-found]
    import pyvista as pv  # type: ignore[import-not-found]

    raw_pts: Optional["npt.NDArray[np.float32]"] = parse_gcode_for_3d(
        gcode_path
    )
    if raw_pts is None:
        return

    mask: "npt.NDArray[np.bool_]" = np.isnan(raw_pts).any(axis=1)
    pts: "npt.NDArray[np.float32]" = raw_pts[~mask]

    if len(pts) <= 1:
        return

    valid_indices: "npt.NDArray[np.intp]" = np.where(~mask)[0]
    diff: "npt.NDArray[np.intp]" = np.diff(valid_indices)
    gaps: "npt.NDArray[np.intp]" = np.where(diff > 1)[0]

    starts: "npt.NDArray[np.intp]" = np.concatenate([[0], gaps + 1])
    ends: "npt.NDArray[np.intp]" = np.concatenate([gaps, [len(pts) - 1]])

    lines: list[int] = []
    for s, e in zip(starts, ends):
        if e > s:
            lines.append(int(e - s + 1))
            lines.extend(range(int(s), int(e) + 1))

    poly: "pv.PolyData" = pv.PolyData(pts)
    poly.lines = np.array(lines, dtype=np.int32)

    poly["Z-Höhe"] = pts[:, 2]

    add_mesh: Callable[..., Any] = cast(  # type: ignore[reportUnknownMemberType]
        Callable[..., Any], plotter.add_mesh
    )
    add_mesh(
        poly,
        scalars="Z-Höhe",
        cmap="turbo",
        line_width=2,
        label=tr("log.file_dialog_title"),
        render_lines_as_tubes=True,
    )


def open_3d_viewer(
    gcode_path: Optional[str],
    stl_path: Optional[str],
    log: LoggerCallback,
) -> None:
    """Oeffnet einen hardware-beschleunigten Viewer mit PyVista.

    Args:
        gcode_path: Optional Pfad zu einer G-Code-Datei
        stl_path: Optional Pfad zu einer STL-Datei
        log: Callback fuer Status-/Fehlermeldungen
    """
    if not HAS_3D_LIBS:
        log(tr("log.3d_libs_missing"))
        return

    if not (stl_path and os.path.exists(stl_path)) and \
            not (gcode_path and os.path.exists(gcode_path)):
        log(tr("log.no_gcode_stl"))
        return

    import pyvista as pv  # type: ignore[import-not-found]

    if gcode_path:
        log(tr("log.open_viewer").format(file=os.path.basename(gcode_path)))
    elif stl_path:
        log(tr("log.open_viewer").format(file=os.path.basename(stl_path)))

    try:
        plotter: "pv.Plotter" = pv.Plotter(title="SkipTo 3D Viewer")

        # Die folgenden Casts umgehen typeshed-Luecken in den PyVista-Stubs
        # (Union aus Unknown-ndarray, _Wrapped-Decorator-Rueckgaben etc.).
        # Die Laufzeit-Semantik ist korrekt: alle Calls akzeptieren die hier
        # uebergebenen Argumente.
        add_mesh: Callable[..., Any] = cast(  # type: ignore[reportUnknownMemberType]
            Callable[..., Any], plotter.add_mesh
        )
        add_axes: Callable[..., Any] = cast(  # type: ignore[reportUnknownMemberType]
            Callable[..., Any], plotter.add_axes
        )
        add_legend: Callable[..., Any] = cast(  # type: ignore[reportUnknownMemberType]
            Callable[..., Any], plotter.add_legend
        )
        show: Callable[..., Any] = cast(  # type: ignore[reportUnknownMemberType]
            Callable[..., Any], plotter.show
        )

        if stl_path and os.path.exists(stl_path):
            mesh_data: "pv.DataSet | pv.MultiBlock" = pv.read(stl_path)
            add_mesh(
                mesh_data, color="silver", opacity=0.6,
                label="STL Modell", smooth_shading=True,
            )

        if gcode_path and os.path.exists(gcode_path):
            _add_gcode_path(plotter, gcode_path)

        bounds = plotter.bounds
        x_min, x_max, y_min, y_max = bounds[0], bounds[1], bounds[2], bounds[3]
        _build_grid(plotter, x_min, x_max, y_min, y_max)

        add_axes()
        add_legend()
        show()
    except (OSError, ValueError, RuntimeError) as exc:
        log(tr("log.viewer_error").format(error=exc))
