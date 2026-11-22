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
from dupe_sweeper_settings_dialog import SettingsDialog


class AppearanceMixin:
# ------------------------------------------------------------ i18n & tema
    def _resolve_language(self) -> str:
        choice = self.settings.get("language", "system")
        langs = available_languages()
        return detect_system_language(langs) if choice == "system" else match_language(choice, langs)
    
    def _resolve_theme(self) -> str:
        choice = self.settings.get("theme", "system")
        return detect_system_theme() if choice == "system" else choice
    
    def _filter_display_items(self):
        return [
            ("all", _("All files")),
            ("pdf", _("PDF")),
            ("images", _("Images")),
            ("office", _("Office documents")),
            ("text", _("Text & code")),
            ("audio", _("Audio")),
            ("video", _("Video")),
            ("archives", _("Archives")),
            ("custom", _("Custom")),
        ]
    
    # ------------------------------------------------------ dimensione del testo
    def _init_fonts(self):
        """Memorizza le dimensioni di sistema dei font e applica la scala salvata."""
        self._base_font_sizes = {}
        for name in NAMED_FONTS:
            try:
                self._base_font_sizes[name] = int(tkfont.nametofont(name).cget("size"))
            except tk.TclError:
                pass  # font non presente su questa piattaforma
        self.font_pct = clamp_font_scale(self.settings.get("font_scale", 100))
    
        # Font in grassetto usati per i titoli dei gruppi e dell'anteprima.
        self.font_bold = tkfont.nametofont("TkDefaultFont").copy()
        self.font_bold.configure(weight="bold")
        self.font_title = tkfont.nametofont("TkDefaultFont").copy()
        self.font_title.configure(weight="bold")
        self._apply_font_sizes()
    
    def _apply_font_sizes(self):
        for name, base in self._base_font_sizes.items():
            tkfont.nametofont(name).configure(size=scaled_font_size(base, self.font_pct))
        # Grassetti: 9 pt per i titoli dei gruppi e 10 pt per l'anteprima a 100%, poi in scala.
        self.font_bold.configure(size=scaled_font_size(9, self.font_pct))
        self.font_title.configure(size=scaled_font_size(10, self.font_pct))
    
    def _apply_font_layout(self, ratio=None):
        """Adegua gli elementi che non seguono da soli la dimensione del font."""
        # Altezza righe: 20 px a 100% (predefinito di Tk), in scala, mai meno del testo + 2 px.
        linespace = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        scale = self.font_pct / 100
        self.style.configure("Treeview", rowheight=max(round(20 * scale), linespace + 2))
        # Checkbox, frecce e scrollbar del tema "clam" hanno dimensioni fisse (10 e 14 px a 100%).
        self.style.configure("TCheckbutton", indicatorsize=max(8, round(10 * scale)))
        self.style.configure("TScrollbar", arrowsize=max(10, round(14 * scale)))
        self.style.configure("TCombobox", arrowsize=max(10, round(14 * scale)))
        if ratio and abs(ratio - 1) > 1e-9:
            for col in ("#0", "azione", "percorso", "dim"):
                width = int(self.tree.column(col, "width"))
                self.tree.column(col, width=max(40, int(width * ratio)))
        self._update_window_limits()
        self.update_idletasks()
        self._update_pv_wrap(self.pv_box_frame.winfo_width())
        self._layout_pv_buttons()
    
    def _update_window_limits(self):
        scale = self.font_pct / 100
        min_w = min(int(960 * scale), self.winfo_screenwidth() - 40)
        min_h = min(int(540 * scale), self.winfo_screenheight() - 80)
        self.minsize(min_w, min_h)
        if self.winfo_ismapped():  # allarga la finestra se è diventata troppo piccola
            self.update_idletasks()
            w, h = self.winfo_width(), self.winfo_height()
            if w < min_w or h < min_h:
                self.geometry(f"{max(w, min_w)}x{max(h, min_h)}")
    
    def set_font_scale(self, pct):
        """Applica subito la nuova dimensione del testo (senza salvarla)."""
        pct = clamp_font_scale(pct)
        if pct == self.font_pct:
            return
        ratio = pct / self.font_pct
        self.font_pct = pct
        self._apply_font_sizes()
        self._apply_font_layout(ratio)
    
    def _layout_pv_buttons(self, _event=None):
        """Affianca i pulsanti dell'anteprima; se non c'è spazio li impila uno sotto l'altro."""
        buttons = (self.btn_keep, self.btn_open, self.btn_folder)
        avail = self.pv_btns_frame.winfo_width()
        need = sum(b.winfo_reqwidth() for b in buttons) + 6 * (len(buttons) - 1)
        stacked = avail > 1 and avail < need
        if stacked == self._pv_btns_stacked:
            return
        self._pv_btns_stacked = stacked
        for i, b in enumerate(buttons):
            b.grid_forget()
            if stacked:
                b.grid(row=i, column=0, sticky="ew", pady=(0 if i == 0 else 4, 0))
            else:
                b.grid(row=0, column=i, padx=(0, 6))
        self.pv_btns_frame.columnconfigure(0, weight=1 if stacked else 0)
    
    def _update_pv_wrap(self, panel_width):
        """A capo dei testi dell'anteprima: 400/380 px a 100% (in scala), ma mai oltre il pannello."""
        scale = self.font_pct / 100
        fit = max(160, panel_width - 30) if panel_width > 1 else 10**6
        self.pv_title.configure(wraplength=min(fit, int(400 * scale)))
        self.pv_info.configure(wraplength=min(fit, int(400 * scale)))
        self.pv_note.configure(wraplength=min(fit, int(380 * scale)))
    
    def _on_pv_configure(self, event):
        self._update_pv_wrap(event.width)
    
    def _on_filter_detail_configure(self, event):
        self.filter_detail_label.configure(wraplength=max(200, event.width - 8))
    
    def _apply_theme(self):
        self.theme_name = self._resolve_theme()
        p = self.palette = THEMES[self.theme_name]
    
        self.configure(background=p["bg"])
        self.option_add("*TCombobox*Listbox.background", p["surface"])
        self.option_add("*TCombobox*Listbox.foreground", p["fg"])
        self.option_add("*TCombobox*Listbox.selectBackground", p["select_bg"])
        self.option_add("*TCombobox*Listbox.selectForeground", p["select_fg"])
    
        self.style.configure(".", background=p["bg"], foreground=p["fg"], bordercolor=p["border"])
        self.style.configure("TFrame", background=p["bg"])
        self.style.configure("TLabel", background=p["bg"], foreground=p["fg"])
        self.style.configure("Muted.TLabel", background=p["bg"], foreground=p["muted"])
        self.style.configure("TLabelframe", background=p["bg"], bordercolor=p["border"])
        self.style.configure("TLabelframe.Label", background=p["bg"], foreground=p["fg"])
        self.style.configure(
            "TButton",
            background=p["btn_bg"],
            foreground=p["fg"],
            bordercolor=p["border"],
            padding=(8, 4),
        )
        self.style.map(
            "TButton",
            background=[("active", p["btn_active"]), ("disabled", p["bg"])],
            foreground=[("disabled", p["muted"])],
        )
        self.style.configure(
            "TEntry",
            fieldbackground=p["surface"],
            foreground=p["fg"],
            insertcolor=p["fg"],
            bordercolor=p["border"],
        )
        self.style.configure(
            "TCombobox",
            fieldbackground=p["surface"],
            background=p["btn_bg"],
            foreground=p["fg"],
            arrowcolor=p["fg"],
            bordercolor=p["border"],
        )
        self.style.map(
            "TCombobox",
            fieldbackground=[("readonly", p["surface"])],
            foreground=[("readonly", p["fg"])],
            selectbackground=[("readonly", p["surface"])],
            selectforeground=[("readonly", p["fg"])],
        )
        self.style.configure("TCheckbutton", background=p["bg"], foreground=p["fg"])
        self.style.map("TCheckbutton", background=[("active", p["bg"])])
        self.style.configure("TPanedwindow", background=p["bg"])
        self.style.configure("Sash", sashthick=5, background=p["border"])
        self.style.configure(
            "TProgressbar", background=p["accent"], troughcolor=p["surface"], bordercolor=p["border"]
        )
        self.style.configure(
            "Treeview",
            background=p["surface"],
            fieldbackground=p["surface"],
            foreground=p["fg"],
            bordercolor=p["border"],
        )
        self.style.map(
            "Treeview",
            background=[("selected", p["select_bg"])],
            foreground=[("selected", p["select_fg"])],
        )
        self.style.configure(
            "Treeview.Heading",
            background=p["btn_bg"],
            foreground=p["fg"],
            bordercolor=p["border"],
        )
        self.style.map("Treeview.Heading", background=[("active", p["btn_active"])])
    
        self.tree.tag_configure("keep", foreground=p["keep"])
        self.tree.tag_configure("move", foreground=p["move"])
        self.pv_text.configure(
            background=p["surface_alt"],
            foreground=p["fg"],
            insertbackground=p["fg"],
            selectbackground=p["select_bg"],
            selectforeground=p["select_fg"],
        )
    
    def apply_settings(self, updated: dict):
        old_copy_default = self.settings.get("default_copy_keep", True)
        self.settings.update(updated)
        self.lang = set_language(self._resolve_language())
        self._apply_theme()
        self.set_font_scale(self.settings.get("font_scale", 100))
        if self.copy_keep_var.get() == old_copy_default:
            self.copy_keep_var.set(self.settings["default_copy_keep"])
        self._refresh_texts()
        self._persist_state()
    
    def _persist_state(self):
        self.settings["last_folder"] = self.folder_var.get().strip()
        self.settings["last_filter_key"] = self.current_filter_key
        self.settings["custom_extensions"] = sorted(self.custom_extensions)
        save_settings(self.settings)
    
    def _refresh_texts(self):
        dest = self.settings["ignore_dir_name"]
        self.title(_("Dedupe - duplicate files"))
        self.lbl_folder.configure(text=_("Folder:"))
        self.btn_browse.configure(text=_("Browse…"))
        self.btn_scan.configure(text=_("Find duplicates"))
        self.btn_settings.configure(text=_("Settings…"))
        self.lbl_file_types.configure(text=_("File types:"))
        self.btn_custom_filter.configure(text=_("Extensions…"))
        self.lbl_hint.configure(text=_("Click a file to preview; double-click (or “Keep this file”) to mark it as the one to keep."))
    
        self.tree.heading("#0", text=_("File"))
        self.tree.heading("azione", text=_("Action"))
        self.tree.heading("percorso", text=_("Folder"))
        self.tree.heading("dim", text=_("Size"))
    
        self.pv_box_frame.configure(text=_("Preview"))
        self.btn_keep.configure(text=_("Keep this file"))
        self.btn_open.configure(text=_("Open"))
        self.btn_folder.configure(text=_("Show in folder"))
    
        self.chk_copy_keep.configure(text=_("Also copy kept file to {dest}").format(dest=dest))
        self.btn_cancel.configure(text=_("Cancel"))
        self.btn_apply.configure(text=_("Apply (move to {dest})").format(dest=dest))
    
        self._sync_filter_ui()
    
        if self.groups:
            for n in range(len(self.groups)):
                self._draw_group(n)
            n_dups = sum(len(g["paths"]) - 1 for g in self.groups)
            saved = sum(file_size(g["paths"][0]) * (len(g["paths"]) - 1) for g in self.groups)
            self.status_var.set(
                _("{groups}, {dups} (≈ {saved} recoverable).").format(groups=ngettext("{n} group", "{n} groups", len(self.groups)).format(n=len(self.groups)), dups=ngettext("{n} duplicate file", "{n} duplicate files", n_dups).format(n=n_dups), saved=fmt_size(saved))
            )
        elif not self.busy:
            self.status_var.set(_("Choose a folder and click “Find duplicates”."))
    
        if self._pv_path is None:
            self._clear_preview()
        else:
            self._show_preview(self._pv_path)
    