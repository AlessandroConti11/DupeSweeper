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
    
    def _show_groups(self, groups):
        self.groups = [{"paths": g, "keep": g[0]} for g in groups]
        self.tree.delete(*self.tree.get_children())
        if not self.groups:
            self.status_var.set(_("No duplicate files found."))
            self._update_buttons()
            return
        for n in range(len(self.groups)):
            self._draw_group(n)
        n_dups = sum(len(g["paths"]) - 1 for g in self.groups)
        saved = sum(file_size(g["paths"][0]) * (len(g["paths"]) - 1) for g in self.groups)
        self.status_var.set(
            _("{groups}, {dups} (≈ {saved} recoverable).").format(groups=ngettext("{n} group", "{n} groups", len(self.groups)).format(n=len(self.groups)), dups=ngettext("{n} duplicate file", "{n} duplicate files", n_dups).format(n=n_dups), saved=fmt_size(saved))
        )
        self._update_buttons()
    
    def _draw_group(self, n):
        g = self.groups[n]
        gid = f"g{n}"
        size = fmt_size(file_size(g["paths"][0]))
        group_text = ngettext("Group {n} — {count} identical file", "Group {n} — {count} identical files", len(g["paths"])).format(n=n + 1, count=len(g["paths"]))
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
            self.tree.insert(
                gid,
                "end",
                iid=f"{gid}:{i}",
                text=p.name,
                values=(
                    _("KEEP") if keep else _("MOVE"),
                    str(p.parent),
                    size,
                ),
                tags=("keep" if keep else "move",),
            )
    
    def on_double_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid or ":" not in iid or self.busy:
            return
        gid, idx = iid.split(":")
        self._set_keep(int(gid[1:]), int(idx))
    
    def _set_keep(self, n, i):
        self.groups[n]["keep"] = self.groups[n]["paths"][i]
        self._draw_group(n)
        self.tree.selection_set(f"g{n}:{i}")
    