import re
import sys
import tarfile
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator
from pathlib import Path

# The root folder of the project, i.e. the parent of the folder that contains this script.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dupe_sweeper_constants import PREVIEW_CHARS
from dupe_sweeper_i18n import _, ngettext, N_
from dupe_sweeper_utils import fmt_size


class MissingDep(Exception):
    """
    Class that represents the exception raised when an optional library needed for a preview is missing.

    The name of the missing package is available in the package attribute, e.g. to suggest "pip install <package>".
    """


    def __init__(self, package: str) -> None:
        """
        Function that creates the exception, remembering the missing package.

        :param package: the name of the missing package.
        """


        super().__init__(package)
        # The name of the missing package.
        self.package = package


def _iter_paragraphs(zf: zipfile.ZipFile, name: str, para_tag: str, text_tag: str) -> Iterator[str]:
    """
    Function that iterates over the paragraphs of an XML file inside a zip, without loading it all in memory.

    The text of each paragraph is the concatenation of its text elements, stripped; the empty paragraphs are skipped.
    The parsed elements are cleared as soon as they are used.

    @note It is a generator: the XML is read while the caller iterates, so the caller can stop early.

    :param zf: the open zip file.
    :param name: the name of the XML file inside the zip.
    :param para_tag: the tag (with namespace) of the paragraph elements.
    :param text_tag: the tag (with namespace) of the elements that contain the text.
    :return: an iterator over the non-empty paragraphs, as strings.
    """


    # The texts collected for the paragraph being read.
    texts = []

    # parse the XML file incrementally
    with zf.open(name) as f:
        # read each element when it ends (_ev is the event, not used, el the element)
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == text_tag:
                # collect the text
                texts.append(el.text or "")
            elif el.tag == para_tag:
                # The text of the paragraph that just ended.
                line = "".join(texts).strip()
                texts = []
                el.clear()
                if line:
                    yield line


def extract_docx(path: Path) -> tuple[str, str]:
    """
    Function that extracts the text of a Word document (.docx, .docm).

    The paragraphs are separated by a blank line. The reading stops when the text exceeds PREVIEW_CHARS characters.

    :param path: the path of the Word document.
    :return: the tuple (text of the document, "Word").
    """


    # The prefix (namespace) of the tags of the Word XML.
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    # The paragraphs read so far, and the total number of characters read.
    out, total = [], 0

    # read the paragraphs of the main document until there is enough text
    with zipfile.ZipFile(path) as z:
        for line in _iter_paragraphs(z, "word/document.xml", w + "p", w + "t"):
            out.append(line)
            total += len(line)
            if total > PREVIEW_CHARS:
                break

    return ("\n\n".join(out) or _("(document without text)")), "Word"

def extract_pptx(path: Path) -> tuple[str, str]:
    """
    Function that extracts the text of a PowerPoint presentation (.pptx, .pptm).

    The slides are read in numeric order, each one introduced by its number. The reading stops when the text exceeds
    PREVIEW_CHARS characters.

    :param path: the path of the presentation.
    :return: the tuple (text of the slides, number of slides as a translated text such as "3 slides").
    """


    # The prefix (namespace) of the tags of the drawing XML.
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    # The lines of text read so far, and the total number of characters read.
    out, total = [], 0

    with zipfile.ZipFile(path) as z:
        # The names of the slide files, sorted by slide number.
        slides = sorted(
            (n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.findall(r"\d+", n)[-1]),
        )
        # read each slide until there is enough text (n is the name of the slide file)
        for n in slides:
            if total > PREVIEW_CHARS:
                break
            out.append(_("— Slide {n} —").format(n=re.findall(r"[0-9]+", n)[-1]))
            for line in _iter_paragraphs(z, n, a + "p", a + "t"):
                out.append(line)
                total += len(line)

    return ("\n".join(out) or _("(no text)")), ngettext("{n} slide", "{n} slides", len(slides)).format(n=len(slides))


def _col_index(ref: str | None) -> int:
    """
    Function that converts the column letters of a cell reference into a zero-based index (e.g. "B3" -> 1, "AA1" -> 26).

    @note A missing or invalid reference is treated as the first column.

    :param ref: the reference of the cell, e.g. "C12", or None.
    :return: the zero-based index of the column.
    """


    # The match of the column letters at the beginning of the reference, or None.
    letters = re.match(r"[A-Z]+", ref or "")
    # The number of the column, computed as a base-26 number.
    n = 0

    # add each letter to the number (ch is the letter being processed)
    for ch in letters.group(0) if letters else "A":
        n = n * 26 + (ord(ch) - 64)

    return n - 1


def extract_xlsx(path: Path, max_rows: int = 40, max_cols: int = 12) -> tuple[str, str]:
    """
    Function that extracts the beginning of the first sheet of an Excel workbook (.xlsx, .xlsm) as text.

    The cells of a row are separated by " | ". The text starts with the names of the sheets, followed by the name of
    the first sheet. At most 5000 shared strings are loaded.

    :param path: the path of the workbook.
    :param max_rows: the maximum number of rows to extract.
    :param max_cols: the maximum number of columns to extract.
    :return: the tuple (text of the sheet, number of sheets as a translated text such as "2 sheets").
    """


    # The prefix (namespace) of the tags of the spreadsheet XML.
    m = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    # The prefix (namespace) of the attributes of the relationships.
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

    with zipfile.ZipFile(path) as z:
        # The names of the files in the workbook.
        names = set(z.namelist())
        # The XML of the workbook, which lists the sheets.
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        # The sheets as (name, relationship id).
        sheets = [(s.get("name"), s.get(rel + "id")) for s in wb.iter(m + "sheet")]

        # find the file of the first sheet through the relationships
        # The name of the file of the first sheet, or None if not found.
        target = None
        if sheets and "xl/_rels/workbook.xml.rels" in names:
            # look for the relationship of the first sheet (r is a relationship)
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
                if r.get("Id") == sheets[0][1]:
                    # The target of the relationship, absolute or relative to the "xl" folder.
                    t = r.get("Target", "")
                    target = t.lstrip("/") if t.startswith("/") else "xl/" + t
        # fall back to the usual name of the first sheet
        if target not in names:
            target = "xl/worksheets/sheet1.xml"

        # The shared strings, i.e. the texts that the cells refer to by index.
        shared = []
        # load the shared strings, up to 5000
        if "xl/sharedStrings.xml" in names:
            with z.open("xl/sharedStrings.xml") as f:
                for _ev, el in ET.iterparse(f, events=("end",)):
                    if el.tag == m + "si":
                        shared.append("".join(t.text or "" for t in el.iter(m + "t")))
                        el.clear()
                        if len(shared) >= 5000:
                            break

        # The rows extracted, as text.
        rows = []
        # read the rows of the sheet until max_rows (el is the element being read)
        with z.open(target) as f:
            for _ev, el in ET.iterparse(f, events=("end",)):
                if el.tag != m + "row":
                    continue
                # The values of the cells of the row, by column index.
                cells = {}
                # read the cells of the row (c is a cell)
                for c in el.iter(m + "c"):
                    # The index of the column of the cell.
                    idx = _col_index(c.get("r"))
                    # skip the columns after max_cols
                    if idx >= max_cols:
                        continue
                    # The type of the cell and its value element.
                    t, v = c.get("t"), c.find(m + "v")
                    # The text of the cell, according to its type.
                    if t == "s" and v is not None and v.text and int(v.text) < len(shared):
                        val = shared[int(v.text)]
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(m + "t"))
                    elif t == "b" and v is not None:
                        val = "TRUE" if v.text == "1" else "FALSE"
                    else:
                        val = v.text if v is not None and v.text else ""
                    cells[idx] = val
                # add the row, filling the empty columns
                if cells:
                    rows.append(" | ".join(cells.get(i, "") for i in range(max(cells) + 1)))
                el.clear()
                if len(rows) >= max_rows:
                    break

    # The names of all the sheets, comma-separated.
    head = ", ".join(n for n, __ in sheets) if sheets else ""
    # The name of the first sheet, between brackets, on its own line.
    first = f"\n\n[{sheets[0][0]}]\n" if sheets else "\n\n"

    return head + first + ("\n".join(rows) or _("(empty)")), ngettext("{n} sheet", "{n} sheets", len(sheets)).format(n=len(sheets))


def extract_pdf(path: Path, maxw: int, maxh: int) -> tuple[bytes | None, str]:
    """
    Function that renders the first page of a PDF as a PNG image that fits a given size.

    The zoom is chosen to fit the page in the given size, limited between 0.2 and 3.

    @warning Raises MissingDep if neither pymupdf nor fitz is installed.

    :param path: the path of the PDF file.
    :param maxw: the maximum width of the image in pixels.
    :param maxh: the maximum height of the image in pixels.
    :return: the tuple (PNG bytes of the first page, number of pages as a translated text such as "5 pages"), or
        (None, "protected") if the PDF is password-protected.
    """


    # load the PDF library (pymupdf, or fitz with the old name)
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
    except ImportError:
        raise MissingDep("pymupdf") from None
    # The opened PDF document.
    doc = fitz.open(str(path))
    try:
        # protected PDF: the page cannot be rendered
        if doc.needs_pass:
            return None, "protected"
        # The number of pages of the document.
        pages = doc.page_count
        # The first page.
        page = doc[0]
        # The zoom that fits the page in the given size, limited between 0.2 and 3.
        zoom = min(maxw / page.rect.width, maxh / page.rect.height)
        zoom = max(0.2, min(zoom, 3.0))
        # The first page rendered as a PNG image.
        png = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).tobytes("png")
    finally:
        doc.close()

    return png, ngettext("{n} page", "{n} pages", pages).format(n=pages)


def extract_archive(path: Path, max_entries: int = 150) -> tuple[str, str]:
    """
    Function that lists the content of an archive (zip or tar) as text.

    For a zip archive every file is listed with its size, up to max_entries, with the number and total size of the
    files. For a tar archive the entries are counted while reading, and the reading stops after ten times max_entries
    files.

    :param path: the path of the archive.
    :param max_entries: the maximum number of files to list.
    :return: the tuple (text with the summary and the list of the files, the translated word "archive"); if the format is
        not supported, a message and the word "archive".
    """


    # The lines of the list, and the number of files found.
    lines, total = [], 0

    if zipfile.is_zipfile(path):
        # read the list of the files of the zip
        with zipfile.ZipFile(path) as z:
            # The entries of the zip that are files (not folders).
            infos = [i for i in z.infolist() if not i.is_dir()]
        total = len(infos)
        # The total size of the files.
        size = sum(i.file_size for i in infos)
        lines = [f"{fmt_size(i.file_size):>10}  {i.filename}" for i in infos[:max_entries]]
        # The summary line, followed by a blank line.
        head = ngettext("{n} file, {size}", "{n} files, {size}", total).format(n=total, size=fmt_size(size)) + "\n\n"
    else:
        # read the entries of the tar, counting the files and listing the first ones
        try:
            with tarfile.open(path) as t:
                # (m is the entry being read)
                for m in t:
                    if not m.isfile():
                        continue
                    total += 1
                    if total <= max_entries:
                        lines.append(f"{fmt_size(m.size):>10}  {m.name}")
                    elif total > max_entries * 10:
                        break
        except tarfile.TarError:
            return _("Archive format not supported for preview."), _("archive")
        # build the summary line: the count is a lower bound if the reading was stopped
        if total > max_entries * 10:
            head = _("More than {n} files").format(n=total) + "\n\n"
        else:
            head = ngettext("{n} file", "{n} files", total).format(n=total) + "\n\n"
    # tell how many files are not listed
    if total > max_entries:
        lines.append(ngettext("… +{n} more file", "… +{n} more files", total - max_entries).format(n=total - max_entries))

    return head + "\n".join(lines), _("archive")


def _fmt_duration(sec: float) -> str:
    """
    Function that formats a duration in seconds as m:ss, or h:mm:ss if it lasts at least one hour.

    :param sec: the duration in seconds.
    :return: the formatted duration, e.g. "3:07" or "1:02:03".
    """


    # The duration in whole seconds, rounded.
    sec = int(round(sec))
    # The whole hours and the remaining seconds.
    h, rem = divmod(sec, 3600)
    # The minutes and the seconds left.
    m, s = divmod(rem, 60)

    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def extract_audio(path: Path) -> tuple[str, str]:
    """
    Function that describes an audio file as text: duration, bitrate, sample rate, channels and tags.

    The tags shown are title, artist, album, year, genre and track. Without the mutagen library only the .wav files are
    supported, with the standard wave module and without tags.

    @warning Raises MissingDep if mutagen is not installed and the file is not a .wav.

    :param path: the path of the audio file.
    :return: the tuple (text with the details, duration as m:ss or the translated word "audio" if unknown).
    """


    # load mutagen, or fall back to the wave module for the .wav files
    try:
        import mutagen
    except ImportError:
        if path.suffix.lower() == ".wav":
            import wave

            with wave.open(str(path), "rb") as w:
                # The duration in seconds.
                dur = w.getnframes() / float(w.getframerate())
                # The text with duration, sample rate and channels.
                text = "\n".join([
                    _("Duration: {value}").format(value=_fmt_duration(dur)),
                    _("Sample rate: {value} Hz").format(value=w.getframerate()),
                    _("Channels: {value}").format(value=w.getnchannels()),
                ])
            return text, _fmt_duration(dur)
        raise MissingDep("mutagen") from None

    # The audio file read by mutagen, with simplified tags if possible, or None if unrecognized.
    try:
        f = mutagen.File(str(path), easy=True)
    except Exception:  # noqa: BLE001
        f = mutagen.File(str(path))
    # unrecognized format
    if f is None or f.info is None:
        return _("Unrecognized audio format."), _("audio")

    # The technical information of the file.
    info = f.info
    # The lines of the text to show.
    lines = []
    # The duration in seconds, or None if unknown.
    length = getattr(info, "length", None)
    # add the technical details that are available
    if length:
        lines.append(_("Duration: {value}").format(value=_fmt_duration(length)))
    if getattr(info, "bitrate", 0):
        lines.append(_("Bitrate: {value} kbps").format(value=int(info.bitrate / 1000)))
    if getattr(info, "sample_rate", 0):
        lines.append(_("Sample rate: {value} Hz").format(value=info.sample_rate))
    if getattr(info, "channels", 0):
        lines.append(_("Channels: {value}").format(value=info.channels))

    # The lines of the tags.
    tags = []
    # add the tags that are present
    if f.tags:
        # The tags to show, as (tag key, label to translate).
        labels = [
            ("title", N_("Title")),
            ("artist", N_("Artist")),
            ("album", N_("Album")),
            ("date", N_("Year")),
            ("genre", N_("Genre")),
            ("tracknumber", N_("Track")),
        ]
        # read each tag (key is the key of the tag, label its label)
        for key, label in labels:
            try:
                # The value of the tag, or None if missing or unreadable.
                val = f.tags.get(key)
            except Exception:  # noqa: BLE001
                val = None
            if val:
                tags.append(_("{label}: {value}").format(
                    label=_(label), value=", ".join(map(str, val)) if isinstance(val, list) else val))
    # separate the tags from the details with a blank line
    if tags:
        lines += [""] + tags

    return "\n".join(lines) or _("No details available."), (_fmt_duration(length) if length else _("audio"))
