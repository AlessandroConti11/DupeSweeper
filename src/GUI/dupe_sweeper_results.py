import sys
import tkinter as tk
from pathlib import Path

# The root folder of the project, i.e. the parent of the folder that contains this script.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dupe_sweeper_i18n import _, ngettext
from dupe_sweeper_utils import fmt_size, file_size


class ResultsMixin:
    """
    Class that groups the methods of the main window that handle the results: the groups of duplicates and their
    tree, the file to keep in each group and the groups to skip.

    Each group is a dictionary {"paths": list of the identical files, "keeps": set of the files to keep, "skip": True if the group is skipped}.

    @note It is a mixin: it relies on the attributes created by the main window (groups, tree, busy, palette,
    status_var) and on the methods _clear_preview and _update_buttons.
    """


    def _clear_results(self) -> None:
        """
        Function that removes all the groups from the list, from the tree and from the preview.
        """


        self.groups = []
        self.tree.delete(*self.tree.get_children())
        self._clear_preview()
        self._update_buttons()

    def _after_apply(self) -> None:
        """
        Function that updates the results after the plan was applied: only the skipped groups remain in the list.
        """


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
        # The recoverable space of the active groups, in bytes.
        saved = sum(file_size(g["paths"][0]) * (len(g["paths"]) - len(g["keeps"])) for g in active)
        # The summary text.
        text = _("{groups}, {dups} (≈ {saved} recoverable).").format(
            groups=ngettext("{n} group", "{n} groups", len(active)).format(n=len(active)),
            dups=ngettext("{n} duplicate file", "{n} duplicate files", n_dups).format(n=n_dups),
            saved=fmt_size(saved),
        )

        # add the number of skipped groups, if any
        if n_skip:
            text += " " + ngettext("{n} group skipped.", "{n} groups skipped.", n_skip).format(n=n_skip)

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
        # The size of each file of the group, formatted.
        size = fmt_size(file_size(g["paths"][0]))
        # The text of the group row.
        group_text = ngettext("Group {n} — {count} identical file", "Group {n} — {count} identical files", len(g["paths"])).format(n=n + 1, count=len(g["paths"]))

        # mark the skipped groups
        if g["skip"]:
            group_text = _("[SKIPPED]") + " " + group_text

        # update the group row if it exists, otherwise create it
        if self.tree.exists(gid):
            self.tree.item(gid, text=group_text, values=("", "", size))
            self.tree.delete(*self.tree.get_children(gid))
        else:
            self.tree.insert(
                "",
                "end",
                iid=gid,
                text=group_text,
                values=("", "", size),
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
            self.tree.insert(
                gid, "end", iid=f"{gid}:{i}", text=p.name,
                values=(action, str(p.parent), size), tags=(tag,),
            )


    def on_double_click(self, event: tk.Event) -> None:
        """
        Function that handles the double click on the tree: the file under the mouse becomes the file to keep.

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

    def _set_keep(self, n: int, i: int) -> None:
        """
        Function that sets the file to keep in a group.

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

    def _toggle_keep(self, n: int, i: int) -> None:
        """
        Function that adds a file to the files to keep of a group, or removes it if it is already among them.

        If the group was skipped, it is included again and the file becomes the only one to keep. A group must always
        keep at least one file and move at least one file: a change that would break this rule is refused and the
        status line explains why.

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
            # keeping every file would leave nothing to move
            if len(g["keeps"]) + 1 >= len(g["paths"]):
                self.status_var.set(_("At least one file of the group must be moved: skip the group to leave it untouched."))
                return
            g["keeps"].add(path)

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
