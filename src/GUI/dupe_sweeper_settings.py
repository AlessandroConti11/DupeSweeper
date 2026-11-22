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

DEFAULT_SETTINGS = {
    "language": "system",          # "system" oppure il codice di una lingua disponibile (es. "it", "en")
    "theme": "system",             # "system" | "light" | "dark"
    "excluded_folders": [],        # lista di nomi cartella o percorsi completi
    "ignore_hidden": False,        # ignora file/cartelle nascosti o di sistema
    "ignore_dir_name": ".ignore",  # nome cartella destinazione duplicati
    "default_copy_keep": False,     # valore default spunta copia file tenuto
    "font_scale": 100,             # dimensione del testo in percentuale (70-200)
    "last_folder": "",
    "last_filter_key": "all",
    "custom_extensions": [],
}

def _settings_path() -> Path:
    primary = _app_base_dir() / "dedupe_settings.json"
    if primary.exists():
        return primary
    try:
        if os.access(_app_base_dir(), os.W_OK):
            return primary
    except OSError:
        pass
    cfg_dir = Path.home() / ".config" / "dedupe"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir / "dedupe_settings.json"
 
 
def load_settings() -> dict:
    data = dict(DEFAULT_SETTINGS)
    data["excluded_folders"] = list(DEFAULT_SETTINGS["excluded_folders"])
    data["custom_extensions"] = list(DEFAULT_SETTINGS["custom_extensions"])
    path = _settings_path()
    try:
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, default_val in DEFAULT_SETTINGS.items():
                    if k in raw and isinstance(raw[k], type(default_val)):
                        data[k] = raw[k]
    except Exception:  # noqa: BLE001
        pass
    if data["language"] != "system" and not _LANG_CODE_RE.fullmatch(data["language"]):
        data["language"] = "system"
    if data["theme"] not in {"system", "light", "dark"}:
        data["theme"] = "system"
    data["ignore_dir_name"] = core.sanitize_ignore_dir_name(data["ignore_dir_name"])
    data["font_scale"] = clamp_font_scale(data["font_scale"])
    return data
 
 
def save_settings(settings: dict) -> None:
    path = _settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
