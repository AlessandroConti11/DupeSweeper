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


class ResultsMixin:
    def _clear_results(self):
        self.groups = []
        self.tree.delete(*self.tree.get_children())
        self._clear_preview()
        self._update_buttons()

    def _after_apply(self):
        """Dopo lo spostamento restano in elenco solo i gruppi ignorati."""
        self.groups = [g for g in self.groups if g["skip"]]
        self.tree.delete(*self.tree.get_children())
        for n in range(len(self.groups)):
            self._draw_group(n)
        self._clear_preview()
        self._update_buttons()
        
    def _show_groups(self, groups):
        self.groups = [{"paths": g, "keep": g[0], "skip": False} for g in groups]
        self.tree.delete(*self.tree.get_children())
        if not self.groups:
            self.status_var.set(_("No duplicate files found."))
            self._update_buttons()
            return
        for n in range(len(self.groups)):
            self._draw_group(n)
        n_dups = sum(len(g["paths"]) - 1 for g in self.groups)
        saved = sum(file_size(g["paths"][0]) * (len(g["paths"]) - 1) for g in self.groups)
        self.status_var.set(self._summary_text())
        self._update_buttons()

    def _summary_text(self):
        active = [g for g in self.groups if not g["skip"]]
        n_skip = len(self.groups) - len(active)
        n_dups = sum(len(g["paths"]) - 1 for g in active)
        saved = sum(file_size(g["paths"][0]) * (len(g["paths"]) - 1) for g in active)
        text = _("{groups}, {dups} (≈ {saved} recoverable).").format(
            groups=ngettext("{n} group", "{n} groups", len(active)).format(n=len(active)),
            dups=ngettext("{n} duplicate file", "{n} duplicate files", n_dups).format(n=n_dups),
            saved=fmt_size(saved),
        )
        if n_skip:
            text += " " + ngettext("{n} group skipped.", "{n} groups skipped.", n_skip).format(n=n_skip)
        return text

    def _draw_group(self, n):
        g = self.groups[n]
        gid = f"g{n}"
        size = fmt_size(file_size(g["paths"][0]))
        group_text = ngettext("Group {n} — {count} identical file", "Group {n} — {count} identical files", len(g["paths"])).format(n=n + 1, count=len(g["paths"]))
        if g["skip"]:
            group_text = "⏭ " + group_text
        if self.tree.exists(gid):
            self.tree.item(gid, text=group_text, values=("", "", size))
            self.tree.delete(*self.tree.get_children(gid))
        else:
            self.tree.insert(
                "",
                "end",
                iid=gid,
                text=group_text,
                values=("", "", size),
                open=True,
                tags=("group",),
            )
        for i, p in enumerate(g["paths"]):
            keep = p == g["keep"]
            if g["skip"]:
                action, tag = _("SKIP"), "skip"
            else:
                action, tag = (_("KEEP"), "keep") if keep else (_("MOVE"), "move")
            self.tree.insert(
                gid, "end", iid=f"{gid}:{i}", text=p.name,
                values=(action, str(p.parent), size), tags=(tag,),
            )
    
    def on_double_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid or ":" not in iid or self.busy:
            return
        gid, idx = iid.split(":")
        self._set_keep(int(gid[1:]), int(idx))
    
    def _set_keep(self, n, i):
        g = self.groups[n]
        g["keep"] = g["paths"][i]
        g["skip"] = False          # scegliere il file da tenere reincludere il gruppo
        self._draw_group(n)
        self.tree.selection_set(f"g{n}:{i}")
        self.status_var.set(self._summary_text())
        self._update_buttons()

    def _group_index(self, iid):
        """Indice del gruppo di una riga ('g3' oppure 'g3:1'), o None."""
        if not iid or not iid.startswith("g"):
            return None
        try:
            n = int(iid[1:].split(":")[0])
        except ValueError:
            return None
        return n if n < len(self.groups) else None

    def _toggle_skip(self, n):
        g = self.groups[n]
        g["skip"] = not g["skip"]
        selected = self.tree.selection()
        self._draw_group(n)  # ricrea le righe dei file: la selezione va ripristinata
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])
        self.status_var.set(self._summary_text())
        self._update_buttons()

    def on_toggle_skip(self, _event=None):
        if self.busy:
            return "break"
        sel = self.tree.selection()
        n = self._group_index(sel[0]) if sel else None
        if n is not None:
            self._toggle_skip(n)
        return "break"  # evita il comportamento predefinito della barra spaziatrice

    def on_right_click(self, event):
        if self.busy:
            return
        iid = self.tree.identify_row(event.y)
        n = self._group_index(iid)
        if n is None:
            return
        self.tree.selection_set(iid)
        p = self.palette
        menu = tk.Menu(
            self, tearoff=0, bg=p["surface"], fg=p["fg"],
            activebackground=p["select_bg"], activeforeground=p["select_fg"],
        )
        label = _("Include group") if self.groups[n]["skip"] else _("Skip group")
        menu.add_command(label=label, command=lambda: self._toggle_skip(n))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()