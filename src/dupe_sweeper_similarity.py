import bisect
import calendar
import datetime
import math
import os
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from dupe_sweeper_constants import IMAGE_EXTS
from dupe_sweeper_core import (
    IGNORE_DIR_NAME, _check, _list_files, _normalize_extensions, _prepare_exclusions, sanitize_ignore_dir_name, sort_key,
)
from dupe_sweeper_criteria import DEFAULT_CRITERIA, FileInfo, best_first, file_info

if TYPE_CHECKING:
    from dupe_sweeper_cache import FingerprintCache

# Pillow is optional for the program: without it the search of the similar images is not available.
try:
    from PIL import Image, ImageOps, ImageStat

    # The flag that tells whether Pillow is installed: True if it is, False otherwise.
    HAVE_PIL = True
except Exception:  # noqa: BLE001
    HAVE_PIL = False

# pillow-heif is optional too: when present, the HEIC/HEIF images (iPhone photos) can be opened.
HAVE_HEIF = False
if HAVE_PIL:
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
        HAVE_HEIF = True
    except Exception:  # noqa: BLE001
        pass


# The version of the way the fingerprint is computed: it must be increased whenever the fingerprints change, so that the
# ones saved in the cache by an older version are discarded.
FINGERPRINT_VERSION = 2
# The positions, in the variants of a fingerprint, of the image turned by 90 and by 180 degrees. The one turned by 270
# degrees is not stored: comparing the other image turned by 90 degrees gives the same result.
VARIANT_ROTATE_90 = 0
VARIANT_ROTATE_180 = 1
# The positions of the mirrored variants: flipped left to right, top to bottom, and the two diagonal reflections. Each of
# them is its own inverse, so one direction of comparison is enough.
VARIANT_MIRRORS = (2, 3, 4, 5)
# The number of variants stored for each image.
VARIANT_COUNT = 6
# The side of the grid of the difference hash: the hash has HASH_GRID * HASH_GRID bits.
HASH_GRID = 16
# The number of bits of each hash (the distance between two hashes goes from 0 to HASH_BITS).
HASH_BITS = HASH_GRID * HASH_GRID
# The side, in pixels, of the working copy of the image from which the hashes are computed.
WORK_SIZE = 128
# The size requested to the JPEG decoder, which then decodes the image already reduced (the result is at least this big).
DRAFT_SIZE = 4 * WORK_SIZE
# The images with a side shorter than this, in pixels, are not compared: their hash says too little.
MIN_SIDE = 32
# The images whose gray levels have a standard deviation below this are not compared: they are almost one flat color.
MIN_STDDEV = 3.0
# The maximum mean difference (0-255) between the colors of the two images, over the cells of the color signature.
COLOR_TOLERANCE = 40.0
# The side of the grid of the color signature.
COLOR_GRID = 4
# The maximum difference between the logarithms of the aspect ratios (width / height) of two images to compare them.
ASPECT_TOLERANCE = 0.06
# The number of threads that decode the images at the same time: one per core, at most 4 (each one holds a whole image).
DEFAULT_WORKERS = max(1, min(4, os.cpu_count() or 1))

# The threshold limits, in bits of difference out of HASH_BITS, for the slider of the window.
THRESHOLD_MIN = 1
THRESHOLD_MAX = 40
# The presets of the threshold, as (key, bits): about 2%, 6% and 12% of the bits of the hash.
PRESETS = (("almost_identical", 5), ("similar", 15), ("wide", 31))

# The reasons why an image is not compared.
REASON_SMALL = "small"
REASON_FLAT = "flat"
REASON_UNREADABLE = "unreadable"


class Unusable(Exception):
    """
    Class that represents the exception raised when an image cannot be compared: the reason is in the reason attribute,
    one of REASON_SMALL, REASON_FLAT and REASON_UNREADABLE.
    """


    def __init__(self, reason: str) -> None:
        """
        Function that creates the exception with the reason of the rejection.

        :param reason: the reason why the image is not compared.
        """


        super().__init__(reason)
        # The reason why the image is not compared.
        self.reason = reason


class Variant(NamedTuple):
    """
    Class that holds the hashes and the colors of an image after a rotation or a reflection.
    """


    # The horizontal and the vertical difference hash.
    dh: int
    dv: int
    # The color signature.
    color: bytes


@dataclass(frozen=True, slots=True)
class Fingerprint:
    """
    Class that describes an image with what is needed to compare it with the others, without reading it again.

    The size is the one of the image as it is shown, i.e. after the rotation given by the EXIF data. The hashes are two
    difference hashes (horizontal and vertical) of HASH_BITS bits each, and a coarse color signature. The same data are
    kept for the image turned by 90 and by 180 degrees and for its four reflections (see the VARIANT_* constants), to find
    the pictures that were turned or mirrored.
    """


    # The width and the height of the image in pixels, after the EXIF rotation.
    width: int
    height: int
    # The horizontal and the vertical difference hash of the image.
    dh: int
    dv: int
    # The color signature (the mean RGB of each cell of a COLOR_GRID x COLOR_GRID grid) of the image.
    color: bytes
    # True if the image has EXIF metadata.
    has_meta: bool
    # The moment the picture was taken, from the EXIF data, as seconds since the epoch (UTC), or None if it is not known.
    taken: float | None
    # The data of the image turned and reflected, VARIANT_COUNT items in the order of the VARIANT_* constants.
    variants: tuple[Variant, ...]


@dataclass
class SimilarGroup:
    """
    Class that describes a group of similar images: the reference is the first one, and each image has its distance from
    the reference, in bits (0 for the reference itself).
    """


    # The paths of the images of the group, the reference first.
    paths: list[Path]
    # The distance in bits of each image from the reference, in the same order as the paths.
    distances: list[int]


def image_extensions() -> set[str]:
    """
    Function that returns the extensions of the images that can be compared.

    :return: the set of the extensions of the image files, including HEIC and HEIF if pillow-heif is installed.
    """


    # The extensions known by the program.
    exts = set(IMAGE_EXTS)

    # add the formats of the iPhone photos if they can be opened
    if HAVE_HEIF:
        exts |= {".heic", ".heif"}

    return exts


def percent(bits: int) -> float:
    """
    Function that converts a distance in bits into a percentage of the bits of the hash.

    :param bits: the distance in bits.
    :return: the percentage, from 0 to 100.
    """


    return bits / HASH_BITS * 100


def _parse_exif_date(raw: object) -> float | None:
    """
    Function that converts a date of the EXIF data ("2024:05:17 14:03:09") into seconds since the epoch.

    :param raw: the value read from the EXIF data, a string or bytes.
    :return: the seconds since the epoch (UTC), or None if the value is missing or not a valid date.
    """


    if isinstance(raw, bytes):
        raw = raw.decode("ascii", errors="ignore")
    if not isinstance(raw, str):
        return None
    try:
        # The date and time, read from the first 19 characters.
        moment = datetime.datetime.strptime(raw.strip("\x00 ")[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None

    return float(calendar.timegm(moment.timetuple()))


def _exif_info(im: "Image.Image") -> tuple[bool, float | None, int]:
    """
    Function that reads from the header of an image its EXIF metadata, without decoding the pixels.

    :param im: the image, opened but not necessarily loaded.
    :return: the tuple (True if there is EXIF data, moment the picture was taken or None, orientation from 1 to 8).
    """


    try:
        # The EXIF data of the image.
        exif = im.getexif()
    except Exception:  # noqa: BLE001
        return False, None, 1

    try:
        # The EXIF sub-folder that contains the dates of the shot.
        ifd = exif.get_ifd(0x8769)
    except Exception:  # noqa: BLE001
        ifd = {}
    # The moment of the shot: original date, digitized date, then the date of the last change of the file.
    taken = None
    for raw in (ifd.get(0x9003), ifd.get(0x9004), exif.get(0x0132)):
        taken = _parse_exif_date(raw)
        if taken is not None:
            break
    # The orientation of the image, 1 if not given or not valid.
    orientation = exif.get(0x0112, 1)
    if orientation not in range(1, 9):
        orientation = 1

    return len(exif) > 0, taken, orientation


def _working_rgb(im: "Image.Image") -> "Image.Image":
    """
    Function that builds the small RGB working copy of an image.

    The image is reduced first, and converted after, so that big images are not converted at full size. The images with
    transparency are put on a white background.

    :param im: the image, already rotated according to its EXIF data.
    :return: the RGB image whose longest side is at most WORK_SIZE pixels.
    """


    # bring the modes that cannot be resized well to one that can
    if im.mode in ("I;16", "I;16L", "I;16B", "I;16N", "I"):
        # 16-bit gray images: keep the 8 most significant bits
        im = im.point(lambda v: v * (1 / 256)).convert("L")
    elif im.mode in ("P", "PA"):
        # palette images may have transparency
        im = im.convert("RGBA")
    elif im.mode not in ("RGB", "RGBA", "L", "LA"):
        im = im.convert("RGB")
    im.thumbnail((WORK_SIZE, WORK_SIZE), Image.Resampling.BILINEAR, reducing_gap=2.0)

    # put the transparent images on a white background
    if im.mode in ("RGBA", "LA"):
        # The image with the alpha channel, and the white background.
        rgba = im.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        im = Image.alpha_composite(background, rgba)

    return im.convert("RGB")


def _dhash(gray: "Image.Image", vertical: bool) -> int:
    """
    Function that computes the difference hash of a gray image.

    The image is reduced to a small grid and each bit tells whether a pixel is brighter than the next one (the one on
    its right, or the one below if vertical is True).

    :param gray: the gray image.
    :param vertical: True to compare each pixel with the one below, False with the one on its right.
    :return: the hash, as an integer of HASH_BITS bits.
    """


    # The reduced image: one more column (or row) than the grid, to have a neighbour for each pixel.
    small = gray.resize(
        (HASH_GRID, HASH_GRID + 1) if vertical else (HASH_GRID + 1, HASH_GRID), Image.Resampling.LANCZOS
    )
    # The gray levels of the reduced image, row by row.
    data = small.tobytes()
    # The distance in the data between a pixel and its neighbour, and the number of pixels in a row.
    step, stride = (HASH_GRID, HASH_GRID) if vertical else (1, HASH_GRID + 1)
    # The hash being built.
    value = 0

    # one bit for each cell of the grid (row and col are the position of the cell)
    for row in range(HASH_GRID):
        for col in range(HASH_GRID):
            # The position of the pixel in the data.
            pos = row * stride + col
            value = (value << 1) | (data[pos] > data[pos + step])

    return value


def _color_signature(rgb: "Image.Image") -> bytes:
    """
    Function that computes the color signature of an image: the mean color of each cell of a small grid.

    :param rgb: the RGB image.
    :return: the bytes of the mean R, G and B of each cell, COLOR_GRID * COLOR_GRID * 3 values in total.
    """


    return rgb.resize((COLOR_GRID, COLOR_GRID), Image.Resampling.BOX).tobytes()


# The transformations of the working copy that give the variants of a fingerprint, in the order of the VARIANT_*
# constants (only when Pillow is installed).
_VARIANT_MOVES = (
    (
        Image.Transpose.ROTATE_90,
        Image.Transpose.ROTATE_180,
        Image.Transpose.FLIP_LEFT_RIGHT,
        Image.Transpose.FLIP_TOP_BOTTOM,
        Image.Transpose.TRANSPOSE,
        Image.Transpose.TRANSVERSE,
    )
    if HAVE_PIL
    else ()
)


def fingerprint_image(path: Path) -> Fingerprint:
    """
    Function that computes the fingerprint of an image file.

    The file is decoded once: the JPEG decoder is asked for a reduced version, which is faster, and the other formats
    are decoded fully and reduced afterwards. The EXIF rotation is applied before the hashes are computed, which are
    computed also for the turned and mirrored image, from the same reduced copy. Of the
    animated or multi-image formats (GIF, ICO) only the first image is used.

    @warning Raises Unusable if the image is too small, almost of one flat color, or cannot be read, and RuntimeError if
    Pillow is not installed.

    :param path: the path of the image.
    :return: the fingerprint of the image.
    """


    if not HAVE_PIL:
        raise RuntimeError("Pillow is required to compare the images")

    try:
        # open the image: this reads only the header
        with Image.open(path) as im:
            # The EXIF data, and the size of the image as it is shown (the sides are swapped by the rotated orientations).
            has_meta, taken, orientation = _exif_info(im)
            width, height = im.size
            if orientation in (5, 6, 7, 8):
                width, height = height, width
            # reject the small images before decoding anything
            if min(width, height) < MIN_SIDE:
                raise Unusable(REASON_SMALL)

            # ask the JPEG decoder for a reduced version, which is faster to decode (other formats ignore the request)
            try:
                im.draft("RGB", (DRAFT_SIZE, DRAFT_SIZE))
            except Exception:  # noqa: BLE001
                pass
            if orientation != 1:
                im = ImageOps.exif_transpose(im)
            # The small RGB copy and its gray version.
            rgb = _working_rgb(im)

        gray = rgb.convert("L")
        if ImageStat.Stat(gray).stddev[0] < MIN_STDDEV:
            raise Unusable(REASON_FLAT)
        # The data of the image turned and reflected, to recognise the pictures that were turned or mirrored.
        variants = tuple(
            Variant(
                _dhash(gray.transpose(move), vertical=False),
                _dhash(gray.transpose(move), vertical=True),
                _color_signature(rgb.transpose(move)),
            )
            for move in _VARIANT_MOVES
        )

        return Fingerprint(
            width=width,
            height=height,
            dh=_dhash(gray, vertical=False),
            dv=_dhash(gray, vertical=True),
            color=_color_signature(rgb),
            has_meta=has_meta,
            taken=taken,
            variants=variants,
        )
    except Unusable:
        raise
    except Exception as e:  # noqa: BLE001
        raise Unusable(REASON_UNREADABLE) from e


def _safe_fingerprint(path: Path) -> tuple[Path, Fingerprint | None, str | None]:
    """
    Function that computes the fingerprint of an image without raising the errors of the image, to be used in a thread.

    :param path: the path of the image.
    :return: the tuple (path, fingerprint, reason), where the reason is None if the fingerprint was computed.
    """


    try:
        return path, fingerprint_image(path), None
    except Unusable as e:
        return path, None, e.reason


def compute_fingerprints(
    paths: Sequence[Path],
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    workers: int = DEFAULT_WORKERS,
    cache: "FingerprintCache | None" = None,
) -> tuple[dict[Path, Fingerprint], dict[str, int]]:
    """
    Function that computes the fingerprints of many images, a few at a time in several threads.

    The decoders of Pillow release the interpreter lock, so the threads work in parallel on the slow formats. With a
    cache, the images that were not modified since the last time (same size and modification time) are not decoded
    again, and the new results are saved in it, also the ones of the images that cannot be compared.

    @note The progress callback is called as progress("fingerprint", images_done, total_images), at most about 500 times
    even for a huge number of images.

    @warning The function raises Cancelled as soon as the cancel callback returns True; what was computed up to that
    moment is saved in the cache anyway.

    @warning The cache is used only by the calling thread, while the images are decoded by the threads of the function.

    :param paths: the paths of the images.
    :param progress: the callback called with (phase, done, total) to report the progress, or None.
    :param cancel: the callable that returns True when the operation has to be cancelled, or None.
    :param workers: the number of threads that decode the images at the same time.
    :param cache: the cache of the fingerprints, or None to compute them all.
    :return: the tuple (fingerprints by path, number of images not compared by reason).
    """


    # The fingerprints of the images that can be compared, by path.
    result = {}
    # The number of images that were not compared, by reason.
    skipped = {REASON_SMALL: 0, REASON_FLAT: 0, REASON_UNREADABLE: 0}
    # The total number of images, the number already processed and how many images pass between two reports.
    total, done = len(paths), 0
    step = max(1, total // 500)
    # The paths still to submit, and the tasks running with the (path, size, modification time) of their image.
    queue = iter(paths)
    pending = {}

    def finish(path: Path, fp: Fingerprint | None, reason: str | None) -> None:
        """
        Function that records the outcome of an image and reports the progress.

        :param path: the path of the image.
        :param fp: the fingerprint of the image, or None if it cannot be compared.
        :param reason: the reason why the image cannot be compared, None if it has a fingerprint.
        """


        nonlocal done

        if fp is not None:
            result[path] = fp
        else:
            skipped[reason] += 1
        done += 1
        if progress and (done == total or done % step == 0):
            progress("fingerprint", done, total)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        try:
            while True:
                # keep a few tasks queued, so the threads never wait (path is the image being examined)
                while len(pending) < workers * 2:
                    path = next(queue, None)
                    if path is None:
                        break
                    # abort if the user cancelled the operation
                    _check(cancel)

                    # The size and the modification time of the file, which tell whether it changed (only needed by the cache).
                    size = mtime = None
                    if cache is not None:
                        try:
                            st = path.stat()
                        except OSError:
                            finish(path, None, REASON_UNREADABLE)
                            continue
                        size, mtime = st.st_size, st.st_mtime_ns
                        # use the result saved in the cache, if there is one (a Fingerprint, or the reason of a rejection)
                        hit = cache.lookup(path, size, mtime)
                        if isinstance(hit, Fingerprint):
                            finish(path, hit, None)
                            continue
                        if hit is not None:
                            finish(path, None, hit)
                            continue
                    pending[pool.submit(_safe_fingerprint, path)] = (path, size, mtime)
                if not pending:
                    break

                # wait for at least one task and collect the finished ones
                finished, __ = wait(set(pending), return_when=FIRST_COMPLETED)
                for task in finished:
                    path, size, mtime = pending.pop(task)
                    __, fp, reason = task.result()
                    if cache is not None:
                        cache.store(path, size, mtime, fp if fp is not None else reason)
                    finish(path, fp, reason)
                # abort if the user cancelled the operation
                _check(cancel)
        finally:
            # do not start the tasks still waiting if the operation ended early, and keep what was computed
            for task in pending:
                task.cancel()
            if cache is not None:
                cache.flush()

    return result, skipped


def _color_distance(c1: bytes, c2: bytes) -> float:
    """
    Function that measures how different the colors of two images are.

    :param c1: the color signature of the first image.
    :param c2: the color signature of the second image.
    :return: the mean absolute difference of the values of the two signatures, from 0 to 255.
    """


    return sum(abs(p - q) for p, q in zip(c1, c2)) / len(c1)


def _oriented_distance(
    h1: int, v1: int, c1: bytes, h2: int, v2: int, c2: bytes, threshold: int
) -> int | None:
    """
    Function that compares two images in a given orientation.

    Both hashes must be within the threshold and the colors must be alike: the second hash and the colors discard most
    of the false matches of the first one (screenshots, flat backgrounds).

    :param h1: the horizontal hash of the first image.
    :param v1: the vertical hash of the first image.
    :param c1: the color signature of the first image.
    :param h2: the horizontal hash of the second image.
    :param v2: the vertical hash of the second image.
    :param c2: the color signature of the second image.
    :param threshold: the maximum distance in bits for each hash.
    :return: the larger of the two distances, or None if the images do not match.
    """


    # the horizontal hash is the cheapest check and rejects almost every pair
    dh = (h1 ^ h2).bit_count()
    if dh > threshold:
        return None
    dv = (v1 ^ v2).bit_count()
    if dv > threshold:
        return None
    if _color_distance(c1, c2) > COLOR_TOLERANCE:
        return None

    return max(dh, dv)


def _variant_distance(v: Variant, other: Fingerprint, threshold: int) -> int | None:
    """
    Function that compares a variant of an image with another image as it is.

    :param v: the data of the turned or mirrored image.
    :param other: the fingerprint of the other image.
    :param threshold: the maximum distance in bits.
    :return: the distance, or None if the images do not match.
    """


    return _oriented_distance(v.dh, v.dv, v.color, other.dh, other.dv, other.color, threshold)


def distance(a: Fingerprint, b: Fingerprint, threshold: int, mirrors: bool = False) -> int | None:
    """
    Function that measures how far two images are, if they are similar.

    @note The distance goes from 0 (same picture) to the threshold. The pictures turned by 90, 180 or 270 degrees (without
    EXIF data) are always found; with mirrors the pictures that were mirrored are found too, also when turned.

    :param a: the fingerprint of the first image.
    :param b: the fingerprint of the second image.
    :param threshold: the maximum distance in bits, out of HASH_BITS.
    :param mirrors: True to compare also the mirrored images.
    :return: the distance in bits, or None if the images are not similar.
    """


    # The distance in the normal orientation.
    best = _oriented_distance(a.dh, a.dv, a.color, b.dh, b.dv, b.color, threshold)
    # The comparisons to make: the first image turned by 90 degrees (and by 270, as the second one turned by 90), and by
    # 180 degrees; with the mirrors, each reflection of the first image.
    attempts = [
        (a.variants[VARIANT_ROTATE_90], b),
        (b.variants[VARIANT_ROTATE_90], a),
        (a.variants[VARIANT_ROTATE_180], b),
    ]
    if mirrors:
        attempts.extend((a.variants[k], b) for k in VARIANT_MIRRORS)

    # keep the smallest distance (v is the variant, other the image it is compared with)
    for v, other in attempts:
        d = _variant_distance(v, other, threshold)
        if d is not None and (best is None or d < best):
            best = d

    return best


def group_similar(
    items: Sequence[tuple[Path, Fingerprint]],
    threshold: int,
    mirrors: bool = False,
    aspect_tolerance: float = ASPECT_TOLERANCE,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> list[SimilarGroup]:
    """
    Function that groups the similar images.

    The images are examined in the order given, which is the order of preference: the first image not yet in a group is
    the reference of a new group. An image joins the group only if it is similar to the reference AND to every image
    already in the group, so the groups cannot grow by chains (A like B, B like C, but A not like C). Only the images
    with an almost equal aspect ratio are compared (the inverse one too, because of the turned images).

    The function does not read any file: it works on the fingerprints, so it can be called again with another threshold.

    @note The progress callback is called as progress("group", references_examined, total_images).

    @warning The function raises Cancelled as soon as the cancel callback returns True.

    :param items: the (path, fingerprint) of the images, the preferred first.
    :param threshold: the maximum distance in bits, out of HASH_BITS.
    :param mirrors: True to find also the mirrored images.
    :param aspect_tolerance: the maximum difference between the logarithms of the aspect ratios.
    :param progress: the callback called with (phase, done, total) to report the progress, or None.
    :param cancel: the callable that returns True when the operation has to be cancelled, or None.
    :return: the groups of at least two images, in the order of their reference.
    """


    # The number of images, their fingerprints and the hashes in separate lists (faster to scan).
    n = len(items)
    fps = [fp for __, fp in items]
    dh = [fp.dh for fp in fps]
    # The positions of the variants whose first hash is checked when the images are compared by it.
    checked = (VARIANT_ROTATE_90, VARIANT_ROTATE_180) + (VARIANT_MIRRORS if mirrors else ())
    # The first hash of those variants, for each image.
    dh_v = [tuple(fp.variants[k].dh for k in checked) for fp in fps]
    # The first hash of the images turned by 90 degrees.
    dh_90 = [fp.variants[VARIANT_ROTATE_90].dh for fp in fps]
    # The logarithm of the aspect ratio of each image, and the positions sorted by it.
    logs = [math.log(fp.width / fp.height) for fp in fps]
    by_aspect = sorted(range(n), key=logs.__getitem__)
    sorted_logs = [logs[i] for i in by_aspect]
    # True for the images already in a group (or that are the reference of one).
    assigned = [False] * n
    # The groups found.
    groups = []

    # take each image not yet in a group as the reference of a new one (i is the position of the reference)
    for i in range(n):
        if assigned[i]:
            continue
        _check(cancel)
        if progress and i % 50 == 0:
            progress("group", i, n)
        assigned[i] = True
        # The reference and its hashes.
        ref = fps[i]
        ref_h, ref_v = dh[i], dh_v[i]

        # The ranges of the aspect ratio to examine: the same one and the inverse one (turned images), joined in a single
        # range when they overlap (aspect ratio near 1), so that no image is examined twice.
        windows = [
            (logs[i] - aspect_tolerance, logs[i] + aspect_tolerance),
            (-logs[i] - aspect_tolerance, -logs[i] + aspect_tolerance),
        ]
        if windows[1][0] <= windows[0][1] and windows[0][0] <= windows[1][1]:
            windows = [(min(windows[0][0], windows[1][0]), max(windows[0][1], windows[1][1]))]
        # The positions of the images with such an aspect ratio, that are not yet in a group.
        near = []
        for low, high in windows:
            near += by_aspect[bisect.bisect_left(sorted_logs, low) : bisect.bisect_right(sorted_logs, high)]
        near = [j for j in near if not assigned[j]]

        # Quick rejection on the first hash only, in all the orientations (the full check comes after). The checks are
        # written out one by one because this is the part of the program that runs the most.
        rot90, rot180 = ref_v[0], ref_v[1]
        hits = [
            j for j in near
            if (ref_h ^ dh[j]).bit_count() <= threshold
            or (dh_90[j] ^ ref_h).bit_count() <= threshold
            or (rot90 ^ dh[j]).bit_count() <= threshold
            or (rot180 ^ dh[j]).bit_count() <= threshold
        ]
        # the mirrored images are examined only if requested, among the ones not yet accepted
        if mirrors:
            found = set(hits)
            m0, m1, m2, m3 = ref_v[2:]
            hits += [
                j for j in near
                if j not in found
                and (
                    (m0 ^ dh[j]).bit_count() <= threshold
                    or (m1 ^ dh[j]).bit_count() <= threshold
                    or (m2 ^ dh[j]).bit_count() <= threshold
                    or (m3 ^ dh[j]).bit_count() <= threshold
                )
            ]
        # The images that are similar to the reference, as (position, distance), in the order of preference.
        matches = []

        # measure the distance of each candidate (j is the position of the candidate)
        for j in hits:
            d = distance(ref, fps[j], threshold, mirrors)
            if d is not None:
                matches.append((j, d))
        matches.sort()

        # The members of the group, as (position, distance from the reference).
        members = [(i, 0)]
        # add the images that are similar also to all the members already accepted
        for j, d in matches:
            if all(distance(fps[j], fps[m], threshold, mirrors) is not None for m, __ in members[1:]):
                members.append((j, d))
                assigned[j] = True
        if len(members) > 1:
            groups.append(SimilarGroup([items[m][0] for m, __ in members], [d for __, d in members]))

    if progress:
        progress("group", n, n)

    return groups


def build_infos(fps: dict[Path, Fingerprint]) -> dict[Path, FileInfo]:
    """
    Function that collects, for each image, the data used to choose the file to keep: resolution, metadata and date of the
    shot from the fingerprint, size and date from the file.

    @note It reads only the status of the files, so it is fast; the result can be kept and used for any threshold.

    :param fps: the fingerprints of the images, by path.
    :return: the data of each image, by path.
    """


    return {path: file_info(path, fp) for path, fp in fps.items()}


def _rebase(
    group: SimilarGroup,
    fps: dict[Path, Fingerprint],
    ordered: list[Path],
    threshold: int,
    mirrors: bool,
) -> SimilarGroup:
    """
    Function that puts the images of a group in another order: the first one becomes the reference and the distances
    are measured from it.

    @note Every pair of images of a group is within the threshold (this is what group_similar guarantees), so the
    distance from the new reference is always known.

    :param group: the group to reorder.
    :param fps: the fingerprints of the images, by path.
    :param ordered: the paths of the group in the new order.
    :param threshold: the maximum distance in bits used to make the group.
    :param mirrors: True if the mirrored images were allowed.
    :return: the group in the new order.
    """


    # nothing to do if the reference is the same
    if ordered[0] == group.paths[0]:
        return SimilarGroup(ordered, [dict(zip(group.paths, group.distances))[p] for p in ordered])

    # The new reference.
    ref = fps[ordered[0]]
    # The distances from it (the threshold if, against the expectations, they are not known).
    distances = [0]
    for path in ordered[1:]:
        d = distance(ref, fps[path], threshold, mirrors)
        distances.append(threshold if d is None else d)

    return SimilarGroup(ordered, distances)


def group_with_criteria(
    fps: dict[Path, Fingerprint],
    infos: dict[Path, FileInfo],
    threshold: int,
    criteria: list[str] | None = None,
    mirrors: bool = False,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> list[SimilarGroup]:
    """
    Function that groups the similar images and sorts each group so that the first image is the one to keep.

    The images are examined from the best to the worst according to the criteria, so each group is built around the best
    of its images. Then every group is sorted again by itself: the criterion of the size compares only files of the same
    format, so it has to look at the formats of the group and not at those of all the images.

    It reads no file: it works on the fingerprints and on the data collected by build_infos, so it can be called again
    when the threshold or the criteria change.

    @warning The function raises Cancelled as soon as the cancel callback returns True.

    :param fps: the fingerprints of the images, by path.
    :param infos: the data of the files, by path, as built by build_infos.
    :param threshold: the maximum distance in bits, out of HASH_BITS.
    :param criteria: the names of the criteria from the most to the least important, or None for the default ones.
    :param mirrors: True to find also the mirrored images.
    :param progress: the callback called with (phase, done, total) to report the progress, or None.
    :param cancel: the callable that returns True when the operation has to be cancelled, or None.
    :return: the groups of at least two images, each one with the image to keep first.
    """


    # The criteria in use.
    criteria = DEFAULT_CRITERIA if criteria is None else criteria
    # The images from the best to the worst.
    items = [(i.path, fps[i.path]) for i in best_first([infos[p] for p in fps], criteria)]
    # The groups, each one built around the best of its images.
    groups = group_similar(items, threshold, mirrors, progress=progress, cancel=cancel)

    # sort again the images of each group (group is the group being examined)
    return [
        _rebase(g, fps, [i.path for i in best_first([infos[p] for p in g.paths], criteria)], threshold, mirrors)
        for g in groups
    ]


@dataclass
class SimilarResult:
    """
    Class that holds the outcome of a search of similar images: the groups, and what is needed to make them again with
    another threshold or other criteria without reading any file.
    """


    # The root folder of the search.
    root: Path
    # The number of image files found in the folder (those that can be compared and those that cannot).
    found: int
    # The fingerprints of the images that can be compared, by path.
    fingerprints: dict[Path, Fingerprint]
    # The data used to choose the file to keep, by path.
    infos: dict[Path, FileInfo]
    # The number of images that were not compared, by reason.
    skipped: dict[str, int]
    # The groups of similar images, each one with the image to keep first.
    groups: list[SimilarGroup]

    def regroup(
        self,
        threshold: int,
        criteria: list[str] | None = None,
        mirrors: bool = False,
        progress: Callable[[str, int, int], None] | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> list[SimilarGroup]:
        """
        Function that makes the groups again with another threshold or other criteria, without reading any file.

        The groups of the result are replaced by the new ones.

        @warning The function raises Cancelled as soon as the cancel callback returns True; the groups are not changed then.

        :param threshold: the maximum distance in bits, out of HASH_BITS.
        :param criteria: the names of the criteria from the most to the least important, or None for the default ones.
        :param mirrors: True to find also the mirrored images.
        :param progress: the callback called with (phase, done, total) to report the progress, or None.
        :param cancel: the callable that returns True when the operation has to be cancelled, or None.
        :return: the new groups.
        """


        self.groups = group_with_criteria(
            self.fingerprints, self.infos, threshold, criteria, mirrors, progress, cancel
        )

        return self.groups


def find_similar_images(
    root: Path | str,
    threshold: int,
    criteria: list[str] | None = None,
    mirrors: bool = False,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    extensions: Iterable[str] | None = None,
    excluded_folders: Iterable[str] | None = None,
    ignore_hidden: bool = False,
    ignore_dir_name: str = IGNORE_DIR_NAME,
    cache_file: Path | str | None = None,
    workers: int = DEFAULT_WORKERS,
) -> SimilarResult:
    """
    Function that searches the similar images under a root folder.

    It lists the images (with the same filters of the search of the identical files, the destination folder being left
    out), computes their fingerprints, reusing those saved in the cache, and groups the similar ones, each group with
    the image to keep first. The result keeps the fingerprints, so the groups can be made again with another threshold
    without reading the files (see SimilarResult.regroup).

    @note The progress callback is called as progress("scan", files_seen, 0), then progress("fingerprint", done, total),
    then progress("group", done, total).

    @warning The function raises Cancelled as soon as the cancel callback returns True; what was computed is saved in the
    cache anyway. It raises RuntimeError if Pillow is not installed.

    :param root: the root folder where to search.
    :param threshold: the maximum distance in bits, out of HASH_BITS.
    :param criteria: the names of the criteria from the most to the least important, or None for the default ones.
    :param mirrors: True to find also the mirrored images.
    :param progress: the callback called with (phase, done, total) to report the progress, or None.
    :param cancel: the callable that returns True when the operation has to be cancelled, or None.
    :param extensions: the extensions to search among those of the images, or None for all the images.
    :param excluded_folders: the collection of folder names or paths to exclude, or None.
    :param ignore_hidden: True to skip the hidden and system files and folders, False to include them.
    :param ignore_dir_name: the name of the destination folder, which is excluded from the search.
    :param cache_file: the path of the file of the cache of the fingerprints, or None to work without it.
    :param workers: the number of threads that decode the images at the same time.
    :return: the groups, with the data to make them again.
    """


    if not HAVE_PIL:
        raise RuntimeError("Pillow is required to compare the images")

    # The absolute path of the root folder, and of the destination folder, which is never scanned.
    root = Path(root).resolve()
    ignore_dir = (root / sanitize_ignore_dir_name(ignore_dir_name)).resolve()
    # The extensions of the images to search: all of them, or only those among them chosen by the caller.
    allowed = image_extensions()
    if extensions is not None:
        allowed &= _normalize_extensions(extensions)
    # The names and the absolute paths of the excluded folders, in this order.
    excluded_names, excluded_paths = _prepare_exclusions(root, excluded_folders)
    excluded_paths.add(ignore_dir)

    # The files found, grouped by size by the listing (the size is not used here, the images are all candidates).
    by_size = _list_files(root, progress, cancel, allowed, excluded_names, excluded_paths, ignore_hidden)
    # The paths of the images, in a fixed order.
    paths = sorted((p for same_size in by_size.values() for p in same_size), key=sort_key)

    # The cache is imported here because it needs this module (a circular import otherwise).
    cache = None
    if cache_file is not None:
        from dupe_sweeper_cache import FingerprintCache

        cache = FingerprintCache(cache_file)
    try:
        fps, skipped = compute_fingerprints(paths, progress, cancel, workers, cache)
        # forget the images that no longer exist in this folder (not done if the search was cancelled)
        if cache is not None:
            cache.purge_missing(root)
    finally:
        if cache is not None:
            cache.close()

    # The data of the files, and the groups.
    infos = build_infos(fps)
    groups = group_with_criteria(fps, infos, threshold, criteria, mirrors, progress, cancel)

    return SimilarResult(root, len(paths), fps, infos, skipped, groups)


def carry_over_choices(previous: Sequence[dict], groups: Sequence[SimilarGroup]) -> tuple[list[dict], int]:
    """
    Function that builds the groups of the window from new groups of similar images, keeping the choices that the user
    already made in the groups that did not change.

    A group is the same as before if it has exactly the same images. Its choice (the images to keep, or the group skipped)
    is kept only if the user changed it: a group left as proposed takes the new proposal, so that a change of the
    criteria is not ignored. The new or changed groups start with their first image to keep.

    :param previous: the groups of the window before the change, as {"paths": [...], "keeps": {...}, "skip": bool}.
    :param groups: the new groups of similar images.
    :return: the tuple (groups of the window, as {"paths", "keeps", "skip", "distances"}; number of choices of the user
        that were lost because their group is not the same anymore).
    """


    # The previous groups that the user changed, by the set of their images.
    touched = {
        frozenset(g["paths"]): g for g in previous
        if g.get("skip") or set(g["keeps"]) != {g["paths"][0]}
    }
    # The groups of the window, and the sets of images whose choice was kept.
    result = []
    kept = set()

    # build each group (group is the new group of similar images)
    for group in groups:
        key = frozenset(group.paths)
        old = touched.get(key)
        keeps, skip = {group.paths[0]}, False
        if old is not None:
            keeps, skip = set(old["keeps"]), bool(old.get("skip"))
            kept.add(key)
        result.append({"paths": list(group.paths), "keeps": keeps, "skip": skip, "distances": list(group.distances)})

    return result, len(touched) - len(kept)
