import base64
import datetime
import math
import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from tkinter import font as tkfont


# The root folder of the project, i.e. the parent of the folder that contains this script.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dupe_sweeper_constants import IMAGE_EXTS, TK_NATIVE_IMAGE_EXTS, TEXT_EXTS, PDF_EXTS, OFFICE_EXTS, OLD_OFFICE_EXTS, ARCHIVE_EXTS, AUDIO_EXTS, PREVIEW_CHARS
from dupe_sweeper_i18n import _
from dupe_sweeper_utils import fmt_size
from dupe_sweeper_previews import MissingDep, extract_docx, extract_pptx, extract_xlsx, extract_pdf, extract_archive, extract_audio

# Pillow is optional: without it, the preview of the images works only for PNG/GIF.
try:
    from PIL import Image, ImageOps, ImageTk

    # The flag that tells whether Pillow is installed: True if it is, False otherwise.
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False

# add the HEIC/HEIF extensions to the image ones, when Pillow is available
if HAVE_PIL:
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
        # HEIC/HEIF (iPhone photos) if pillow-heif is installed
        IMAGE_EXTS |= {".heic", ".heif"}
    except Exception:
        pass


class PreviewPanelMixin:
    """
    Class that groups the methods of the main window that handle the preview panel: its construction, the preview of
    the selected file and the buttons to keep, open and show the file.

    @note It is a mixin: it relies on the attributes created by the main window (tree, groups, busy, font_title and
    so on) and on the methods _toggle_keep and _on_pv_configure, defined by the other mixins.
    """


    def _build_preview(self, paned: ttk.PanedWindow) -> None:
        """
        Function that builds the preview panel and adds it to the paned window.

        The panel has a title, an information line, an area that shows an image, a text or a note, and the buttons
        to keep the file, open it and show it in its folder.

        :param paned: the paned window where the panel is added.
        """


        # the panel with its title and information line
        # The frame of the preview panel.
        self.pv_box_frame = ttk.LabelFrame(paned, text=_("Preview"), padding=8)
        paned.add(self.pv_box_frame, weight=2)
        # The label with the name of the file.
        self.pv_title = ttk.Label(
            self.pv_box_frame, wraplength=360, font=self.font_title
        )
        self.pv_title.pack(anchor="w")
        # The label with the folder, size, date and extra information of the file.
        self.pv_info = ttk.Label(
            self.pv_box_frame, wraplength=360, justify="left", style="Muted.TLabel"
        )
        self.pv_info.pack(anchor="w", pady=(2, 8))

        # the area that shows the preview, as an image, a text or a note
        # The frame that contains the widgets of the preview.
        self.pv_area = ttk.Frame(self.pv_box_frame)
        self.pv_area.pack(fill="both", expand=True)
        self.pv_area.pack_propagate(False)
        # The label that shows the image.
        self.pv_image = ttk.Label(self.pv_area, anchor="center")
        # The read-only text box that shows the text of the file.
        self.pv_text = tk.Text(self.pv_area, wrap="word", state="disabled", relief="flat")
        # The label that shows a note when the preview is not available.
        self.pv_note = ttk.Label(
            self.pv_area, anchor="center", justify="center", wraplength=340, style="Muted.TLabel"
        )
        self.pv_box_frame.bind("<Configure>", self._on_pv_configure)

        # the buttons of the panel
        # The frame that contains the buttons.
        btns = ttk.Frame(self.pv_box_frame)
        btns.pack(fill="x", pady=(8, 0))
        self.btn_keep = ttk.Button(btns, text=_("Keep this file"), command=self._keep_selected)
        self.btn_open = ttk.Button(btns, text=_("Open"), command=self._open_file)
        self.btn_folder = ttk.Button(
            btns, text=_("Show in folder"), command=self._show_in_folder
        )
        # The frame of the buttons, used by the appearance mixin to lay them out.
        self.pv_btns_frame = btns
        # True if the buttons are stacked, False if side by side, None before the first layout.
        self._pv_btns_stacked = None
        btns.bind("<Configure>", self._layout_pv_buttons)
        self._layout_pv_buttons()

        # start with no file selected
        # The image shown in the preview, kept so that it is not garbage collected.
        self._photo = None
        # The path of the file in the preview, or None if there is none.
        self._pv_path = None
        self._clear_preview()

    def _set_pv_buttons(self, enabled: bool) -> None:
        """
        Function that enables or disables the buttons of the preview panel.

        :param enabled: True to enable the buttons, False to disable them.
        """


        # The state to give to the buttons.
        state = "normal" if enabled else "disabled"

        # apply the state to each button (b is the button being updated)
        for b in (self.btn_keep, self.btn_open, self.btn_folder):
            b.configure(state=state)

    def _clear_preview(self) -> None:
        """
        Function that clears the preview: no file is shown and the buttons are disabled.
        """


        self._pv_path = None
        self._photo = None
        self.pv_title.configure(text=_("No file selected"))
        self.pv_info.configure(text=_("Click a file in the list to preview it."))

        # hide the widgets of the preview area (w is the widget being hidden)
        for w in (self.pv_image, self.pv_text, self.pv_note):
            w.pack_forget()
        self._set_pv_buttons(False)

    def _selected(self) -> tuple[int, int, Path] | None:
        """
        Function that finds the file selected in the tree.

        The identifier of a file row has the form "g<group>:<index>", e.g. "g3:1".

        @note The rows that are not files (the groups) give None.

        :return: the tuple (group number, position of the file in the group, path of the file), or None if no file is
            selected.
        """


        # The identifiers of the selected rows.
        sel = self.tree.selection()

        # nothing selected, or a row that is not a file
        if not sel or ":" not in sel[0]:
            return None
        # The identifier of the group and the position of the file in it, in this order.
        gid, idx = sel[0].split(":")
        try:
            # The number of the group and the position of the file, as integers.
            n, i = int(gid[1:]), int(idx)
            return n, i, self.groups[n]["paths"][i]
        except (ValueError, IndexError):
            return None

    def on_select(self, _event: tk.Event | None = None) -> None:
        """
        Function that handles the selection of a row of the tree: it shows the preview of the file, or clears it if the
        row is not a file.

        :param _event: the Tk selection event, not used, or None when called directly.
        """


        # The selected file as (group, position, path), or None.
        s = self._selected()

        # no file selected: clear the preview
        if s is None:
            self._clear_preview()
            return
        self._show_preview(s[2])
        self._set_pv_buttons(True)

    def _keep_selected(self) -> None:
        """
        Function that marks the selected file as the one to keep in its group, unless an operation is running.
        """


        # The selected file as (group, position, path), or None.
        s = self._selected()

        if s and not self.busy:
            self._toggle_keep(s[0], s[1])


    def _pv_box(self) -> tuple[int, int]:
        """
        Function that computes the size available for an image or a text in the preview area.

        @note The size is never smaller than 220 px in each direction, and leaves a margin of 10 px.

        :return: the tuple (width, height) in pixels.
        """


        self.update_idletasks()

        return max(self.pv_area.winfo_width() - 10, 220), max(self.pv_area.winfo_height() - 10, 220)

    def _show_preview(self, path: Path) -> None:
        """
        Function that shows the preview of a file, choosing the way according to its extension.

        The title shows the name of the file, the information line its folder, size, modification date and, when
        available, extra information (e.g. the size of the image). If the preview fails, a note explains why.

        :param path: the path of the file to preview.
        """


        # show the name and hide the previous preview
        self._pv_path = path
        self._photo = None
        self.pv_title.configure(text=path.name)
        # hide the widgets of the preview area (w is the widget being hidden)
        for w in (self.pv_image, self.pv_text, self.pv_note):
            w.pack_forget()

        # The information line: the folder, then the size and the modification date if the file is accessible.
        info = str(path.parent)
        try:
            # The status of the file.
            st = path.stat()
            # The modification date of the file, formatted.
            mod = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")
            info += _("\n{size} · modified on {mod}").format(size=fmt_size(st.st_size), mod=mod)
        except OSError:
            info += _("\n(file not accessible)")

        # The extension of the file, lowercase.
        ext = path.suffix.lower()
        # The extra information to append to the information line, or None.
        extra = None
        # show the preview that fits the type of the file
        try:
            if ext in IMAGE_EXTS and HAVE_PIL:
                # The size of the image in pixels, as (width, height).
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
                # The text with the content of the archive, and the extra information.
                text, extra = extract_archive(path)
                self._show_text(text)
            elif ext in AUDIO_EXTS:
                # The text with the tags of the audio file, and the extra information.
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

        # append the extra information and show the information line
        if extra:
            info += f" · {extra}"
        self.pv_info.configure(text=info)

    def _note(self, text: str) -> None:
        """
        Function that shows a note in the preview area, used when the preview is not available.

        :param text: the text of the note.
        """


        self.pv_note.configure(text=text)
        self.pv_note.pack(fill="both", expand=True)

    def _preview_image_pil(self, path: Path) -> tuple[int, int]:
        """
        Function that shows an image in the preview using Pillow.

        The image is rotated according to its EXIF data and reduced to fit the preview area.

        @note The Pillow draft mode is used, when supported, to decode big JPEG files faster.

        :param path: the path of the image.
        :return: the original size of the image in pixels, as (width, height).
        """


        # The maximum width and height of the image in the preview.
        maxw, maxh = self._pv_box()

        # open the image and prepare the thumbnail
        with Image.open(path) as im:
            # The original size of the image.
            size = im.size
            try:
                # ask the decoder for a reduced version, faster to load
                im.draft("RGB", (maxw * 2, maxh * 2))
            except Exception:  # noqa: BLE001
                pass
            im = ImageOps.exif_transpose(im)
            im.thumbnail((maxw, maxh))
            # convert the modes that Tk cannot show
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA")
            self._photo = ImageTk.PhotoImage(im)

        # show the image
        self.pv_image.configure(image=self._photo)
        self.pv_image.pack(fill="both", expand=True)

        return size

    def _preview_image_tk(self, path: Path) -> None:
        """
        Function that shows an image in the preview using only Tk, for the formats it loads natively.

        The image is reduced by an integer factor to fit the preview area.

        :param path: the path of the image.
        """


        # The maximum width and height of the image in the preview.
        maxw, maxh = self._pv_box()
        # The image loaded by Tk.
        img = tk.PhotoImage(file=str(path))
        # The integer reduction factor needed to fit the preview area (1 means no reduction).
        factor = max(1, math.ceil(img.width() / maxw), math.ceil(img.height() / maxh))

        # reduce the image if needed and show it
        self._photo = img.subsample(factor) if factor > 1 else img
        self.pv_image.configure(image=self._photo)
        self.pv_image.pack(fill="both", expand=True)

    def _preview_text(self, path: Path) -> None:
        """
        Function that shows the beginning of a text file in the preview.

        @note Only the first 6000 bytes are read; a file that contains a null byte is treated as binary and a note is
        shown instead.

        :param path: the path of the text file.
        """


        # The first bytes of the file.
        with path.open("rb") as f:
            data = f.read(6000)

        # binary file: no text preview
        if b"\x00" in data:
            self._note(_("Binary file: preview unavailable.\nUse “Open”."))
            return
        self._show_text(data.decode("utf-8", errors="replace"))

    def _show_text(self, text: str) -> None:
        """
        Function that shows a text in the read-only text box of the preview.

        @note The text is cut to twice PREVIEW_CHARS characters.

        :param text: the text to show.
        """


        # unlock the text box, replace its content and lock it again
        self.pv_text.configure(state="normal")
        self.pv_text.delete("1.0", "end")
        self.pv_text.insert("1.0", text[: PREVIEW_CHARS * 2])
        self.pv_text.configure(state="disabled")
        self.pv_text.pack(fill="both", expand=True)

    def _preview_pdf(self, path: Path) -> str | None:
        """
        Function that shows the first page of a PDF in the preview.

        If the PDF is password-protected a note is shown instead.

        :param path: the path of the PDF file.
        :return: the extra information to show in the information line (the text "Password-protected PDF" if the file is
            protected), or None if there is none.
        """


        # The maximum width and height of the image in the preview.
        maxw, maxh = self._pv_box()
        # The image of the first page (None if the PDF is protected) and the extra information, in this order.
        data, extra = extract_pdf(path, maxw, maxh)

        # protected PDF: show a note
        if data is None:
            self._note(_("Password-protected PDF") + _(".\nUse “Open” to view it."))
            return _("Password-protected PDF")

        # show the image of the page
        self._photo = tk.PhotoImage(data=base64.b64encode(data).decode("ascii"))
        self.pv_image.configure(image=self._photo)
        self.pv_image.pack(fill="both", expand=True)

        return extra

    def _preview_office(self, path: Path, ext: str) -> str | None:
        """
        Function that shows the text of an Office file (Word, Excel or PowerPoint) in the preview.

        :param path: the path of the Office file.
        :param ext: the lowercase extension of the file, with the dot, which tells the kind of document.
        :return: the extra information to show in the information line, or None if there is none.
        """


        # extract the text with the function that fits the kind of document
        if ext in {".docx", ".docm"}:
            # The text of the document and the extra information, in this order.
            text, extra = extract_docx(path)
        elif ext in {".xlsx", ".xlsm"}:
            text, extra = extract_xlsx(path)
        else:
            text, extra = extract_pptx(path)
        self._show_text(text)

        return extra


    def _open_file(self) -> None:
        """
        Function that opens the file of the preview with the default application of the system.

        If the file cannot be opened, an error dialog is shown.
        """


        # The path of the file in the preview, or None.
        p = self._pv_path

        # nothing to open
        if not p:
            return
        # open the file with the command of the platform
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(p))  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p)])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(_("DupeSweeper - duplicate files"), _("Unable to open file:\n{err}").format(err=e))

    def _show_in_folder(self) -> None:
        """
        Function that shows the file of the preview in its folder, with the file manager of the system.

        @note On Windows and macOS the file is selected in its folder; on the other systems only the folder is opened.
        If the folder cannot be opened, an error dialog is shown.
        """


        # The path of the file in the preview, or None.
        p = self._pv_path

        # nothing to show
        if not p:
            return
        # open the folder with the command of the platform
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen(["explorer", f"/select,{p}"])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(p)])
            else:
                subprocess.Popen(["xdg-open", str(p.parent)])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(_("DupeSweeper - duplicate files"), _("Unable to open folder:\n{err}").format(err=e))
