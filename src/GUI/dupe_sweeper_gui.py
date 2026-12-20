import queue
import re
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont

# The root folder of the project, i.e. the parent of the folder that contains this script.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import dupe_sweeper_core as core
import dupe_sweeper_similarity as sim
from dupe_sweeper_constants import FILTER_PRESETS
from dupe_sweeper_criteria import order_exact_groups
from dupe_sweeper_paths import _resource_path
from dupe_sweeper_i18n import _, ngettext, set_language
from dupe_sweeper_theme import THEMES
from dupe_sweeper_settings import load_settings, similar_cache_path
from dupe_sweeper_settings_dialog import SettingsDialog
from dupe_sweeper_preview_panel import PreviewPanelMixin
from dupe_sweeper_appearance import AppearanceMixin
from dupe_sweeper_results import ResultsMixin
from dupe_sweeper_undo import undo_last, undo_preview


class App(AppearanceMixin, PreviewPanelMixin, ResultsMixin, tk.Tk):
    """
    Class that implements the main window of Dupe Sweeper: it builds the interface, starts the search (of the identical
    files or of the similar images), the application of the plan and its undo in a worker thread, and shows their
    progress and result.

    @note The groups of duplicates are shown and handled by the results mixin, the preview by the preview panel
    mixin, and the theme, fonts and texts by the appearance mixin.
    """


    def __init__(self) -> None:
        """
        Function that creates the main window: icon, settings, language, theme, fonts, geometry, state variables and
        user interface.

        @note The window polls the worker queue every 100 ms.
        """


        super().__init__(className="DupeSweeper")

        # set the icon of the window, in the format suited to the platform
        if sys.platform.startswith("win"):
            try:
                self.iconbitmap(default=str(_resource_path("dupe_sweeper.ico")))
            except tk.TclError:
                # missing or invalid icon: the default one is used
                pass
        if not sys.platform.startswith("win"):
            try:
                # The icon of the window, kept as attribute so that it is not garbage collected.
                self._icon_img = tk.PhotoImage(file=str(_resource_path("dupe_sweeper.png")))
                self.iconphoto(True, self._icon_img)
            except tk.TclError:
                pass

        # The settings of the user.
        self.settings = load_settings()
        # The code of the language in use.
        self.lang = set_language(self._resolve_language())
        # The name of the theme in use.
        self.theme_name = self._resolve_theme()
        # The colors of the theme in use.
        self.palette = THEMES[self.theme_name]

        # The ttk style of the window, using the "clam" theme when available.
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self._init_fonts()

        # set the title and the initial size of the window, scaled by the font scale and limited by the screen
        self.title(_("DupeSweeper"))
        # The font scale as a factor (1 is 100%).
        scale = self.font_pct / 100
        self.geometry(
            f"{min(int(1260 * scale), self.winfo_screenwidth() - 40)}"
            f"x{min(int(700 * scale), self.winfo_screenheight() - 80)}"
        )

        # The queue where the worker thread puts its messages for the interface.
        self.q = queue.Queue()
        # The flag set when the user cancels the running operation.
        self.cancel_flag = threading.Event()
        # True while the worker thread is running.
        self.busy = False

        # The root folder of the last search, or None before the first one.
        self.root_dir = None
        # The groups of duplicates, as [{"paths": [Path], "keeps": {Path}, "skip": bool}].
        self.groups = []
        # The result of the last search of similar images, or None (it makes the groups again with another threshold).
        self.similar_result = None
        # The note on the images that were not compared, added to the summary of the results.
        self._skipped_note = ""
        # The kind of the operation of the worker thread ("scan", "similar", "regroup", "apply", "undo").
        self._worker_kind = ""
        # The pending call that makes the groups again, after the slider of the threshold stopped.
        self._regroup_job = None

        # The folder typed or chosen by the user.
        self.folder_var = tk.StringVar(value=self.settings.get("last_folder", ""))
        # The "also copy the kept file" option, starting from the default in the settings.
        self.copy_keep_var = tk.BooleanVar(value=self.settings.get("default_copy_keep", True))
        # The extensions of the custom filter.
        self.custom_extensions = set(self.settings.get("custom_extensions", []))
        # The key of the file type filter in use.
        self.current_filter_key = self.settings.get("last_filter_key", "all")
        # fall back to all the files if the saved filter does not exist anymore
        if self.current_filter_key not in (*FILTER_PRESETS.keys(), "custom"):
            self.current_filter_key = "all"

        # The search mode in use: "exact" (identical files) or "similar" (similar images, which needs Pillow).
        self.mode_var = tk.StringVar(value=self.settings["last_search_mode"] if sim.HAVE_PIL else "exact")
        # The threshold of the similar images in bits, moved by the slider.
        self.threshold_var = tk.DoubleVar(value=self.settings["similar_threshold"])
        # The text that describes the threshold.
        self.threshold_text_var = tk.StringVar()
        # The options of the groups shown now (threshold, mirrors, criteria), see _search_options.
        self._shown_options = None

        # The text shown in the filter combobox.
        self.filter_var = tk.StringVar()
        # The description of the filter, with its extensions.
        self.filter_detail_var = tk.StringVar()
        # The text of the status line.
        self.status_var = tk.StringVar()

        # build the interface and apply theme, font layout and filter
        self._build_ui()
        self._apply_theme()
        self._apply_font_layout(self.font_pct / 100)
        self._sync_filter_ui()
        self._sync_mode_ui()
        self.status_var.set(self._idle_text())
        self.after(100, self._poll_queue)


    def _build_ui(self) -> None:
        """
        Function that builds all the widgets of the main window.

        The window has the folder row, the mode row, the filter row, the similarity row (only in the mode of the similar
        images), a hint, a paned area with the tree of the groups and the preview panel, and a bottom bar with the
        progress bar, the status line and the action buttons.
        """


        # The common padding of the main blocks.
        pad = {"padx": 10, "pady": 6}
        # The name of the destination folder, shown in the texts.
        dest = self.settings["ignore_dir_name"]

        # folder row: label, entry, browse, search and settings buttons
        # The frame of the folder row.
        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        self.lbl_folder = ttk.Label(top, text=_("Folder:"))
        self.lbl_folder.pack(side="left")
        self.entry = ttk.Entry(top, textvariable=self.folder_var)
        self.entry.pack(side="left", fill="x", expand=True, padx=8)
        self.btn_browse = ttk.Button(top, text=_("Browse…"), command=self.browse)
        self.btn_browse.pack(side="left")
        self.btn_scan = ttk.Button(top, text=self._scan_button_text(), command=self.start_scan)
        self.btn_scan.pack(side="left", padx=(8, 0))
        self.btn_undo = ttk.Button(top, text=_("Undo last operation"), command=self.undo)
        self.btn_undo.pack(side="left", padx=(8, 0))
        self.btn_settings = ttk.Button(top, text=_("Settings…"), command=self.open_settings)
        self.btn_settings.pack(side="left", padx=(8, 0))

        # mode row: identical files or similar images
        # The frame of the mode row.
        self.mode_row = ttk.Frame(self)
        self.mode_row.pack(fill="x", padx=10, pady=(0, 5))
        self.lbl_mode = ttk.Label(self.mode_row, text=_("Search for:"))
        self.lbl_mode.pack(side="left")
        self.rb_exact = ttk.Radiobutton(
            self.mode_row, text=_("Identical files"), value="exact", variable=self.mode_var, command=self._on_mode_changed
        )
        self.rb_exact.pack(side="left", padx=(8, 0))
        self.rb_similar = ttk.Radiobutton(
            self.mode_row, text=_("Similar images"), value="similar", variable=self.mode_var, command=self._on_mode_changed
        )
        self.rb_similar.pack(side="left", padx=(12, 0))
        # The note shown when the similar images cannot be searched.
        self.lbl_no_pillow = ttk.Label(self.mode_row, text=_("(requires the Pillow library)"), style="Muted.TLabel")
        if not sim.HAVE_PIL:
            self.lbl_no_pillow.pack(side="left", padx=(8, 0))

        # filter row: label, combobox, custom extensions button and description
        # The frame of the filter row.
        self.filter_row = ttk.Frame(self)
        self.filter_row.pack(fill="x", padx=10, pady=(0, 5))
        self.lbl_file_types = ttk.Label(self.filter_row, text=_("File types:"))
        self.lbl_file_types.pack(side="left")
        self.filter_combo = ttk.Combobox(
            self.filter_row,
            textvariable=self.filter_var,
            state="readonly",
            width=22,
        )
        self.filter_combo.pack(side="left", padx=(8, 8))
        self.filter_combo.bind("<<ComboboxSelected>>", self._on_filter_selected)
        self.btn_custom_filter = ttk.Button(
            self.filter_row, text=_("Extensions…"), command=self._edit_custom_extensions
        )
        self.btn_custom_filter.pack(side="left")
        self.filter_detail_label = ttk.Label(
            self.filter_row,
            textvariable=self.filter_detail_var,
            style="Muted.TLabel",
            wraplength=400,
            justify="left",
        )
        self.filter_detail_label.pack(side="left", padx=(10, 0), fill="x", expand=True)
        self.filter_detail_label.bind("<Configure>", self._on_filter_detail_configure)

        # similarity row (shown only in the mode of the similar images): presets, slider and description
        # The frame of the similarity row, not shown until the mode of the similar images is chosen.
        self.sim_row = ttk.Frame(self)
        self.lbl_similarity = ttk.Label(self.sim_row, text=_("Similarity:"))
        self.lbl_similarity.pack(side="left")
        # The buttons of the presets, as (key of the preset, button).
        self.preset_buttons = []

        # one button for each preset (key is the preset, bits its threshold)
        for key, bits in sim.PRESETS:
            btn = ttk.Button(self.sim_row, text=self._preset_label(key), command=lambda v=bits: self._set_threshold(v))
            btn.pack(side="left", padx=(8, 0))
            self.preset_buttons.append((key, btn))
        self.scale = ttk.Scale(
            self.sim_row,
            from_=sim.THRESHOLD_MIN,
            to=sim.THRESHOLD_MAX,
            orient="horizontal",
            variable=self.threshold_var,
            command=self._on_threshold_move,
        )
        self.scale.pack(side="left", fill="x", expand=True, padx=12)
        self.scale.bind("<ButtonRelease-1>", self._schedule_regroup)
        self.scale.bind("<KeyRelease>", self._schedule_regroup)
        self.lbl_threshold = ttk.Label(self.sim_row, textvariable=self.threshold_text_var, width=34)
        self.lbl_threshold.pack(side="left")

        # hint on how to use the tree
        self.lbl_hint = ttk.Label(self, text=self._hint_text(), style="Muted.TLabel")
        self.lbl_hint.pack(anchor="w", padx=12)

        # paned area: tree of the groups on the left, preview panel on the right
        # The paned window that splits the tree and the preview.
        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, **pad)
        # The frame that contains the tree and its scrollbars.
        mid = ttk.Frame(paned)
        paned.add(mid, weight=3)
        self._build_preview(paned)

        # tree of the groups: columns, headings and tag of the group rows
        # The identifiers of the columns of the tree (the file name is in the column "#0").
        cols = ("azione", "percorso", "dim", "res", "dist")
        self.tree = ttk.Treeview(mid, columns=cols, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text=_("File"))
        self.tree.heading("azione", text=_("Action"))
        self.tree.heading("percorso", text=_("Folder"))
        self.tree.heading("dim", text=_("Size"))
        self.tree.heading("res", text=_("Resolution"))
        self.tree.heading("dist", text=_("Distance (bits)"))
        self.tree.column("#0", width=210, anchor="w")
        self.tree.column("azione", width=70, anchor="center", stretch=False)
        self.tree.column("percorso", width=300, anchor="w")
        self.tree.column("dim", width=90, anchor="e", stretch=False)
        self.tree.column("res", width=100, anchor="e", stretch=False)
        self.tree.column("dist", width=110, anchor="e", stretch=False)
        self.tree.tag_configure("group", font=self.font_bold)

        # scrollbars of the tree
        # The vertical scrollbar of the tree.
        ysb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        # The horizontal scrollbar of the tree.
        xsb = ttk.Scrollbar(mid, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ysb.grid(row=0, column=1, sticky="ns")
        xsb.grid(row=1, column=0, sticky="ew")
        mid.rowconfigure(0, weight=1)
        mid.columnconfigure(0, weight=1)
        # events of the tree: double click keeps a file, space and right click skip a group
        self.tree.bind("<Double-1>", self.on_double_click)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<space>", self.on_toggle_skip)
        self.tree.bind("<Button-3>", self.on_right_click)
        if sys.platform == "darwin":
            # right button on macOS
            self.tree.bind("<Button-2>", self.on_right_click)

        # bottom bar: progress bar, status line and action buttons
        # The frame of the bottom bar.
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", **pad)
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x", pady=(0, 6))

        # The row that contains the status line and the buttons.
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

    def _preset_label(self, key: str) -> str:
        """
        Function that gives the translated name of a preset of the threshold.

        :param key: the key of the preset, one of those of sim.PRESETS.
        :return: the name of the preset.
        """


        return {"almost_identical": _("Almost identical"), "similar": _("Similar"), "wide": _("Wide")}[key]

    def _threshold(self) -> int:
        """
        Function that reads the threshold set with the slider.

        :return: the threshold in bits, an integer inside the allowed range.
        """


        return max(sim.THRESHOLD_MIN, min(sim.THRESHOLD_MAX, int(round(self.threshold_var.get()))))

    def _search_options(self) -> tuple[int, bool, tuple[str, ...]]:
        """
        Function that reads the options that decide the groups of similar images.

        @note If they change after a search, the groups are made again without reading the files.

        :return: the tuple (threshold in bits, True if the mirrored images are searched, criteria that choose the image to
            keep).
        """


        return self._threshold(), bool(self.settings["find_mirrored"]), tuple(self.settings["keep_criteria"])

    def _update_threshold_text(self) -> None:
        """
        Function that describes the threshold: bits, percentage and, if it is one of the presets, its name.
        """


        # The threshold in bits.
        bits = self._threshold()
        # The description of the threshold.
        text = _("{bits} of {total} bits ({pct:.1f}%)").format(bits=bits, total=sim.HASH_BITS, pct=sim.percent(bits))

        # add the name of the preset that has this threshold (key is the preset, value its threshold)
        for key, value in sim.PRESETS:
            if value == bits:
                text += " — " + self._preset_label(key)
        self.threshold_text_var.set(text)

    def _on_threshold_move(self, _value: str | None = None) -> None:
        """
        Function that updates the description of the threshold while the slider moves: the groups are made again only
        when it stops.

        :param _value: the value given by the slider, not used.
        """


        self._update_threshold_text()

    def _set_threshold(self, bits: int) -> None:
        """
        Function that sets the threshold from a preset and makes the groups again.

        @note It does nothing while an operation is running.

        :param bits: the threshold in bits.
        """


        if self.busy:
            return
        self.threshold_var.set(bits)
        self._update_threshold_text()
        self._schedule_regroup()

    def _schedule_regroup(self, _event: tk.Event | None = None) -> None:
        """
        Function that saves the threshold and makes the groups again 300 ms after the last movement of the slider.

        :param _event: the Tk event of the slider, not used, or None when called directly.
        """


        if self.busy:
            return
        self._persist_state()

        # restart the wait if the slider moved again
        if self._regroup_job is not None:
            self.after_cancel(self._regroup_job)
        self._regroup_job = self.after(300, self._regroup)

    def _regroup(self) -> None:
        """
        Function that makes the groups of the similar images again with the new threshold, in a worker thread, without
        reading any file.

        The choices of the user are kept in the groups that did not change. It does nothing without a result of a
        search, while an operation is running, or if the options are the ones of the groups shown (threshold, mirrored
        images and criteria, which can also change in the settings).
        """


        self._regroup_job = None

        # nothing to do without a result, while busy, or if the options did not change
        if self.busy or self.similar_result is None or self._search_options() == self._shown_options:
            return
        # The threshold, the mirrors, the criteria and the result to use.
        threshold, mirrors, criteria = self._search_options()
        result = self.similar_result
        self.status_var.set(_("Comparing images…"))
        self._start_worker(
            "regroup",
            lambda: result.regroup(
                threshold, list(criteria), mirrors, progress=self._progress_cb, cancel=self.cancel_flag.is_set
            ),
        )

    def _scan_button_text(self) -> str:
        """
        Function that gives the text of the search button for the current mode.

        :return: the translated text.
        """


        return _("Find similar images") if self.mode_var.get() == "similar" else _("Find duplicates")

    def _idle_text(self) -> str:
        """
        Function that gives the text of the status line before a search, for the current mode.

        :return: the translated text.
        """


        if self.mode_var.get() == "similar":
            return _("Choose a folder and click “Find similar images”.")

        return _("Choose a folder and click “Find duplicates”.")

    def _sync_mode_ui(self) -> None:
        """
        Function that aligns the interface with the search mode: text of the search button, filter row or similarity row,
        and columns of the tree.
        """


        # True in the mode of the similar images.
        similar = self.mode_var.get() == "similar"
        self.btn_scan.configure(text=self._scan_button_text())
        self.tree.configure(
            displaycolumns=("azione", "percorso", "dim", "res", "dist") if similar else ("azione", "percorso", "dim")
        )

        # the similar images ignore the filter of the file types (they search every image format): its row is hidden
        # and replaced by the similarity row, both placed right below the mode row
        if similar:
            self.filter_row.pack_forget()
            self.sim_row.pack(fill="x", padx=10, pady=(0, 5), after=self.mode_row)
        else:
            self.sim_row.pack_forget()
            self.filter_row.pack(fill="x", padx=10, pady=(0, 5), after=self.mode_row)
            self._sync_filter_ui()
        self._update_threshold_text()
        self._update_buttons()

    def _on_mode_changed(self) -> None:
        """
        Function that handles the change of the search mode: the results are cleared and the choice is saved.

        @note It does nothing while an operation is running.
        """


        if self.busy:
            return
        self._clear_results()
        self._sync_mode_ui()
        self.status_var.set(self._idle_text())
        self._persist_state()

    def _sync_filter_ui(self) -> None:
        """
        Function that aligns the filter combobox and its description with the current filter.

        If the current filter key is not valid, the filter falls back to all the files.
        """


        # The items of the filter as (key, translated label).
        items = self._filter_display_items()
        # The keys of the filters, in the order shown.
        keys = [k for k, __ in items]
        # The translated labels of the filters, in the order shown.
        labels = [lbl for __, lbl in items]

        # fill the combobox and select the current filter
        self.filter_combo.configure(values=labels)
        if self.current_filter_key not in keys:
            self.current_filter_key = "all"
        # The position of the current filter in the combobox.
        idx = keys.index(self.current_filter_key)
        self.filter_combo.current(idx)
        self.filter_var.set(labels[idx])

        # custom filter: describe it with its extensions
        if self.current_filter_key == "custom":
            # The custom extensions, sorted and comma-separated.
            names = ", ".join(sorted(self.custom_extensions))
            self.filter_detail_var.set(
                _("{name} ({count}): {exts}").format(name=_("Custom"), count=len(self.custom_extensions), exts=names)
            )
            return

        # The extensions of the preset in use, or None if there is no filter.
        extensions = FILTER_PRESETS.get(self.current_filter_key)
        # describe the preset with its extensions
        if extensions is None:
            self.filter_detail_var.set(_("All formats: no extension filter applied."))
        else:
            names = ", ".join(sorted(extensions))
            self.filter_detail_var.set(
                _("{name} ({count}): {exts}").format(name=labels[idx], count=len(extensions), exts=names)
            )

    def _on_filter_selected(self, _event: tk.Event | None = None) -> None:
        """
        Function that handles the selection of a filter in the combobox.

        The "custom" item opens the dialog of the extensions; any other item becomes the current filter, which is saved.

        :param _event: the Tk event of the selection, not used, or None when called directly.
        """


        # The items of the filter as (key, translated label).
        items = self._filter_display_items()
        # The position of the selected item in the combobox.
        idx = self.filter_combo.current()

        # ignore an invalid selection
        if idx < 0 or idx >= len(items):
            return
        # The key of the selected filter.
        key, __ = items[idx]

        # the custom filter needs the extensions from the user
        if key == "custom":
            self._edit_custom_extensions()
            return

        # use the selected preset and save the state
        self.current_filter_key = key
        self._sync_filter_ui()
        self._persist_state()

    def _edit_custom_extensions(self) -> None:
        """
        Function that asks the user for the extensions of the custom filter and applies them.

        The extensions are normalized (lowercase, leading dot) and only the valid ones are kept. If the dialog is
        cancelled, or no valid extension is given, the custom filter is not changed (and the filter falls back to all
        the files if no custom extension was saved yet).
        """


        # The custom extensions currently saved, comma-separated.
        current = ", ".join(sorted(self.custom_extensions))
        # The text entered by the user, or None if the dialog was cancelled.
        value = simpledialog.askstring(
            _("DupeSweeper - duplicate files"),
            _("Enter extensions to compare, separated by commas.\nExample: .pdf, .jpg, .jpeg, .png"),
            initialvalue=current,
            parent=self,
        )

        # dialog cancelled: keep the previous state
        if value is None:
            if not self.custom_extensions:
                self.current_filter_key = "all"
            self._sync_filter_ui()
            return

        # The set of the valid extensions entered by the user.
        extensions = set()

        # normalize and validate each entered extension (item is the extension being processed)
        for item in value.split(","):
            item = item.strip().lower()
            # skip the empty values
            if not item:
                continue
            # add the leading dot if missing
            if not item.startswith("."):
                item = "." + item
            # keep only the extensions made of allowed characters
            if re.fullmatch(r"\.[a-z0-9][a-z0-9._+-]*", item):
                extensions.add(item)

        # no valid extension: warn the user and keep the previous state
        if not extensions:
            messagebox.showwarning(_("DupeSweeper - duplicate files"), _("Enter at least one valid extension, e.g. .pdf or .jpg."))
            if not self.custom_extensions:
                self.current_filter_key = "all"
            self._sync_filter_ui()
            return

        # use the new extensions and save the state
        self.custom_extensions = extensions
        self.current_filter_key = "custom"
        self._sync_filter_ui()
        self._persist_state()

    def _selected_extensions(self) -> set[str] | None:
        """
        Function that returns the extensions selected by the current filter.

        :return: the set of the extensions to search, or None if there is no extension filter (all the files).
        """


        # the custom filter uses the extensions of the user
        if self.current_filter_key == "custom":
            return set(self.custom_extensions)

        # The extensions of the preset in use, or None if there is no filter.
        extensions = FILTER_PRESETS.get(self.current_filter_key)

        return None if extensions is None else set(extensions)

    def _update_buttons(self) -> None:
        """
        Function that enables or disables the buttons and the inputs according to the state of the window.

        While the worker is running everything is disabled but the cancel button; the apply button is enabled only
        when at least one group is not skipped.

        @note It reads the "skip" key of each group, which is not created by this class: it is expected to be set by
        the results mixin.
        """


        # True when no operation is running.
        idle = not self.busy

        # True in the mode of the identical files, the only one that uses the filter of the file types.
        exact = self.mode_var.get() == "exact"

        # enable the inputs only when idle
        self.btn_browse.configure(state="normal" if idle else "disabled")
        self.btn_scan.configure(state="normal" if idle else "disabled")
        self.btn_undo.configure(state="normal" if idle else "disabled")
        self.btn_settings.configure(state="normal" if idle else "disabled")
        self.entry.configure(state="normal" if idle else "disabled")
        self.filter_combo.configure(state="readonly" if idle and exact else "disabled")
        self.btn_custom_filter.configure(state="normal" if idle and exact else "disabled")
        self.rb_exact.configure(state="normal" if idle else "disabled")
        self.rb_similar.configure(state="normal" if idle and sim.HAVE_PIL else "disabled")
        # the threshold can be set before the first search: the groups are made again only if there is a result
        self.scale.state(["!disabled"] if idle else ["disabled"])

        # the buttons of the presets follow the slider (btn is the button being updated)
        for __, btn in self.preset_buttons:
            btn.configure(state="normal" if idle else "disabled")
        # apply only when idle and at least one group is not skipped, cancel only while busy
        self.btn_apply.configure(state="normal" if idle and any(not g["skip"] for g in self.groups) else "disabled")
        self.btn_cancel.configure(state="normal" if self.busy else "disabled")


    def open_settings(self) -> None:
        """
        Function that opens the settings dialog, unless an operation is running.
        """


        if not self.busy:
            SettingsDialog(self)

    def browse(self) -> None:
        """
        Function that asks the user to choose the starting folder and stores it.

        The dialog starts from the folder already entered, if it exists.
        """


        # The folder currently entered, or None if empty.
        initial = self.folder_var.get().strip() or None
        # The folder chosen by the user, empty if the dialog was cancelled.
        folder = filedialog.askdirectory(
            title=_("Choose starting folder"),
            initialdir=initial if initial and Path(initial).is_dir() else None,
        )

        # store the chosen folder
        if folder:
            self.folder_var.set(folder)
            self._persist_state()

    def start_scan(self) -> None:
        """
        Function that starts the search in the chosen folder, in a worker thread: the identical files, or the similar
        images if that mode is chosen.

        The folder and the filter are validated first; the excluded folders, the hidden files option and the name of
        the destination folder come from the settings. The identical images are ordered with the criteria of the
        settings, so that the first one is the best to keep.
        """


        # The folder entered by the user.
        folder = Path(self.folder_var.get().strip()).expanduser()

        # the folder must exist
        if not folder.is_dir():
            messagebox.showerror(_("DupeSweeper - duplicate files"), _("Please select a valid folder."))
            return
        self.root_dir = folder.resolve()
        self.folder_var.set(str(self.root_dir))
        self._persist_state()

        # the similar images have their own search
        if self.mode_var.get() == "similar":
            self._start_similar()
            return

        # The extensions to search, or None for all the files.
        extensions = self._selected_extensions()
        # an empty custom filter cannot find anything
        if extensions == set():
            messagebox.showwarning(_("DupeSweeper - duplicate files"), _("The custom filter has no extensions."))
            return
        self._clear_results()
        # The description of the filter, shown in the status line.
        if extensions is None:
            filter_label = _("All files").lower()
        else:
            filter_label = ", ".join(sorted(extensions))
        self.status_var.set(_("Scanning ({filter})…").format(filter=filter_label))

        # The folders excluded from the search.
        excluded = list(self.settings.get("excluded_folders", []))
        # True if the hidden and system files have to be ignored.
        ignore_hidden = bool(self.settings.get("ignore_hidden", False))
        # The name of the destination folder.
        dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)
        # The criteria that choose the file to keep among identical images.
        criteria = list(self.settings["keep_criteria"])

        # run the search in the worker thread (the groups of identical images are ordered there too, because it reads
        # the dates of the files)
        self._start_worker(
            "scan",
            lambda: order_exact_groups(
                core.find_duplicates(
                    self.root_dir,
                    progress=self._progress_cb,
                    cancel=self.cancel_flag.is_set,
                    extensions=extensions,
                    excluded_folders=excluded,
                    ignore_hidden=ignore_hidden,
                    ignore_dir_name=dest_name,
                ),
                criteria,
                sim.image_extensions(),
            ),
        )

    def _start_similar(self) -> None:
        """
        Function that starts the search of the similar images in the chosen folder, in a worker thread.

        The fingerprints of the images are kept in a cache, so that a second search in the same folder is much faster.
        The result is kept to make the groups again, without reading the files, when the threshold changes.
        """


        # the search needs Pillow
        if not sim.HAVE_PIL:
            messagebox.showerror(
                _("DupeSweeper - duplicate files"), _("The search of similar images needs the Pillow library.")
            )
            return
        self._clear_results()
        self.status_var.set(_("Scanning images…"))

        # The threshold, the criteria and the options of the scan.
        threshold, mirrors, criteria = self._search_options()
        criteria = list(criteria)
        excluded = list(self.settings.get("excluded_folders", []))
        ignore_hidden = bool(self.settings.get("ignore_hidden", False))
        dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)
        # The file of the cache of the images.
        cache_file = similar_cache_path()

        # run the search in the worker thread
        self._start_worker(
            "similar",
            lambda: sim.find_similar_images(
                self.root_dir,
                threshold,
                criteria,
                mirrors,
                progress=self._progress_cb,
                cancel=self.cancel_flag.is_set,
                excluded_folders=excluded,
                ignore_hidden=ignore_hidden,
                ignore_dir_name=dest_name,
                cache_file=cache_file,
            ),
        )

    def apply(self) -> None:
        """
        Function that builds the plan from the groups that are not skipped and applies it, after the confirmation of
        the user, in a worker thread.

        The duplicates are moved into the destination folder and, if the option is active, the kept files are copied
        there too. Every operation is written in a journal, so that it can be undone.
        """


        # nothing to do without groups
        if not self.groups:
            return
        # The name of the destination folder.
        dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)
        # The plan as a list of (files to keep, duplicates to move), one item per group that is not skipped.
        plan = []

        # build the plan (g is the group being examined)
        for g in self.groups:
            if g["skip"]:
                continue
            # The files to keep in the group, in the order of the group.
            keeps = [p for p in g["paths"] if p in g["keeps"]]
            # The duplicates of the group, i.e. every file that is not kept.
            dups = [p for p in g["paths"] if p not in g["keeps"]]
            # nothing to keep or nothing to move: the group does not need any operation
            if not keeps or not dups:
                continue
            plan.append((keeps, dups))
        # nothing to do if every group is skipped
        if not plan:
            return

        # The number of files to move.
        n_move = sum(len(d) for __, d in plan)
        # The number of files to keep (and to copy, if requested).
        n_keep = sum(len(k) for k, __ in plan)
        # True if the kept files are also copied into the destination folder.
        copy_keep = self.copy_keep_var.get()
        # The confirmation message, with the right plural forms.
        msg = ngettext("{n_move} file will be moved to:\n{dest_path}\n", "{n_move} files will be moved to:\n{dest_path}\n", n_move).format(n_move=n_move, dest_path=self.root_dir / dest_name)
        if copy_keep:
            msg += ngettext("and the {n_keep} kept file will also be copied there.\n", "and the {n_keep} kept files will also be copied there.\n", n_keep).format(n_keep=n_keep)
        # warn that the files of the similar images are not identical
        if self.mode_var.get() == "similar":
            msg += _("\nThe files are similar, not identical: check every group before proceeding.\n")
        msg += _("\nProceed?")

        # ask for the confirmation
        if not messagebox.askyesno(_("DupeSweeper - duplicate files"), msg):
            return
        self.status_var.set(_("Moving files…"))

        # run the plan in the worker thread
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

    def undo(self) -> None:
        """
        Function that undoes the last operation done in the chosen folder, after the confirmation of the user, in a
        worker thread.

        The duplicates are moved back to their original place; the copies of the kept files are left in the
        destination folder.
        """


        # The folder entered by the user.
        folder = Path(self.folder_var.get().strip()).expanduser()

        # the folder must exist
        if not folder.is_dir():
            messagebox.showerror(_("DupeSweeper - duplicate files"), _("Please select a valid folder."))
            return
        self.root_dir = folder.resolve()
        # The name of the destination folder.
        dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)
        # What the undo would do, or None if there is nothing to undo.
        preview = undo_preview(self.root_dir, dest_name)

        if preview is None:
            messagebox.showinfo(_("DupeSweeper - duplicate files"), _("There is nothing to undo in this folder."))
            return
        if preview.restorable == 0:
            messagebox.showinfo(
                _("DupeSweeper - duplicate files"),
                _("The files of the last operation cannot be restored (they are no longer in the destination folder, or their original place is occupied)."),
            )
            return

        # The number of files that cannot be restored.
        n_skip = preview.missing + preview.blocked
        # The confirmation message, with the right plural forms.
        msg = ngettext("{n} file will be moved back to its original folder.\n", "{n} files will be moved back to their original folders.\n", preview.restorable).format(n=preview.restorable)
        if n_skip:
            msg += ngettext("{n} file cannot be restored and will be skipped.\n", "{n} files cannot be restored and will be skipped.\n", n_skip).format(n=n_skip)
        msg += _("\nProceed?")

        # ask for the confirmation
        if not messagebox.askyesno(_("DupeSweeper - duplicate files"), msg):
            return
        self.status_var.set(_("Restoring files…"))

        # run the undo in the worker thread
        self._start_worker(
            "undo",
            lambda: undo_last(
                self.root_dir,
                progress=self._progress_cb,
                cancel=self.cancel_flag.is_set,
                ignore_dir_name=dest_name,
            ),
        )

    def cancel(self) -> None:
        """
        Function that asks the running operation to stop.

        @note The operation stops at its next cancellation check; the worker then reports "cancelled".
        """


        self.cancel_flag.set()
        self.status_var.set(_("Cancelling…"))


    def _start_worker(self, kind: str, fn: Callable[[], object]) -> None:
        """
        Function that runs a function in a daemon thread and puts its result in the queue of the window.

        The interface is put in the busy state: indeterminate progress bar and disabled buttons. The result is
        delivered as (kind, result), or as ("cancelled", None) or ("error", message).

        :param kind: the kind of operation: "scan", "similar", "regroup", "apply" or "undo", sent back with the result.
        :param fn: the function without arguments to run in the thread.
        """


        # put the interface in the busy state
        self._worker_kind = kind
        self.cancel_flag.clear()
        self.busy = True
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self._update_buttons()

        def run() -> None:
            """
            Function that runs the operation and puts its outcome in the queue.
            """


            # report the result, the cancellation or the error to the interface
            try:
                self.q.put((kind, fn()))
            except core.Cancelled:
                self.q.put(("cancelled", None))
            except Exception as e:
                self.q.put(("error", str(e)))

        threading.Thread(target=run, daemon=True).start()

    def _progress_cb(self, stage: str, done: int, total: int) -> None:
        """
        Function that receives the progress from the core, in the worker thread, and forwards it to the interface
        through the queue.

        :param stage: the stage reported by the core, one of "scan", "hash", "fingerprint", "group", "apply" and "undo".
        :param done: the number of items already processed.
        :param total: the total number of items to process.
        """


        self.q.put(("progress", (stage, done, total)))

    def _poll_queue(self) -> None:
        """
        Function that handles all the messages in the queue and schedules itself again after 100 ms.
        """


        # handle every message until the queue is empty
        try:
            while True:
                # The kind of the message and its data.
                kind, data = self.q.get_nowait()
                self._handle(kind, data)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _handle(self, kind: str, data: list | tuple | str | None) -> None:
        """
        Function that handles a message of the worker thread, updating the interface.

        The "progress" messages update the progress bar and the status line; the other ones end the busy state and show
        the groups found ("scan", "similar", "regroup"), the outcome ("apply", "undo"), the cancellation ("cancelled")
        or the error ("error").

        :param kind: the kind of message: "progress", "scan", "similar", "regroup", "apply", "undo", "cancelled" or
            "error".
        :param data: the data of the message: (stage, done, total) for the progress, the groups of identical files for
            "scan", the result of the search for "similar", the groups of similar images for "regroup", (moved, copied,
            errors) for "apply", (restored, skipped, notes) for "undo", the error text for "error", None for
            "cancelled".
        """


        # progress message: update the progress bar and the status line
        if kind == "progress":
            # The stage, the number of items processed and their total, in this order.
            stage, done, total = data
            if stage == "scan":
                self.status_var.set(_("Scanning… {done} files checked").format(done=done))
            else:
                # switch to the determinate progress bar when the hashing or the moving starts
                if str(self.progress.cget("mode")) != "determinate":
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=max(total, 1))
                self.progress.configure(maximum=max(total, 1), value=done)
                # The text that describes the stage.
                label = {
                    "hash": _("Computing hashes"),
                    "fingerprint": _("Analysing images"),
                    "group": _("Comparing images"),
                    "undo": _("Restoring"),
                }.get(stage, _("Moving"))
                self.status_var.set(f"{label}… {done}/{total}")
            return

        # any other message ends the busy state
        self._finish_busy()

        # show the outcome of the operation
        if kind == "scan":
            self._show_groups(data)
        elif kind == "similar":
            self.similar_result = data
            self._shown_options = self._search_options()
            self._show_similar(data.groups, [])
        elif kind == "regroup":
            self._shown_options = self._search_options()
            self._show_similar(data, self.groups)
        elif kind == "apply":
            # The number of moved files, of copied files and the error messages, in this order.
            moved, copied, errors = data
            # The name of the destination folder.
            dest_name = self.settings.get("ignore_dir_name", core.IGNORE_DIR_NAME)
            self._after_apply()
            # The summary message, with the right plural forms.
            msg = ngettext("Done: {moved} file moved, {copied} copied to {dest}.", "Done: {moved} files moved, {copied} copied to {dest}.", moved).format(moved=moved, copied=copied, dest=dest_name)
            self.status_var.set(msg)
            # show the first 15 errors, if any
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
        elif kind == "undo":
            # The number of files restored, of files skipped and the notes, in this order.
            restored, skipped, notes = data
            # the files are back in place: the list of the groups is not valid anymore
            self._clear_results()
            # The summary message, with the right plural forms.
            msg = ngettext("Done: {n} file restored.", "Done: {n} files restored.", restored).format(n=restored)
            if skipped:
                msg += " " + ngettext("{n} file skipped.", "{n} files skipped.", skipped).format(n=skipped)
            self.status_var.set(msg)
            # show the first 15 notes, if any
            if notes:
                messagebox.showwarning(
                    _("DupeSweeper - duplicate files"),
                    msg
                    + _("\n\nDetails:\n")
                    + "\n".join(notes[:15])
                    + ("\n…" if len(notes) > 15 else ""),
                )
            else:
                messagebox.showinfo(
                    _("DupeSweeper - duplicate files"),
                    msg + "\n" + _("Run a new search to see the current duplicates."),
                )
        elif kind == "cancelled":
            if self._worker_kind == "regroup":
                # the groups shown are still valid: only the slider goes back to their threshold
                self.threshold_var.set(self._shown_options[0])
                self._update_threshold_text()
                self.status_var.set(self._summary_text())
            else:
                self._clear_results()
                self.status_var.set(_("Operation cancelled."))
        elif kind == "error":
            self.status_var.set(_("Error."))
            messagebox.showerror(_("DupeSweeper - duplicate files"), _("An error occurred:\n{err}").format(err=data))

    def _finish_busy(self) -> None:
        """
        Function that ends the busy state: it stops and resets the progress bar and enables the buttons again.
        """


        self.progress.stop()
        self.progress.configure(mode="determinate", value=0, maximum=100)
        self.busy = False
        self._update_buttons()


def _log_path() -> Path:
    """
    Function that builds the path of the crash log.

    The file is placed next to the executable when the program is frozen (e.g. by PyInstaller), next to the script
    otherwise.

    :return: the path of the crash.log file.
    """


    # The folder of the executable (frozen program) or of the script.
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent

    return base / "crash.log"


def main() -> None:
    """
    Function that starts the application: it opens the main window and runs its event loop.

    If any error occurs, its traceback is written in the crash log, an error dialog is shown and the error is raised
    again.

    @note On Windows the process is set as DPI aware, for sharp text on high resolution screens.
    """


    import traceback

    try:
        # set the DPI awareness on Windows (sharpness on high resolution screens)
        try:  # sharpness on Windows with high resolution screens
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
        App().mainloop()
    except BaseException:
        # The traceback of the error, as text.
        err = traceback.format_exc()
        # save the traceback in the crash log
        try:
            _log_path().write_text(err, encoding="utf-8")
        except OSError:
            pass
        # show the last part of the traceback in an error dialog
        try:
            # The hidden root window needed by the dialog.
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("DupeSweeper", f"Startup error:\n\n{err[-1500:]}")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
