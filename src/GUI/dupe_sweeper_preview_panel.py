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


class PreviewPanelMixin:
    def _build_preview(self, paned):
            self.pv_box_frame = ttk.LabelFrame(paned, text=_("Preview"), padding=8)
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
            self.btn_keep = ttk.Button(btns, text=_("Keep this file"), command=self._keep_selected)
            self.btn_open = ttk.Button(btns, text=_("Open"), command=self._open_file)
            self.btn_folder = ttk.Button(
                btns, text=_("Show in folder"), command=self._show_in_folder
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
        self.pv_title.configure(text=_("No file selected"))
        self.pv_info.configure(text=_("Click a file in the list to preview it."))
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
            info += _("\n{size} · modified on {mod}").format(size=fmt_size(st.st_size), mod=mod)
        except OSError:
            info += _("\n(file not accessible)")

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
                self._note(_("Legacy Office files ({ext}) do not have built-in preview.\nUse “Open” to view with the default app.").format(ext=ext))
            elif ext in IMAGE_EXTS or ext in {".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}:
                self._note(_("Pillow is required to preview this image type:\npip install pillow\n\nOr use “Open”."))
            else:
                self._note(_("Preview not available for {ext} files.\nUse “Open” to view with the default app.").format(ext=ext or _("without extension")))
        except MissingDep as e:
            self._note(_("The {pkg} library is required for this preview:\npip install {pkg}\n\nOr use “Open”.").format(pkg=e.package))
        except Exception as e:  # noqa: BLE001
            self._note(_("Preview unavailable.\n({err})").format(err=e))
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
            self._note(_("Binary file: preview unavailable.\nUse “Open”."))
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
            self._note(_("Password-protected PDF") + _(".\nUse “Open” to view it."))
            return _("Password-protected PDF")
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
            messagebox.showerror(_("DupeSweeper - duplicate files"), _("Unable to open file:\n{err}").format(err=e))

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
            messagebox.showerror(_("Dedupe - duplicate files"), _("Unable to open folder:\n{err}").format(err=e))
