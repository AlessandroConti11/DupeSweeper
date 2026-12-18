import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dupe_sweeper_core import IGNORE_DIR_NAME, _check, sanitize_ignore_dir_name
from dupe_sweeper_journal import JournalWriter, count_copies, list_runs, pending_moves, read_run


@dataclass(frozen=True)
class UndoPreview:
    """
    Class that describes what undoing the last run would do, without touching any file.
    """


    # The name of the journal of the run, which tells its date and time.
    run_id: str
    # The number of files that can be put back in their place.
    restorable: int
    # The number of files that are no longer in the destination folder.
    missing: int
    # The number of files whose original place is now occupied by another file.
    blocked: int
    # The number of copies of kept files made by the run, which are left where they are.
    kept_copies: int


def _split(root: Path, ignore_dir: Path, entry: dict) -> tuple[Path, Path]:
    """
    Function that finds the original place and the current place of a moved file.

    @note Only the name of the file is taken from the journal for the current place, so it is always inside the
    destination folder.

    :param root: the root folder of the search.
    :param ignore_dir: the destination folder.
    :param entry: the "move" operation, as read from the journal.
    :return: the tuple (original path, current path in the destination folder).
    """


    return root / Path(entry["src"]), ignore_dir / Path(entry["dst"]).name


def _changed(path: Path, entry: dict) -> bool:
    """
    Function that tells whether a file was modified after it was moved.

    :param path: the current path of the file, in the destination folder.
    :param entry: the "move" operation, with the size and the modification time recorded.
    :return: True if the size or the modification time are not the recorded ones, False otherwise.
    """


    try:
        # The status of the file.
        st = path.stat()
    except OSError:
        return False
    # The size and the modification time recorded by the move.
    size, mtime = entry.get("size"), entry.get("mtime")

    if size is not None and st.st_size != size:
        return True

    return mtime is not None and abs(st.st_mtime - mtime) > 2


def _last_run(ignore_dir: Path) -> Path | None:
    """
    Function that finds the journal of the last run.

    :param ignore_dir: the destination folder.
    :return: the path of the newest journal, or None if there are none.
    """


    # The journals, from the oldest to the newest.
    runs = list_runs(ignore_dir)

    return runs[-1] if runs else None


def undo_preview(root: Path | str, ignore_dir_name: str = IGNORE_DIR_NAME) -> UndoPreview | None:
    """
    Function that checks what undoing the last run would do, without changing anything.

    :param root: the root folder that contains the destination folder.
    :param ignore_dir_name: the name of the destination folder.
    :return: the description of the undo, or None if the last run has nothing left to undo (or there is no run).
    """


    # The destination folder.
    ignore_dir = Path(root) / sanitize_ignore_dir_name(ignore_dir_name)
    # The journal of the last run.
    run = _last_run(ignore_dir)

    if run is None:
        return None
    try:
        __, entries = read_run(run)
    except (OSError, ValueError):
        return None

    # The moves that were not undone yet.
    pending = pending_moves(entries)
    if not pending:
        return None

    # The counters of the files that can, cannot be restored and why.
    restorable = missing = blocked = 0
    # classify each move (entry is the operation read from the journal)
    for entry in pending:
        src, dst = _split(Path(root), ignore_dir, entry)
        if not os.path.lexists(dst):
            missing += 1
        elif os.path.lexists(src):
            blocked += 1
        else:
            restorable += 1

    return UndoPreview(run.stem, restorable, missing, blocked, count_copies(entries))


def undo_last(
    root: Path | str,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    ignore_dir_name: str = IGNORE_DIR_NAME,
) -> tuple[int, int, list[str]]:
    """
    Function that undoes the last run, moving the duplicates back to their original place.

    The moves are undone from the last to the first. A file is never overwritten: if its original place is occupied, or
    if it is no longer in the destination folder, it is skipped and the reason is reported. A file modified after the
    move is restored anyway, with a note. The copies of the kept files are left in the destination folder. Every file put
    back is written in the journal, so an undo that is cancelled or has skipped files can be repeated.

    @note The progress callback is called as progress("undo", files_done, total_files).

    @warning The function raises Cancelled as soon as the cancel callback returns True.

    :param root: the root folder that contains the destination folder.
    :param progress: the callback called with (phase, done, total) to report the progress, or None.
    :param cancel: the callable that returns True when the operation has to be cancelled, or None.
    :param ignore_dir_name: the name of the destination folder.
    :return: the tuple (number of files restored, number of files skipped, list of notes and reasons as strings).
    """


    # The root folder and the destination folder.
    root = Path(root)
    ignore_dir = root / sanitize_ignore_dir_name(ignore_dir_name)
    # The journal of the last run.
    run = _last_run(ignore_dir)

    if run is None:
        return 0, 0, []
    try:
        __, entries = read_run(run)
    except (OSError, ValueError) as e:
        return 0, 0, [f"Journal {run.name}: {e}"]

    # The moves to undo, from the last to the first.
    pending = list(reversed(pending_moves(entries)))
    # The number of operations to do, of operations done, of files restored and skipped, and the notes.
    total = len(pending)
    done = restored = skipped = 0
    notes = []
    # The writer that adds the restored files to the journal of the run.
    journal = JournalWriter(run, root, header=False)

    try:
        # undo each move (entry is the operation read from the journal)
        for entry in pending:
            _check(cancel)
            src, dst = _split(root, ignore_dir, entry)

            if not os.path.lexists(dst):
                skipped += 1
                notes.append(f"Not in the destination folder anymore: {dst.name}")
            elif os.path.lexists(src):
                skipped += 1
                notes.append(f"The original place is occupied: {src}")
            else:
                try:
                    # True if the file was modified after it was moved.
                    modified = _changed(dst, entry)
                    src.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst), str(src))
                    restored += 1
                    journal.record_restore(dst.name)
                    if modified:
                        notes.append(f"Modified after the move, restored anyway: {src}")
                except OSError as e:
                    skipped += 1
                    notes.append(f"Restore of {src}: {e}")
            done += 1
            if progress:
                progress("undo", done, total)
    finally:
        journal.close()

    # report a problem with the journal, if any
    if journal.error:
        notes.append(journal.error)

    return restored, skipped, notes