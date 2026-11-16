#!/usr/bin/env python3
"""
Dedupe - trova i file duplicati in una cartella (e sottocartelle) e sposta le copie in .ignore.

Avvio:  python dedupe_gui.py
"""

import base64
import datetime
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
from tkinter import filedialog, messagebox, ttk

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
PREVIEW_CHARS = 6000  # massimo testo mostrato nell'anteprima

APP_TITLE = "Dedupe - file duplicati"
COLOR_KEEP = "#1a7f37"
COLOR_MOVE = "#b42318"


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
# Ognuno ritorna (testo, dettaglio_breve) oppure, per il PDF, (png_bytes, dettaglio).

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
    return ("\n\n".join(out) or "(documento senza testo)"), "documento Word"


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
            out.append(f"— Diapositiva {re.findall(r'[0-9]+', n)[-1]} —")
            for line in _iter_paragraphs(z, n, a + "p", a + "t"):
                out.append(line)
                total += len(line)
    n_sl = len(slides)
    return ("\n".join(out) or "(presentazione senza testo)"), f"{n_sl} diapositiv{'a' if n_sl == 1 else 'e'}"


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
                        val = "VERO" if v.text == "1" else "FALSO"
                    else:
                        val = v.text if v is not None and v.text else ""
                    cells[idx] = val
                if cells:
                    rows.append(" | ".join(cells.get(i, "") for i in range(max(cells) + 1)))
                el.clear()
                if len(rows) >= max_rows:
                    break

    head = "Fogli: " + ", ".join(n for n, _ in sheets) if sheets else ""
    first = f"\n\n[{sheets[0][0]}] (prime {max_rows} righe)\n" if sheets else "\n\n"
    return head + first + ("\n".join(rows) or "(foglio vuoto)"), f"{len(sheets)} foglio" if len(sheets) == 1 else f"{len(sheets)} fogli"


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
            return None, "PDF protetto da password"
        pages = doc.page_count
        page = doc[0]
        zoom = min(maxw / page.rect.width, maxh / page.rect.height)
        zoom = max(0.2, min(zoom, 3.0))
        png = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).tobytes("png")
    finally:
        doc.close()
    return png, ("1 pagina" if pages == 1 else f"{pages} pagine")


def extract_archive(path, max_entries=150):
    lines, total = [], 0
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
        total = len(infos)
        size = sum(i.file_size for i in infos)
        lines = [f"{fmt_size(i.file_size):>10}  {i.filename}" for i in infos[:max_entries]]
        head = f"{total} file, {fmt_size(size)} decompressi\n\n"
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
            return "Non è un archivio con più file (o formato non supportato).\nUsa “Apri”.", "archivio"
        head = f"Almeno {total} file\n\n" if total > max_entries * 10 else f"{total} file\n\n"
    if total > max_entries:
        lines.append(f"… e altri {total - max_entries} file")
    return head + "\n".join(lines), "archivio"


def _fmt_duration(sec):
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def extract_audio(path):
    try:
        import mutagen
    except ImportError:
        if path.suffix.lower() == ".wav":  # fallback senza librerie
            import wave

            with wave.open(str(path), "rb") as w:
                dur = w.getnframes() / float(w.getframerate())
                text = (f"Durata: {_fmt_duration(dur)}\nFrequenza: {w.getframerate()} Hz\n"
                        f"Canali: {w.getnchannels()}")
            return text, _fmt_duration(dur)
        raise MissingDep("mutagen") from None

    try:
        f = mutagen.File(str(path), easy=True)
    except Exception:  # noqa: BLE001
        f = mutagen.File(str(path))
    if f is None or f.info is None:
        return "Formato audio non riconosciuto.", "audio"

    info = f.info
    lines = []
    length = getattr(info, "length", None)
    if length:
        lines.append(f"Durata: {_fmt_duration(length)}")
    if getattr(info, "bitrate", 0):
        lines.append(f"Bitrate: {int(info.bitrate / 1000)} kbps")
    if getattr(info, "sample_rate", 0):
        lines.append(f"Frequenza: {info.sample_rate} Hz")
    if getattr(info, "channels", 0):
        lines.append(f"Canali: {info.channels}")

    tags = []
    if f.tags:
        labels = [("title", "Titolo"), ("artist", "Artista"), ("album", "Album"),
                  ("date", "Anno"), ("genre", "Genere"), ("tracknumber", "Traccia")]
        for key, label in labels:
            try:
                val = f.tags.get(key)
            except Exception:  # noqa: BLE001
                val = None
            if val:
                tags.append(f"{label}: {', '.join(map(str, val)) if isinstance(val, list) else val}")
    if tags:
        lines += [""] + tags
    return "\n".join(lines) or "Nessun dettaglio disponibile.", (_fmt_duration(length) if length else "audio")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1260x700")
        self.minsize(960, 540)

        self.q = queue.Queue()
        self.cancel_flag = threading.Event()
        self.busy = False

        self.root_dir = None
        self.groups = []  # [{"paths": [Path], "keep": Path}]

        self.folder_var = tk.StringVar()
        self.copy_keep_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="Scegli una cartella e premi “Cerca duplicati”.")

        self._build_ui()
        self.after(100, self._poll_queue)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="Cartella:").pack(side="left")
        self.entry = ttk.Entry(top, textvariable=self.folder_var)
        self.entry.pack(side="left", fill="x", expand=True, padx=8)
        self.btn_browse = ttk.Button(top, text="Sfoglia…", command=self.browse)
        self.btn_browse.pack(side="left")
        self.btn_scan = ttk.Button(top, text="Cerca duplicati", command=self.start_scan)
        self.btn_scan.pack(side="left", padx=(8, 0))

        hint = ttk.Label(
            self,
            text="Clic su un file per l'anteprima; doppio clic (o “Tieni questo file”) per sceglierlo come quello da tenere.",
            foreground="#666666",
        )
        hint.pack(anchor="w", padx=12)

        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, **pad)
        mid = ttk.Frame(paned)
        paned.add(mid, weight=3)
        self._build_preview(paned)
        cols = ("azione", "percorso", "dim")
        self.tree = ttk.Treeview(mid, columns=cols, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="File")
        self.tree.heading("azione", text="Azione")
        self.tree.heading("percorso", text="Cartella")
        self.tree.heading("dim", text="Dimensione")
        self.tree.column("#0", width=210, anchor="w")
        self.tree.column("azione", width=70, anchor="center", stretch=False)
        self.tree.column("percorso", width=300, anchor="w")
        self.tree.column("dim", width=90, anchor="e", stretch=False)
        self.tree.tag_configure("keep", foreground=COLOR_KEEP)
        self.tree.tag_configure("move", foreground=COLOR_MOVE)
        self.tree.tag_configure("group", font=("TkDefaultFont", 9, "bold"))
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
        self.btn_apply = ttk.Button(row, text="Applica (sposta in .ignore)", command=self.apply)
        self.btn_apply.pack(side="right")
        self.btn_cancel = ttk.Button(row, text="Annulla", command=self.cancel)
        self.btn_cancel.pack(side="right", padx=(0, 8))
        ttk.Checkbutton(
            row, text="Copia anche il file tenuto in .ignore", variable=self.copy_keep_var
        ).pack(side="right", padx=(0, 16))

        self._update_buttons()

    def _update_buttons(self):
        idle = not self.busy
        self.btn_browse.configure(state="normal" if idle else "disabled")
        self.btn_scan.configure(state="normal" if idle else "disabled")
        self.entry.configure(state="normal" if idle else "disabled")
        self.btn_apply.configure(state="normal" if idle and self.groups else "disabled")
        self.btn_cancel.configure(state="normal" if self.busy else "disabled")

    # ------------------------------------------------------------- actions
    def browse(self):
        folder = filedialog.askdirectory(title="Scegli la cartella di partenza")
        if folder:
            self.folder_var.set(folder)

    def start_scan(self):
        folder = Path(self.folder_var.get().strip()).expanduser()
        if not folder.is_dir():
            messagebox.showerror(APP_TITLE, "Seleziona una cartella valida.")
            return
        self.root_dir = folder.resolve()
        self._clear_results()
        self.status_var.set("Scansione in corso…")
        self._start_worker(
            "scan",
            lambda: core.find_duplicates(
                self.root_dir, progress=self._progress_cb, cancel=self.cancel_flag.is_set
            ),
        )

    def apply(self):
        if not self.groups:
            return
        plan = []
        for g in self.groups:
            dups = [p for p in g["paths"] if p != g["keep"]]
            plan.append((g["keep"], dups))
        n_move = sum(len(d) for _, d in plan)
        copy_keep = self.copy_keep_var.get()
        msg = (
            f"Verranno spostati {n_move} file in:\n{self.root_dir / core.IGNORE_DIR_NAME}\n"
        )
        if copy_keep:
            msg += f"e copiati lì anche i {len(plan)} file tenuti.\n"
        msg += "\nProcedere?"
        if not messagebox.askyesno(APP_TITLE, msg):
            return
        self.status_var.set("Spostamento in corso…")
        self._start_worker(
            "apply",
            lambda: core.apply_plan(
                self.root_dir,
                plan,
                copy_keep=copy_keep,
                progress=self._progress_cb,
                cancel=self.cancel_flag.is_set,
            ),
        )

    def cancel(self):
        self.cancel_flag.set()
        self.status_var.set("Annullamento in corso…")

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
                self.status_var.set(f"Scansione… {done} file esaminati")
            else:
                if str(self.progress.cget("mode")) != "determinate":
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=max(total, 1))
                self.progress.configure(maximum=max(total, 1), value=done)
                label = "Calcolo impronte" if stage == "hash" else "Spostamento"
                self.status_var.set(f"{label}… {done}/{total}")
            return

        self._finish_busy()

        if kind == "scan":
            self._show_groups(data)
        elif kind == "apply":
            moved, copied, errors = data
            self._clear_results()
            msg = f"Fatto: {moved} file spostati, {copied} copiati in .ignore."
            self.status_var.set(msg)
            if errors:
                messagebox.showwarning(
                    APP_TITLE, msg + "\n\nErrori:\n" + "\n".join(errors[:15])
                    + ("\n…" if len(errors) > 15 else "")
                )
            else:
                messagebox.showinfo(APP_TITLE, msg)
        elif kind == "cancelled":
            self._clear_results()
            self.status_var.set("Operazione annullata.")
        elif kind == "error":
            self.status_var.set("Errore.")
            messagebox.showerror(APP_TITLE, f"Si è verificato un errore:\n{data}")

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
            self.status_var.set("Nessun file duplicato trovato.")
            self._update_buttons()
            return
        for n in range(len(self.groups)):
            self._draw_group(n)
        n_dups = sum(len(g["paths"]) - 1 for g in self.groups)
        saved = sum(file_size(g["paths"][0]) * (len(g["paths"]) - 1) for g in self.groups)
        self.status_var.set(
            f"{len(self.groups)} gruppi, {n_dups} file duplicati (≈ {fmt_size(saved)} recuperabili)."
        )
        self._update_buttons()

    def _draw_group(self, n):
        g = self.groups[n]
        gid = f"g{n}"
        size = fmt_size(file_size(g["paths"][0]))
        if self.tree.exists(gid):
            self.tree.delete(*self.tree.get_children(gid))
        else:
            self.tree.insert(
                "", "end", iid=gid,
                text=f"Gruppo {n + 1} — {len(g['paths'])} file uguali",
                values=("", "", size), open=True, tags=("group",),
            )
        for i, p in enumerate(g["paths"]):
            keep = p == g["keep"]
            self.tree.insert(
                gid, "end", iid=f"{gid}:{i}", text=p.name,
                values=("TIENI" if keep else "SPOSTA", str(p.parent), size),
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
        self.tree.selection_set(f"g{n}:{i}")  # mantiene selezione e anteprima

    # ------------------------------------------------------------- preview
    def _build_preview(self, paned):
        box = ttk.LabelFrame(paned, text="Anteprima", padding=8)
        paned.add(box, weight=2)
        self.pv_title = ttk.Label(box, wraplength=400, font=("TkDefaultFont", 10, "bold"))
        self.pv_title.pack(anchor="w")
        self.pv_info = ttk.Label(box, wraplength=400, justify="left", foreground="#555555")
        self.pv_info.pack(anchor="w", pady=(2, 8))

        self.pv_area = ttk.Frame(box)
        self.pv_area.pack(fill="both", expand=True)
        self.pv_area.pack_propagate(False)
        self.pv_image = ttk.Label(self.pv_area, anchor="center")
        self.pv_text = tk.Text(
            self.pv_area, wrap="word", state="disabled", relief="flat", background="#f6f6f6"
        )
        self.pv_note = ttk.Label(
            self.pv_area, anchor="center", justify="center", wraplength=380, foreground="#666666"
        )

        btns = ttk.Frame(box)
        btns.pack(fill="x", pady=(8, 0))
        self.btn_keep = ttk.Button(btns, text="Tieni questo file", command=self._keep_selected)
        self.btn_open = ttk.Button(btns, text="Apri", command=self._open_file)
        self.btn_folder = ttk.Button(btns, text="Mostra nella cartella", command=self._show_in_folder)
        for b in (self.btn_keep, self.btn_open, self.btn_folder):
            b.pack(side="left", padx=(0, 6))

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
        self.pv_title.configure(text="Nessun file selezionato")
        self.pv_info.configure(text="Clicca su un file dell'elenco per vederne l'anteprima.")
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
            info += f"\n{fmt_size(st.st_size)} · modificato il {mod}"
        except OSError:
            info += "\n(file non accessibile)"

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
                self._note(f"I vecchi file Office ({ext}) non hanno un'anteprima integrata.\n"
                           "Usa “Apri” per vederlo con il programma associato.")
            elif ext in IMAGE_EXTS or ext in {".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}:
                self._note("Per l'anteprima di questo tipo di immagine serve Pillow:\n"
                           "pip install pillow\n\nOppure usa “Apri”.")
            else:
                self._note(f"Anteprima non disponibile per i file {ext or 'senza estensione'}.\n"
                           "Usa “Apri” per vederlo con il programma associato.")
        except MissingDep as e:
            self._note(f"Per questa anteprima serve la libreria {e.package}:\n"
                       f"pip install {e.package}\n\nOppure usa “Apri”.")
        except Exception as e:  # noqa: BLE001
            self._note(f"Anteprima non disponibile.\n({e})")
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
                im.draft("RGB", (maxw * 2, maxh * 2))  # decodifica veloce per JPEG grandi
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
            self._note("File binario: anteprima non disponibile.\nUsa “Apri”.")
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
            self._note(extra + ".\nUsa “Apri” per vederlo.")
            return extra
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
            messagebox.showerror(APP_TITLE, f"Impossibile aprire il file:\n{e}")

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
            messagebox.showerror(APP_TITLE, f"Impossibile aprire la cartella:\n{e}")


def _log_path() -> Path:
    """crash.log accanto all'eseguibile (o allo script)."""
    import sys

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
            messagebox.showerror(APP_TITLE, f"Errore all'avvio:\n\n{err[-1500:]}")
        except Exception:  # noqa: BLE001
            pass
        raise


if __name__ == "__main__":
    main()