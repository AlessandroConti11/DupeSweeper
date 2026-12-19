import math
import os
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

from dupe_sweeper_constants import IMAGE_EXTS
from dupe_sweeper_core import sort_key


# The criteria to choose the file to keep, in the default order of importance: the highest resolution, then the one with
# metadata, then the heaviest one, then the oldest one.
CRITERIA_KEYS = ("resolution", "metadata", "size", "oldest")
# The default order of the criteria, as a list that can be modified.
DEFAULT_CRITERIA = list(CRITERIA_KEYS)
# The extensions that name the same format, each one with the name used to compare the formats.
_FORMAT_ALIASES = {"jpeg": "jpg", "jpe": "jpg", "jfif": "jpg", "tiff": "tif"}


@dataclass(frozen=True)
class FileInfo:
    """
    Class that describes a file with what is needed to choose the file to keep.

    The fields that are None are unknown (for example the resolution of a file whose image was not read): a criterion
    that cannot tell the files apart because of it does not decide, and the next one is used.
    """


    # The path of the file.
    path: Path
    # The width and the height of the image in pixels, or None if not known.
    width: int | None = None
    height: int | None = None
    # True if the image has EXIF metadata, False if it has none, None if not known.
    has_meta: bool | None = None
    # The moment the picture was taken, from the EXIF data, as seconds since the epoch, or None if not known.
    taken: float | None = None
    # The size of the file in bytes.
    size: int = 0
    # The date of the file in seconds since the epoch: the oldest of the modification and creation dates, or None.
    date: float | None = None


def normalize_criteria(value: object) -> list[str]:
    """
    Function that cleans a list of criteria read from the settings.

    The unknown names and the repetitions are removed, the order of the others is kept, and the criteria that are
    missing are added at the end in the default order, so that every criterion is always present once.

    :param value: the value read from the settings, expected to be a list of names.
    :return: the list of the criteria, with all the names of CRITERIA_KEYS once.
    """


    # The criteria kept, in the order given.
    result = []

    # keep the valid and new names (name is the item being examined)
    if isinstance(value, (list, tuple)):
        for name in value:
            if isinstance(name, str) and name in CRITERIA_KEYS and name not in result:
                result.append(name)
    # add the missing ones
    result.extend(name for name in CRITERIA_KEYS if name not in result)

    return result


def _file_date(st: os.stat_result) -> float:
    """
    Function that tells the date of a file: the oldest of its modification and creation dates.

    @note The creation date is used only where the system tells it (Windows, macOS). On Linux the change time of the
    inode is not the creation date, so it is never used.

    :param st: the status of the file.
    :return: the date in seconds since the epoch.
    """


    # The creation date, where available (on Windows before Python 3.12 it is the ctime).
    birth = getattr(st, "st_birthtime", None)
    if birth is None and os.name == "nt":
        birth = st.st_ctime

    return min(st.st_mtime, birth) if birth else st.st_mtime


def file_info(path: Path, fp: object | None = None) -> FileInfo:
    """
    Function that collects the data of a file used to choose the file to keep.

    @note A file that cannot be read has size 0 and no date: it comes last for the criteria that look at them.

    :param path: the path of the file.
    :param fp: the fingerprint of the image (an object with width, height, has_meta and taken), or None if the image was
        not read.
    :return: the data of the file.
    """


    # The size and the date of the file.
    size, date = 0, None
    try:
        st = path.stat()
        size, date = st.st_size, _file_date(st)
    except OSError:
        pass
    if fp is None:
        return FileInfo(path, size=size, date=date)

    return FileInfo(path, fp.width, fp.height, fp.has_meta, fp.taken, size, date)


def _format(path: Path) -> str:
    """
    Function that gives the name of the format of a file, from its extension.

    :param path: the path of the file.
    :return: the extension in lowercase without the dot, with the aliases unified (jpeg is jpg), or "" if there is none.
    """


    # The extension without the dot.
    ext = path.suffix.lower().lstrip(".")

    return _FORMAT_ALIASES.get(ext, ext)


def best_first(infos: Sequence[FileInfo], criteria: Sequence[str]) -> list[FileInfo]:
    """
    Function that sorts files from the best to keep to the worst, following the criteria in order.

    Each criterion decides only between the files it can tell apart; the others are left to the next one:
    - "resolution": the image with more pixels first;
    - "metadata": the image with EXIF metadata first;
    - "size": the heaviest file first, but only if all the files have the same format (a PNG is heavier than a JPEG of
      the same picture, which does not make it better), otherwise it does not decide;
    - "oldest": the oldest first, using the date of the shot if known, otherwise the date of the file. The date of the
      shot has no time zone, so it is compared with the dates of the files as if it was in UTC.
    The shortest path, then the alphabetical order, decide at the end, so the result never depends on the input order.

    @note The unknown names of criteria are ignored.

    :param infos: the files to sort.
    :param criteria: the names of the criteria, from the most to the least important.
    :return: the files sorted, the one to keep first.
    """


    # The size is comparable only if all the files have the same format.
    same_format = len({_format(i.path) for i in infos}) <= 1

    def key(info: FileInfo) -> tuple:
        """
        Function that builds the sorting key of a file: one value for each criterion, then the path.

        :param info: the data of the file.
        :return: the key, smaller for the files to keep first.
        """


        # The values of the criteria, in order.
        parts = []

        # one value for each criterion (name is the criterion being examined)
        for name in criteria:
            if name == "resolution":
                parts.append(-((info.width or 0) * (info.height or 0)))
            elif name == "metadata":
                parts.append(0 if info.has_meta else 1)
            elif name == "size":
                parts.append(-info.size if same_format else 0)
            elif name == "oldest":
                # the date of the shot if known, otherwise the date of the file, otherwise last
                moment = info.taken if info.taken is not None else info.date
                parts.append(moment if moment is not None else math.inf)

        return tuple(parts) + (sort_key(info.path),)

    return sorted(infos, key=key)


def order_exact_groups(
    groups: Sequence[Sequence[Path]],
    criteria: Sequence[str],
    image_exts: Collection[str] | None = None,
) -> list[list[Path]]:
    """
    Function that sorts the files of the groups of identical images, the one to keep first.

    The files of a group have the same content, so the resolution, the metadata and the size are the same: only the date
    of the file tells them apart (the oldest first), and then the path. The image files are not opened. The groups of
    files that are not all images keep their order, which already puts the shortest path first.

    @note The order of the groups is not changed.

    :param groups: the groups of identical files, as found by the core.
    :param criteria: the names of the criteria, from the most to the least important.
    :param image_exts: the extensions of the images (with the dot, lowercase), or None for the ones of the program.
    :return: the groups, each one sorted.
    """


    # The extensions that count as images.
    exts = IMAGE_EXTS if image_exts is None else image_exts
    # The groups, sorted where possible.
    result = []

    # sort each group (group is the group being examined)
    for group in groups:
        if group and all(Path(p).suffix.lower() in exts for p in group):
            result.append([i.path for i in best_first([file_info(Path(p)) for p in group], criteria)])
        else:
            result.append(list(group))

    return result