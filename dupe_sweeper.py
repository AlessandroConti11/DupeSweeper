#!/usr/bin/env python3
"""
Dedupe - trova i file duplicati in una cartella (e sottocartelle) e sposta le copie in .ignore.

Avvio:  python dedupe_gui.py
"""

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import dupe_sweeper_core as core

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


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1000x640")
        self.minsize(780, 480)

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
            text="Doppio clic su un file per scegliere quale tenere in ciascun gruppo.",
            foreground="#666666",
        )
        hint.pack(anchor="w", padx=12)

        mid = ttk.Frame(self)
        mid.pack(fill="both", expand=True, **pad)
        cols = ("azione", "percorso", "dim")
        self.tree = ttk.Treeview(mid, columns=cols, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="File")
        self.tree.heading("azione", text="Azione")
        self.tree.heading("percorso", text="Cartella")
        self.tree.heading("dim", text="Dimensione")
        self.tree.column("#0", width=260, anchor="w")
        self.tree.column("azione", width=80, anchor="center", stretch=False)
        self.tree.column("percorso", width=480, anchor="w")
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
        n, i = int(gid[1:]), int(idx)
        self.groups[n]["keep"] = self.groups[n]["paths"][i]
        self._draw_group(n)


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