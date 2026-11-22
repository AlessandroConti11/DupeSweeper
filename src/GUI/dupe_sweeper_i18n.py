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

from dupe_sweeper_paths import _app_base_dir, _resource_path


# I testi del codice sono in inglese (msgid); le traduzioni stanno in
#   locale/<codice>/LC_MESSAGES/dupe_sweeper.mo   (generato da dupe_sweeper.po)
# Per aggiungere una lingua basta una nuova cartella <codice>: vedi locale/README.md.
DOMAIN = "dupe_sweeper"
SOURCE_LANGUAGE = "en"
_LANG_CODE_RE = re.compile(r"[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?")
 
_translation: gettext.NullTranslations = gettext.NullTranslations()


def _(message: str) -> str:
    return _translation.gettext(message)
 
 
def ngettext(singular: str, plural: str, n: int) -> str:
    return _translation.ngettext(singular, plural, n)
 
 
def pgettext(context: str, message: str) -> str:
    return _translation.pgettext(context, message)
 
 
def N_(message: str) -> str:
    """Segna un testo da tradurre senza tradurlo subito (la traduzione avviene all'uso)."""
    return message

def _locale_dirs() -> list:
    """Cartelle 'locale' da cui leggere le lingue. Le ultime hanno la precedenza:
    quella accanto all'eseguibile/script permette di aggiungere o correggere lingue
    senza ricompilare."""
    dirs = []
    bundled = getattr(sys, "_MEIPASS", None)  # cartella dei dati incorporati da PyInstaller
    if bundled:
        dirs.append(Path(bundled) / "locale")
    dirs.append(_app_base_dir() / "locale")
    return dirs
 
 
def available_languages() -> dict:
    """{codice: nome nella propria lingua}. L'inglese (testi del codice) c'è sempre."""
    langs = {SOURCE_LANGUAGE: "English"}
    for base in _locale_dirs():
        try:
            entries = sorted(base.iterdir())
        except OSError:
            continue
        for d in entries:
            mo = d / "LC_MESSAGES" / (DOMAIN + ".mo")
            if not mo.is_file() or d.name == SOURCE_LANGUAGE:
                continue
            try:
                with mo.open("rb") as fh:
                    tr = gettext.GNUTranslations(fh)
            except (OSError, ValueError):  # .mo mancante o corrotto: lingua ignorata
                continue
            # Il nome di ogni lingua è una voce del suo catalogo: se manca si usa il codice.
            # TRANSLATORS: translate this as the name of your language, written in that language (e.g. "Italiano").
            name = tr.pgettext("Name of this language", "English")
            langs[d.name] = d.name if name == "English" else name
    return langs
 
 
def _load_catalog(code: str):
    """Carica il catalogo di `code` (l'ultima cartella 'locale' che lo contiene vince)."""
    found = None
    for base in _locale_dirs():
        mo = base / code / "LC_MESSAGES" / (DOMAIN + ".mo")
        if mo.is_file():
            try:
                with mo.open("rb") as fh:
                    found = gettext.GNUTranslations(fh)
            except (OSError, ValueError):
                pass
    return found
 
 
def match_language(wanted: str, available) -> str:
    """Sceglie la lingua disponibile più vicina a `wanted` (es. 'it_IT.UTF-8' -> 'it')."""
    code = str(wanted or "").split(".")[0].split("@")[0].replace("-", "_")
    low = {a.lower(): a for a in available}
    for cand in (code, code.split("_")[0]):
        if cand.lower() in low:
            return low[cand.lower()]
    return SOURCE_LANGUAGE
 
 
def set_language(code: str) -> str:
    """Attiva la lingua `code` (se non esiste resta l'inglese). Ritorna il codice attivato."""
    global _translation
    code = match_language(code, available_languages())
    catalog = None if code == SOURCE_LANGUAGE else _load_catalog(code)
    _translation = catalog or gettext.NullTranslations()
    return code if catalog else SOURCE_LANGUAGE
 
 
def system_language_candidates() -> list:
    candidates = []
    for env_var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(env_var)
        if val:
            candidates.append(val)
    for val in os.environ.get("LANGUAGE", "").split(":"):  # lista in ordine di preferenza
        if val:
            candidates.append(val)
    try:
        loc = locale.getlocale()[0]
        if loc:
            candidates.append(loc)
    except Exception:  # noqa: BLE001
        pass
    if sys.platform.startswith("win"):
        try:
            import ctypes
 
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            loc_name = locale.windows_locale.get(lang_id)
            if loc_name:
                candidates.append(loc_name)
        except Exception:  # noqa: BLE001
            pass
    return candidates
 
 
def detect_system_language(available=None) -> str:
    """Prima lingua di sistema per cui esiste una traduzione; altrimenti l'inglese."""
    available = available or available_languages()
    for c in system_language_candidates():
        if str(c).split(".")[0] in ("C", "POSIX"):
            continue
        code = match_language(c, available)
        if code != SOURCE_LANGUAGE or str(c).lower().startswith(SOURCE_LANGUAGE):
            return code
    return SOURCE_LANGUAGE
 
 
