import hashlib
import os
import shutil
import stat
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path 

from dupe_sweeper_journal import JournalWriter


# The default name of the folder where the duplicates are moved.
IGNORE_DIR_NAME = ".ignore"
# The number of bytes read at a time when hashing a whole file (1 MiB).
CHUNK_SIZE = 1024 * 1024
# The lowercase names of the system files that are treated as hidden.
SYSTEM_FILENAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
# The number of bytes read from the beginning of a file for the quick discard (64 kB).
PARTIAL_SIZE = 64 * 1024
# The minimum file size, in bytes, above which the quick discard is applied (128 kB).
PARTIAL_MIN_SIZE = 128 * 1024


class Cancelled(Exception):
    """
    Class that represents the exception raised when the user cancels the running operation.
    """


def _check(cancel: Callable[[], bool] | None) -> None:
    """
    Function that raises Cancelled if the user asked to cancel the running operation.

    It does nothing when cancel is None or when it returns a falsy value.

    :param cancel: the callable that returns True when the operation has to be cancelled, or None if it cannot be cancelled.
    """


    # stop the operation if the user requested the cancellation
    if cancel is not None and cancel():
        raise Cancelled()


def file_hash(path: Path, cancel=None) -> str:
    """
    Function that computes the SHA-256 hash of the whole content of a file.

    The content is read in blocks of CHUNK_SIZE bytes, so it is fine for big files too; the cancellation is checked
    after each block.

    :param path: the path of the file to hash.
    :param cancel: the callable that returns True when the operation has to be cancelled, or None if it cannot be cancelled.
    :return: the SHA-256 hash of the content, as a hexadecimal string.
    """


    # The SHA-256 hash object updated with every block of the file.
    h = hashlib.sha256()

    # The file opened in binary mode.
    with path.open("rb") as f:
        # read the file block by block until the end (chunk is the last block read)
        while chunk := f.read(CHUNK_SIZE):
            # abort if the user cancelled the operation
            _check(cancel)
            # add the block to the hash
            h.update(chunk)

    return h.hexdigest()

def partial_hash(path: Path) -> str:
    """
    Function that computes the SHA-256 hash of the first PARTIAL_SIZE bytes of a file.

    It is used to quickly discard the files that are different without reading them entirely.

    :param path: the path of the file to hash.
    :return: the SHA-256 hash of the initial part of the content, as a hexadecimal string.
    """


    # The SHA-256 hash object updated with the initial part of the file.
    h = hashlib.sha256()

    # The file opened in binary mode.
    with path.open("rb") as f:
        # hash only the first PARTIAL_SIZE bytes
        h.update(f.read(PARTIAL_SIZE))

    return h.hexdigest()


def sort_key(p: Path) -> tuple[int, str]:
    """
    Function that builds the key used to choose which file to keep among the duplicates.

    The preferred file is the one with the shortest path (fewest parts), then the first in alphabetical order, ignoring
    the case.

    :param p: the path of the file.
    :return: the tuple (number of parts of the path, lowercase path) to use as sorting key.
    """


    # shorter paths first, then alphabetical order
    return (len(p.parts), str(p).lower())


def _normalize_extensions(extensions: Iterable[str] | None) -> set[str] | None:
    """
    Function that normalizes a collection of file extensions.

    Each extension is stripped, lowercased and prefixed with a dot when missing; empty values are dropped.

    :param extensions: the collection of extensions to normalize, or None for no filter.
    :return: the set of normalized extensions, or None if no filter has to be applied.
    """


    # no extensions means no filter
    if extensions is None:
        return None

    # The set of normalized extensions.
    normalized = set()

    # clean every extension (ext is the extension being processed)
    for ext in extensions:
        ext = str(ext).strip().lower()
        # skip the empty values
        if not ext:
            continue
        # add the leading dot if missing
        if not ext.startswith("."):
            ext = "." + ext
        normalized.add(ext)

    return normalized


def sanitize_ignore_dir_name(name: str) -> str:
    """
    Function that cleans the name of the destination folder, avoiding invalid paths.

    The default name IGNORE_DIR_NAME is returned when the name is empty, is "." or ".." or contains a path separator.

    :param name: the name of the destination folder chosen by the user.
    :return: the cleaned name, or IGNORE_DIR_NAME if the given one is not valid.
    """


    # The name without spaces and without leading or trailing separators.
    cleaned = str(name or "").strip().strip("/\\")

    # fall back to the default name if the result is not a plain folder name
    if not cleaned or cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned:
        return IGNORE_DIR_NAME

    return cleaned


def _is_hidden_or_system(path: Path) -> bool:
    """
    Function that detects hidden files or folders (dotfiles or Windows attributes) and the known system files.

    :param path: the path of the file or folder to check.
    :return: True if the path is hidden or is a system file, False otherwise.
    """


    # The name of the file or folder.
    name = path.name

    # dotfiles and known system files are always hidden
    if name.startswith(".") or name.lower() in SYSTEM_FILENAMES:
        return True

    # on Windows also check the hidden and system attributes
    if os.name == "nt":
        try:
            # The Windows attributes of the path.
            attrs = path.stat().st_file_attributes
            # The bit mask that selects the hidden and system attributes.
            hidden_mask = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
            if attrs & hidden_mask:
                return True
        except (OSError, AttributeError):
            # attributes not readable or not available: treat the path as visible
            pass

    return False


def _prepare_exclusions(root: Path, excluded_folders: Iterable[str] | None) -> tuple[set[str], set[Path]]:
    """
    Function that splits the excluded folders into plain folder names and absolute paths.

    A value is treated as a path when it is absolute or contains a separator; relative paths are resolved against the
    root. On Windows the plain names are lowercased, because the file system is case-insensitive.

    :param root: the root folder of the search.
    :param excluded_folders: the collection of folder names or paths to exclude, or None.
    :return: the tuple (set of excluded folder names, set of excluded absolute paths).
    """


    # The names of the folders to exclude wherever they are found.
    excluded_names = set()
    # The absolute paths of the folders to exclude.
    excluded_paths = set()

    # classify every excluded item (raw is the value as given by the user)
    for raw in excluded_folders or ():
        # The excluded item without surrounding spaces.
        item = str(raw).strip()
        # skip the empty values
        if not item:
            continue

        # The excluded item as a path, with the home folder expanded.
        p = Path(item).expanduser()
        # items that are paths go in the set of paths, plain names in the set of names
        if p.is_absolute() or "/" in item or "\\" in item:
            # The absolute version of the path, relative ones being anchored to the root.
            target = p if p.is_absolute() else (root / p)
            try:
                excluded_paths.add(target.resolve())
            except OSError:
                # path not resolvable: keep it as it is
                excluded_paths.add(target)
        else:
            excluded_names.add(item.lower() if os.name == "nt" else item)

    return excluded_names, excluded_paths

def _is_excluded_dir(dir_path: Path, excluded_names, excluded_paths) -> bool:
    """
    Function that checks whether a folder is excluded, either by its name or by its path.

    :param dir_path: the path of the folder to check.
    :param excluded_names: the set of excluded folder names.
    :param excluded_paths: the set of excluded absolute paths.
    :return: True if the folder is excluded, False otherwise.
    """


    # The name of the folder, lowercased on Windows to match the excluded names.
    name_key = dir_path.name.lower() if os.name == "nt" else dir_path.name

    # excluded by name
    if name_key in excluded_names:
        return True

    # excluded by path
    if excluded_paths:
        try:
            # The absolute path of the folder, to compare with the excluded paths.
            resolved = dir_path.resolve()
        except OSError:
            # path not resolvable: compare it as it is
            resolved = dir_path
        if resolved in excluded_paths:
            return True

    return False


def _list_files(
    root: Path,
    progress: Callable[[str, int, int], None] | None,
    cancel: Callable[[], bool] | None,
    allowed_extensions: set[str] | None,
    excluded_names: set[str],
    excluded_paths: set[Path],
    ignore_hidden: bool,
) -> dict[int, list[Path]]:
    """
    Function that lists the allowed files under a root folder, grouped by size.

    The folders are visited with os.walk and the excluded ones are pruned right away, so they are never entered. The
    symbolic links, the files that are not regular, the hidden files (if requested), the files with a not allowed
    extension and everything that cannot be accessed are skipped.

    @note The progress callback is called as progress("scan", files_seen, 0) every 200 files and once more at the end.

    @warning The function raises Cancelled as soon as the cancel callback returns True.

    :param root: the absolute path of the root folder where to search.
    :param progress: the callback called with (phase, done, total) to report the progress, or None.
    :param cancel: the callable that returns True when the search has to be cancelled, or None.
    :param allowed_extensions: the set of normalized extensions the files must have, or None to accept every file.
    :param excluded_names: the names of the folders to exclude wherever they are found.
    :param excluded_paths: the absolute paths of the folders to exclude.
    :param ignore_hidden: True to skip the hidden and system files and folders, False to include them.
    :return: the paths of the allowed files, grouped by size in bytes.
    """


    # The paths of the allowed files, grouped by size in bytes.
    by_size = defaultdict(list)
    # The number of allowed files seen so far.
    seen = 0


    # list the allowed files with os.walk, pruning the excluded folders right away (dirpath is the folder being visited, dirnames its subfolders and filenames its files)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # abort if the user cancelled the search
        _check(cancel)
        # The folder being visited.
        current_dir = Path(dirpath)

        # The names of the subfolders that have to be visited.
        kept_dirs = []
        # filter the subfolders (dname is the name of the subfolder being checked)
        for dname in dirnames:
            # The path of the subfolder being checked.
            dpath = current_dir / dname
            try:
                # skip the symbolic links
                if dpath.is_symlink():
                    continue
                # skip the hidden and system folders if requested
                if ignore_hidden and _is_hidden_or_system(dpath):
                    continue
                # skip the excluded folders
                if _is_excluded_dir(dpath, excluded_names, excluded_paths):
                    continue
                kept_dirs.append(dname)
            except OSError:
                # folder not accessible: skip it
                continue
        # prune os.walk in place so that it does not enter the skipped folders
        dirnames[:] = kept_dirs

        # filter the files (fname is the name of the file being checked)
        for fname in filenames:
            # abort if the user cancelled the search
            _check(cancel)
            # The path of the file being checked.
            p = current_dir / fname
            try:
                # skip the symbolic links and everything that is not a regular file
                if p.is_symlink() or not p.is_file():
                    continue
                # skip the hidden and system files if requested
                if ignore_hidden and _is_hidden_or_system(p):
                    continue
                # skip the files whose extension is not allowed
                if allowed_extensions is not None and p.suffix.lower() not in allowed_extensions:
                    continue
                by_size[p.stat().st_size].append(p)
            except OSError:
                # file not accessible: skip it
                continue
            seen += 1
            # report the progress every 200 files
            if progress and seen % 200 == 0:
                progress("scan", seen, 0)

    # report the final number of files seen
    if progress:
        progress("scan", seen, 0)

    return by_size

def _discard_by_head(
    paths: list[Path],
    cancel: Callable[[], bool] | None,
    tick: Callable[[], None],
) -> list[Path]:
    """
    Function that discards the files whose first PARTIAL_SIZE bytes are not shared with any other file.

    A file with a unique initial fingerprint cannot be a duplicate, so it does not need to be read entirely. The files
    that survive still have to be compared with their full fingerprint, which is the only one that decides the equality.

    @note The tick callback is called once for every file that is discarded or cannot be read, so that every candidate
    advances the progress exactly once.

    @warning The function raises Cancelled as soon as the cancel callback returns True.

    :param paths: the files that share the same size.
    :param cancel: the callable that returns True when the search has to be cancelled, or None.
    :param tick: the callable that counts one more candidate file as processed.
    :return: the files whose initial part is shared with at least another file.
    """


    # The files grouped by the hash of their initial part.
    by_head = defaultdict(list)
    # The files whose initial part is shared with another file, which need the full hash.
    remaining = []


    # group the files by the hash of their initial part (p is the file being read)
    for p in paths:
        # abort if the user cancelled the search
        _check(cancel)
        try:
            by_head[partial_hash(p)].append(p)
        except OSError:
            # unreadable file: skip it, but count it as processed
            tick()

    # keep only the files that share their beginning with another file
    for group in by_head.values():
        if len(group) > 1:
            # same beginning: the full hash is needed
            remaining.extend(group)
        else:
            # unique beginning: it cannot be a duplicate, count it as processed
            tick()

    return remaining

def _group_by_hash(
    paths: list[Path],
    cancel: Callable[[], bool] | None,
    tick: Callable[[], None],
) -> list[list[Path]]:
    """
    Function that groups the files that have exactly the same content.

    Two files are declared equal only when their full fingerprint is the same. Each group is sorted with sort_key, so
    the first file of the group is the one to keep.

    @note The tick callback is called once for every file, whether it can be read or not.

    @warning The function raises Cancelled as soon as the cancel callback returns True.

    :param paths: the files to compare.
    :param cancel: the callable that returns True when the search has to be cancelled, or None.
    :param tick: the callable that counts one more candidate file as processed.
    :return: the groups of at least two identical files.
    """


    # The files grouped by the hash of their whole content.
    by_hash = defaultdict(list)


    # compute the full hash of every file (p is the file being read)
    for p in paths:
        # abort if the user cancelled the search
        _check(cancel)
        try:
            by_hash[file_hash(p, cancel)].append(p)
        except OSError:
            # unreadable file: skip it
            pass
        tick()

    # keep only the hashes shared by at least two files, sorting each group by the keep criterion
    return [sorted(g, key=sort_key) for g in by_hash.values() if len(g) > 1]

def find_duplicates(
    root: Path | str,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    extensions: Iterable[str] | None = None,
    excluded_folders: Iterable[str] | None = None,
    ignore_hidden: bool = False,
    ignore_dir_name: str = IGNORE_DIR_NAME,
) -> list[list[Path]]:
    """
    Function that searches the duplicate files under a root folder.

    The destination folder, the symbolic links and the excluded folders and files are not considered. The search has two
    phases: first the allowed files are listed and grouped by size, then only the files that share their size with at
    least one other file are hashed. For the files bigger than PARTIAL_MIN_SIZE the first PARTIAL_SIZE bytes are
    compared first, so the files with a unique initial fingerprint are not read entirely.

    @note The progress callback is called as progress("scan", files_seen, 0) during the listing and as
    progress("hash", files_processed, total_candidates) during the hashing.

    @warning The function raises Cancelled as soon as the cancel callback returns True.

    :param root: the root folder where to search.
    :param progress: the callback called with (phase, done, total) to report the progress, or None.
    :param cancel: the callable that returns True when the search has to be cancelled, or None.
    :param extensions: the collection of extensions the files must have, or None to accept every file.
    :param excluded_folders: the collection of folder names or paths to exclude, or None.
    :param ignore_hidden: True to skip the hidden and system files and folders, False to include them.
    :param ignore_dir_name: the name of the destination folder, which is excluded from the search.
    :return: the list of groups of duplicates, each one sorted with sort_key (the first is the file to keep), the groups
        being sorted by their first file.
    """


    # The absolute path of the root folder.
    root = Path(root).resolve()
    # The cleaned name of the destination folder.
    dest_name = sanitize_ignore_dir_name(ignore_dir_name)
    # The absolute path of the destination folder.
    ignore_dir = (root / dest_name).resolve()
    # The set of allowed extensions, or None if every file is allowed.
    allowed_extensions = _normalize_extensions(extensions)
    # The names and the absolute paths of the excluded folders, in this order.
    excluded_names, excluded_paths = _prepare_exclusions(root, excluded_folders)


    # never scan the destination folder
    excluded_paths.add(ignore_dir)

    # The paths of the allowed files, grouped by size in bytes.
    by_size = _list_files(root, progress, cancel, allowed_extensions, excluded_names, excluded_paths, ignore_hidden)
    # The number of candidate files (those that share their size with at least one other file), used as total of the progress.
    total = sum(len(paths) for paths in by_size.values() if len(paths) > 1)
    # The number of candidate files already processed.
    done = 0
    # The groups of duplicate files found.
    groups = []


    def tick() -> None:
        """
        Function that counts one more candidate file as processed and reports the progress.
        """


        nonlocal done

        done += 1
        if progress:
            progress("hash", done, total)

    # examine each set of files with the same size (size is the common size, paths the files of that size)
    for size, paths in by_size.items():
        # a file with a unique size cannot have duplicates
        if len(paths) < 2:
            continue

        # quick discard on the beginning of the big files
        if size > PARTIAL_MIN_SIZE:
            paths = _discard_by_head(paths, cancel, tick)

        # compare the full content of the remaining files
        groups.extend(_group_by_hash(paths, cancel, tick))

    # sort the groups by their first file
    groups.sort(key=lambda g: sort_key(g[0]))
    return groups


def unique_destination(ignore_dir: Path, name: str) -> Path:
    """
    Function that builds a destination path that does not overwrite any file already present in the destination folder.

    If a file with the same name already exists, a numeric suffix is added to the name (name_1.ext, name_2.ext, ...).

    :param ignore_dir: the destination folder.
    :param name: the name of the file to put in the destination folder.
    :return: the first free path in the destination folder for the given name.
    """


    # The path with the original name.
    dest = ignore_dir / name

    # use the original name if it is free
    if not dest.exists():
        return dest

    # The name without extension and the extension of the file.
    stem, suffix = Path(name).stem, Path(name).suffix
    # The number to append to the name to make it unique.
    i = 1

    # try name_1, name_2, ... until a free path is found
    while True:
        dest = ignore_dir / f"{stem}_{i}{suffix}"
        if not dest.exists():
            return dest
        i += 1


def apply_plan(
    root: Path | str,
    plan: Sequence[tuple[Sequence[Path], list[Path]]],
    copy_keep: bool = True,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    ignore_dir_name: str = IGNORE_DIR_NAME,
) -> tuple[int, int, list[str]]:
    """
    Function that applies the plan of duplicates, moving them into the destination folder.

    The duplicates are moved into <root>/<ignore_dir_name>; if copy_keep is True the files to keep are copied there too.
    Every operation is written in a journal inside the destination folder, so the last run can be undone (see
    dupe_sweeper_undo). The errors do not stop the operation: they are collected and returned.

    @note The progress callback is called as progress("apply", operations_done, total_operations).

    @warning The function raises Cancelled as soon as the cancel callback returns True.

    :param root: the root folder that contains the destination folder.
    :param plan: the list of tuples ([keeps], [duplicates]), where the first element is the list of the files to keep
        and the second the list of the files to move.
    :param copy_keep: True to copy the files to keep into the destination folder too, False otherwise.
    :param progress: the callback called with (phase, done, total) to report the progress, or None.
    :param cancel: the callable that returns True when the operation has to be cancelled, or None.
    :param ignore_dir_name: the name of the destination folder.
    :return: the tuple (number of moved files, number of copied files, list of error messages as strings).
    """


    # The cleaned name of the destination folder.
    dest_name = sanitize_ignore_dir_name(ignore_dir_name)
    # The path of the destination folder.
    ignore_dir = Path(root) / dest_name
    # The total number of operations to perform (one per duplicate, plus one per kept file if they have to be copied).
    total = sum(len(dups) + (len(keeps) if copy_keep else 0) for keeps, dups in plan)
    # The number of operations done, of files moved and of files copied so far.
    done = moved = copied = 0
    # The messages of the errors that occurred.
    errors = []
    # The journal where every operation is recorded, so that the run can be undone.
    journal = JournalWriter.new_run(ignore_dir, Path(root))

    # create the destination folder only if there is something to process
    if plan:
        ignore_dir.mkdir(exist_ok=True)

    try:
        # process each group (keeps are the files to keep, dups the duplicates to move)
        for keeps, dups in plan:
            # abort if the user cancelled the operation
            _check(cancel)

            # copy the files to keep into the destination folder if requested
            if copy_keep:
                # copy each file to keep (keep is the file being copied)
                for keep in keeps:
                    # abort if the user cancelled the operation
                    _check(cancel)
                    try:
                        # The path of the copy, which does not overwrite any file.
                        dest = unique_destination(ignore_dir, keep.name)
                        shutil.copy2(keep, dest)
                        copied += 1
                        journal.record("copy", keep, dest)
                    except OSError as e:
                        # record the failed copy (e is the error raised)
                        errors.append(f"Copy of {keep}: {e}")
                    done += 1
                    if progress:
                        progress("apply", done, total)

            # move each duplicate into the destination folder (d is the duplicate being moved)
            for d in dups:
                # abort if the user cancelled the operation
                _check(cancel)
                try:
                    # The path of the moved file, which does not overwrite any file.
                    dest = unique_destination(ignore_dir, d.name)
                    shutil.move(str(d), str(dest))
                    moved += 1
                    journal.record("move", d, dest)
                except OSError as e:
                    # record the failed move (e is the error raised)
                    errors.append(f"Moving of {d}: {e}")
                done += 1
                if progress:
                    progress("apply", done, total)
    finally:
        journal.close()

    # report a problem with the journal: the run is still done, but it cannot be fully undone
    if journal.error:
        errors.append(f"{journal.error} (undo may be incomplete)")

    return moved, copied, errors
