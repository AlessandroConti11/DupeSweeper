import base64
import datetime
import gettext
import json
import locale
import math
import os
import queue
import re
import subprocess
import sys
import tarfile
import threading
import tkinter as tk
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont


ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
import dupe_sweeper_core as core

from dupe_sweeper_constants import IMAGE_EXTS, TK_NATIVE_IMAGE_EXTS, TEXT_EXTS, PDF_EXTS, OFFICE_EXTS, OLD_OFFICE_EXTS, ARCHIVE_EXTS, AUDIO_EXTS, VIDEO_EXTS, FILTER_PRESETS, PREVIEW_CHARS
from dupe_sweeper_paths import _app_base_dir, _resource_path
from dupe_sweeper_i18n import DOMAIN, SOURCE_LANGUAGE, _LANG_CODE_RE, _translation, _, ngettext, pgettext, N_, _locale_dirs, available_languages, _load_catalog, match_language, set_language, system_language_candidates, detect_system_language
from dupe_sweeper_utils import fmt_size, file_size
from dupe_sweeper_theme import THEMES, detect_system_theme, FONT_SCALE_MIN, FONT_SCALE_MAX, FONT_SCALE_STEP, NAMED_FONTS, clamp_font_scale, scaled_font_size
from dupe_sweeper_settings import DEFAULT_SETTINGS, _settings_path, load_settings, save_settings
from dupe_sweeper_previews import MissingDep, _iter_paragraphs, extract_docx, extract_pptx, _col_index, extract_xlsx, extract_pdf, extract_archive, _fmt_duration, extract_audio


class SettingsDialog(tk.Toplevel):
    def __init__(self, parent: "App"):
        super().__init__(parent)
        self.app = parent
        self.transient(parent)
        self.grab_set()
        self.resizable(True, True)
 
        self.focus_force()
        self.lift()
 
        self.lang_choice = tk.StringVar(value=self.app.settings["language"])
        self.theme_choice = tk.StringVar(value=self.app.settings["theme"])
        self.ignore_hidden_var = tk.BooleanVar(value=self.app.settings["ignore_hidden"])
        self.default_copy_var = tk.BooleanVar(value=self.app.settings["default_copy_keep"])
        self.dest_name_var = tk.StringVar(value=self.app.settings["ignore_dir_name"])
        self.excluded_items = list(self.app.settings["excluded_folders"])
        self.font_pct = self.app.font_pct        # valore mostrato (applicato dal vivo)
        self._orig_font_pct = self.app.font_pct  # valore da ripristinare se si chiude senza salvare
        self._saved = False
 
        self._build_ui()
        self._apply_theme()
 
        # Calcola la dimensione ideale e la imposta come minima e iniziale
        self.update_idletasks()
        req_w = max(self.winfo_reqwidth() + 24, 620)
        req_h = max(self.winfo_reqheight() + 24, 520)
        self.minsize(req_w, req_h)
 
        parent.update_idletasks()
        p_x = parent.winfo_rootx()
        p_y = parent.winfo_rooty()
        p_w = parent.winfo_width()
        p_h = parent.winfo_height()
        # Centrata perfettamente sopra la finestra principale (Consigliata)
        x = p_x + max(0, (p_w - req_w) // 2)
        y = p_y + max(0, (p_h - req_h) // 2)
 
        self.geometry(f"{req_w}x{req_h}+{x}+{y}")
 
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda event: self._close())
        self.bind("<Return>", lambda event: self._save())
        self.bind("<KP_Enter>", lambda event: self._save())
 
    def _close(self):
        """Chiude senza salvare: la dimensione del testo torna a quella di prima."""
        if not self._saved and self.app.font_pct != self._orig_font_pct:
            self.app.set_font_scale(self._orig_font_pct)
        self.destroy()
 
    def _fit_window(self):
        """Dopo un cambio di dimensione del testo, adegua la finestra al nuovo contenuto."""
        self.update_idletasks()
        req_w = min(max(self.winfo_reqwidth() + 24, 620), self.winfo_screenwidth() - 40)
        req_h = min(max(self.winfo_reqheight() + 24, 520), self.winfo_screenheight() - 80)
        self.minsize(req_w, req_h)
        self.geometry(f"{req_w}x{req_h}")  # cresce o si riduce insieme al testo
 
    def _change_font(self, delta):
        new_pct = clamp_font_scale(self.font_pct + delta)
        if new_pct == self.font_pct:
            return
        self.font_pct = new_pct
        self.app.set_font_scale(new_pct)  # anteprima dal vivo su tutta l'app
        self._update_font_controls()
        self._fit_window()
 
    def _update_font_controls(self):
        self.font_pct_label.configure(text=f"{self.font_pct}%")
        self.btn_font_down.configure(
            state="disabled" if self.font_pct <= FONT_SCALE_MIN else "normal"
        )
        self.btn_font_up.configure(
            state="disabled" if self.font_pct >= FONT_SCALE_MAX else "normal"
        )
 
    def _build_ui(self):
        self.title(_("Settings"))
 
        # 1. Footer posizionato prima, ancorato in basso alla finestra (non viene mai tagliato)
        footer = ttk.Frame(self, padding=(14, 0, 14, 14))
        footer.pack(side="bottom", fill="x")
        ttk.Button(
            footer,
            text=_("Restore Defaults"),
            command=self._restore_defaults,
        ).pack(side="left")
        ttk.Button(footer, text=_("Save"), command=self._save).pack(side="right")
        ttk.Button(footer, text=_("Close"), command=self._close).pack(
            side="right", padx=(0, 8)
        )
 
        # 2. Contenitore principale sopra al footer
        container = ttk.Frame(self, padding=(14, 14, 14, 10))
        container.pack(side="top", fill="both", expand=True)
 
        # --- Sezione Aspetto e lingua
        sec1 = ttk.LabelFrame(container, text=_("Appearance & language"), padding=10)
        sec1.pack(fill="x", pady=(0, 10))
        sec1.columnconfigure(1, weight=1)
 
        ttk.Label(sec1, text=_("Language:")).grid(row=0, column=0, sticky="w", pady=4)
        langs = available_languages()
        self._lang_keys = ["system"] + sorted(langs, key=lambda c: langs[c].lower())
        if self.lang_choice.get() not in self._lang_keys:  # lingua salvata ma non più installata
            self.lang_choice.set("system")
        lang_labels = [pgettext("language option", "System default")] + [langs[c] for c in self._lang_keys[1:]]
        self.lang_combo = ttk.Combobox(sec1, values=lang_labels, state="readonly")
        self.lang_combo.current(self._lang_keys.index(self.lang_choice.get()))
        self.lang_combo.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=4)
 
        ttk.Label(sec1, text=_("Theme:")).grid(row=1, column=0, sticky="w", pady=4)
        self._theme_keys = ["system", "light", "dark"]
        theme_labels = [pgettext("theme option", "System default"), _("Light"), _("Dark")]
        self.theme_combo = ttk.Combobox(sec1, values=theme_labels, state="readonly")
        self.theme_combo.current(self._theme_keys.index(self.theme_choice.get()))
        self.theme_combo.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=4)
 
        ttk.Label(sec1, text=_("Text size:")).grid(row=2, column=0, sticky="w", pady=4)
        size_row = ttk.Frame(sec1)
        size_row.grid(row=2, column=1, sticky="w", padx=(10, 0), pady=4)
        self.btn_font_down = ttk.Button(
            size_row, text="A−", width=4, command=lambda: self._change_font(-FONT_SCALE_STEP)
        )
        self.btn_font_down.pack(side="left")
        self.font_pct_label = ttk.Label(size_row, width=6, anchor="center")
        self.font_pct_label.pack(side="left", padx=6)
        self.btn_font_up = ttk.Button(
            size_row, text="A+", width=4, command=lambda: self._change_font(FONT_SCALE_STEP)
        )
        self.btn_font_up.pack(side="left")
        self._update_font_controls()
 
        # --- Sezione Scansione e destinazione
        sec2 = ttk.LabelFrame(container, text=_("Scan & destination"), padding=10)
        sec2.pack(fill="x", pady=(0, 10))
        sec2.columnconfigure(1, weight=1)
 
        ttk.Checkbutton(
            sec2, text=_("Ignore hidden and system files/folders (e.g. .DS_Store, Thumbs.db)"), variable=self.ignore_hidden_var
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=2)
 
        ttk.Checkbutton(
            sec2, text=_("Check “Also copy kept file” by default"), variable=self.default_copy_var
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=2)
 
        ttk.Label(sec2, text=_("Destination folder name:")).grid(
            row=2, column=0, sticky="w", pady=(6, 2)
        )
        ttk.Entry(sec2, textvariable=self.dest_name_var).grid(
            row=2, column=1, sticky="ew", padx=(10, 0), pady=(6, 2)
        )
 
        # --- Sezione Cartelle escluse
        sec3 = ttk.LabelFrame(container, text=_("Automatically excluded folders"), padding=10)
        sec3.pack(fill="both", expand=True)
        sec3.rowconfigure(1, weight=1)
        sec3.columnconfigure(0, weight=1)
 
        ttk.Label(sec3, text=_("You can add full paths or folder names (e.g. .git, node_modules)."), wraplength=540).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6)
        )
 
        list_frame = ttk.Frame(sec3)
        list_frame.grid(row=1, column=0, sticky="nsew")
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)
 
        self.excl_listbox = tk.Listbox(
            list_frame, height=5, selectmode="extended", relief="flat", bd=1
        )
        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.excl_listbox.yview)
        self.excl_listbox.configure(yscrollcommand=sb.set)
        self.excl_listbox.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        for item in self.excluded_items:
            self.excl_listbox.insert("end", item)
 
        side_btns = ttk.Frame(sec3)
        side_btns.grid(row=1, column=1, sticky="ns", padx=(8, 0))
        ttk.Button(side_btns, text=_("Add folder…"), command=self._add_folder).pack(
            fill="x", pady=(0, 6)
        )
        ttk.Button(side_btns, text=_("Remove selected"), command=self._remove_selected).pack(
            fill="x"
        )
 
    def _apply_theme(self):
        palette = self.app.palette
        self.configure(background=palette["bg"])
        self.excl_listbox.configure(
            background=palette["surface"],
            foreground=palette["fg"],
            selectbackground=palette["select_bg"],
            selectforeground=palette["select_fg"],
            highlightbackground=palette["border"],
            highlightcolor=palette["accent"],
        )
 
    def _add_folder(self):
        folder = filedialog.askdirectory(title=_("Choose a folder to exclude"), parent=self)
        if not folder:
            return
        norm = str(Path(folder).resolve())
        if norm not in self.excluded_items:
            self.excluded_items.append(norm)
            self.excl_listbox.insert("end", norm)
 
    def _remove_selected(self):
        sel = list(self.excl_listbox.curselection())
        for idx in reversed(sel):
            self.excl_listbox.delete(idx)
            del self.excluded_items[idx]
 
    def _restore_defaults(self):
        if not messagebox.askyesno(
            _("Settings"), _("Do you want to restore all settings to their default values?"), parent=self
        ):
            return
        self.lang_combo.current(self._lang_keys.index(DEFAULT_SETTINGS["language"]))
        self.theme_combo.current(self._theme_keys.index(DEFAULT_SETTINGS["theme"]))
        self.font_pct = DEFAULT_SETTINGS["font_scale"]
        self.app.set_font_scale(self.font_pct)
        self._update_font_controls()
        self._fit_window()
        self.ignore_hidden_var.set(DEFAULT_SETTINGS["ignore_hidden"])
        self.default_copy_var.set(DEFAULT_SETTINGS["default_copy_keep"])
        self.dest_name_var.set(DEFAULT_SETTINGS["ignore_dir_name"])
        self.excluded_items.clear()
        self.excl_listbox.delete(0, "end")
 
    def _save(self):
        raw_dest = self.dest_name_var.get().strip()
        sanitized_dest = core.sanitize_ignore_dir_name(raw_dest)
        if raw_dest and raw_dest != sanitized_dest:
            messagebox.showwarning(
                _("Settings"), _("Invalid folder name. “.ignore” will be used."), parent=self
            )
 
        new_settings = {
            "language": self._lang_keys[self.lang_combo.current()],
            "theme": self._theme_keys[self.theme_combo.current()],
            "excluded_folders": list(self.excluded_items),
            "ignore_hidden": bool(self.ignore_hidden_var.get()),
            "ignore_dir_name": sanitized_dest,
            "default_copy_keep": bool(self.default_copy_var.get()),
            "font_scale": self.font_pct,
        }
        self._saved = True
        self.app.apply_settings(new_settings)
        self.destroy()
