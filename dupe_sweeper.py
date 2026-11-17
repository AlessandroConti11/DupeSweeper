#!/usr/bin/env python3
"""
Dedupe - trova i file duplicati in una cartella (e sottocartelle) e sposta le copie in .ignore.

Avvio:  python dupe_sweeper.py
"""



import base64
import datetime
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

import dupe_sweeper_core as core

# Pillow è opzionale: senza, l'anteprima delle immagini funziona solo per PNG/GIF.
try:
    from PIL import Image, ImageOps, ImageTk

    HAVE_PIL = True
except Exception:  # noqa: BLE001
    HAVE_PIL = False

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico"}
if HAVE_PIL:
    try:  # HEIC/HEIF (foto iPhone) se è installato pillow-heif
        import pillow_heif

        pillow_heif.register_heif_opener()
        IMAGE_EXTS |= {".heic", ".heif"}
    except Exception:  # noqa: BLE001
        pass
TK_NATIVE_IMAGE_EXTS = {".png", ".gif", ".ppm", ".pgm"}
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".css", ".js", ".py",
    ".log", ".ini", ".cfg", ".conf", ".yml", ".yaml", ".toml", ".sql", ".sh", ".bat",
    ".c", ".h", ".cpp", ".java", ".ts", ".rtf", ".srt",
}
PDF_EXTS = {".pdf"}
OFFICE_EXTS = {".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm"}
OLD_OFFICE_EXTS = {".doc", ".xls", ".ppt"}
ARCHIVE_EXTS = {".zip", ".tar", ".tgz", ".gz", ".bz2", ".xz"}
AUDIO_EXTS = {
    ".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wav", ".wma", ".aif", ".aiff",
}
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v", ".mpeg", ".mpg"}

# Chiavi interne dei preset (indipendenti dalla lingua salvata in JSON)
FILTER_PRESETS = {
    "all": None,
    "pdf": PDF_EXTS,
    "images": IMAGE_EXTS,
    "office": OFFICE_EXTS | OLD_OFFICE_EXTS,
    "text": TEXT_EXTS,
    "audio": AUDIO_EXTS,
    "video": VIDEO_EXTS,
    "archives": ARCHIVE_EXTS,
}
PREVIEW_CHARS = 6000

DEFAULT_SETTINGS = {
    "language": "system",          # "system" | "it" | "en"
    "theme": "system",             # "system" | "light" | "dark"
    "excluded_folders": [],        # lista di nomi cartella o percorsi completi
    "ignore_hidden": False,        # ignora file/cartelle nascosti o di sistema
    "ignore_dir_name": ".ignore",  # nome cartella destinazione duplicati
    "default_copy_keep": True,     # valore default spunta copia file tenuto
    "font_scale": 100,             # dimensione del testo in percentuale (70-200)
    "last_folder": "",
    "last_filter_key": "all",
    "custom_extensions": [],
}

# Dimensione del testo: limiti e passo (in percentuale rispetto al valore di sistema)
FONT_SCALE_MIN = 70
FONT_SCALE_MAX = 200
FONT_SCALE_STEP = 10
# Font "nominati" di Tk: cambiandone la dimensione si aggiornano tutti i widget che li usano.
NAMED_FONTS = (
    "TkDefaultFont", "TkTextFont", "TkFixedFont", "TkMenuFont", "TkHeadingFont",
    "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont",
)


def clamp_font_scale(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = DEFAULT_SETTINGS["font_scale"]
    return max(FONT_SCALE_MIN, min(FONT_SCALE_MAX, value))


def scaled_font_size(base: int, pct: int) -> int:
    """Scala una dimensione Tk (positiva = punti, negativa = pixel) mantenendone il segno."""
    size = int(round(base * pct / 100))
    if size == 0:
        size = 1 if base >= 0 else -1
    return size


THEMES = {
    "light": {
        "bg": "#f3f4f6",
        "fg": "#111827",
        "muted": "#555555",
        "surface": "#ffffff",
        "surface_alt": "#f6f6f6",
        "border": "#d1d5db",
        "accent": "#2563eb",
        "accent_fg": "#ffffff",
        "select_bg": "#dbeafe",
        "select_fg": "#111827",
        "btn_bg": "#e5e7eb",
        "btn_active": "#d1d5db",
        "keep": "#1a7f37",
        "move": "#b42318",
    },
    "dark": {
        "bg": "#1e1e1e",
        "fg": "#e5e7eb",
        "muted": "#9ca3af",
        "surface": "#252526",
        "surface_alt": "#2d2d30",
        "border": "#3f3f46",
        "accent": "#3b82f6",
        "accent_fg": "#ffffff",
        "select_bg": "#264f78",
        "select_fg": "#ffffff",
        "btn_bg": "#333337",
        "btn_active": "#3e3e42",
        "keep": "#4ade80",
        "move": "#f87171",
    },
}

STRINGS = {
    "it": {
        "app_title": "Dedupe - file duplicati",
        "folder_label": "Cartella:",
        "browse": "Sfoglia…",
        "scan": "Cerca duplicati",
        "settings": "Impostazioni…",
        "file_types": "Tipi di file:",
        "extensions_btn": "Estensioni…",
        "filter_all": "Tutti i file",
        "filter_pdf": "PDF",
        "filter_images": "Immagini",
        "filter_office": "Documenti Office",
        "filter_text": "Testo e codice",
        "filter_audio": "Audio",
        "filter_video": "Video",
        "filter_archives": "Archivi",
        "filter_custom": "Personalizzato",
        "filter_all_desc": "Tutti i formati: nessun filtro sulle estensioni.",
        "filter_preset_desc": "{name} ({count}): {exts}",
        "hint": "Clic su un file per l'anteprima; doppio clic (o “Tieni questo file”) per sceglierlo come quello da tenere.",
        "col_file": "File",
        "col_action": "Azione",
        "col_folder": "Cartella",
        "col_size": "Dimensione",
        "action_keep": "TIENI",
        "action_move": "SPOSTA",
        "group_label": "Gruppo {n} — {count} file uguali",
        "preview_box": "Anteprima",
        "pv_none_title": "Nessun file selezionato",
        "pv_none_info": "Clicca su un file dell'elenco per vederne l'anteprima.",
        "btn_keep": "Tieni questo file",
        "btn_open": "Apri",
        "btn_folder": "Mostra nella cartella",
        "copy_keep_chk": "Copia anche il file tenuto in {dest}",
        "cancel": "Annulla",
        "apply": "Applica (sposta in {dest})",
        "status_ready": "Scegli una cartella e premi “Cerca duplicati”.",
        "status_scanning": "Scansione in corso ({filter})…",
        "status_scan_count": "Scansione… {done} file esaminati",
        "status_hash": "Calcolo impronte",
        "status_move": "Spostamento",
        "status_moving": "Spostamento in corso…",
        "status_cancelling": "Annullamento in corso…",
        "status_cancelled": "Operazione annullata.",
        "status_error": "Errore.",
        "status_no_dups": "Nessun file duplicato trovato.",
        "status_found": "{groups} gruppi, {dups} file duplicati (≈ {saved} recuperabili).",
        "status_done": "Fatto: {moved} file spostati, {copied} copiati in {dest}.",
        "choose_start_folder": "Scegli la cartella di partenza",
        "err_invalid_folder": "Seleziona una cartella valida.",
        "warn_empty_custom": "Il filtro personalizzato non contiene estensioni.",
        "custom_ext_prompt": "Inserisci le estensioni da confrontare, separate da virgole.\nEsempio: .pdf, .jpg, .jpeg, .png",
        "warn_invalid_ext": "Inserisci almeno un'estensione valida, ad esempio .pdf o .jpg.",
        "confirm_apply": "Verranno spostati {n_move} file in:\n{dest_path}\n",
        "confirm_apply_copy": "e copiati lì anche i {n_keep} file tenuti.\n",
        "confirm_apply_ask": "\nProcedere?",
        "msg_errors_header": "\n\nErrori:\n",
        "msg_generic_error": "Si è verificato un errore:\n{err}",
        "pv_inaccessible": "\n(file non accessibile)",
        "pv_modified": "\n{size} · modificato il {mod}",
        "pv_old_office": "I vecchi file Office ({ext}) non hanno un'anteprima integrata.\nUsa “Apri” per vederlo con il programma associato.",
        "pv_need_pil": "Per l'anteprima di questo tipo di immagine serve Pillow:\npip install pillow\n\nOppure usa “Apri”.",
        "pv_unsupported": "Anteprima non disponibile per i file {ext}.\nUsa “Apri” per vederlo con il programma associato.",
        "pv_no_ext": "senza estensione",
        "pv_need_dep": "Per questa anteprima serve la libreria {pkg}:\npip install {pkg}\n\nOppure usa “Apri”.",
        "pv_unavail": "Anteprima non disponibile.\n({err})",
        "pv_binary": "File binario: anteprima non disponibile.\nUsa “Apri”.",
        "pv_protected_pdf": "PDF protetto da password",
        "pv_open_suffix": ".\nUsa “Apri” per vederlo.",
        "err_open_file": "Impossibile aprire il file:\n{err}",
        "err_open_folder": "Impossibile aprire la cartella:\n{err}",
        # Impostazioni
        "settings_title": "Impostazioni",
        "sec_appearance": "Aspetto e lingua",
        "lbl_language": "Lingua:",
        "lang_system": "Predefinita di sistema",
        "lang_it": "Italiano",
        "lang_en": "English",
        "lbl_theme": "Tema:",
        "theme_system": "Predefinito di sistema",
        "theme_light": "Chiaro",
        "theme_dark": "Scuro",
        "lbl_font_size": "Dimensione testo:",
        "sec_scan": "Scansione e destinazione",
        "chk_ignore_hidden": "Ignora file e cartelle nascosti o di sistema (es. .DS_Store, Thumbs.db)",
        "chk_default_copy": "Spunta di default “Copia anche il file tenuto”",
        "lbl_dest_name": "Nome cartella di destinazione:",
        "sec_excluded": "Cartelle escluse automaticamente",
        "lbl_excluded_hint": "Puoi inserire percorsi completi oppure nomi di cartella (es. .git, node_modules).",
        "btn_add_folder": "Aggiungi cartella…",
        "btn_add_name": "Aggiungi nome…",
        "btn_remove": "Rimuovi selezionata",
        "prompt_folder_name": "Inserisci il nome della cartella da ignorare ovunque (es. node_modules):",
        "choose_exclude_folder": "Scegli una cartella da escludere",
        "btn_save": "Salva",
        "btn_close": "Chiudi",
        "btn_restore_defaults": "Ripristina predefiniti",
        "confirm_restore_defaults": "Vuoi ripristinare tutte le impostazioni ai valori predefiniti?",
        "warn_invalid_dest_name": "Nome cartella non valido. Verrà usato “.ignore”.",
    },
    "en": {
        "app_title": "Dedupe - duplicate files",
        "folder_label": "Folder:",
        "browse": "Browse…",
        "scan": "Find duplicates",
        "settings": "Settings…",
        "file_types": "File types:",
        "extensions_btn": "Extensions…",
        "filter_all": "All files",
        "filter_pdf": "PDF",
        "filter_images": "Images",
        "filter_office": "Office documents",
        "filter_text": "Text & code",
        "filter_audio": "Audio",
        "filter_video": "Video",
        "filter_archives": "Archives",
        "filter_custom": "Custom",
        "filter_all_desc": "All formats: no extension filter applied.",
        "filter_preset_desc": "{name} ({count}): {exts}",
        "hint": "Click a file to preview; double-click (or “Keep this file”) to mark it as the one to keep.",
        "col_file": "File",
        "col_action": "Action",
        "col_folder": "Folder",
        "col_size": "Size",
        "action_keep": "KEEP",
        "action_move": "MOVE",
        "group_label": "Group {n} — {count} identical files",
        "preview_box": "Preview",
        "pv_none_title": "No file selected",
        "pv_none_info": "Click a file in the list to preview it.",
        "btn_keep": "Keep this file",
        "btn_open": "Open",
        "btn_folder": "Show in folder",
        "copy_keep_chk": "Also copy kept file to {dest}",
        "cancel": "Cancel",
        "apply": "Apply (move to {dest})",
        "status_ready": "Choose a folder and click “Find duplicates”.",
        "status_scanning": "Scanning ({filter})…",
        "status_scan_count": "Scanning… {done} files checked",
        "status_hash": "Computing hashes",
        "status_move": "Moving",
        "status_moving": "Moving files…",
        "status_cancelling": "Cancelling…",
        "status_cancelled": "Operation cancelled.",
        "status_error": "Error.",
        "status_no_dups": "No duplicate files found.",
        "status_found": "{groups} groups, {dups} duplicate files (≈ {saved} recoverable).",
        "status_done": "Done: {moved} files moved, {copied} copied to {dest}.",
        "choose_start_folder": "Choose starting folder",
        "err_invalid_folder": "Please select a valid folder.",
        "warn_empty_custom": "The custom filter has no extensions.",
        "custom_ext_prompt": "Enter extensions to compare, separated by commas.\nExample: .pdf, .jpg, .jpeg, .png",
        "warn_invalid_ext": "Enter at least one valid extension, e.g. .pdf or .jpg.",
        "confirm_apply": "{n_move} files will be moved to:\n{dest_path}\n",
        "confirm_apply_copy": "and the {n_keep} kept files will also be copied there.\n",
        "confirm_apply_ask": "\nProceed?",
        "msg_errors_header": "\n\nErrors:\n",
        "msg_generic_error": "An error occurred:\n{err}",
        "pv_inaccessible": "\n(file not accessible)",
        "pv_modified": "\n{size} · modified on {mod}",
        "pv_old_office": "Legacy Office files ({ext}) do not have built-in preview.\nUse “Open” to view with the default app.",
        "pv_need_pil": "Pillow is required to preview this image type:\npip install pillow\n\nOr use “Open”.",
        "pv_unsupported": "Preview not available for {ext} files.\nUse “Open” to view with the default app.",
        "pv_no_ext": "without extension",
        "pv_need_dep": "The {pkg} library is required for this preview:\npip install {pkg}\n\nOr use “Open”.",
        "pv_unavail": "Preview unavailable.\n({err})",
        "pv_binary": "Binary file: preview unavailable.\nUse “Open”.",
        "pv_protected_pdf": "Password-protected PDF",
        "pv_open_suffix": ".\nUse “Open” to view it.",
        "err_open_file": "Unable to open file:\n{err}",
        "err_open_folder": "Unable to open folder:\n{err}",
        # Settings
        "settings_title": "Settings",
        "sec_appearance": "Appearance & language",
        "lbl_language": "Language:",
        "lang_system": "System default",
        "lang_it": "Italiano",
        "lang_en": "English",
        "lbl_theme": "Theme:",
        "theme_system": "System default",
        "theme_light": "Light",
        "theme_dark": "Dark",
        "lbl_font_size": "Text size:",
        "sec_scan": "Scan & destination",
        "chk_ignore_hidden": "Ignore hidden and system files/folders (e.g. .DS_Store, Thumbs.db)",
        "chk_default_copy": "Check “Also copy kept file” by default",
        "lbl_dest_name": "Destination folder name:",
        "sec_excluded": "Automatically excluded folders",
        "lbl_excluded_hint": "You can add full paths or folder names (e.g. .git, node_modules).",
        "btn_add_folder": "Add folder…",
        "btn_add_name": "Add name…",
        "btn_remove": "Remove selected",
        "prompt_folder_name": "Enter the folder name to ignore everywhere (e.g. node_modules):",
        "choose_exclude_folder": "Choose a folder to exclude",
        "btn_save": "Save",
        "btn_close": "Close",
        "btn_restore_defaults": "Restore Defaults",
        "confirm_restore_defaults": "Do you want to restore all settings to their default values?",
        "warn_invalid_dest_name": "Invalid folder name. “.ignore” will be used.",
    },
}


# ------------------------------------------------------------ configurazione
def _app_base_dir() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent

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
    if data["language"] not in {"system", "it", "en"}:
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


def detect_system_language() -> str:
    candidates = []
    for env_var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        val = os.environ.get(env_var)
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
    for c in candidates:
        code = str(c).lower()
        if code.startswith("it"):
            return "it"
        if code.startswith("en"):
            return "en"
    return "en"


def detect_system_theme() -> str:
    if sys.platform.startswith("win"):
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if int(val) == 1 else "dark"
        except Exception:  # noqa: BLE001
            return "light"
    if sys.platform == "darwin":
        try:
            res = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            return "dark" if "dark" in res.stdout.lower() else "light"
        except Exception:  # noqa: BLE001
            return "light"
    try:
        res = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if "dark" in res.stdout.lower():
            return "dark"
    except Exception:  # noqa: BLE001
        pass
    return "light"


def fmt_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def file_size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


class MissingDep(Exception):
    """Manca una libreria opzionale necessaria per l'anteprima."""

    def __init__(self, package):
        super().__init__(package)
        self.package = package


# ---------------------------------------------------------------- estrattori
def _iter_paragraphs(zf, name, para_tag, text_tag):
    """Itera i paragrafi di un XML dentro uno zip senza caricarlo tutto in memoria."""
    texts = []
    with zf.open(name) as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == text_tag:
                texts.append(el.text or "")
            elif el.tag == para_tag:
                line = "".join(texts).strip()
                texts = []
                el.clear()
                if line:
                    yield line


def extract_docx(path):
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    out, total = [], 0
    with zipfile.ZipFile(path) as z:
        for line in _iter_paragraphs(z, "word/document.xml", w + "p", w + "t"):
            out.append(line)
            total += len(line)
            if total > PREVIEW_CHARS:
                break
    return ("\n\n".join(out) or "(documento senza testo)"), "Word"


def extract_pptx(path):
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    out, total = [], 0
    with zipfile.ZipFile(path) as z:
        slides = sorted(
            (n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.findall(r"\d+", n)[-1]),
        )
        for n in slides:
            if total > PREVIEW_CHARS:
                break
            out.append(f"— Slide {re.findall(r'[0-9]+', n)[-1]} —")
            for line in _iter_paragraphs(z, n, a + "p", a + "t"):
                out.append(line)
                total += len(line)
    return ("\n".join(out) or "(senza testo)"), f"{len(slides)} slide"


def _col_index(ref):
    letters = re.match(r"[A-Z]+", ref or "")
    n = 0
    for ch in letters.group(0) if letters else "A":
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def extract_xlsx(path, max_rows=40, max_cols=12):
    m = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        sheets = [(s.get("name"), s.get(rel + "id")) for s in wb.iter(m + "sheet")]

        target = None
        if sheets and "xl/_rels/workbook.xml.rels" in names:
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
                if r.get("Id") == sheets[0][1]:
                    t = r.get("Target", "")
                    target = t.lstrip("/") if t.startswith("/") else "xl/" + t
        if target not in names:
            target = "xl/worksheets/sheet1.xml"

        shared = []
        if "xl/sharedStrings.xml" in names:
            with z.open("xl/sharedStrings.xml") as f:
                for _ev, el in ET.iterparse(f, events=("end",)):
                    if el.tag == m + "si":
                        shared.append("".join(t.text or "" for t in el.iter(m + "t")))
                        el.clear()
                        if len(shared) >= 5000:
                            break

        rows = []
        with z.open(target) as f:
            for _ev, el in ET.iterparse(f, events=("end",)):
                if el.tag != m + "row":
                    continue
                cells = {}
                for c in el.iter(m + "c"):
                    idx = _col_index(c.get("r"))
                    if idx >= max_cols:
                        continue
                    t, v = c.get("t"), c.find(m + "v")
                    if t == "s" and v is not None and v.text and int(v.text) < len(shared):
                        val = shared[int(v.text)]
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(m + "t"))
                    elif t == "b" and v is not None:
                        val = "TRUE" if v.text == "1" else "FALSE"
                    else:
                        val = v.text if v is not None and v.text else ""
                    cells[idx] = val
                if cells:
                    rows.append(" | ".join(cells.get(i, "") for i in range(max(cells) + 1)))
                el.clear()
                if len(rows) >= max_rows:
                    break

    head = ", ".join(n for n, _ in sheets) if sheets else ""
    first = f"\n\n[{sheets[0][0]}]\n" if sheets else "\n\n"
    return head + first + ("\n".join(rows) or "(empty)"), f"{len(sheets)} sheet(s)"


def extract_pdf(path, maxw, maxh):
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
    except ImportError:
        raise MissingDep("pymupdf") from None
    doc = fitz.open(str(path))
    try:
        if doc.needs_pass:
            return None, "protected"
        pages = doc.page_count
        page = doc[0]
        zoom = min(maxw / page.rect.width, maxh / page.rect.height)
        zoom = max(0.2, min(zoom, 3.0))
        png = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).tobytes("png")
    finally:
        doc.close()
    return png, f"{pages} p."


def extract_archive(path, max_entries=150):
    lines, total = [], 0
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
        total = len(infos)
        size = sum(i.file_size for i in infos)
        lines = [f"{fmt_size(i.file_size):>10}  {i.filename}" for i in infos[:max_entries]]
        head = f"{total} file, {fmt_size(size)}\n\n"
    else:
        try:
            with tarfile.open(path) as t:
                for m in t:
                    if not m.isfile():
                        continue
                    total += 1
                    if total <= max_entries:
                        lines.append(f"{fmt_size(m.size):>10}  {m.name}")
                    elif total > max_entries * 10:
                        break
        except tarfile.TarError:
            return "Archive format not supported for preview.", "archive"
        head = f">{total} file\n\n" if total > max_entries * 10 else f"{total} file\n\n"
    if total > max_entries:
        lines.append(f"… +{total - max_entries} file")
    return head + "\n".join(lines), "archive"


def _fmt_duration(sec):
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def extract_audio(path):
    try:
        import mutagen
    except ImportError:
        if path.suffix.lower() == ".wav":
            import wave

            with wave.open(str(path), "rb") as w:
                dur = w.getnframes() / float(w.getframerate())
                text = (
                    f"Duration: {_fmt_duration(dur)}\nSample rate: {w.getframerate()} Hz\n"
                    f"Channels: {w.getnchannels()}"
                )
            return text, _fmt_duration(dur)
        raise MissingDep("mutagen") from None

    try:
        f = mutagen.File(str(path), easy=True)
    except Exception:  # noqa: BLE001
        f = mutagen.File(str(path))
    if f is None or f.info is None:
        return "Unrecognized audio format.", "audio"

    info = f.info
    lines = []
    length = getattr(info, "length", None)
    if length:
        lines.append(f"Duration: {_fmt_duration(length)}")
    if getattr(info, "bitrate", 0):
        lines.append(f"Bitrate: {int(info.bitrate / 1000)} kbps")
    if getattr(info, "sample_rate", 0):
        lines.append(f"Sample rate: {info.sample_rate} Hz")
    if getattr(info, "channels", 0):
        lines.append(f"Channels: {info.channels}")

    tags = []
    if f.tags:
        labels = [
            ("title", "Title"),
            ("artist", "Artist"),
            ("album", "Album"),
            ("date", "Year"),
            ("genre", "Genre"),
            ("tracknumber", "Track"),
        ]
        for key, label in labels:
            try:
                val = f.tags.get(key)
            except Exception:  # noqa: BLE001
                val = None
            if val:
                tags.append(f"{label}: {', '.join(map(str, val)) if isinstance(val, list) else val}")
    if tags:
        lines += [""] + tags
    return "\n".join(lines) or "No details available.", (_fmt_duration(length) if length else "audio")


# ------------------------------------------------------- finestra impostazioni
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

    def _t(self, key, **kw):
        return self.app.t(key, **kw)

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
        self.title(self._t("settings_title"))

        # 1. Footer posizionato prima, ancorato in basso alla finestra (non viene mai tagliato)
        footer = ttk.Frame(self, padding=(14, 0, 14, 14))
        footer.pack(side="bottom", fill="x")
        ttk.Button(
            footer,
            text=self._t("btn_restore_defaults"),
            command=self._restore_defaults,
        ).pack(side="left")
        ttk.Button(footer, text=self._t("btn_save"), command=self._save).pack(side="right")
        ttk.Button(footer, text=self._t("btn_close"), command=self._close).pack(
            side="right", padx=(0, 8)
        )

        # 2. Contenitore principale sopra al footer
        container = ttk.Frame(self, padding=(14, 14, 14, 10))
        container.pack(side="top", fill="both", expand=True)

        # --- Sezione Aspetto e lingua
        sec1 = ttk.LabelFrame(container, text=self._t("sec_appearance"), padding=10)
        sec1.pack(fill="x", pady=(0, 10))
        sec1.columnconfigure(1, weight=1)

        ttk.Label(sec1, text=self._t("lbl_language")).grid(row=0, column=0, sticky="w", pady=4)
        self._lang_keys = ["system", "it", "en"]
        lang_labels = [self._t("lang_system"), self._t("lang_it"), self._t("lang_en")]
        self.lang_combo = ttk.Combobox(sec1, values=lang_labels, state="readonly")
        self.lang_combo.current(self._lang_keys.index(self.lang_choice.get()))
        self.lang_combo.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=4)

        ttk.Label(sec1, text=self._t("lbl_theme")).grid(row=1, column=0, sticky="w", pady=4)
        self._theme_keys = ["system", "light", "dark"]
        theme_labels = [self._t("theme_system"), self._t("theme_light"), self._t("theme_dark")]
        self.theme_combo = ttk.Combobox(sec1, values=theme_labels, state="readonly")
        self.theme_combo.current(self._theme_keys.index(self.theme_choice.get()))
        self.theme_combo.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=4)

        ttk.Label(sec1, text=self._t("lbl_font_size")).grid(row=2, column=0, sticky="w", pady=4)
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
        sec2 = ttk.LabelFrame(container, text=self._t("sec_scan"), padding=10)
        sec2.pack(fill="x", pady=(0, 10))
        sec2.columnconfigure(1, weight=1)

        ttk.Checkbutton(
            sec2, text=self._t("chk_ignore_hidden"), variable=self.ignore_hidden_var
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=2)

        ttk.Checkbutton(
            sec2, text=self._t("chk_default_copy"), variable=self.default_copy_var
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=2)

        ttk.Label(sec2, text=self._t("lbl_dest_name")).grid(
            row=2, column=0, sticky="w", pady=(6, 2)
        )
        ttk.Entry(sec2, textvariable=self.dest_name_var).grid(
            row=2, column=1, sticky="ew", padx=(10, 0), pady=(6, 2)
        )

        # --- Sezione Cartelle escluse
        sec3 = ttk.LabelFrame(container, text=self._t("sec_excluded"), padding=10)
        sec3.pack(fill="both", expand=True)
        sec3.rowconfigure(1, weight=1)
        sec3.columnconfigure(0, weight=1)

        ttk.Label(sec3, text=self._t("lbl_excluded_hint"), wraplength=540).grid(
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
        ttk.Button(side_btns, text=self._t("btn_add_folder"), command=self._add_folder).pack(
            fill="x", pady=(0, 6)
        )
        ttk.Button(side_btns, text=self._t("btn_remove"), command=self._remove_selected).pack(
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
        folder = filedialog.askdirectory(title=self._t("choose_exclude_folder"), parent=self)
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
            self._t("settings_title"), self._t("confirm_restore_defaults"), parent=self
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
                self._t("settings_title"), self._t("warn_invalid_dest_name"), parent=self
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

# -------------------------------------------------------------- app principale
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.lang = self._resolve_language()
        self.theme_name = self._resolve_theme()
        self.palette = THEMES[self.theme_name]

        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self._init_fonts()

        self.title(self.t("app_title"))
        scale = self.font_pct / 100
        self.geometry(
            f"{min(int(1260 * scale), self.winfo_screenwidth() - 40)}"
            f"x{min(int(700 * scale), self.winfo_screenheight() - 80)}"
        )

        self.q = queue.Queue()
        self.cancel_flag = threading.Event()
        self.busy = False

        self.root_dir = None
        self.groups = []  # [{"paths": [Path], "keep": Path}]

        self.folder_var = tk.StringVar(value=self.settings.get("last_folder", ""))
        self.copy_keep_var = tk.BooleanVar(value=self.settings.get("default_copy_keep", True))
        self.custom_extensions = set(self.settings.get("custom_extensions", []))
        self.current_filter_key = self.settings.get("last_filter_key", "all")
        if self.current_filter_key not in (*FILTER_PRESETS.keys(), "custom"):
            self.current_filter_key = "all"

        self.filter_var = tk.StringVar()
        self.filter_detail_var = tk.StringVar()
        self.status_var = tk.StringVar(value=self.t("status_ready"))

        self._build_ui()
        self._apply_theme()
        self._apply_font_layout(self.font_pct / 100)
        self._sync_filter_ui()
        self.after(100, self._poll_queue)

    # ------------------------------------------------------------ i18n & tema
    def _resolve_language(self) -> str:
        choice = self.settings.get("language", "system")
        return detect_system_language() if choice == "system" else choice

    def _resolve_theme(self) -> str:
        choice = self.settings.get("theme", "system")
        return detect_system_theme() if choice == "system" else choice

    def t(self, key: str, **kwargs) -> str:
        table = STRINGS.get(self.lang, STRINGS["en"])
        template = table.get(key, STRINGS["en"].get(key, key))
        return template.format(**kwargs) if kwargs else template

    def _filter_display_items(self):
        return [
            ("all", self.t("filter_all")),
            ("pdf", self.t("filter_pdf")),
            ("images", self.t("filter_images")),
            ("office", self.t("filter_office")),
            ("text", self.t("filter_text")),
            ("audio", self.t("filter_audio")),
            ("video", self.t("filter_video")),
            ("archives", self.t("filter_archives")),
            ("custom", self.t("filter_custom")),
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
        self.lang = self._resolve_language()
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
        self.title(self.t("app_title"))
        self.lbl_folder.configure(text=self.t("folder_label"))
        self.btn_browse.configure(text=self.t("browse"))
        self.btn_scan.configure(text=self.t("scan"))
        self.btn_settings.configure(text=self.t("settings"))
        self.lbl_file_types.configure(text=self.t("file_types"))
        self.btn_custom_filter.configure(text=self.t("extensions_btn"))
        self.lbl_hint.configure(text=self.t("hint"))

        self.tree.heading("#0", text=self.t("col_file"))
        self.tree.heading("azione", text=self.t("col_action"))
        self.tree.heading("percorso", text=self.t("col_folder"))
        self.tree.heading("dim", text=self.t("col_size"))

        self.pv_box_frame.configure(text=self.t("preview_box"))
        self.btn_keep.configure(text=self.t("btn_keep"))
        self.btn_open.configure(text=self.t("btn_open"))
        self.btn_folder.configure(text=self.t("btn_folder"))

        self.chk_copy_keep.configure(text=self.t("copy_keep_chk", dest=dest))
        self.btn_cancel.configure(text=self.t("cancel"))
        self.btn_apply.configure(text=self.t("apply", dest=dest))

        self._sync_filter_ui()

        if self.groups:
            for n in range(len(self.groups)):
                self._draw_group(n)
            n_dups = sum(len(g["paths"]) - 1 for g in self.groups)
            saved = sum(file_size(g["paths"][0]) * (len(g["paths"]) - 1) for g in self.groups)
            self.status_var.set(
                self.t("status_found", groups=len(self.groups), dups=n_dups, saved=fmt_size(saved))
            )
        elif not self.busy:
            self.status_var.set(self.t("status_ready"))

        if self._pv_path is None:
            self._clear_preview()
        else:
            self._show_preview(self._pv_path)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}
        dest = self.settings["ignore_dir_name"]

        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        self.lbl_folder = ttk.Label(top, text=self.t("folder_label"))
        self.lbl_folder.pack(side="left")
        self.entry = ttk.Entry(top, textvariable=self.folder_var)
        self.entry.pack(side="left", fill="x", expand=True, padx=8)
        self.btn_browse = ttk.Button(top, text=self.t("browse"), command=self.browse)
        self.btn_browse.pack(side="left")
        self.btn_scan = ttk.Button(top, text=self.t("scan"), command=self.start_scan)
        self.btn_scan.pack(side="left", padx=(8, 0))
        self.btn_settings = ttk.Button(top, text=self.t("settings"), command=self.open_settings)
        self.btn_settings.pack(side="left", padx=(8, 0))

        filter_row = ttk.Frame(self)
        filter_row.pack(fill="x", padx=10, pady=(0, 5))
        self.lbl_file_types = ttk.Label(filter_row, text=self.t("file_types"))
        self.lbl_file_types.pack(side="left")
        self.filter_combo = ttk.Combobox(
            filter_row,
            textvariable=self.filter_var,
            state="readonly",
            width=22,
        )
        self.filter_combo.pack(side="left", padx=(8, 8))
        self.filter_combo.bind("<<ComboboxSelected>>", self._on_filter_selected)
        self.btn_custom_filter = ttk.Button(
            filter_row, text=self.t("extensions_btn"), command=self._edit_custom_extensions
        )
        self.btn_custom_filter.pack(side="left")
        self.filter_detail_label = ttk.Label(
            filter_row,
            textvariable=self.filter_detail_var,
            style="Muted.TLabel",
            wraplength=400,
            justify="left",
        )
        self.filter_detail_label.pack(side="left", padx=(10, 0), fill="x", expand=True)
        self.filter_detail_label.bind("<Configure>", self._on_filter_detail_configure)

        self.lbl_hint = ttk.Label(self, text=self.t("hint"), style="Muted.TLabel")
        self.lbl_hint.pack(anchor="w", padx=12)

        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, **pad)
        mid = ttk.Frame(paned)
        paned.add(mid, weight=3)
        self._build_preview(paned)

        cols = ("azione", "percorso", "dim")
        self.tree = ttk.Treeview(mid, columns=cols, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text=self.t("col_file"))
        self.tree.heading("azione", text=self.t("col_action"))
        self.tree.heading("percorso", text=self.t("col_folder"))
        self.tree.heading("dim", text=self.t("col_size"))
        self.tree.column("#0", width=210, anchor="w")
        self.tree.column("azione", width=70, anchor="center", stretch=False)
        self.tree.column("percorso", width=300, anchor="w")
        self.tree.column("dim", width=90, anchor="e", stretch=False)
        self.tree.tag_configure("group", font=self.font_bold)

        ysb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        xsb = ttk.Scrollbar(mid, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ysb.grid(row=0, column=1, sticky="ns")
        xsb.grid(row=1, column=0, sticky="ew")
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", self.on_double_click)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", **pad)
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x", pady=(0, 6))

        row = ttk.Frame(bottom)
        row.pack(fill="x")
        ttk.Label(row, textvariable=self.status_var).pack(side="left")
        self.btn_apply = ttk.Button(row, text=self.t("apply", dest=dest), command=self.apply)
        self.btn_apply.pack(side="right")
        self.btn_cancel = ttk.Button(row, text=self.t("cancel"), command=self.cancel)
        self.btn_cancel.pack(side="right", padx=(0, 8))
        self.chk_copy_keep = ttk.Checkbutton(
            row, text=self.t("copy_keep_chk", dest=dest), variable=self.copy_keep_var
        )
        self.chk_copy_keep.pack(side="right", padx=(0, 16))

        self._update_buttons()

    def _sync_filter_ui(self):
        items = self._filter_display_items()
        keys = [k for k, _ in items]
        labels = [lbl for _, lbl in items]
        self.filter_combo.configure(values=labels)
        if self.current_filter_key not in keys:
            self.current_filter_key = "all"
        idx = keys.index(self.current_filter_key)
        self.filter_combo.current(idx)
        self.filter_var.set(labels[idx])

        if self.current_filter_key == "custom":
            names = ", ".join(sorted(self.custom_extensions))
            self.filter_detail_var.set(
                self.t(
                    "filter_preset_desc",
                    name=self.t("filter_custom"),
                    count=len(self.custom_extensions),
                    exts=names,
                )
            )
            return

        extensions = FILTER_PRESETS.get(self.current_filter_key)
        if extensions is None:
            self.filter_detail_var.set(self.t("filter_all_desc"))
        else:
            names = ", ".join(sorted(extensions))
            self.filter_detail_var.set(
                self.t(
                    "filter_preset_desc",
                    name=labels[idx],
                    count=len(extensions),
                    exts=names,
                )
            )

    def _on_filter_selected(self, _event=None):
        items = self._filter_display_items()
        idx = self.filter_combo.current()
        if idx < 0 or idx >= len(items):
            return
        key, _ = items[idx]
        if key == "custom":
            self._edit_custom_extensions()
            return
        self.current_filter_key = key
        self._sync_filter_ui()
        self._persist_state()

    def _edit_custom_extensions(self):
        current = ", ".join(sorted(self.custom_extensions))
        value = simpledialog.askstring(
            self.t("app_title"),
            self.t("custom_ext_prompt"),
            initialvalue=current,
            parent=self,
        )
        if value is None:
            if not self.custom_extensions:
                self.current_filter_key = "all"
            self._sync_filter_ui()
            return

        extensions = set()
        for item in value.split(","):
            item = item.strip().lower()
            if not item:
                continue
            if not item.startswith("."):
                item = "." + item
            if re.fullmatch(r"\.[a-z0-9][a-z0-9._+-]*", item):
                extensions.add(item)
        if not extensions:
            messagebox.showwarning(self.t("app_title"), self.t("warn_invalid_ext"))
            if not self.custom_extensions:
                self.current_filter_key = "all"
            self._sync_filter_ui()
            return

        self.custom_extensions = extensions
        self.current_filter_key = "custom"
        self._sync_filter_ui()
        self._persist_state()

    def _selected_extensions(self):
        if self.current_filter_key == "custom":
            return set(self.custom_extensions)
        extensions = FILTER_PRESETS.get(self.current_filter_key)
        return None if extensions is None else set(extensions)

    def _update_buttons(self):
        idle = not self.busy
        self.btn_browse.configure(state="normal" if idle else "disabled")
        self.btn_scan.configure(state="normal" if idle else "disabled")
        self.btn_settings.configure(state="normal" if idle else "disabled")
        self.entry.configure(state="normal" if idle else "disabled")
        self.filter_combo.configure(state="readonly" if idle else "disabled")
        self.btn_custom_filter.configure(state="normal" if idle else "disabled")
        self.btn_apply.configure(state="normal" if idle and self.groups else "disabled")
        self.btn_cancel.configure(state="normal" if self.busy else "disabled")

    # ------------------------------------------------------------- actions
    def open_settings(self):
        if not self.busy:
            SettingsDialog(self)

    def browse(self):
        initial = self.folder_var.get().strip() or None
        folder = filedialog.askdirectory(
            title=self.t("choose_start_folder"),
            initialdir=initial if initial and Path(initial).is_dir() else None,
        )
        if folder:
            self.folder_var.set(folder)
            self._persist_state()

    def start_scan(self):
        folder = Path(self.folder_var.get().strip()).expanduser()
        if not folder.is_dir():
            messagebox.showerror(self.t("app_title"), self.t("err_invalid_folder"))
            return
        self.root_dir = folder.resolve()
        self.folder_var.set(str(self.root_dir))
        self._persist_state()

        extensions = self._selected_extensions()
        if extensions == set():
            messagebox.showwarning(self.t("app_title"), self.t("warn_empty_custom"))
            return
        self._clear_results()
        if extensions is None:
            filter_label = self.t("filter_all").lower()
        else:
            filter_label = ", ".join(sorted(extensions))
        self.status_var.set(self.t("status_scanning", filter=filter_label))

        excluded = list(self.settings.get("excluded_folders", []))
        ignore_hidden = bool(self.settings.get("ignore_hidden", False))
        dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)

        self._start_worker(
            "scan",
            lambda: core.find_duplicates(
                self.root_dir,
                progress=self._progress_cb,
                cancel=self.cancel_flag.is_set,
                extensions=extensions,
                excluded_folders=excluded,
                ignore_hidden=ignore_hidden,
                ignore_dir_name=dest_name,
            ),
        )

    def apply(self):
        if not self.groups:
            return
        dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)
        plan = []
        for g in self.groups:
            dups = [p for p in g["paths"] if p != g["keep"]]
            plan.append((g["keep"], dups))
        n_move = sum(len(d) for _, d in plan)
        copy_keep = self.copy_keep_var.get()
        msg = self.t("confirm_apply", n_move=n_move, dest_path=self.root_dir / dest_name)
        if copy_keep:
            msg += self.t("confirm_apply_copy", n_keep=len(plan))
        msg += self.t("confirm_apply_ask")
        if not messagebox.askyesno(self.t("app_title"), msg):
            return
        self.status_var.set(self.t("status_moving"))
        self._start_worker(
            "apply",
            lambda: core.apply_plan(
                self.root_dir,
                plan,
                copy_keep=copy_keep,
                progress=self._progress_cb,
                cancel=self.cancel_flag.is_set,
                ignore_dir_name=dest_name,
            ),
        )

    def cancel(self):
        self.cancel_flag.set()
        self.status_var.set(self.t("status_cancelling"))

    # -------------------------------------------------------------- worker
    def _start_worker(self, kind, fn):
        self.cancel_flag.clear()
        self.busy = True
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self._update_buttons()

        def run():
            try:
                self.q.put((kind, fn()))
            except core.Cancelled:
                self.q.put(("cancelled", None))
            except Exception as e:  # noqa: BLE001
                self.q.put(("error", str(e)))

        threading.Thread(target=run, daemon=True).start()

    def _progress_cb(self, stage, done, total):
        self.q.put(("progress", (stage, done, total)))

    def _poll_queue(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                self._handle(kind, data)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _handle(self, kind, data):
        if kind == "progress":
            stage, done, total = data
            if stage == "scan":
                self.status_var.set(self.t("status_scan_count", done=done))
            else:
                if str(self.progress.cget("mode")) != "determinate":
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=max(total, 1))
                self.progress.configure(maximum=max(total, 1), value=done)
                label = self.t("status_hash") if stage == "hash" else self.t("status_move")
                self.status_var.set(f"{label}… {done}/{total}")
            return

        self._finish_busy()

        if kind == "scan":
            self._show_groups(data)
        elif kind == "apply":
            moved, copied, errors = data
            dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)
            self._clear_results()
            msg = self.t("status_done", moved=moved, copied=copied, dest=dest_name)
            self.status_var.set(msg)
            if errors:
                messagebox.showwarning(
                    self.t("app_title"),
                    msg
                    + self.t("msg_errors_header")
                    + "\n".join(errors[:15])
                    + ("\n…" if len(errors) > 15 else ""),
                )
            else:
                messagebox.showinfo(self.t("app_title"), msg)
        elif kind == "cancelled":
            self._clear_results()
            self.status_var.set(self.t("status_cancelled"))
        elif kind == "error":
            self.status_var.set(self.t("status_error"))
            messagebox.showerror(self.t("app_title"), self.t("msg_generic_error", err=data))

    def _finish_busy(self):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0, maximum=100)
        self.busy = False
        self._update_buttons()

    # ------------------------------------------------------------- results
    def _clear_results(self):
        self.groups = []
        self.tree.delete(*self.tree.get_children())
        self._clear_preview()
        self._update_buttons()

    def _show_groups(self, groups):
        self.groups = [{"paths": g, "keep": g[0]} for g in groups]
        self.tree.delete(*self.tree.get_children())
        if not self.groups:
            self.status_var.set(self.t("status_no_dups"))
            self._update_buttons()
            return
        for n in range(len(self.groups)):
            self._draw_group(n)
        n_dups = sum(len(g["paths"]) - 1 for g in self.groups)
        saved = sum(file_size(g["paths"][0]) * (len(g["paths"]) - 1) for g in self.groups)
        self.status_var.set(
            self.t("status_found", groups=len(self.groups), dups=n_dups, saved=fmt_size(saved))
        )
        self._update_buttons()

    def _draw_group(self, n):
        g = self.groups[n]
        gid = f"g{n}"
        size = fmt_size(file_size(g["paths"][0]))
        group_text = self.t("group_label", n=n + 1, count=len(g["paths"]))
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
                    self.t("action_keep") if keep else self.t("action_move"),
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

    # ------------------------------------------------------------- preview
    def _build_preview(self, paned):
        self.pv_box_frame = ttk.LabelFrame(paned, text=self.t("preview_box"), padding=8)
        paned.add(self.pv_box_frame, weight=2)
        self.pv_title = ttk.Label(
            self.pv_box_frame, wraplength=360, font=self.font_title
        )
        self.pv_title.pack(anchor="w")
        self.pv_info = ttk.Label(
            self.pv_box_frame, wraplength=360, justify="left", style="Muted.TLabel"
        )
        self.pv_info.pack(anchor="w", pady=(2, 8))

        self.pv_area = ttk.Frame(self.pv_box_frame)
        self.pv_area.pack(fill="both", expand=True)
        self.pv_area.pack_propagate(False)
        self.pv_image = ttk.Label(self.pv_area, anchor="center")
        self.pv_text = tk.Text(self.pv_area, wrap="word", state="disabled", relief="flat")
        self.pv_note = ttk.Label(
            self.pv_area, anchor="center", justify="center", wraplength=340, style="Muted.TLabel"
        )
        self.pv_box_frame.bind("<Configure>", self._on_pv_configure)

        btns = ttk.Frame(self.pv_box_frame)
        btns.pack(fill="x", pady=(8, 0))
        self.btn_keep = ttk.Button(btns, text=self.t("btn_keep"), command=self._keep_selected)
        self.btn_open = ttk.Button(btns, text=self.t("btn_open"), command=self._open_file)
        self.btn_folder = ttk.Button(
            btns, text=self.t("btn_folder"), command=self._show_in_folder
        )
        self.pv_btns_frame = btns
        self._pv_btns_stacked = None
        btns.bind("<Configure>", self._layout_pv_buttons)
        self._layout_pv_buttons()

        self._photo = None
        self._pv_path = None
        self._clear_preview()

    def _set_pv_buttons(self, enabled):
        state = "normal" if enabled else "disabled"
        for b in (self.btn_keep, self.btn_open, self.btn_folder):
            b.configure(state=state)

    def _clear_preview(self):
        self._pv_path = None
        self._photo = None
        self.pv_title.configure(text=self.t("pv_none_title"))
        self.pv_info.configure(text=self.t("pv_none_info"))
        for w in (self.pv_image, self.pv_text, self.pv_note):
            w.pack_forget()
        self._set_pv_buttons(False)

    def _selected(self):
        sel = self.tree.selection()
        if not sel or ":" not in sel[0]:
            return None
        gid, idx = sel[0].split(":")
        try:
            n, i = int(gid[1:]), int(idx)
            return n, i, self.groups[n]["paths"][i]
        except (ValueError, IndexError):
            return None

    def on_select(self, _event=None):
        s = self._selected()
        if s is None:
            self._clear_preview()
            return
        self._show_preview(s[2])
        self._set_pv_buttons(True)

    def _keep_selected(self):
        s = self._selected()
        if s and not self.busy:
            self._set_keep(s[0], s[1])

    def _pv_box(self):
        self.update_idletasks()
        return max(self.pv_area.winfo_width() - 10, 220), max(self.pv_area.winfo_height() - 10, 220)

    def _show_preview(self, path: Path):
        self._pv_path = path
        self._photo = None
        self.pv_title.configure(text=path.name)
        for w in (self.pv_image, self.pv_text, self.pv_note):
            w.pack_forget()

        info = str(path.parent)
        try:
            st = path.stat()
            mod = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")
            info += self.t("pv_modified", size=fmt_size(st.st_size), mod=mod)
        except OSError:
            info += self.t("pv_inaccessible")

        ext = path.suffix.lower()
        extra = None
        try:
            if ext in IMAGE_EXTS and HAVE_PIL:
                dims = self._preview_image_pil(path)
                extra = f"{dims[0]}×{dims[1]} px"
            elif ext in TK_NATIVE_IMAGE_EXTS:
                self._preview_image_tk(path)
            elif ext in TEXT_EXTS:
                self._preview_text(path)
            elif ext in PDF_EXTS:
                extra = self._preview_pdf(path)
            elif ext in OFFICE_EXTS:
                extra = self._preview_office(path, ext)
            elif ext in ARCHIVE_EXTS:
                text, extra = extract_archive(path)
                self._show_text(text)
            elif ext in AUDIO_EXTS:
                text, extra = extract_audio(path)
                self._show_text(text)
            elif ext in OLD_OFFICE_EXTS:
                self._note(self.t("pv_old_office", ext=ext))
            elif ext in IMAGE_EXTS or ext in {".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}:
                self._note(self.t("pv_need_pil"))
            else:
                self._note(self.t("pv_unsupported", ext=ext or self.t("pv_no_ext")))
        except MissingDep as e:
            self._note(self.t("pv_need_dep", pkg=e.package))
        except Exception as e:  # noqa: BLE001
            self._note(self.t("pv_unavail", err=e))
        if extra:
            info += f" · {extra}"
        self.pv_info.configure(text=info)

    def _note(self, text):
        self.pv_note.configure(text=text)
        self.pv_note.pack(fill="both", expand=True)

    def _preview_image_pil(self, path):
        maxw, maxh = self._pv_box()
        with Image.open(path) as im:
            size = im.size
            try:
                im.draft("RGB", (maxw * 2, maxh * 2))
            except Exception:  # noqa: BLE001
                pass
            im = ImageOps.exif_transpose(im)
            im.thumbnail((maxw, maxh))
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA")
            self._photo = ImageTk.PhotoImage(im)
        self.pv_image.configure(image=self._photo)
        self.pv_image.pack(fill="both", expand=True)
        return size

    def _preview_image_tk(self, path):
        maxw, maxh = self._pv_box()
        img = tk.PhotoImage(file=str(path))
        factor = max(1, math.ceil(img.width() / maxw), math.ceil(img.height() / maxh))
        self._photo = img.subsample(factor) if factor > 1 else img
        self.pv_image.configure(image=self._photo)
        self.pv_image.pack(fill="both", expand=True)

    def _preview_text(self, path):
        with path.open("rb") as f:
            data = f.read(6000)
        if b"\x00" in data:
            self._note(self.t("pv_binary"))
            return
        self._show_text(data.decode("utf-8", errors="replace"))

    def _show_text(self, text):
        self.pv_text.configure(state="normal")
        self.pv_text.delete("1.0", "end")
        self.pv_text.insert("1.0", text[: PREVIEW_CHARS * 2])
        self.pv_text.configure(state="disabled")
        self.pv_text.pack(fill="both", expand=True)

    def _preview_pdf(self, path):
        maxw, maxh = self._pv_box()
        data, extra = extract_pdf(path, maxw, maxh)
        if data is None:
            self._note(self.t("pv_protected_pdf") + self.t("pv_open_suffix"))
            return self.t("pv_protected_pdf")
        self._photo = tk.PhotoImage(data=base64.b64encode(data).decode("ascii"))
        self.pv_image.configure(image=self._photo)
        self.pv_image.pack(fill="both", expand=True)
        return extra

    def _preview_office(self, path, ext):
        if ext in {".docx", ".docm"}:
            text, extra = extract_docx(path)
        elif ext in {".xlsx", ".xlsm"}:
            text, extra = extract_xlsx(path)
        else:
            text, extra = extract_pptx(path)
        self._show_text(text)
        return extra

    def _open_file(self):
        p = self._pv_path
        if not p:
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(p))  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p)])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(self.t("app_title"), self.t("err_open_file", err=e))

    def _show_in_folder(self):
        p = self._pv_path
        if not p:
            return
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen(["explorer", f"/select,{p}"])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p.parent)])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(self.t("app_title"), self.t("err_open_folder", err=e))


def _log_path() -> Path:
    """crash.log accanto all'eseguibile (o allo script)."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
    return base / "crash.log"


def main():
    import traceback

    try:
        try:  # nitidezza su Windows con schermi ad alta risoluzione
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
        App().mainloop()
    except BaseException:  # noqa: BLE001
        err = traceback.format_exc()
        try:
            _log_path().write_text(err, encoding="utf-8")
        except OSError:
            pass
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Dedupe", f"Startup error:\n\n{err[-1500:]}")
        except Exception:  # noqa: BLE001
            pass
        raise


if __name__ == "__main__":
    main()