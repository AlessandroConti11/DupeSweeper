import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# The root folder of the project, i.e. the parent of the folder that contains this script.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import dupe_sweeper_core as core
from dupe_sweeper_cache import cache_size, clear_cache
from dupe_sweeper_criteria import CRITERIA_KEYS
from dupe_sweeper_i18n import _, pgettext, available_languages
from dupe_sweeper_theme import FONT_SCALE_MIN, FONT_SCALE_MAX, FONT_SCALE_STEP, clamp_font_scale
from dupe_sweeper_settings import DEFAULT_SETTINGS, similar_cache_path
from dupe_sweeper_utils import fmt_size


class SettingsDialog(tk.Toplevel):
    """
    Class that implements the modal settings dialog of the application.

    The text size is applied live to the whole application while the dialog is open: it is kept only if the settings
    are saved, otherwise it goes back to the previous value when the dialog is closed.

    @note The dialog reads and applies the settings through the main window (app), which must provide the settings,
    the palette, the font scale and the methods set_font_scale and apply_settings.
    """

    
    def __init__(self, parent: "App") -> None:
        """
        Function that creates the dialog: it reads the current settings, builds the interface, sizes and centers the
        window over the main window and binds the keys.

        The Escape key closes the dialog without saving, the Enter keys save the settings.

        :param parent: the main window of the application.
        """


        super().__init__(parent)
        # The main window of the application.
        self.app = parent

        # make the dialog modal, in front of the main window
        self.transient(parent)
        self.grab_set()
        self.resizable(True, True)

        self.focus_force()
        self.lift()

        # The language chosen in the settings ("system" or a language code).
        self.lang_choice = tk.StringVar(value=self.app.settings["language"])
        # The theme chosen in the settings ("system", "light" or "dark").
        self.theme_choice = tk.StringVar(value=self.app.settings["theme"])
        # The option to ignore hidden and system files and folders.
        self.ignore_hidden_var = tk.BooleanVar(value=self.app.settings["ignore_hidden"])
        # The default value of the "also copy the kept file" option.
        self.default_copy_var = tk.BooleanVar(value=self.app.settings["default_copy_keep"])
        # The name of the destination folder.
        self.dest_name_var = tk.StringVar(value=self.app.settings["ignore_dir_name"])
        # The folders excluded from the search, as names or paths.
        self.excluded_items = list(self.app.settings["excluded_folders"])
        # The criteria that choose the image to keep in the groups of similar images, from the most important.
        self.criteria_items = list(self.app.settings["keep_criteria"])
        # The option to find also the mirrored images in the search of the similar images.
        self.mirrored_var = tk.BooleanVar(value=self.app.settings["find_mirrored"])
        # The font scale shown in the dialog, as a percentage (applied live).
        self.font_pct = self.app.font_pct
        # The font scale to restore if the dialog is closed without saving.
        self._orig_font_pct = self.app.font_pct
        # True once the settings were saved.
        self._saved = False

        self._build_ui()
        self._apply_theme()

        # compute the ideal size and set it as the minimum and initial size
        self.update_idletasks()
        # The ideal width and height of the dialog, with a margin and a minimum.
        req_w = max(self.winfo_reqwidth() + 24, 620)
        req_h = max(self.winfo_reqheight() + 24, 520)
        self.minsize(req_w, req_h)

        # read the position and size of the main window
        parent.update_idletasks()
        # The position and the size of the main window on the screen.
        p_x = parent.winfo_rootx()
        p_y = parent.winfo_rooty()
        p_w = parent.winfo_width()
        p_h = parent.winfo_height()
        # center the dialog over the main window (recommended)
        # The position of the dialog on the screen.
        x = p_x + max(0, (p_w - req_w) // 2)
        y = p_y + max(0, (p_h - req_h) // 2)

        self.geometry(f"{req_w}x{req_h}+{x}+{y}")

        # bind the window close button and the keys
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda event: self._close())
        self.bind("<Return>", lambda event: self._save())
        self.bind("<KP_Enter>", lambda event: self._save())


    def _close(self) -> None:
        """
        Function that closes the dialog without saving: the text size goes back to the previous one.
        """


        # restore the text size if it was changed and not saved
        if not self._saved and self.app.font_pct != self._orig_font_pct:
            self.app.set_font_scale(self._orig_font_pct)
        self.destroy()

    
    def _fit_window(self) -> None:
        """
        Function that adapts the dialog to its new content after a change of the text size.

        @note The size never exceeds the screen size, minus a margin.
        """


        self.update_idletasks()
        # The ideal width of the dialog, with a margin, a minimum and the limit of the screen.
        req_w = min(max(self.winfo_reqwidth() + 24, 620), self.winfo_screenwidth() - 40)
        # The ideal height of the dialog, with a margin, a minimum and the limit of the screen.
        req_h = min(max(self.winfo_reqheight() + 24, 520), self.winfo_screenheight() - 80)
        self.minsize(req_w, req_h)
        # the window grows or shrinks together with the text
        self.geometry(f"{req_w}x{req_h}")

    
    def _change_font(self, delta: int) -> None:
        """
        Function that changes the text size of the whole application by a step, as a live preview.

        Nothing is done if the new (clamped) size is the same as the current one.

        :param delta: the change of the font scale in percentage points, negative to reduce the text.
        """


        # The new font scale, limited to the allowed range.
        new_pct = clamp_font_scale(self.font_pct + delta)

        # nothing to do if the scale did not change
        if new_pct == self.font_pct:
            return
        self.font_pct = new_pct
        # live preview on the whole application
        self.app.set_font_scale(new_pct)
        self._update_font_controls()
        self._fit_window()

    def _update_font_controls(self) -> None:
        """
        Function that updates the label of the text size and enables or disables the A- and A+ buttons according to the
        limits of the font scale.
        """


        self.font_pct_label.configure(text=f"{self.font_pct}%")
        self.btn_font_down.configure(
            state="disabled" if self.font_pct <= FONT_SCALE_MIN else "normal"
        )
        self.btn_font_up.configure(
            state="disabled" if self.font_pct >= FONT_SCALE_MAX else "normal"
        )


    def _build_ui(self) -> None:
        """
        Function that builds all the widgets of the dialog.

        The dialog has a footer with the buttons, anchored at the bottom, and a container with four sections:
        appearance and language, scan and destination, similar images, and excluded folders.

        @warning The footer has to be built before the container: it is anchored at the bottom of the window, so this
        way it is never cut off.
        """


        self.title(_("Settings"))

        # build the footer first, so that it stays anchored at the bottom of the window
        self._build_footer()

        # The frame that contains the sections, placed above the footer.
        container = ttk.Frame(self, padding=(14, 14, 14, 10))
        container.pack(side="top", fill="both", expand=True)

        # build the four sections from the top to the bottom
        self._build_appearance_section(container)
        self._build_scan_section(container)
        self._build_similar_section(container)
        self._build_excluded_section(container)

    def _build_footer(self) -> None:
        """
        Function that builds the footer of the dialog, with the buttons Restore Defaults, Save and Close.

        The footer is anchored at the bottom of the window, so it is never cut off.
        """


        # The frame of the footer.
        footer = ttk.Frame(self, padding=(14, 0, 14, 14))
        footer.pack(side="bottom", fill="x")


        # restore defaults on the left, save and close on the right
        ttk.Button(
            footer,
            text=_("Restore Defaults"),
            command=self._restore_defaults,
        ).pack(side="left")
        ttk.Button(footer, text=_("Save"), command=self._save).pack(side="right")
        ttk.Button(footer, text=_("Close"), command=self._close).pack(
            side="right", padx=(0, 8)
        )

    def _build_appearance_section(self, container: ttk.Frame) -> None:
        """
        Function that builds the section of the appearance and language: language, theme and text size.

        :param container: the frame that contains the sections of the dialog.
        """


        # The section of the appearance and language.
        sec1 = ttk.LabelFrame(container, text=_("Appearance & language"), padding=10)
        sec1.pack(fill="x", pady=(0, 10))
        sec1.columnconfigure(1, weight=1)


        # language: the system default plus the available languages, sorted by name
        ttk.Label(sec1, text=_("Language:")).grid(row=0, column=0, sticky="w", pady=4)
        # The available languages, as {code: name}.
        langs = available_languages()
        # The keys of the language choices: "system" first, then the language codes.
        self._lang_keys = ["system"] + sorted(langs, key=lambda c: langs[c].lower())
        # a saved language that is no longer installed falls back to the system one
        if self.lang_choice.get() not in self._lang_keys:
            self.lang_choice.set("system")
        # The labels of the language choices, in the same order as the keys.
        lang_labels = [pgettext("language option", "System default")] + [langs[c] for c in self._lang_keys[1:]]
        self.lang_combo = ttk.Combobox(sec1, values=lang_labels, state="readonly")
        self.lang_combo.current(self._lang_keys.index(self.lang_choice.get()))
        self.lang_combo.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=4)

        # theme: system default, light or dark
        ttk.Label(sec1, text=_("Theme:")).grid(row=1, column=0, sticky="w", pady=4)
        # The keys of the theme choices.
        self._theme_keys = ["system", "light", "dark"]
        # The labels of the theme choices, in the same order as the keys.
        theme_labels = [pgettext("theme option", "System default"), _("Light"), _("Dark")]
        self.theme_combo = ttk.Combobox(sec1, values=theme_labels, state="readonly")
        self.theme_combo.current(self._theme_keys.index(self.theme_choice.get()))
        self.theme_combo.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=4)

        # text size: buttons to reduce and increase it, with the current value
        ttk.Label(sec1, text=_("Text size:")).grid(row=2, column=0, sticky="w", pady=4)
        # The row that contains the text size controls.
        size_row = ttk.Frame(sec1)
        size_row.grid(row=2, column=1, sticky="w", padx=(10, 0), pady=4)
        self.btn_font_down = ttk.Button(
            size_row, text="A-", width=4, command=lambda: self._change_font(-FONT_SCALE_STEP)
        )
        self.btn_font_down.pack(side="left")
        self.font_pct_label = ttk.Label(size_row, width=6, anchor="center")
        self.font_pct_label.pack(side="left", padx=6)
        self.btn_font_up = ttk.Button(
            size_row, text="A+", width=4, command=lambda: self._change_font(FONT_SCALE_STEP)
        )
        self.btn_font_up.pack(side="left")
        self._update_font_controls()

    def _build_scan_section(self, container: ttk.Frame) -> None:
        """
        Function that builds the section of the scan and destination: the scan options and the destination folder name.

        :param container: the frame that contains the sections of the dialog.
        """


        # The section of the scan options and of the destination folder.
        sec2 = ttk.LabelFrame(container, text=_("Scan & destination"), padding=10)
        sec2.pack(fill="x", pady=(0, 10))
        sec2.columnconfigure(1, weight=1)


        # the two checkboxes: ignore the hidden files and copy the kept file by default
        ttk.Checkbutton(
            sec2, text=_("Ignore hidden and system files/folders (e.g. .DS_Store, Thumbs.db)"), variable=self.ignore_hidden_var
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=2)

        ttk.Checkbutton(
            sec2, text=_("Check “Also copy kept file” by default"), variable=self.default_copy_var
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=2)

        # the name of the destination folder
        ttk.Label(sec2, text=_("Destination folder name:")).grid(
            row=2, column=0, sticky="w", pady=(6, 2)
        )
        ttk.Entry(sec2, textvariable=self.dest_name_var).grid(
            row=2, column=1, sticky="ew", padx=(10, 0), pady=(6, 2)
        )

    def _criteria_labels(self) -> dict[str, str]:
        """
        Function that builds the translated names of the criteria that choose the image to keep.

        :return: the names, by key of the criterion.
        """


        return {
            "resolution": _("Highest resolution"),
            "metadata": _("With metadata (EXIF)"),
            "size": _("Heaviest file (same format only)"),
            "oldest": _("Oldest (date of the shot or of the file)"),
        }

    def _build_similar_section(self, container: ttk.Frame) -> None:
        """
        Function that builds the section of the similar images: the order of the criteria that choose the image to keep
        and the cache of the images.

        :param container: the frame that contains the sections of the dialog.
        """


        # The section of the similar images.
        sec = ttk.LabelFrame(container, text=_("Similar images"), padding=10)
        sec.pack(fill="x", pady=(0, 10))
        sec.columnconfigure(0, weight=1)


        # the hint, the list of the criteria and the buttons to move them
        ttk.Label(sec, text=_("Image to keep in each group, in order of importance:"), wraplength=540).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6)
        )
        self.crit_listbox = tk.Listbox(
            sec, height=len(CRITERIA_KEYS), exportselection=False, activestyle="none", relief="flat", bd=1
        )
        self.crit_listbox.grid(row=1, column=0, sticky="ew")
        # The frame that contains the buttons next to the list.
        side = ttk.Frame(sec)
        side.grid(row=1, column=1, sticky="ns", padx=(8, 0))
        ttk.Button(side, text=_("Up"), command=lambda: self._move_criterion(-1)).pack(fill="x", pady=(0, 6))
        ttk.Button(side, text=_("Down"), command=lambda: self._move_criterion(1)).pack(fill="x")
        self._fill_criteria(0)

        # the option of the mirrored images
        ttk.Checkbutton(
            sec,
            text=_("Also find mirrored images (slower)"),
            variable=self.mirrored_var,
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))

        # the cache of the images: its size and the button to empty it
        # The row that contains the size of the cache and the button.
        cache_row = ttk.Frame(sec)
        cache_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.cache_label = ttk.Label(cache_row)
        self.cache_label.pack(side="left")
        ttk.Button(cache_row, text=_("Clear cache"), command=self._clear_cache).pack(side="right")
        self._update_cache_label()

    def _fill_criteria(self, select: int | None = None) -> None:
        """
        Function that shows the criteria in the list, numbered, and selects one of them.

        :param select: the position of the criterion to select, or None to select none.
        """


        # The translated names of the criteria.
        labels = self._criteria_labels()
        self.crit_listbox.delete(0, "end")

        # one line per criterion (i is the position, key the criterion)
        for i, key in enumerate(self.criteria_items):
            self.crit_listbox.insert("end", f"{i + 1}. {labels[key]}")
        if select is not None:
            self.crit_listbox.selection_set(select)
            self.crit_listbox.see(select)

    def _move_criterion(self, delta: int) -> None:
        """
        Function that moves the selected criterion up or down, keeping it selected.

        :param delta: -1 to move it up, 1 to move it down.
        """


        # The positions selected in the list.
        sel = self.crit_listbox.curselection()

        # nothing selected: nothing to move
        if not sel:
            return
        # The current position of the criterion and the new one.
        i, j = sel[0], sel[0] + delta

        # the criterion is already the first or the last
        if not 0 <= j < len(self.criteria_items):
            return
        self.criteria_items[i], self.criteria_items[j] = self.criteria_items[j], self.criteria_items[i]
        self._fill_criteria(j)

    def _update_cache_label(self) -> None:
        """
        Function that shows the space used on the disk by the cache of the images.
        """


        # The space used by the cache, in bytes.
        size = cache_size(similar_cache_path())
        self.cache_label.configure(
            text=_("Cache of the images: {size}").format(size=fmt_size(size)) if size else _("Cache of the images: empty")
        )

    def _clear_cache(self) -> None:
        """
        Function that empties the cache of the images, after the confirmation of the user.

        @note It acts at once, it does not wait for the Save button.
        """


        # ask for the confirmation
        if not messagebox.askyesno(
            _("Settings"), _("Delete the cache? The next search of similar images will be slower."), parent=self
        ):
            return
        if not clear_cache(similar_cache_path()):
            messagebox.showwarning(_("Settings"), _("The cache could not be deleted."), parent=self)
        self._update_cache_label()

    def _build_excluded_section(self, container: ttk.Frame) -> None:
        """
        Function that builds the section of the automatically excluded folders.

        The section has a hint, the list of the excluded folders with its scrollbar and the buttons to add and remove
        folders.

        :param container: the frame that contains the sections of the dialog.
        """


        # The section of the excluded folders.
        sec3 = ttk.LabelFrame(container, text=_("Automatically excluded folders"), padding=10)
        sec3.pack(fill="both", expand=True)
        sec3.rowconfigure(1, weight=1)
        sec3.columnconfigure(0, weight=1)


        # the hint on what can be added
        ttk.Label(sec3, text=_("You can add full paths or folder names (e.g. .git, node_modules)."), wraplength=540).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6)
        )

        # the list of the excluded folders, with its scrollbar
        # The frame that contains the list and its scrollbar.
        list_frame = ttk.Frame(sec3)
        list_frame.grid(row=1, column=0, sticky="nsew")
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)

        self.excl_listbox = tk.Listbox(
            list_frame, height=5, selectmode="extended", relief="flat", bd=1
        )
        # The vertical scrollbar of the list.
        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.excl_listbox.yview)
        self.excl_listbox.configure(yscrollcommand=sb.set)
        self.excl_listbox.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        # fill the list with the excluded folders (item is the folder being added)
        for item in self.excluded_items:
            self.excl_listbox.insert("end", item)

        # the buttons to add and remove folders
        # The frame that contains the buttons next to the list.
        side_btns = ttk.Frame(sec3)
        side_btns.grid(row=1, column=1, sticky="ns", padx=(8, 0))
        ttk.Button(side_btns, text=_("Add folder…"), command=self._add_folder).pack(
            fill="x", pady=(0, 6)
        )
        ttk.Button(side_btns, text=_("Remove selected"), command=self._remove_selected).pack(
            fill="x"
        )


    def _apply_theme(self) -> None:
        """
        Function that applies the colors of the current theme to the dialog and to its lists.
        """


        # The colors of the current theme.
        palette = self.app.palette
        self.configure(background=palette["bg"])

        # the two lists have the same colors (listbox is the list being colored)
        for listbox in (self.excl_listbox, self.crit_listbox):
            listbox.configure(
                background=palette["surface"],
                foreground=palette["fg"],
                selectbackground=palette["select_bg"],
                selectforeground=palette["select_fg"],
                highlightbackground=palette["border"],
                highlightcolor=palette["accent"],
            )


    def _add_folder(self) -> None:
        """
        Function that asks the user for a folder and adds it to the excluded ones.

        The folder is added as an absolute resolved path, unless it is already in the list.
        """


        # The folder chosen by the user, empty if the dialog was cancelled.
        folder = filedialog.askdirectory(title=_("Choose a folder to exclude"), parent=self)

        # dialog cancelled: nothing to add
        if not folder:
            return
        # The absolute resolved path of the folder.
        norm = str(Path(folder).resolve())
        # add the folder only once
        if norm not in self.excluded_items:
            self.excluded_items.append(norm)
            self.excl_listbox.insert("end", norm)


    def _remove_selected(self) -> None:
        """
        Function that removes the folders selected in the list from the excluded ones.
        """


        # The positions of the selected items.
        sel = list(self.excl_listbox.curselection())

        # remove from the last to the first, so that the positions stay valid (idx is the position being removed)
        for idx in reversed(sel):
            self.excl_listbox.delete(idx)
            del self.excluded_items[idx]


    def _restore_defaults(self) -> None:
        """
        Function that restores all the settings of the dialog to their default values, after the confirmation of the
        user.

        @note The values are only changed in the dialog (the text size is also applied live): they are stored when the
        user saves.
        """


        # ask for the confirmation
        if not messagebox.askyesno(
            _("Settings"), _("Do you want to restore all settings to their default values?"), parent=self
        ):
            return

        # restore the language, the theme and the text size
        self.lang_combo.current(self._lang_keys.index(DEFAULT_SETTINGS["language"]))
        self.theme_combo.current(self._theme_keys.index(DEFAULT_SETTINGS["theme"]))
        self.font_pct = DEFAULT_SETTINGS["font_scale"]
        self.app.set_font_scale(self.font_pct)
        self._update_font_controls()
        self._fit_window()
        # restore the scan options and the destination folder
        self.ignore_hidden_var.set(DEFAULT_SETTINGS["ignore_hidden"])
        self.default_copy_var.set(DEFAULT_SETTINGS["default_copy_keep"])
        self.dest_name_var.set(DEFAULT_SETTINGS["ignore_dir_name"])
        # empty the list of the excluded folders
        self.excluded_items.clear()
        self.excl_listbox.delete(0, "end")
        # restore the order of the criteria (the cache is not touched: it has its own button)
        self.criteria_items = list(DEFAULT_SETTINGS["keep_criteria"])
        self._fill_criteria(0)
        self.mirrored_var.set(DEFAULT_SETTINGS["find_mirrored"])


    def _save(self) -> None:
        """
        Function that saves the settings: it applies them to the application and closes the dialog.

        If the name of the destination folder is not valid, a warning is shown and the default name is used.

        @note The new settings are applied through the apply_settings method of the main window.
        """


        # The name of the destination folder typed by the user.
        raw_dest = self.dest_name_var.get().strip()
        # The name of the destination folder after the cleaning of the core.
        sanitized_dest = core.sanitize_ignore_dir_name(raw_dest)

        # warn the user if the name was not valid
        if raw_dest and raw_dest != sanitized_dest:
            messagebox.showwarning(
                _("Settings"), _("Invalid folder name. “.ignore” will be used."), parent=self
            )

        # The new settings, as read from the dialog.
        new_settings = {
            "language": self._lang_keys[self.lang_combo.current()],
            "theme": self._theme_keys[self.theme_combo.current()],
            "excluded_folders": list(self.excluded_items),
            "ignore_hidden": bool(self.ignore_hidden_var.get()),
            "ignore_dir_name": sanitized_dest,
            "default_copy_keep": bool(self.default_copy_var.get()),
            "font_scale": self.font_pct,
            "keep_criteria": list(self.criteria_items),
            "find_mirrored": bool(self.mirrored_var.get()),
        }

        # apply the settings and close the dialog
        self._saved = True
        error = self.app.apply_settings(new_settings)
        self.destroy()
        if error:
            messagebox.showwarning(
                _("Settings"),
                _("The settings could not be saved:\n{err}").format(err=error),
                parent=self.app,
            )
