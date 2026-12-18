import datetime
import json
from pathlib import Path


# The name of the folder, inside the destination folder, that contains the journals of the runs.
JOURNAL_DIR_NAME = ".journal"
# The version of the format of the journal files.
JOURNAL_VERSION = 1
# The beginning of the name of a journal file.
JOURNAL_PREFIX = "run-"
# The extension of a journal file (JSON Lines: one JSON object per line).
JOURNAL_EXT = ".jsonl"


def journal_dir(ignore_dir: Path) -> Path:
    """
    Function that builds the path of the folder that contains the journals of the runs.

    :param ignore_dir: the destination folder, where the duplicates are moved.
    :return: the path of the folder of the journals, inside the destination folder.
    """


    return ignore_dir / JOURNAL_DIR_NAME


def _relative(path: Path, root: Path) -> str:
    """
    Function that writes a path relative to the root folder, in the POSIX form, so that the journal stays valid if the
    root folder is moved or renamed, and is portable between Windows and Linux.

    @note A path that is not inside the root folder is returned as an absolute path.

    :param path: the path to write.
    :param root: the root folder of the search.
    :return: the path relative to the root folder, with "/" as separator.
    """


    # try the root as it is, then its resolved version
    for base in (root, root.resolve()):
        try:
            return path.relative_to(base).as_posix()
        except ValueError:
            pass

    return path.as_posix()


class JournalWriter:
    """
    Class that appends to the journal of a run one line for each operation, writing it to disk right away, so that the
    journal describes what really happened even if the run is cancelled or interrupted.

    The file is created when the first line is written, so a run without operations leaves no journal. A write error
    never stops the run: it is stored in the error attribute and the following writes are skipped.
    """


    def __init__(self, path: Path, root: Path, header: bool) -> None:
        """
        Function that prepares the writer, without touching the disk.

        :param path: the path of the journal file.
        :param root: the root folder of the search, used to write the paths relative to it.
        :param header: True to write the header line when the file is created (new run), False to only append lines
            (journal of an existing run).
        """


        # The path of the journal file.
        self.path = path
        # The root folder of the search.
        self.root = Path(root)
        # The message of the first write error, or None if everything went well.
        self.error = None
        # True while the header line still has to be written.
        self._header = header
        # The journal file, opened at the first write, or None.
        self._file = None

    @classmethod
    def new_run(cls, ignore_dir: Path, root: Path) -> "JournalWriter":
        """
        Function that creates the writer of the journal of a new run.

        The name of the file contains the date and time with microseconds, so the alphabetical order of the names is the
        chronological order of the runs.

        :param ignore_dir: the destination folder, where the duplicates are moved.
        :param root: the root folder of the search.
        :return: the writer of the new journal.
        """


        # The folder of the journals.
        folder = journal_dir(ignore_dir)
        # The moment of the run.
        now = datetime.datetime.now()
        # The path of the journal, moving the moment forward if the name is already taken.
        path = folder / f"{JOURNAL_PREFIX}{now:%Y%m%d-%H%M%S-%f}{JOURNAL_EXT}"
        while path.exists():
            now += datetime.timedelta(microseconds=1)
            path = folder / f"{JOURNAL_PREFIX}{now:%Y%m%d-%H%M%S-%f}{JOURNAL_EXT}"

        return cls(path, root, header=True)

    def _write(self, data: dict) -> None:
        """
        Function that appends a line to the journal and flushes it to disk, opening the file if needed.

        @note On a write error the message is stored in the error attribute and the line is lost.

        :param data: the dictionary to write as a JSON line.
        """


        # nothing to do after an error
        if self.error is not None:
            return

        try:
            # open the file, creating the folder, at the first write
            if self._file is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self._file = self.path.open("a", encoding="utf-8")
                # write the header of a new run
                if self._header:
                    self._header = False
                    header = {
                        "op": "run",
                        "version": JOURNAL_VERSION,
                        "created": datetime.datetime.now().isoformat(timespec="seconds"),
                    }
                    self._file.write(json.dumps(header) + "\n")
            self._file.write(json.dumps(data, ensure_ascii=False) + "\n")
            self._file.flush()
        except OSError as e:
            self.error = f"Journal {self.path}: {e}"

    def record(self, op: str, source: Path, destination: Path) -> None:
        """
        Function that records a move or a copy that was just done.

        The size and the modification time are read from the destination, which keeps the ones of the source, and are
        used by the undo to detect a file modified after the move.

        :param op: the operation, "move" or "copy".
        :param source: the original path of the file.
        :param destination: the path of the file in the destination folder.
        """


        # The size and the modification time of the file, or None if not readable.
        size = mtime = None
        try:
            # The status of the file in the destination folder.
            st = destination.stat()
            size, mtime = st.st_size, st.st_mtime
        except OSError:
            pass
        self._write({
            "op": op,
            "src": _relative(source, self.root),
            "dst": destination.name,
            "size": size,
            "mtime": mtime,
        })

    def record_restore(self, name: str) -> None:
        """
        Function that records that a moved file was put back in its place.

        :param name: the name of the file in the destination folder, as recorded by the move.
        """


        self._write({"op": "restore", "dst": name})

    def close(self) -> None:
        """
        Function that closes the journal file, if it was opened.
        """


        if self._file is not None:
            try:
                self._file.close()
            except OSError:
                pass
            self._file = None


def list_runs(ignore_dir: Path) -> list[Path]:
    """
    Function that lists the journals of the runs, from the oldest to the newest.

    :param ignore_dir: the destination folder, where the duplicates are moved.
    :return: the paths of the journal files, or an empty list if there are none.
    """


    try:
        return sorted(
            p for p in journal_dir(ignore_dir).glob(f"{JOURNAL_PREFIX}*{JOURNAL_EXT}") if p.is_file()
        )
    except OSError:
        return []


def read_run(path: Path) -> tuple[dict, list[dict]]:
    """
    Function that reads the journal of a run.

    The lines that are not valid JSON, such as the last one if the program stopped while writing it, are ignored.

    @warning Raises ValueError if the journal was written by a newer version of the format, and OSError if the file
    cannot be read.

    :param path: the path of the journal file.
    :return: the tuple (header, list of the operations).
    """


    # The header of the run and its operations.
    header, entries = {}, []

    with path.open(encoding="utf-8") as f:
        # read one line at a time (line is the text of the line)
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except ValueError:
                # incomplete line: ignore it
                continue
            if not isinstance(data, dict):
                continue
            if data.get("op") == "run":
                header = data
            else:
                entries.append(data)

    if header.get("version", JOURNAL_VERSION) > JOURNAL_VERSION:
        raise ValueError("journal written by a newer version of DupeSweeper")

    return header, entries


def pending_moves(entries: list[dict]) -> list[dict]:
    """
    Function that selects the moves of a run that were not undone yet.

    :param entries: the operations of the run, as returned by read_run.
    :return: the moves that have no "restore" line, in the order they were done.
    """


    # The names, in the destination folder, of the files already put back.
    restored = {e.get("dst") for e in entries if e.get("op") == "restore"}

    return [e for e in entries if e.get("op") == "move" and e.get("dst") not in restored]


def count_copies(entries: list[dict]) -> int:
    """
    Function that counts the copies of the kept files done by a run.

    :param entries: the operations of the run, as returned by read_run.
    :return: the number of "copy" operations.
    """


    return sum(1 for e in entries if e.get("op") == "copy")