import sys
import tkinter as tk
from pathlib import Path

# The root folder of the project, i.e. the parent of the folder that contains this script.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import dupe_sweeper_similarity as sim
from dupe_sweeper_i18n import _, ngettext
from dupe_sweeper_utils import fmt_size, file_size


class ResultsMixin:
    """
    Class that groups the methods of the main window that handle the results: the groups of duplicates and their
    tree, the file to keep in each group and the groups to skip.

    Each group is a dictionary {"paths": list of the files, "keeps": set of the files to keep, "skip": True if the
    group is skipped}. The groups of similar images also have "distances" (the distance in bits of each file from the
    first one) and "resolutions" (the size in pixels of each file, as text). In the tree the group rows have the
    identifier "g<n>" and the file rows "g<n>:<i>".

    @note It is a mixin: it relies on the attributes created by the main window (groups, tree, busy, palette,
    status_var, similar_result, _skipped_note) and on the methods _clear_preview and _update_buttons.
    """


    def _clear_results(self) -> None:
        """
        Function that removes all the groups from the list, from the tree and from the preview.
        """


        self.groups = []
        # the result of the similar images and the note on the images not compared are not valid anymore
        self.similar_result = None
        self._skipped_note = ""
        self.tree.delete(*self.tree.get_children())
        self._clear_preview()
        self._update_buttons()

    def _after_apply(self) -> None:
        """
        Function that updates the results after the plan was applied: only the skipped groups remain in the list.
        """


        # the files were moved: the result of the similar images cannot be used to make the groups again
        self.similar_result = None
        # keep only the skipped groups, which were not touched by the plan
        self.groups = [g for g in self.groups if g["skip"]]
        self.tree.delete(*self.tree.get_children())

        # draw again the remaining groups (n is the index of the group)
        for n in range(len(self.groups)):
            self._draw_group(n)
        self._clear_preview()
        self._update_buttons()

    def _show_groups(self, groups: list[list[Path]]) -> None:
        """
        Function that shows the groups found by the search.

        Each group starts with the first file as the one to keep and is not skipped. If there are no groups, the status
        line says so.

        :param groups: the groups of identical files, as lists of paths.
        """


        # The groups in the format of the window, as dictionaries with the files, the files to keep and the skip flag.
        self.groups = [{"paths": g, "keeps": {g[0]}, "skip": False} for g in groups]
        self.tree.delete(*self.tree.get_children())

        # nothing found: say it and stop
        if not self.groups:
            self.status_var.set(_("No duplicate files found."))
            self._update_buttons()
            return

        # draw each group (n is the index of the group)
        for n in range(len(self.groups)):
            self._draw_group(n)
        self.status_var.set(self._summary_text())
        self._update_buttons()

    def _show_similar(self, groups: list, previous: list[dict]) -> None:
        """
        Function that shows the groups of similar images.

        The choices already made in the groups that did not change are kept, the other groups start from the proposal
        of the search. If some choices of the user are lost because their group changed, the status line says it.

        :param groups: the groups of similar images, as found by the search.
        :param previous: the groups shown before, with the choices of the user, empty at the first search.
        """


        # The groups in the format of the window, and the number of the choices of the user that were lost.
        self.groups, lost = sim.carry_over_choices(previous, groups)
        # The fingerprints of the images, with their size in pixels.
        fps = self.similar_result.fingerprints

        # add the resolution of each file, shown in the tree (g is the group)
        for g in self.groups:
            g["resolutions"] = [f"{fps[p].width}×{fps[p].height}" if p in fps else "" for p in g["paths"]]
        self._skipped_note = self._skipped_text(self.similar_result)
        self.tree.delete(*self.tree.get_children())

        # draw each group (n is the index of the group)
        for n in range(len(self.groups)):
            self._draw_group(n)
        # The summary, or the note that nothing was found.
        text = self._summary_text() if self.groups else _("No similar images found.") + self._skipped_note
        # add the number of the choices that were lost, if any
        if lost:
            text += " " + ngettext(
                "{n} choice was reset because its group changed.",
                "{n} choices were reset because their groups changed.",
                lost,
            ).format(n=lost)
        self.status_var.set(text)
        self._update_buttons()

    @staticmethod
    def _skipped_text(result: "sim.SimilarResult") -> str:
        """
        Function that describes the images that were not compared.

        :param result: the result of the search of the similar images.
        :return: the text, with a leading space, or an empty string if all the images were compared.
        """


        # The number of the images that were not compared.
        n = sum(result.skipped.values())

        if not n:
            return ""

        return " " + ngettext(
            "{n} image was not compared (too small, flat or unreadable).",
            "{n} images were not compared (too small, flat or unreadable).",
            n,
        ).format(n=n)

    def _summary_text(self) -> str:
        """
        Function that builds the summary of the results shown in the status line.

        Only the groups that are not skipped are counted; the number of skipped groups is added at the end.

        :return: the translated summary: number of groups, number of duplicate files and recoverable space.
        """


        # The groups that are not skipped.
        active = [g for g in self.groups if not g["skip"]]
        # The number of skipped groups.
        n_skip = len(self.groups) - len(active)
        # The number of duplicate files in the active groups, i.e. the files that will be moved.
        n_dups = sum(len(g["paths"]) - len(g["keeps"]) for g in active)
        # The recoverable space of the active groups, in bytes: the size of the files that will be moved.
        saved = sum(file_size(p) for g in active for p in g["paths"] if p not in g["keeps"])
        # The summary text.
        text = _("{groups}, {dups} (≈ {saved} recoverable).").format(
            groups=ngettext("{n} group", "{n} groups", len(active)).format(n=len(active)),
            dups=ngettext("{n} duplicate file", "{n} duplicate files", n_dups).format(n=n_dups),
            saved=fmt_size(saved),
        )

        # add the number of skipped groups, if any
        if n_skip:
            text += " " + ngettext("{n} group skipped.", "{n} groups skipped.", n_skip).format(n=n_skip)

        # add the note on the images not compared, if any
        text += self._skipped_note

        return text

    def _draw_group(self, n: int) -> None:
        """
        Function that draws a group in the tree: a row for the group and a row for each of its files.

        The group row is created, or updated if it already exists (its file rows are removed and created again). A
        skipped group is marked with a symbol and all its files have the action SKIP; otherwise the file to keep has
        the action KEEP and the others MOVE.

        :param n: the index of the group in the list of the groups.
        """


        # The group to draw.
        g = self.groups[n]
        # The identifier of the group row in the tree.
        gid = f"g{n}"
        # True if the group comes from the search of the similar images.
        similar = "distances" in g
        # The size shown in the group row: only for the identical files, which all have the same size.
        group_size = "" if similar else fmt_size(file_size(g["paths"][0]))
        # The text of the group row.
        if similar:
            group_text = ngettext("Group {n} — {count} similar image", "Group {n} — {count} similar images", len(g["paths"])).format(n=n + 1, count=len(g["paths"]))
        else:
            group_text = ngettext("Group {n} — {count} identical file", "Group {n} — {count} identical files", len(g["paths"])).format(n=n + 1, count=len(g["paths"]))

        # mark the skipped groups
        if g["skip"]:
            group_text = _("[SKIPPED]") + " " + group_text

        # update the group row if it exists, otherwise create it
        if self.tree.exists(gid):
            self.tree.item(gid, text=group_text, values=("", "", group_size, "", ""))
            self.tree.delete(*self.tree.get_children(gid))
        else:
            self.tree.insert(
                "",
                "end",
                iid=gid,
                text=group_text,
                values=("", "", group_size, "", ""),
                open=True,
                tags=("group",),
            )

        # add a row for each file (i is the position of the file, p its path)
        for i, p in enumerate(g["paths"]):
            # True if the file is one of those to keep.
            keep = p in g["keeps"]
            # The action shown and the tag that gives its color, in this order.
            if g["skip"]:
                action, tag = _("SKIP"), "skip"
            else:
                action, tag = (_("KEEP"), "keep") if keep else (_("MOVE"), "move")
            # The resolution and the distance from the first image, empty for the identical files.
            resolution = distance = ""
            if similar:
                resolution = g["resolutions"][i]
                # The distance of the file from the first one, in bits.
                bits = g["distances"][i]
                distance = _("reference") if i == 0 else f"{bits} ({sim.percent(bits):.1f}%)"
            self.tree.insert(
                gid, "end", iid=f"{gid}:{i}", text=p.name,
                values=(action, str(p.parent), fmt_size(file_size(p)), resolution, distance), tags=(tag,),
            )


    def on_double_click(self, event: tk.Event) -> None:
        """
        Function that handles the double click on the tree: the file under the mouse is added to the files to keep of its
        group, or removed from them if it is already among them.

        @note It does nothing when an operation is running or when the row is not a file.

        :param event: the Tk mouse event, whose y coordinate tells the row.
        """


        # The identifier of the row under the mouse, or an empty value if there is none.
        iid = self.tree.identify_row(event.y)

        # ignore the rows that are not files, and the clicks while busy
        if not iid or ":" not in iid or self.busy:
            return
        # The identifier of the group and the position of the file, in this order.
        gid, idx = iid.split(":")
        self._toggle_keep(int(gid[1:]), int(idx))

    def _toggle_keep(self, n: int, i: int) -> None:
        """
        Function that adds a file to the files to keep of a group, or removes it if it is already among them.

        If the group was skipped, it is included again and the file becomes the only one to keep. A group must always
        keep at least one file and move at least one file: the last file kept cannot be removed, and a change that would
        keep every file makes the file the only one kept.

        :param n: the index of the group.
        :param i: the position of the file in the group.
        """


        # The group to update.
        g = self.groups[n]
        # The file under the mouse.
        path = g["paths"][i]

        # a skipped group is included again, with only this file kept
        if g["skip"]:
            self._set_keep(n, i)
            return

        if path in g["keeps"]:
            # the last file kept cannot be removed
            if len(g["keeps"]) == 1:
                self.status_var.set(_("Each group must keep at least one file."))
                return
            g["keeps"].discard(path)
        else:
            # keeping every file would leave nothing to move: this file becomes the only one kept
            if len(g["keeps"]) + 1 >= len(g["paths"]):
                self._set_keep(n, i)
                return
            g["keeps"].add(path)

        self._draw_group(n)
        self.tree.selection_set(f"g{n}:{i}")
        self.status_var.set(self._summary_text())
        self._update_buttons()

    def _set_keep(self, n: int, i: int) -> None:
        """
        Function that sets a file as the only one to keep in a group.

        The group is included again if it was skipped, drawn again, and the file is selected in the tree.

        :param n: the index of the group.
        :param i: the position of the file to keep in the group.
        """


        # The group to update.
        g = self.groups[n]
        g["keeps"] = {g["paths"][i]}
        # choosing the file to keep includes the group again
        g["skip"] = False
        self._draw_group(n)
        self.tree.selection_set(f"g{n}:{i}")
        self.status_var.set(self._summary_text())
        self._update_buttons()

    def _group_index(self, iid: str | None) -> int | None:
        """
        Function that finds the index of the group of a row of the tree.

        :param iid: the identifier of the row, 'g3' for a group or 'g3:1' for a file; it can be empty or None.
        :return: the index of the group, or None if the identifier is not valid or the group does not exist.
        """


        # not a group or file row
        if not iid or not iid.startswith("g"):
            return None
        try:
            # The index of the group, read from the identifier.
            n = int(iid[1:].split(":")[0])
        except ValueError:
            return None

        return n if n < len(self.groups) else None

    def _toggle_skip(self, n: int) -> None:
        """
        Function that skips a group, or includes it again if it was skipped.

        The group is drawn again and the selection of the tree is restored.

        :param n: the index of the group.
        """


        # The group to update.
        g = self.groups[n]
        g["skip"] = not g["skip"]
        # The rows selected before the group is drawn again.
        selected = self.tree.selection()
        # the file rows are created again, so the selection has to be restored
        self._draw_group(n)
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])
        self.status_var.set(self._summary_text())
        self._update_buttons()

    def on_toggle_skip(self, _event: tk.Event | None = None) -> str:
        """
        Function that handles the space bar on the tree: it skips, or includes again, the group of the selected row.

        @note It does nothing while an operation is running.

        :param _event: the Tk key event, not used, or None when called directly.
        :return: always "break", to avoid the default behavior of the space bar.
        """


        if self.busy:
            return "break"
        # The identifiers of the selected rows.
        sel = self.tree.selection()
        # The index of the group of the selected row, or None.
        n = self._group_index(sel[0]) if sel else None

        # toggle the group, if the row belongs to one
        if n is not None:
            self._toggle_skip(n)

        # avoid the default behavior of the space bar
        return "break"

    def on_right_click(self, event: tk.Event) -> None:
        """
        Function that handles the right click on the tree: it shows a menu to skip, or include again, the group under
        the mouse.

        @note It does nothing when an operation is running or when the row does not belong to a group.

        :param event: the Tk mouse event, with the coordinates of the click on the tree and on the screen.
        """


        if self.busy:
            return
        # The identifier of the row under the mouse, or an empty value if there is none.
        iid = self.tree.identify_row(event.y)
        # The index of the group of the row, or None.
        n = self._group_index(iid)
        if n is None:
            return
        self.tree.selection_set(iid)
        # The colors of the current theme.
        p = self.palette
        # The context menu, with the colors of the theme.
        menu = tk.Menu(
            self, tearoff=0, bg=p["surface"], fg=p["fg"],
            activebackground=p["select_bg"], activeforeground=p["select_fg"],
        )
        # The text of the menu item, according to the state of the group.
        label = _("Include group") if self.groups[n]["skip"] else _("Skip group")
        menu.add_command(label=label, command=lambda: self._toggle_skip(n))

        # show the menu and release the mouse when it is closed
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
