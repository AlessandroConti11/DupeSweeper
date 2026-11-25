#!/usr/bin/env python3
"""
Dedupe - trova i file duplicati in una cartella (e sottocartelle) e sposta le copie in .ignore.

WINDOWS
da ROOT
- python -m PyInstaller --clean --noconfirm --onedir --noconsole --name DupeSweeper --paths "src" --icon "assets\dupe_sweeper.ico" --add-data "locale;locale" --add-data "assets\dupe_sweeper.ico;." --add-data "assets\dupe_sweeper.png;assets" .\src\GUI\dupe_sweeper_gui.py
- download Inno Setup
- packaging\Windows\DupeSweeper.iss --> compilare su Inno

LINUX
- python3 -m PyInstaller --clean --noconfirm --onedir --noconsole --name DupeSweeper --add-data "locale:locale" --add-data "dupe_sweeper.png:." dupe_sweeper.py
- download https://github.com/AppImage/appimagetool/releases --> appimagetool-x86_64.AppImage
- ARCH=x86_64 ./appimagetool-x86_64.AppImage DupeSweeper.AppDir DupeSweeper-x86_64.AppImage


 
Avvio:  python dupe_sweeper.py 
"""
 
 
 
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


from dupe_sweeper_preview_panel import PreviewPanelMixin
from dupe_sweeper_appearance import AppearanceMixin
from dupe_sweeper_results import ResultsMixin

 
# Pillow è opzionale: senza, l'anteprima delle immagini funziona solo per PNG/GIF.
try:
    from PIL import Image, ImageOps, ImageTk
 
    HAVE_PIL = True
except Exception:  # noqa: BLE001
    HAVE_PIL = False
 

if HAVE_PIL:
    try:  # HEIC/HEIF (foto iPhone) se è installato pillow-heif
        import pillow_heif
 
        pillow_heif.register_heif_opener()
        IMAGE_EXTS |= {".heic", ".heif"}
    except Exception:  # noqa: BLE001
        pass


 
# -------------------------------------------------------------- app principale
class App(AppearanceMixin, PreviewPanelMixin, ResultsMixin, tk.Tk):
    def __init__(self):
        super().__init__(className="DupeSweeper")
        if sys.platform.startswith("win"):
            try:
                self.iconbitmap(default=str(_resource_path("dupe_sweeper.ico")))
            except tk.TclError:
                pass  # icona mancante o non valida: si usa quella di default
        if not sys.platform.startswith("win"):
            try:
                self._icon_img = tk.PhotoImage(file=str(_resource_path("dupe_sweeper.png")))
                self.iconphoto(True, self._icon_img)
            except tk.TclError:
                pass
        self.settings = load_settings()
        self.lang = set_language(self._resolve_language())
        self.theme_name = self._resolve_theme()
        self.palette = THEMES[self.theme_name]
 
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass
 
        self._init_fonts()
 
        self.title(_("DupeSweeper"))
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
        self.status_var = tk.StringVar(value=_("Choose a folder and click “Find duplicates”."))
 
        self._build_ui()
        self._apply_theme()
        self._apply_font_layout(self.font_pct / 100)
        self._sync_filter_ui()
        self.after(100, self._poll_queue)
 
    
    
    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}
        dest = self.settings["ignore_dir_name"]
 
        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        self.lbl_folder = ttk.Label(top, text=_("Folder:"))
        self.lbl_folder.pack(side="left")
        self.entry = ttk.Entry(top, textvariable=self.folder_var)
        self.entry.pack(side="left", fill="x", expand=True, padx=8)
        self.btn_browse = ttk.Button(top, text=_("Browse…"), command=self.browse)
        self.btn_browse.pack(side="left")
        self.btn_scan = ttk.Button(top, text=_("Find duplicates"), command=self.start_scan)
        self.btn_scan.pack(side="left", padx=(8, 0))
        self.btn_settings = ttk.Button(top, text=_("Settings…"), command=self.open_settings)
        self.btn_settings.pack(side="left", padx=(8, 0))
 
        filter_row = ttk.Frame(self)
        filter_row.pack(fill="x", padx=10, pady=(0, 5))
        self.lbl_file_types = ttk.Label(filter_row, text=_("File types:"))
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
            filter_row, text=_("Extensions…"), command=self._edit_custom_extensions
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
 
        self.lbl_hint = ttk.Label(self, text=_("Click a file to preview; double-click (or “Keep this file”) to mark it as the one to keep; space bar or right-click to skip a group."), style="Muted.TLabel")
        self.lbl_hint.pack(anchor="w", padx=12)
 
        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, **pad)
        mid = ttk.Frame(paned)
        paned.add(mid, weight=3)
        self._build_preview(paned)
 
        cols = ("azione", "percorso", "dim")
        self.tree = ttk.Treeview(mid, columns=cols, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text=_("File"))
        self.tree.heading("azione", text=_("Action"))
        self.tree.heading("percorso", text=_("Folder"))
        self.tree.heading("dim", text=_("Size"))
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
        self.tree.bind("<space>", self.on_toggle_skip)
        self.tree.bind("<Button-3>", self.on_right_click)
        if sys.platform == "darwin":
            self.tree.bind("<Button-2>", self.on_right_click)  # tasto destro su macOS
 
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", **pad)
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x", pady=(0, 6))
 
        row = ttk.Frame(bottom)
        row.pack(fill="x")
        ttk.Label(row, textvariable=self.status_var).pack(side="left")
        self.btn_apply = ttk.Button(row, text=_("Apply (move to {dest})").format(dest=dest), command=self.apply)
        self.btn_apply.pack(side="right")
        self.btn_cancel = ttk.Button(row, text=_("Cancel"), command=self.cancel)
        self.btn_cancel.pack(side="right", padx=(0, 8))
        self.chk_copy_keep = ttk.Checkbutton(
            row, text=_("Also copy kept file to {dest}").format(dest=dest), variable=self.copy_keep_var
        )
        self.chk_copy_keep.pack(side="right", padx=(0, 16))
 
        self._update_buttons()
 
    def _sync_filter_ui(self):
        items = self._filter_display_items()
        keys = [k for k, __ in items]
        labels = [lbl for __, lbl in items]
        self.filter_combo.configure(values=labels)
        if self.current_filter_key not in keys:
            self.current_filter_key = "all"
        idx = keys.index(self.current_filter_key)
        self.filter_combo.current(idx)
        self.filter_var.set(labels[idx])
 
        if self.current_filter_key == "custom":
            names = ", ".join(sorted(self.custom_extensions))
            self.filter_detail_var.set(
                _("{name} ({count}): {exts}").format(name=_("Custom"), count=len(self.custom_extensions), exts=names)
            )
            return
 
        extensions = FILTER_PRESETS.get(self.current_filter_key)
        if extensions is None:
            self.filter_detail_var.set(_("All formats: no extension filter applied."))
        else:
            names = ", ".join(sorted(extensions))
            self.filter_detail_var.set(
                _("{name} ({count}): {exts}").format(name=labels[idx], count=len(extensions), exts=names)
            )
 
    def _on_filter_selected(self, _event=None):
        items = self._filter_display_items()
        idx = self.filter_combo.current()
        if idx < 0 or idx >= len(items):
            return
        key, __ = items[idx]
        if key == "custom":
            self._edit_custom_extensions()
            return
        self.current_filter_key = key
        self._sync_filter_ui()
        self._persist_state()
 
    def _edit_custom_extensions(self):
        current = ", ".join(sorted(self.custom_extensions))
        value = simpledialog.askstring(
            _("DupeSweeper - duplicate files"),
            _("Enter extensions to compare, separated by commas.\nExample: .pdf, .jpg, .jpeg, .png"),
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
            messagebox.showwarning(_("DupeSweeper - duplicate files"), _("Enter at least one valid extension, e.g. .pdf or .jpg."))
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
        self.btn_apply.configure(state="normal" if idle and any(not g["skip"] for g in self.groups) else "disabled")
        self.btn_cancel.configure(state="normal" if self.busy else "disabled")
 
    # ------------------------------------------------------------- actions
    def open_settings(self):
        if not self.busy:
            SettingsDialog(self)
 
    def browse(self):
        initial = self.folder_var.get().strip() or None
        folder = filedialog.askdirectory(
            title=_("Choose starting folder"),
            initialdir=initial if initial and Path(initial).is_dir() else None,
        )
        if folder:
            self.folder_var.set(folder)
            self._persist_state()
 
    def start_scan(self):
        folder = Path(self.folder_var.get().strip()).expanduser()
        if not folder.is_dir():
            messagebox.showerror(_("DupeSweeper - duplicate files"), _("Please select a valid folder."))
            return
        self.root_dir = folder.resolve()
        self.folder_var.set(str(self.root_dir))
        self._persist_state()
 
        extensions = self._selected_extensions()
        if extensions == set():
            messagebox.showwarning(_("DupeSweeper - duplicate files"), _("The custom filter has no extensions."))
            return
        self._clear_results()
        if extensions is None:
            filter_label = _("All files").lower()
        else:
            filter_label = ", ".join(sorted(extensions))
        self.status_var.set(_("Scanning ({filter})…").format(filter=filter_label))
 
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
            if g["skip"]:
                continue
            dups = [p for p in g["paths"] if p != g["keep"]]
            plan.append((g["keep"], dups))
        if not plan:
            return
        n_move = sum(len(d) for __, d in plan)
        copy_keep = self.copy_keep_var.get()
        msg = ngettext("{n_move} file will be moved to:\n{dest_path}\n", "{n_move} files will be moved to:\n{dest_path}\n", n_move).format(n_move=n_move, dest_path=self.root_dir / dest_name)
        if copy_keep:
            msg += ngettext("and the {n_keep} kept file will also be copied there.\n", "and the {n_keep} kept files will also be copied there.\n", len(plan)).format(n_keep=len(plan))
        msg += _("\nProceed?")
        if not messagebox.askyesno(_("DupeSweeper - duplicate files"), msg):
            return
        self.status_var.set(_("Moving files…"))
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
        self.status_var.set(_("Cancelling…"))
 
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
                self.status_var.set(_("Scanning… {done} files checked").format(done=done))
            else:
                if str(self.progress.cget("mode")) != "determinate":
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=max(total, 1))
                self.progress.configure(maximum=max(total, 1), value=done)
                label = _("Computing hashes") if stage == "hash" else _("Moving")
                self.status_var.set(f"{label}… {done}/{total}")
            return
 
        self._finish_busy()
 
        if kind == "scan":
            self._show_groups(data)
        elif kind == "apply":
            moved, copied, errors = data
            dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)
            self._after_apply()
            msg = ngettext("Done: {moved} file moved, {copied} copied to {dest}.", "Done: {moved} files moved, {copied} copied to {dest}.", moved).format(moved=moved, copied=copied, dest=dest_name)
            self.status_var.set(msg)
            if errors:
                messagebox.showwarning(
                    _("DupeSweeper - duplicate files"),
                    msg
                    + _("\n\nErrors:\n")
                    + "\n".join(errors[:15])
                    + ("\n…" if len(errors) > 15 else ""),
                )
            else:
                messagebox.showinfo(_("DupeSweeper - duplicate files"), msg)
        elif kind == "cancelled":
            self._clear_results()
            self.status_var.set(_("Operation cancelled."))
        elif kind == "error":
            self.status_var.set(_("Error."))
            messagebox.showerror(_("DupeSweeper - duplicate files"), _("An error occurred:\n{err}").format(err=data))
 
    def _finish_busy(self):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0, maximum=100)
        self.busy = False
        self._update_buttons()
 
    # ------------------------------------------------------------- results
    
    # ------------------------------------------------------------- preview
    
    
 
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