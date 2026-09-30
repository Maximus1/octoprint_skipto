"""Tkinter-Dialoge fuer die SkipTo-Anwendung."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from typing import Callable, cast

from .constants import (
    MACRO_ACTIONS,
    MACRO_ACTION_EDIT,
    MACRO_ACTION_END,
    MACRO_ACTION_KEEP,
    MACRO_ACTION_LABELS,
    MACRO_ACTION_START,
    MACRO_ACTION_REMOVE,
    SECTION_HEADER,
)
from .gcode_scanner import MacroMatch
from .i18n import tr
from .type_defs import MacroAction, MacroDialogResult, MacroEditMap, MacroSelectionMap


class MacroSelectionDialog(tk.Toplevel):
    """Modaler Dialog zur Auswahl, wie mit gefundenen Makros verfahren wird.

    Pro gefundenem Makro kann der User eine der folgenden Aktionen waehlen:
      - Behalten
      - Entfernen
      - Anpassen (bearbeite die G-Code-Zeile direkt im Editor-Feld)
      - Als Start-Makro (nur 1x pro Datei - Parameter fuer die Resume-Logik)
      - Als End-Makro (entfernen)

    Pro Zeile werden Kontextzeilen (3 davor, 3 danach) angezeigt, damit
    der User sicher entscheiden kann, ob es sich wirklich um sein Makro
    handelt.
    """

    def __init__(
        self, parent: tk.Misc, matches: list[MacroMatch], filepath: str
    ) -> None:
        super().__init__(parent)
        self.title(tr("dialog.title"))
        self.transient(cast(tk.Tk, parent))
        self.grab_set()  # modal

        self.matches: list[MacroMatch] = matches
        self.filepath: str = filepath
        self.action_vars: dict[str, tk.StringVar] = {}
        self.edits: MacroEditMap = {}
        self.result: MacroDialogResult | None = None
        self.tree: ttk.Treeview
        self.preview_widget: scrolledtext.ScrolledText
        self.edit_entry: ttk.Entry
        self.edit_var: tk.StringVar = tk.StringVar()
        self.edit_frame: ttk.Frame
        self._combobox: ttk.Combobox | None = None

        # Geometrie
        self.geometry("900x650")
        self.minsize(750, 500)

        self._build_ui()
        self._center_on_parent(parent)

    def _center_on_parent(self, parent: tk.Misc) -> None:
        """Zentriert den Dialog auf dem Parent-Fenster."""
        self.update_idletasks()
        try:
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            w = self.winfo_width()
            h = self.winfo_height()
            x = px + (pw - w) // 2
            y = py + (ph - h) // 2
            self.geometry(f"+{x}+{y}")
        except tk.TclError:
            self.geometry("+200+100")

    def _action_label(self, action: str) -> str:
        """Gibt den uebersetzten Anzeigetext fuer eine Aktion zurueck."""
        return tr(MACRO_ACTION_LABELS[action])

    def _build_ui(self) -> None:
        """Baut die UI-Elemente auf."""
        # Top: Erklaerung
        top_frame = ttk.Frame(self, padding=10)
        top_frame.pack(fill=tk.X)

        info_text = tr("dialog.info_text").format(
            count=len(self.matches)
        )
        ttk.Label(top_frame, text=info_text, justify=tk.LEFT,
                  wraplength=850).pack(anchor=tk.W)

        ttk.Label(
            top_frame,
            text=f"{tr('dialog.file_label')} {os.path.basename(self.filepath)}",
            font=("", 8, "italic"),
        ).pack(anchor=tk.W, pady=(5, 0))

        # Mittlerer Bereich: Split in Liste (links) + Vorschau (rechts)
        paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        # ttk.PanedWindow.add ist im typeshed-Fallback nur partiell
        # spezifiziert (Unknown-Rueckgabe, **kwargs: Unknown). Der
        # Doppel-Cast ueber die Methode und die gebundene Form besanftigt
        # Pylance, ohne das Laufzeitverhalten zu aendern.
        paned_add: Callable[..., None] = cast(
            Callable[..., None], paned.add
        )  # type: ignore[reportUnknownMemberType]

        left_frame = ttk.Frame(paned)
        paned_add(left_frame, weight=2)

        columns = ("action", "name", "line", "section", "params")
        self.tree = ttk.Treeview(
            left_frame, columns=columns, show="headings",
            selectmode="browse", height=15,
        )
        self.tree.heading("action", text=tr("dialog.col_action"))
        self.tree.heading("name", text=tr("dialog.col_name"))
        self.tree.heading("line", text=tr("dialog.col_line"))
        self.tree.heading("section", text=tr("dialog.col_section"))
        self.tree.heading("params", text=tr("dialog.col_params"))

        self.tree.column("action", width=140, anchor=tk.W)
        self.tree.column("name", width=140, anchor=tk.W)
        self.tree.column("line", width=60, anchor=tk.E)
        self.tree.column("section", width=70, anchor=tk.W)
        self.tree.column("params", width=280, anchor=tk.W)

        tree_scroll = ttk.Scrollbar(
            left_frame, orient=tk.VERTICAL,
            command=cast(Callable[..., None], self.tree.yview),
        )  # type: ignore[reportUnknownMemberType]
        # typeshed spezifiziert Treeview.yview als Overload mit Unknown; der
        # Cast auf Callable[..., None] ist jedoch semantisch korrekt.
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._on_double_click)

        # Rechte Seite: Kontext-Vorschau
        right_frame = ttk.Labelframe(paned, text=tr("dialog.context_preview"), padding=5)
        paned_add(right_frame, weight=1)

        self.preview_widget = scrolledtext.ScrolledText(
            right_frame, wrap=tk.NONE, font=("Consolas", 9), height=20
        )
        self.preview_widget.pack(fill=tk.BOTH, expand=True)
        self.preview_widget.config(state=tk.DISABLED)

        # Edit-Frame (unsichtbar bis ein Makro mit Aktion 'edit' ausgewaehlt ist)
        self.edit_frame = ttk.Labelframe(self, text=tr("dialog.edit_frame"), padding=5)
        ttk.Label(
            self.edit_frame, text=tr("dialog.edit_label")
        ).pack(anchor=tk.W)
        self.edit_entry = ttk.Entry(
            self.edit_frame, textvariable=self.edit_var
        )
        self.edit_entry.pack(fill=tk.BOTH, expand=True, pady=2)
        self.edit_entry.bind(
            "<KeyRelease>", self._on_edit_changed
        )
        self.edit_frame.pack(fill=tk.X, padx=10, pady=5)
        self.edit_frame.pack_forget()

        self._populate_tree()

        # Buttons unten
        button_frame = ttk.Frame(self, padding=10)
        button_frame.pack(fill=tk.X)

        ttk.Button(button_frame, text=tr("dialog.all_keep"),
                   command=self._set_all_keep).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_frame, text=tr("dialog.all_remove"),
                   command=self._set_all_remove).pack(side=tk.LEFT, padx=2)

        ttk.Button(button_frame, text=tr("dialog.cancel"),
                   command=self._on_cancel).pack(side=tk.RIGHT, padx=2)
        ttk.Button(button_frame, text=tr("dialog.ok"),
                   command=self._on_ok).pack(side=tk.RIGHT, padx=2)

        # Tastatur-Shortcuts
        self.bind("<Escape>", lambda _e: self._on_cancel())
        self.bind("<Return>", lambda _e: self._on_ok())

    def _populate_tree(self) -> None:
        """Befuellt das Treeview mit den gefundenen Makros."""
        # Vorauswahl: Wenn nur ein Header-Makro -> "Start"
        default_start: MacroMatch | None = None
        header_macros: list[MacroMatch] = [
            m for m in self.matches if m.section == SECTION_HEADER
        ]
        if len(header_macros) == 1:
            default_start = header_macros[0]
        elif header_macros:
            for m in header_macros:
                if "START" in m.name.upper():
                    default_start = m
                    break
            if default_start is None:
                default_start = header_macros[0]

        for match in self.matches:
            if match is default_start:
                default_action: str = MACRO_ACTION_START
            elif match.section == "footer":
                default_action = MACRO_ACTION_END
            else:
                default_action = MACRO_ACTION_KEEP

            var = tk.StringVar(value=default_action)
            self.action_vars[match.short_id()] = var

            self.tree.insert(
                "", tk.END, iid=match.short_id(),
                values=(
                    self._action_label(default_action),
                    match.name,
                    match.line_number,
                    match.section,
                    match.params_summary()[:60],
                ),
            )

        if self.matches:
            first_id = self.matches[0].short_id()
            self.tree.selection_set(first_id)
            self._on_select(None)

    def _on_double_click(self, event: tk.Event) -> None:
        """Oeffnet eine Combobox in der Aktion-Spalte."""
        region: str = cast(
            str, self.tree.identify("region", event.x, event.y)
        )  # type: ignore[reportUnknownMemberType]
        # typeshed deklariert Treeview.identify-Parameter und Rueckgabe als
        # Unknown; der Cast auf str ist semantisch korrekt.
        if region != "cell":
            return

        column = self.tree.identify_column(event.x)
        item = self.tree.identify_row(event.y)
        if not item:
            return

        if column != "#1":
            return

        if self._combobox is not None:
            self._combobox.destroy()

        bbox = self.tree.bbox(item, column)
        if not bbox:
            return
        x, y, w, h = bbox
        var = self.action_vars[item]

        self._combobox = ttk.Combobox(
            self.tree, state="readonly",
            values=[self._action_label(a) for a in MACRO_ACTIONS],
        )
        self._combobox.set(self._action_label(var.get()))
        self._combobox.place(x=x, y=y, width=w, height=h)
        self._combobox.focus_set()
        self._combobox.bind("<<ComboboxSelected>>",
                            lambda _e: self._on_combobox_selected(item))
        self._combobox.bind("<FocusOut>", lambda _e: self._close_combobox())

    def _on_combobox_selected(self, item: str) -> None:
        """Aktion wurde im Dropdown gewaehlt."""
        if self._combobox is None:
            return
        label = self._combobox.get()
        for action, key in MACRO_ACTION_LABELS.items():
            if tr(key) == label:
                self.action_vars[item].set(action)
                self.tree.set(item, "action", self._action_label(action))
                if action == MACRO_ACTION_EDIT:
                    self._show_edit_entry(item)
                else:
                    self._hide_edit_entry()
                break
        self._close_combobox()

    def _close_combobox(self) -> None:
        """Schliesst die Dropdown-Combobox."""
        if self._combobox is not None:
            self._combobox.destroy()
            self._combobox = None

    def _on_select(self, _event: tk.Event | None) -> None:
        """Zeigt die Kontext-Vorschau fuer das selektierte Makro."""
        selection = self.tree.selection()
        if not selection:
            return
        item_id = selection[0]
        match: MacroMatch | None = next(
            (m for m in self.matches if m.short_id() == item_id), None
        )
        if match is None:
            return

        self.preview_widget.config(state=tk.NORMAL)
        self.preview_widget.delete("1.0", tk.END)

        self.preview_widget.insert(tk.END, tr("dialog.context_before") + "\n",
                                   "context_header")
        for ctx in match.context_before:
            self.preview_widget.insert(tk.END, f"  {ctx}\n", "context")

        self.preview_widget.insert(tk.END, f">>> {match.raw_line} <<<\n",
                                   "highlight")
        for ctx in match.context_after:
            self.preview_widget.insert(tk.END, f"  {ctx}\n", "context")

        if match.params:
            self.preview_widget.insert(
                tk.END, "\n" + tr("dialog.params_header") + "\n",
                "context_header"
            )
            for k, v in match.params.items():
                self.preview_widget.insert(tk.END, f"  {k} = {v}\n", "param")

        self.preview_widget.tag_config(
            "highlight", background="#ffe082", font=("Consolas", 9, "bold")
        )
        self.preview_widget.tag_config("context", foreground="#666")
        self.preview_widget.tag_config(
            "context_header", font=("Consolas", 9, "bold")
        )
        self.preview_widget.tag_config("param", foreground="#1565c0")

        self.preview_widget.config(state=tk.DISABLED)

        action = self.action_vars.get(item_id)
        if action is not None and action.get() == MACRO_ACTION_EDIT:
            self._show_edit_entry(item_id)
        else:
            self._hide_edit_entry()

    def _on_edit_changed(self, _event: tk.Event | None = None) -> None:
        """Speichert die bearbeitete Zeile im Edits-Dict."""
        selection = self.tree.selection()
        if not selection:
            return
        item_id = selection[0]
        self.edits[item_id] = self.edit_var.get()

    def _show_edit_entry(self, item_id: str) -> None:
        """Zeigt das Edit-Feld mit der aktuellen Makro-Zeile."""
        match = next(
            (m for m in self.matches if m.short_id() == item_id), None
        )
        if match is None:
            self._hide_edit_entry()
            return

        self.edit_frame.pack(fill=tk.X, padx=10, pady=5)
        current = self.edits.get(item_id, match.raw_line)
        self.edit_var.set(current)
        self.edit_entry.configure(state=tk.NORMAL)
        self.edit_entry.focus_set()

    def _hide_edit_entry(self) -> None:
        """Verbirgt das Edit-Feld."""
        self.edit_frame.pack_forget()

    def _set_all_keep(self) -> None:
        """Setzt alle Aktionen auf 'Behalten'."""
        for sid, var in self.action_vars.items():
            var.set(MACRO_ACTION_KEEP)
            self.tree.set(
                sid, "action", self._action_label(MACRO_ACTION_KEEP)
            )

    def _set_all_remove(self) -> None:
        """Setzt alle Aktionen auf 'Entfernen'."""
        for sid, var in self.action_vars.items():
            var.set(MACRO_ACTION_REMOVE)
            self.tree.set(
                sid, "action", self._action_label(MACRO_ACTION_REMOVE)
            )

    def _on_ok(self) -> None:
        """Prueft die Auswahl und gibt das Ergebnis zurueck."""
        start_count = sum(
            1 for v in self.action_vars.values() if v.get() == MACRO_ACTION_START
        )
        if start_count > 1:
            messagebox.showerror(
                tr("dialog.error"),
                tr("dialog.max_one_start"),
                parent=self,
            )
            return

        selection: MacroSelectionMap = {
            m.short_id(): cast(
                MacroAction, self.action_vars[m.short_id()].get()
            )
            for m in self.matches
        }

        for short_id, action in selection.items():
            if action == MACRO_ACTION_EDIT and short_id not in self.edits:
                match_opt = next(
                    (m for m in self.matches if m.short_id() == short_id), None
                )
                if match_opt is not None:
                    self.edits[short_id] = match_opt.raw_line

        self.result = MacroDialogResult(
            selection=selection, edits=dict(self.edits)
        )
        self.destroy()

    def _on_cancel(self) -> None:
        """Bricht den Dialog ab."""
        self.result = None
        self.destroy()

    def show(self) -> MacroDialogResult | None:
        """Zeigt den Dialog modal an und gibt das Ergebnis zurueck."""
        self.wait_window()
        return self.result
