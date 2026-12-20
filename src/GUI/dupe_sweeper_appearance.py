import sys
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dupe_sweeper_i18n import _, available_languages, match_language, set_language, detect_system_language
from dupe_sweeper_theme import THEMES, detect_system_theme, NAMED_FONTS, clamp_font_scale, scaled_font_size
from dupe_sweeper_settings import save_settings


class AppearanceMixin:
    """
    Class that groups the methods of the main window that handle its appearance: language, theme, font size, layout
    of the preview panel and refresh of the translated texts.

    @note It is a mixin: it relies on the attributes created by the main window (settings, style, tree, the widgets
    of the preview panel, the Tk variables and so on).
    """


    def _resolve_language(self) -> str:
        """
        Function that resolves the language to use, following the system language when requested.

        :return: the code of the language to use.
        """


        # The language chosen in the settings, or "system" to follow the operating system.
        choice = self.settings.get("language", "system")
        # The codes of the available languages.
        langs = available_languages()

        # use the system language or the available language that best matches the choice
        return detect_system_language(langs) if choice == "system" else match_language(choice, langs)

    def _resolve_theme(self) -> str:
        """
        Function that resolves the theme to use, following the system theme when requested.

        :return: the name of the theme to use.
        """


        # The theme chosen in the settings, or "system" to follow the operating system.
        choice = self.settings.get("theme", "system")

        # use the system theme or the chosen one
        return detect_system_theme() if choice == "system" else choice

    def _filter_display_items(self) -> list[tuple[str, str]]:
        """
        Function that builds the items of the file type filter, with the translated labels.

        :return: the list of (filter key, translated label), in the order shown to the user.
        """


        # one item per preset, plus the custom one
        return [
            ("all", _("All files")),
            ("pdf", _("PDF")),
            ("images", _("Images")),
            ("office", _("Office documents")),
            ("text", _("Text & code")),
            ("audio", _("Audio")),
            ("video", _("Video")),
            ("archives", _("Archives")),
            ("custom", _("Custom")),
        ]


    def _hint_text(self) -> str:
        """
        Function that gives the text of the hint on how to use the tree, the same in the window and in its refresh.

        :return: the translated text.
        """


        return _("Click a file to preview; double-click (or “Keep / unkeep this file”) to keep or unkeep it; space bar or right-click to skip a group.")

    def _keep_button_text(self) -> str:
        """
        Function that gives the text of the button of the preview that keeps or unkeeps the selected file.

        @note It has to be used also when the button is built, so that the text does not change after the refresh.

        :return: the translated text.
        """


        return _("Keep / unkeep this file")


    def _init_fonts(self) -> None:
        """
        Function that stores the system sizes of the fonts and applies the saved scale.

        It also creates the bold fonts used for the titles of the groups and of the preview.
        """


        # The system size of each named font, by font name.
        self._base_font_sizes = {}

        # store the system size of each named font (name is the name of the font)
        for name in NAMED_FONTS:
            try:
                self._base_font_sizes[name] = int(tkfont.nametofont(name).cget("size"))
            except tk.TclError:
                # font not available on this platform
                pass
        # The current font scale, as a percentage.
        self.font_pct = clamp_font_scale(self.settings.get("font_scale", 100))

        # The bold font used for the titles of the groups.
        self.font_bold = tkfont.nametofont("TkDefaultFont").copy()
        self.font_bold.configure(weight="bold")
        # The bold font used for the title of the preview.
        self.font_title = tkfont.nametofont("TkDefaultFont").copy()
        self.font_title.configure(weight="bold")
        self._apply_font_sizes()

    def _apply_font_sizes(self) -> None:
        """
        Function that applies the current font scale to the named fonts and to the bold fonts.
        """


        # scale each named font starting from its system size (name is the font name, base its system size)
        for name, base in self._base_font_sizes.items():
            tkfont.nametofont(name).configure(size=scaled_font_size(base, self.font_pct))
        # Bold fonts: 9 pt for the group titles and 10 pt for the preview at 100%, then scaled.
        self.font_bold.configure(size=scaled_font_size(9, self.font_pct))
        self.font_title.configure(size=scaled_font_size(10, self.font_pct))

    def _apply_font_layout(self, ratio: float | None = None) -> None:
        """
        Function that adjusts the elements that do not follow the font size by themselves.

        It updates the row height, the size of the checkboxes, arrows and scrollbars, the width of the columns of the
        tree, the limits of the window and the wrapping of the preview.

        :param ratio: the ratio between the new and the previous font scale used to resize the columns, or None to keep
            their width.
        """


        # The height in pixels of a line of the default font.
        linespace = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        # The font scale as a factor (1 is 100%).
        scale = self.font_pct / 100

        # Row height: 20 px at 100% (Tk default), scaled, never less than the text + 2 px.
        self.style.configure("Treeview", rowheight=max(round(20 * scale), linespace + 2))
        # Checkbox, arrows and scrollbar of the "clam" theme have a fixed size (10 and 14 px at 100%).
        self.style.configure("TCheckbutton", indicatorsize=max(8, round(10 * scale)))
        self.style.configure("TRadiobutton", indicatorsize=max(8, round(10 * scale)))
        self.style.configure("TScrollbar", arrowsize=max(10, round(14 * scale)))
        self.style.configure("TCombobox", arrowsize=max(10, round(14 * scale)))

        # resize the columns of the tree by the ratio of the scales (col is the column identifier)
        if ratio and abs(ratio - 1) > 1e-9:
            for col in ("#0", "azione", "percorso", "dim", "res", "dist"):
                # The current width of the column.
                width = int(self.tree.column(col, "width"))
                self.tree.column(col, width=max(40, int(width * ratio)))

        # update the limits of the window and the layout of the preview
        self._update_window_limits()
        self.update_idletasks()
        self._update_pv_wrap(self.pv_box_frame.winfo_width())
        self._layout_pv_buttons()

    def _update_window_limits(self) -> None:
        """
        Function that updates the minimum size of the window according to the font scale.

        If the window is already shown and is smaller than the new minimum, it is enlarged.

        @note The minimum size never exceeds the screen size, minus a margin.
        """


        # The font scale as a factor (1 is 100%).
        scale = self.font_pct / 100
        # The minimum width of the window, limited by the screen width.
        min_w = min(int(960 * scale), self.winfo_screenwidth() - 40)
        # The minimum height of the window, limited by the screen height.
        min_h = min(int(540 * scale), self.winfo_screenheight() - 80)
        self.minsize(min_w, min_h)

        # enlarge the window if it became too small
        if self.winfo_ismapped():  # allarga la finestra se è diventata troppo piccola
            self.update_idletasks()
            # The current width and height of the window.
            w, h = self.winfo_width(), self.winfo_height()
            if w < min_w or h < min_h:
                self.geometry(f"{max(w, min_w)}x{max(h, min_h)}")

    def set_font_scale(self, pct: int) -> None:
        """
        Function that immediately applies a new text size, without saving it.

        Nothing is done if the (clamped) scale is the same as the current one.

        :param pct: the new font scale, as a percentage.
        """


        # The requested scale, limited to the allowed range.
        pct = clamp_font_scale(pct)

        # nothing to do if the scale did not change
        if pct == self.font_pct:
            return

        # The ratio between the new and the previous scale.
        ratio = pct / self.font_pct
        self.font_pct = pct
        self._apply_font_sizes()
        self._apply_font_layout(ratio)


    def _layout_pv_buttons(self, _event: tk.Event | None = None) -> None:
        """
        Function that places the buttons of the preview side by side, or one below the other if there is not enough
        space.

        :param _event: the Tk event that triggered the layout, not used, or None when called directly.
        """


        # The buttons of the preview panel.
        buttons = (self.btn_keep, self.btn_open, self.btn_folder)
        # The width available in the buttons frame.
        avail = self.pv_btns_frame.winfo_width()
        # The width needed to put all the buttons side by side, with 6 px of space between them.
        need = sum(b.winfo_reqwidth() for b in buttons) + 6 * (len(buttons) - 1)
        # True if the buttons have to be stacked, i.e. the space is known and not enough.
        stacked = avail > 1 and avail < need

        # nothing to do if the layout did not change
        if stacked == self._pv_btns_stacked:
            return
        self._pv_btns_stacked = stacked

        # place the buttons again (i is the position of the button b)
        for i, b in enumerate(buttons):
            b.grid_forget()
            if stacked:
                b.grid(row=i, column=0, sticky="ew", pady=(0 if i == 0 else 4, 0))
            else:
                b.grid(row=0, column=i, padx=(0, 6))
        self.pv_btns_frame.columnconfigure(0, weight=1 if stacked else 0)

    def _update_pv_wrap(self, panel_width: int) -> None:
        """
        Function that sets the wrapping width of the texts of the preview.

        The width is 400/380 px at 100% (scaled), but never wider than the panel.

        :param panel_width: the current width of the preview panel in pixels, 1 if not yet known.
        """


        # The font scale as a factor (1 is 100%).
        scale = self.font_pct / 100
        # The maximum width that fits in the panel (no limit while the panel width is not known).
        fit = max(160, panel_width - 30) if panel_width > 1 else 10**6

        # wrap title, info and note of the preview
        self.pv_title.configure(wraplength=min(fit, int(400 * scale)))
        self.pv_info.configure(wraplength=min(fit, int(400 * scale)))
        self.pv_note.configure(wraplength=min(fit, int(380 * scale)))

    def _on_pv_configure(self, event: tk.Event) -> None:
        """
        Function that updates the wrapping of the preview texts when the preview panel is resized.

        :param event: the Tk configure event, whose width is the new width of the panel.
        """


        self._update_pv_wrap(event.width)

    def _on_filter_detail_configure(self, event: tk.Event) -> None:
        """
        Function that updates the wrapping of the filter detail label when its container is resized.

        :param event: the Tk configure event, whose width is the new width of the container.
        """


        self.filter_detail_label.configure(wraplength=max(200, event.width - 8))


    def _apply_theme(self) -> None:
        """
        Function that applies the colors of the current theme to the window, the ttk styles and the widgets.

        The theme name is resolved from the settings and stored in the theme_name attribute, its palette in the
        palette attribute.
        """


        # The name of the theme in use.
        self.theme_name = self._resolve_theme()
        # The colors of the theme in use, also stored in the palette attribute.
        p = self.palette = THEMES[self.theme_name]

        # colors of the window and of the drop-down lists of the comboboxes
        self.configure(background=p["bg"])
        self.option_add("*TCombobox*Listbox.background", p["surface"])
        self.option_add("*TCombobox*Listbox.foreground", p["fg"])
        self.option_add("*TCombobox*Listbox.selectBackground", p["select_bg"])
        self.option_add("*TCombobox*Listbox.selectForeground", p["select_fg"])

        # base styles: default, frames, labels and label frames
        self.style.configure(".", background=p["bg"], foreground=p["fg"], bordercolor=p["border"])
        self.style.configure("TFrame", background=p["bg"])
        self.style.configure("TLabel", background=p["bg"], foreground=p["fg"])
        self.style.configure("Muted.TLabel", background=p["bg"], foreground=p["muted"])
        self.style.configure("TLabelframe", background=p["bg"], bordercolor=p["border"])
        self.style.configure("TLabelframe.Label", background=p["bg"], foreground=p["fg"])
        # buttons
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
        # text entries
        self.style.configure(
            "TEntry",
            fieldbackground=p["surface"],
            foreground=p["fg"],
            insertcolor=p["fg"],
            bordercolor=p["border"],
        )
        # comboboxes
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
        # checkbuttons, paned windows and progress bars
        self.style.configure("TCheckbutton", background=p["bg"], foreground=p["fg"])
        self.style.map("TCheckbutton", background=[("active", p["bg"])])
        self.style.configure("TRadiobutton", background=p["bg"], foreground=p["fg"])
        self.style.map("TRadiobutton", background=[("active", p["bg"])])
        self.style.configure("TScale", background=p["bg"], troughcolor=p["surface"], bordercolor=p["border"])
        self.style.configure("TPanedwindow", background=p["bg"])
        self.style.configure("Sash", sashthick=5, background=p["border"])
        self.style.configure(
            "TProgressbar", background=p["accent"], troughcolor=p["surface"], bordercolor=p["border"]
        )
        # tree of the groups and its heading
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

        # colors of the tags of the tree and of the preview text
        self.tree.tag_configure("keep", foreground=p["keep"])
        self.tree.tag_configure("move", foreground=p["move"])
        self.tree.tag_configure("skip", foreground=p["skip"])
        self.pv_text.configure(
            background=p["surface_alt"],
            foreground=p["fg"],
            insertbackground=p["fg"],
            selectbackground=p["select_bg"],
            selectforeground=p["select_fg"],
        )


    def apply_settings(self, updated: dict) -> str | None:
        """
        Function that applies the updated settings to the interface and saves the state.

        It updates language, theme and font scale, and it follows the new default of the "copy kept file" option only
        if the user had not changed it from the previous default.

        :param updated: the settings that changed, with their new values.
        :return: None if the settings were saved, the message of the writing error otherwise.
        """


        # The previous default value of the "copy kept file" option.
        old_copy_default = self.settings.get("default_copy_keep", True)

        # store the new settings and apply them to the interface
        self.settings.update(updated)
        self.lang = set_language(self._resolve_language())
        self._apply_theme()
        self.set_font_scale(self.settings.get("font_scale", 100))
        # update the option only if it still has the previous default
        if self.copy_keep_var.get() == old_copy_default:
            self.copy_keep_var.set(self.settings["default_copy_keep"])
        self._refresh_texts()
        # the criteria and the mirrored images change the groups of similar images already shown: they are made again
        self._schedule_regroup()
        return self._persist_state()

    def _persist_state(self) -> str | None:
        """
        Function that stores in the settings the state of the window (folder, filter, custom extensions, search mode
        and threshold of the similar images) and saves them.

        :return: None if the settings were saved, the message of the writing error otherwise.
        """


        self.settings["last_folder"] = self.folder_var.get().strip()
        self.settings["last_filter_key"] = self.current_filter_key
        self.settings["custom_extensions"] = sorted(self.custom_extensions)
        self.settings["last_search_mode"] = self.mode_var.get()
        self.settings["similar_threshold"] = self._threshold()
        return save_settings(self.settings)


    def _refresh_texts(self) -> None:
        """
        Function that sets again all the translated texts of the window, after a language change.

        It also redraws the groups, updates the status line and shows again the preview in the new language.
        """


        # The name of the destination folder, shown in the texts.
        dest = self.settings["ignore_dir_name"]

        # texts of the main window
        self.title(_("DupeSweeper - duplicate files"))
        self.lbl_folder.configure(text=_("Folder:"))
        self.btn_browse.configure(text=_("Browse…"))
        self.btn_undo.configure(text=_("Undo last operation"))
        self.btn_settings.configure(text=_("Settings…"))
        self.lbl_mode.configure(text=_("Search for:"))
        self.rb_exact.configure(text=_("Identical files"))
        self.rb_similar.configure(text=_("Similar images"))
        self.lbl_no_pillow.configure(text=_("(requires the Pillow library)"))
        self.lbl_file_types.configure(text=_("File types:"))
        self.btn_custom_filter.configure(text=_("Extensions…"))
        self.lbl_similarity.configure(text=_("Similarity:"))
        # the presets of the threshold (key is the preset, btn its button)
        for key, btn in self.preset_buttons:
            btn.configure(text=self._preset_label(key))
        self.lbl_hint.configure(text=self._hint_text())

        # headings of the tree
        self.tree.heading("#0", text=_("File"))
        self.tree.heading("azione", text=_("Action"))
        self.tree.heading("percorso", text=_("Folder"))
        self.tree.heading("dim", text=_("Size"))
        self.tree.heading("res", text=_("Resolution"))
        self.tree.heading("dist", text=_("Distance (bits)"))

        # texts of the preview panel
        self.pv_box_frame.configure(text=_("Preview"))
        self.btn_keep.configure(text=self._keep_button_text())
        self.btn_open.configure(text=_("Open"))
        self.btn_folder.configure(text=_("Show in folder"))

        # texts of the bottom bar
        self.chk_copy_keep.configure(text=_("Also copy kept file to {dest}").format(dest=dest))
        self.btn_cancel.configure(text=_("Cancel"))
        self.btn_apply.configure(text=_("Apply (move to {dest})").format(dest=dest))

        # the filter and the search mode set again their own texts, including the one of the search button
        self._sync_filter_ui()
        self._sync_mode_ui()

        # redraw the groups and update the status line
        if self.groups:
            # redraw each group (n is the index of the group)
            for n in range(len(self.groups)):
                self._draw_group(n)
            self.status_var.set(self._summary_text())
        elif not self.busy:
            self.status_var.set(self._idle_text())

        # show again the preview in the new language
        if self._pv_path is None:
            self._clear_preview()
        else:
            self._show_preview(self._pv_path)
