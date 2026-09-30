"""Tkinter-Hauptfenster der SkipTo-Anwendung."""
from __future__ import annotations

import os
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Optional

from .gcode_scanner import MacroMatch, MacroScanner
from .i18n import available_languages, get_language, set_language, tr
from .skip_logic import SkipToLogic
from .type_defs import LogLevel, MacroEditMap, MacroSelectionMap, SkipMode
from .ui_dialogs import MacroSelectionDialog, MacroDialogResult
from .viewer_3d import open_3d_viewer, upload_to_klipper


class ToolTip:
    """Einfaches Tooltip-Widget, das bei Mouse-Enter/Leave mit Verzoegerung angezeigt wird."""

    _SHOW_DELAY: int = 500
    _HIDE_DELAY: int = 100

    def __init__(self, widget: tk.Misc, key: str) -> None:
        self.widget = widget
        self.key = key
        self.tipwindow: tk.Toplevel | None = None
        self._after_id: Optional[str] = None
        widget.bind("<Enter>", self._on_enter)
        widget.bind("<Leave>", self._on_leave)

    def _on_enter(self, _event: tk.Event | None = None) -> None:
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
        self._after_id = self.widget.after(self._SHOW_DELAY, self._show)

    def _on_leave(self, _event: tk.Event | None = None) -> None:
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
            self._after_id = None
        if self.tipwindow is not None:
            self._after_id = self.widget.after(self._HIDE_DELAY, self._hide)

    def _show(self) -> None:
        self._after_id = None
        if self.tipwindow is not None:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + 25
        self.tipwindow = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tw.bind("<Enter>", self._on_tooltip_enter)
        tw.bind("<Leave>", self._on_tooltip_leave)
        label = ttk.Label(
            tw, text=tr(self.key), justify=tk.LEFT,
            background="#ffffe0", relief=tk.SOLID, borderwidth=1,
            padding=(4, 2),
        )
        label.pack()

    def _on_tooltip_enter(self, _event: tk.Event | None = None) -> None:
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
            self._after_id = None

    def _on_tooltip_leave(self, _event: tk.Event | None = None) -> None:
        self._hide()

    def _hide(self) -> None:
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
            self._after_id = None
        if self.tipwindow is not None:
            tw = self.tipwindow
            tw.unbind("<Enter>")
            tw.unbind("<Leave>")
            tw.destroy()
            self.tipwindow = None


def create_tooltip(widget: tk.Misc, key: str) -> None:
    """Bindet einen Tooltip an ein Widget (ueber i18n-Schluessel)."""
    ToolTip(widget, key)


class SkipToApp(tk.Tk):  # pylint: disable=too-many-instance-attributes
    """Hauptanwendung fuer den SkipTo G-Code Modifier."""

    def __init__(self) -> None:
        super().__init__()
        self.title(tr("ui.window_title"))
        self.geometry("800x700")

        self.logic: SkipToLogic = SkipToLogic(logger_callback=self.log_message)

        # StringVars fuer dynamische Uebersetzung
        self._i18n_vars: dict[str, tk.StringVar] = {}

        # UI State
        self.filepath_var: tk.StringVar = tk.StringVar()
        self.stl_path_var: tk.StringVar = tk.StringVar()
        self.last_output_path: Optional[str] = None
        self.skip_mode_var: tk.StringVar = tk.StringVar(value="L")
        self.target_var: tk.StringVar = tk.StringVar(value="0")
        self.z_offset_var: tk.DoubleVar = tk.DoubleVar(
            value=float(str(self.logic.settings["z_offset"]))
        )
        self.z_homing_lift_var: tk.DoubleVar = tk.DoubleVar(
            value=float(str(self.logic.settings["z_homing_lift"]))
        )
        self.disable_z_homing_var: tk.BooleanVar = tk.BooleanVar(value=True)
        self.drop_to_bed_var: tk.BooleanVar = tk.BooleanVar(
            value=bool(self.logic.settings["drop_to_bed"])
        )
        self.suffix_var: tk.StringVar = tk.StringVar(
            value=str(self.logic.settings["appending_string"])
        )
        self.klipper_ip_var: tk.StringVar = tk.StringVar(value="")
        self.upload_only_var: tk.BooleanVar = tk.BooleanVar(value=False)
        self.upload_and_print_var: tk.BooleanVar = tk.BooleanVar(value=False)
        # Klipper-Makro-UI
        self.ask_macro_var: tk.BooleanVar = tk.BooleanVar(value=True)
        self._macro_whitelist_var: tk.StringVar = tk.StringVar(
            value=str(self.logic.settings["macro_whitelist"])
        )
        self._macro_blacklist_var: tk.StringVar = tk.StringVar(
            value=str(self.logic.settings["macro_blacklist"])
        )

        # Sprachauswahl
        self._lang_var: tk.StringVar = tk.StringVar(
            value=get_language()
        )

        # UI Components
        self.ignore_codes_text: scrolledtext.ScrolledText
        self.macro_whitelist_text: ttk.Entry
        self.macro_blacklist_text: ttk.Entry
        self.general_print_prep_text: scrolledtext.ScrolledText
        self.log_text: scrolledtext.ScrolledText
        self._notebook: ttk.Notebook
        self._i18n_labels: dict[str, tk.Misc] = {}

        self._setup_ui()

    def _sv(self, key: str) -> tk.StringVar:
        """Erstellt einen StringVar mit uebersetztem Wert und registriert ihn
        fuer dynamische Aktualisierung bei Sprachwechsel."""
        var = tk.StringVar(value=tr(key))
        self._i18n_vars[key] = var
        return var

    def _setup_ui(self) -> None:
        """Initialisiert die Benutzeroberflaeche."""
        style = ttk.Style(self)
        style.theme_use("clam")

        self._setup_main_tab()
        self._update_translations()

    def _setup_main_tab(self) -> None:
        """Konfiguriert das Hauptfenster mit skalierbarer vertikaler Aufteilung."""
        # Vertikales PanedWindow: Eingabesteuerelemente oben, Logs unten
        # (der Benutzer kann die Trennlinie per Drag verschieben)
        v_pane: tk.PanedWindow = tk.PanedWindow(self, orient=tk.VERTICAL)
        v_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        # Container fuer alle Eingabesteuerelemente
        control_frame = ttk.Frame(v_pane)
        v_pane.add(control_frame, minsize=280)

        # --- Dateiauswahl ---
        f_frame = ttk.Labelframe(
            control_frame, text=tr("ui.file_selection"), padding="3"
        )
        f_frame.pack(fill=tk.X, pady=3)
        self._i18n_labels["ui.file_selection"] = f_frame

        row1 = ttk.Frame(f_frame)
        row1.pack(fill=tk.X, pady=1)
        ttk.Label(row1, textvariable=self._sv("ui.gcode_label")).pack(side=tk.LEFT)
        gc_entry = ttk.Entry(row1, textvariable=self.filepath_var)
        gc_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=3)
        create_tooltip(gc_entry, "tooltip.gcode_path")
        gc_btn = ttk.Button(
            row1, textvariable=self._sv("ui.browse_gcode"), command=self.browse_file
        )
        gc_btn.pack(side=tk.LEFT)
        create_tooltip(gc_btn, "tooltip.browse_gcode")

        row2 = ttk.Frame(f_frame)
        row2.pack(fill=tk.X, pady=1)
        ttk.Label(row2, textvariable=self._sv("ui.stl_label")).pack(side=tk.LEFT)
        stl_entry = ttk.Entry(row2, textvariable=self.stl_path_var)
        stl_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=3)
        create_tooltip(stl_entry, "tooltip.stl_path")
        stl_btn = ttk.Button(
            row2, textvariable=self._sv("ui.browse_stl"), command=self.browse_stl
        )
        stl_btn.pack(side=tk.LEFT)
        create_tooltip(stl_btn, "tooltip.browse_stl")

        # --- Skip Konfiguration ---
        m_frame = ttk.Labelframe(
            control_frame, text=tr("ui.skip_config"), padding="3"
        )
        m_frame.pack(fill=tk.X, pady=3)
        self._i18n_labels["ui.skip_config"] = m_frame

        layer_rb = ttk.Radiobutton(
            m_frame, textvariable=self._sv("ui.layer_mode"),
            variable=self.skip_mode_var, value="L",
        )
        layer_rb.grid(row=0, column=0, sticky=tk.W, padx=5)
        create_tooltip(layer_rb, "tooltip.skip_layer")
        zh_rb = ttk.Radiobutton(
            m_frame, textvariable=self._sv("ui.z_mode"),
            variable=self.skip_mode_var, value="Z",
        )
        zh_rb.grid(row=0, column=1, sticky=tk.W, padx=5)
        create_tooltip(zh_rb, "tooltip.skip_z")
        ttk.Label(m_frame, textvariable=self._sv("ui.target_label")).grid(
            row=0, column=2, sticky=tk.E, padx=5
        )
        target_entry = ttk.Entry(m_frame, textvariable=self.target_var, width=10)
        target_entry.grid(row=0, column=3, sticky=tk.W)
        create_tooltip(target_entry, "tooltip.target_value")

        # --- Einstellungen (Notebook fuer kompakte Darstellung) ---
        self._notebook = ttk.Notebook(control_frame)
        self._notebook.pack(fill=tk.X, pady=3)

        # Tab: Grundeinstellungen
        basic_tab = ttk.Frame(self._notebook, padding="5")
        self._notebook.add(basic_tab, text=tr("ui.basic_tab"))

        ttk.Label(basic_tab, textvariable=self._sv("ui.z_offset_label")).grid(
            row=0, column=0, sticky=tk.W, padx=5, pady=2
        )
        z_offset_entry = ttk.Entry(
            basic_tab, textvariable=self.z_offset_var, width=10
        )
        z_offset_entry.grid(row=0, column=1, sticky=tk.W, pady=2)
        create_tooltip(z_offset_entry, "tooltip.z_offset")

        disable_z_cb = ttk.Checkbutton(
            basic_tab, textvariable=self._sv("ui.disable_z_homing"),
            variable=self.disable_z_homing_var,
        )
        disable_z_cb.grid(row=1, column=0, sticky=tk.W, padx=5, pady=2)
        create_tooltip(disable_z_cb, "tooltip.disable_z_homing")

        ttk.Label(basic_tab, textvariable=self._sv("ui.z_homing_lift_label")).grid(
            row=1, column=1, sticky=tk.W, padx=5, pady=2
        )
        z_lift_entry = ttk.Entry(
            basic_tab, textvariable=self.z_homing_lift_var, width=8
        )
        z_lift_entry.grid(row=1, column=2, sticky=tk.W, pady=2)
        create_tooltip(z_lift_entry, "tooltip.z_homing_lift")

        drop_cb = ttk.Checkbutton(
            basic_tab, textvariable=self._sv("ui.drop_to_bed"),
            variable=self.drop_to_bed_var,
        )
        drop_cb.grid(row=1, column=3, sticky=tk.W, padx=5, pady=2)
        create_tooltip(drop_cb, "tooltip.drop_to_bed")

        # Allgemeine Druckvorbereitung (Label oben links + Textfeld darunter)
        # Suffix Muster wird rechts neben das Textfeld platziert
        ttk.Label(
            basic_tab, textvariable=self._sv("ui.general_print_prep_label")
        ).grid(row=2, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)

        self.general_print_prep_text = scrolledtext.ScrolledText(
            basic_tab, height=3, width=45
        )
        self.general_print_prep_text.grid(
            row=3, column=0, columnspan=3, sticky=tk.W, pady=2
        )
        self.general_print_prep_text.insert(
            tk.END, str(self.logic.settings["general_print_prep"])
        )
        create_tooltip(
            self.general_print_prep_text, "tooltip.general_print_prep"
        )

        # Suffix Muster rechts neben dem Allgemeinen-Druckvorbereitung-Textfeld
        suffix_f = ttk.Frame(basic_tab)
        suffix_f.grid(row=3, column=3, sticky=tk.NW, padx=5, pady=2)
        ttk.Label(
            suffix_f, textvariable=self._sv("ui.suffix_label")
        ).pack(side=tk.TOP, anchor=tk.W)
        suffix_entry = ttk.Entry(
            suffix_f, textvariable=self.suffix_var, width=25
        )
        suffix_entry.pack(side=tk.TOP, fill=tk.X)
        create_tooltip(suffix_entry, "tooltip.suffix_pattern")

        # Tab: Erweitert
        adv_tab = ttk.Frame(self._notebook, padding="5")
        self._notebook.add(adv_tab, text=tr("ui.advanced_tab"))

        ttk.Label(adv_tab, textvariable=self._sv("ui.ignore_init_label")).grid(
            row=0, column=0, sticky=tk.NW, padx=5, pady=2
        )
        self.ignore_codes_text = scrolledtext.ScrolledText(
            adv_tab, height=3, width=45
        )
        self.ignore_codes_text.grid(row=0, column=1, sticky=tk.W, pady=2)
        self.ignore_codes_text.insert(
            tk.END, str(self.logic.settings["ignore_init_gcodes"])
        )
        create_tooltip(self.ignore_codes_text, "tooltip.ignore_init")

        ask_macro_cb = ttk.Checkbutton(
            adv_tab, textvariable=self._sv("ui.ask_macro"),
            variable=self.ask_macro_var,
        )
        ask_macro_cb.grid(
            row=1, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2
        )
        create_tooltip(ask_macro_cb, "tooltip.ask_macro")

        ttk.Label(adv_tab, textvariable=self._sv("ui.whitelist_label")).grid(
            row=2, column=0, sticky=tk.W, padx=5, pady=2
        )
        self.macro_whitelist_text = ttk.Entry(
            adv_tab, textvariable=self._macro_whitelist_var, width=45
        )
        self.macro_whitelist_text.grid(row=2, column=1, sticky=tk.W, pady=2)
        self._macro_whitelist_var.set(
            str(self.logic.settings["macro_whitelist"])
        )
        create_tooltip(self.macro_whitelist_text, "tooltip.macro_whitelist")

        ttk.Label(adv_tab, textvariable=self._sv("ui.blacklist_label")).grid(
            row=3, column=0, sticky=tk.W, padx=5, pady=2
        )
        self.macro_blacklist_text = ttk.Entry(
            adv_tab, textvariable=self._macro_blacklist_var, width=45
        )
        self.macro_blacklist_text.grid(row=3, column=1, sticky=tk.W, pady=2)
        self._macro_blacklist_var.set(
            str(self.logic.settings["macro_blacklist"])
        )
        create_tooltip(self.macro_blacklist_text, "tooltip.macro_blacklist")

        tip_label = ttk.Label(
            adv_tab, textvariable=self._sv("ui.macro_tip"),
            font=("", 8, "italic"), foreground="#666",
        )
        tip_label.grid(
            row=4, column=0, columnspan=2, sticky=tk.W, padx=5, pady=(2, 0)
        )

        # --- Klipper Upload ---
        k_frame = ttk.Labelframe(
            control_frame, text=tr("ui.klipper_integration"), padding="3"
        )
        k_frame.pack(fill=tk.X, pady=3)
        self._i18n_labels["ui.klipper_integration"] = k_frame

        ttk.Label(k_frame, textvariable=self._sv("ui.klipper_ip_label")).grid(
            row=0, column=0, sticky=tk.W, padx=5, pady=2
        )
        ip_entry = ttk.Entry(
            k_frame, textvariable=self.klipper_ip_var, width=20
        )
        ip_entry.grid(row=0, column=1, sticky=tk.W, padx=5, pady=2)
        create_tooltip(ip_entry, "tooltip.klipper_ip")

        upload_cb = ttk.Checkbutton(
            k_frame, textvariable=self._sv("ui.upload_only"),
            variable=self.upload_only_var,
            command=lambda: self._toggle_klipper_opts("upload"),
        )
        upload_cb.grid(row=0, column=2, sticky=tk.W, padx=5, pady=2)
        create_tooltip(upload_cb, "tooltip.upload_only")

        upload_print_cb = ttk.Checkbutton(
            k_frame, textvariable=self._sv("ui.upload_and_print"),
            variable=self.upload_and_print_var,
            command=lambda: self._toggle_klipper_opts("print"),
        )
        upload_print_cb.grid(row=0, column=3, sticky=tk.W, padx=5, pady=2)
        create_tooltip(upload_print_cb, "tooltip.upload_and_print")

        # Action Button
        process_btn = ttk.Button(
            control_frame, textvariable=self._sv("ui.process_button"),
            command=self.start_processing,
        )
        process_btn.pack(fill=tk.X, pady=5, ipady=3)
        create_tooltip(process_btn, "tooltip.process_button")

        # Attribution Footer
        footer = ttk.Frame(control_frame)
        footer.pack(fill=tk.X, side=tk.BOTTOM, pady=3)
        ttk.Label(footer, textvariable=self._sv("ui.credits")).pack(side=tk.LEFT)
        link = ttk.Label(footer, text="AWE-SOURCE", foreground="blue", cursor="hand2")
        link.pack(side=tk.LEFT)
        link.bind("<Button-1>", lambda _e: webbrowser.open(
            "https://github.com/awe-source/OctoPrint-SkipTo"
        ))
        ttk.Label(footer, textvariable=self._sv("ui.credits_thanks")).pack(side=tk.LEFT)

        # Sprachauswahl
        ttk.Label(
            footer, textvariable=self._sv("ui.language")
        ).pack(side=tk.LEFT, padx=(15, 3))
        lang_combo = ttk.Combobox(
            footer, textvariable=self._lang_var,
            values=available_languages(), state="readonly", width=12,
        )
        lang_combo.pack(side=tk.LEFT, padx=3)
        lang_combo.bind("<<ComboboxSelected>>", self._on_language_change)
        create_tooltip(lang_combo, "tooltip.language")

        # Logs & Actions (im PanedWindow, resize-fähig)
        l_frame = ttk.Labelframe(
            v_pane, text=tr("ui.logs_title"), padding="3"
        )
        v_pane.add(l_frame, minsize=150, stretch="always")
        self._i18n_labels["ui.logs_title"] = l_frame

        btn_row = ttk.Frame(l_frame)
        btn_row.pack(fill=tk.X, pady=2)

        preview_orig_btn = ttk.Button(
            btn_row, textvariable=self._sv("ui.preview_original"),
            command=self.open_3d_viewer,
        )
        preview_orig_btn.pack(side=tk.LEFT, padx=3)

        preview_result_btn = ttk.Button(
            btn_row, textvariable=self._sv("ui.preview_result"),
            command=self.open_output_preview,
        )
        preview_result_btn.pack(side=tk.LEFT, padx=3)

        self.log_text = scrolledtext.ScrolledText(
            l_frame, state="disabled", height=8
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)

        # PanedWindow-Gewicht fuer resize-faehige Log-Area
        v_pane.paneconfigure(control_frame, stretch="always")
        v_pane.paneconfigure(l_frame, minsize=120)

    def _update_translations(self) -> None:
        """Aktualisiert alle UI-Texte nach Sprachwechsel."""
        for key, var in self._i18n_vars.items():
            var.set(tr(key))
        # Labelframe-Titel aktualisieren (keine textvariable-Unterstuetzung in ttk)
        for key, widget in self._i18n_labels.items():
            widget.config(text=tr(key))  # type: ignore[union-attr]
        # Notebook-Tab-Titel aktualisieren
        self._notebook.tab(0, text=tr("ui.basic_tab"))
        self._notebook.tab(1, text=tr("ui.advanced_tab"))
        # Fenstertitel
        self.title(tr("ui.window_title"))

    def _on_language_change(self, _event: tk.Event | None = None) -> None:
        """Wechsel die Sprache und aktualisiert die UI."""
        new_lang: str = self._lang_var.get()
        set_language(new_lang)
        self._update_translations()

    def _toggle_klipper_opts(self, source: str) -> None:
        """Stellt sicher, dass nur eine Klipper-Option aktiv ist."""
        if source == "upload" and self.upload_only_var.get():
            self.upload_and_print_var.set(False)
        elif source == "print" and self.upload_and_print_var.get():
            self.upload_only_var.set(False)

    def open_3d_viewer(self) -> None:
        """Oeffnet die 3D-Vorschau fuer die Originaldatei."""
        gcode_path: Optional[str] = self.filepath_var.get() or None
        stl_path: Optional[str] = self.stl_path_var.get() or None
        open_3d_viewer(gcode_path, stl_path, self.log_message)

    def open_output_preview(self) -> None:
        """Oeffnet die 3D-Vorschau fuer die zuletzt generierte Datei."""
        if not self.last_output_path or not os.path.exists(self.last_output_path):
            messagebox.showinfo(
                tr("msg.info"),
                tr("dialog.no_output"),
            )
            return
        open_3d_viewer(self.last_output_path, None, self.log_message)

    def browse_stl(self) -> None:
        """Oeffnet einen Dateidialog zur Auswahl einer STL-Datei."""
        fn = filedialog.askopenfilename(
            filetypes=[
                (tr("dialog.filetypes.stl_name"), "*.stl"),
                (tr("dialog.filetypes.all_name"), "*.*"),
            ]
        )
        if fn:
            self.stl_path_var.set(fn)

    def browse_file(self) -> None:
        """Oeffnet einen Dateidialog zur Auswahl einer G-Code Datei."""
        fn = filedialog.askopenfilename(
            filetypes=[
                (tr("dialog.filetypes.gcode_name"), "*.gcode;*.gco"),
                (tr("dialog.filetypes.all_name"), "*.*"),
            ]
        )
        if fn:
            self.filepath_var.set(fn)

    def log_message(
        self, message: str, level: LogLevel = "info"  # pylint: disable=unused-argument
    ) -> None:
        """Fuegt eine Nachricht zum Log-Fenster hinzu.

        Args:
            message: Die anzuzeigende Nachricht (bereits mit Level-Prefix,
                wenn von externem Logger-Adapter aufgerufen).
            level: Log-Level ("info" / "warning" / "error" / "debug").
                Wird hier nicht ausgewertet (Tk-Log-Fenster ohne Filter), ist
                aber Teil der LoggerCallback-Signatur und wird von externen
                Callern mitgegeben.
        """
        self.log_text.config(state="normal")
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state="disabled")
        self.update_idletasks()

    def start_processing(self) -> None:
        """Startet die G-Code Verarbeitung."""
        filepath: str = self.filepath_var.get()
        if not filepath or not os.path.exists(filepath):
            messagebox.showerror(tr("msg.error"), tr("msg.select_valid_file"))
            return

        target_str: str = self.target_var.get()
        if not target_str:
            messagebox.showerror(tr("msg.error"), tr("msg.enter_target_value"))
            return

        self.logic.settings["z_offset"] = self.z_offset_var.get()
        self.logic.settings["z_homing_lift"] = self.z_homing_lift_var.get()
        self.logic.settings["disable_z_homing"] = self.disable_z_homing_var.get()
        self.logic.settings["drop_to_bed"] = self.drop_to_bed_var.get()
        self.logic.settings["ignore_init_gcodes"] = \
            self.ignore_codes_text.get("1.0", tk.END).strip()
        self.logic.settings["appending_string"] = self.suffix_var.get()
        self.logic.settings["macro_whitelist"] = self._macro_whitelist_var.get()
        self.logic.settings["macro_blacklist"] = self._macro_blacklist_var.get()
        self.logic.settings["general_print_prep"] = self.general_print_prep_text.get(
            "1.0", tk.END
        ).strip()

        macro_selection: MacroSelectionMap | None = None
        macro_edits: MacroEditMap | None = None
        try:
            matches: list[MacroMatch] = MacroScanner.scan_file(
                filepath,
                extra_whitelist=self.logic.parse_name_list(
                    str(self.logic.settings.get("macro_whitelist", ""))
                ),
                extra_blacklist=self.logic.parse_name_list(
                    str(self.logic.settings.get("macro_blacklist", ""))
                ),
            )
            if matches and self.ask_macro_var.get():
                self.log_message(
                    tr("msg.macros_found").format(count=len(matches))
                )
                dlg = MacroSelectionDialog(self, matches, filepath)
                dialog_result = dlg.show()
                if dialog_result is None:
                    self.log_message(
                        tr("msg.processing_aborted"), "warning"
                    )
                    return
                macro_selection = dialog_result.selection
                macro_edits = dialog_result.edits
                edit_names = [
                    f"{m.name}({m.short_id()})="
                    f"{macro_selection.get(m.short_id(), 'keep')}"
                    for m in matches
                ]
                self.log_message(
                    tr("msg.macro_selection").format(
                        selections=", ".join(edit_names)
                    )
                )
        except (OSError, IOError) as exc:
            self.log_message(
                tr("msg.macro_scan_error").format(error=exc), "error"
            )
            messagebox.showerror(
                tr("msg.error"),
                tr("msg.file_not_readable").format(error=exc),
            )
            return

        threading.Thread(
            target=self._process_thread,
            args=(filepath, target_str, macro_selection, macro_edits),
            daemon=True,
        ).start()

    def _process_thread(
        self,
        filepath: str,
        target_str: str,
        macro_selection: MacroSelectionMap | None = None,
        macro_edits: MacroEditMap | None = None,
    ) -> None:
        """Hintergrund-Thread fuer die G-Code Verarbeitung."""
        self.log_message(tr("msg.processing_started"))
        skip_mode: SkipMode = self.skip_mode_var.get()  # type: ignore[assignment]
        disable_z_homing: bool = self.disable_z_homing_var.get()
        drop_to_bed: bool = self.drop_to_bed_var.get()

        result_path: Optional[str] = self.logic.process(
            filepath,
            skip_mode,
            target_str,
            disable_z_homing=disable_z_homing,
            drop_to_bed=drop_to_bed,
            macro_selection=macro_selection,
            macro_edits=macro_edits,
        )

        if result_path:
            self.last_output_path = result_path
            self.log_message(tr("msg.processing_success"))

            if self.upload_only_var.get() or self.upload_and_print_var.get():
                upload_to_klipper(
                    result_path,
                    self.klipper_ip_var.get(),
                    self.upload_and_print_var.get(),
                    self.log_message,
                )

            msg = tr("msg.file_processed").format(output=result_path)
            messagebox.showinfo(tr("msg.success"), msg)
        else:
            self.log_message(tr("msg.processing_failed_log"), "error")
            messagebox.showerror(
                tr("msg.error"), tr("msg.processing_failed_msg")
            )

