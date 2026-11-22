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


class MissingDep(Exception):
    """Manca una libreria opzionale necessaria per l'anteprima."""
 
    def __init__(self, package):
        super().__init__(package)
        self.package = package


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
            out.append(_("— Slide {n} —").format(n=re.findall(r"[0-9]+", n)[-1]))
            for line in _iter_paragraphs(z, n, a + "p", a + "t"):
                out.append(line)
                total += len(line)
    return ("\n".join(out) or _("(no text)")), ngettext("{n} slide", "{n} slides", len(slides)).format(n=len(slides))
 
 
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
 
    head = ", ".join(n for n, __ in sheets) if sheets else ""
    first = f"\n\n[{sheets[0][0]}]\n" if sheets else "\n\n"
    return head + first + ("\n".join(rows) or _("(empty)")), ngettext("{n} sheet", "{n} sheets", len(sheets)).format(n=len(sheets))
 
 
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
    return png, ngettext("{n} page", "{n} pages", pages).format(n=pages)
 
 
def extract_archive(path, max_entries=150):
    lines, total = [], 0
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
        total = len(infos)
        size = sum(i.file_size for i in infos)
        lines = [f"{fmt_size(i.file_size):>10}  {i.filename}" for i in infos[:max_entries]]
        head = ngettext("{n} file, {size}", "{n} files, {size}", total).format(n=total, size=fmt_size(size)) + "\n\n"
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
            return _("Archive format not supported for preview."), _("archive")
        if total > max_entries * 10:
            head = _("More than {n} files").format(n=total) + "\n\n"
        else:
            head = ngettext("{n} file", "{n} files", total).format(n=total) + "\n\n"
    if total > max_entries:
        lines.append(ngettext("… +{n} more file", "… +{n} more files", total - max_entries).format(n=total - max_entries))
    return head + "\n".join(lines), _("archive")
 
 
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
                text = "\n".join([
                    _("Duration: {value}").format(value=_fmt_duration(dur)),
                    _("Sample rate: {value} Hz").format(value=w.getframerate()),
                    _("Channels: {value}").format(value=w.getnchannels()),
                ])
            return text, _fmt_duration(dur)
        raise MissingDep("mutagen") from None
 
    try:
        f = mutagen.File(str(path), easy=True)
    except Exception:  # noqa: BLE001
        f = mutagen.File(str(path))
    if f is None or f.info is None:
        return _("Unrecognized audio format."), _("audio")
 
    info = f.info
    lines = []
    length = getattr(info, "length", None)
    if length:
        lines.append(_("Duration: {value}").format(value=_fmt_duration(length)))
    if getattr(info, "bitrate", 0):
        lines.append(_("Bitrate: {value} kbps").format(value=int(info.bitrate / 1000)))
    if getattr(info, "sample_rate", 0):
        lines.append(_("Sample rate: {value} Hz").format(value=info.sample_rate))
    if getattr(info, "channels", 0):
        lines.append(_("Channels: {value}").format(value=info.channels))
 
    tags = []
    if f.tags:
        labels = [
            ("title", N_("Title")),
            ("artist", N_("Artist")),
            ("album", N_("Album")),
            ("date", N_("Year")),
            ("genre", N_("Genre")),
            ("tracknumber", N_("Track")),
        ]
        for key, label in labels:
            try:
                val = f.tags.get(key)
            except Exception:  # noqa: BLE001
                val = None
            if val:
                tags.append(_("{label}: {value}").format(
                    label=_(label), value=", ".join(map(str, val)) if isinstance(val, list) else val))
    if tags:
        lines += [""] + tags
    return "\n".join(lines) or _("No details available."), (_fmt_duration(length) if length else _("audio"))
 