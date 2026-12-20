import os
import sqlite3
import threading
from pathlib import Path

from dupe_sweeper_similarity import COLOR_GRID, FINGERPRINT_VERSION, VARIANT_COUNT, Fingerprint, Variant


# The name of the file of the cache, which is placed in the folder of the settings.
CACHE_FILE_NAME = "DupeSweeper_cache.sqlite"
# The version of the structure of the database: a database with another version is discarded and created again.
SCHEMA_VERSION = 2
# The number of results collected before they are written to the database.
BATCH_SIZE = 200
# The number of bytes of a hash saved in the database (HASH_BITS / 8).
HASH_BYTES = 32
# The number of bytes of a color signature, and of a variant (two hashes and a color signature) saved in the database.
COLOR_BYTES = COLOR_GRID * COLOR_GRID * 3
VARIANT_BYTES = 2 * HASH_BYTES + COLOR_BYTES

# The statement that creates the table of the fingerprints, one row for each image file.
_CREATE = """
CREATE TABLE fingerprints (
    path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    algo INTEGER NOT NULL,
    status TEXT NOT NULL,
    width INTEGER, height INTEGER,
    dh BLOB, dv BLOB, color BLOB,
    variants BLOB,
    has_meta INTEGER, taken REAL
) WITHOUT ROWID
"""
# The status of a row that holds a fingerprint (any other status is the reason why the image cannot be compared).
_OK = "ok"


def cache_path(folder: Path | str) -> Path:
    """
    Function that builds the path of the file of the cache.

    @note The cache is a single file for all the folders, placed next to the settings.

    :param folder: the folder of the settings.
    :return: the path of the file of the cache.
    """


    return Path(folder) / CACHE_FILE_NAME


def _pack_variants(variants: tuple[Variant, ...]) -> bytes:
    """
    Function that packs the variants of a fingerprint in a single block of bytes.

    :param variants: the VARIANT_COUNT variants of the fingerprint.
    :return: the bytes: for each variant the two hashes and the color signature, one after the other.
    """


    return b"".join(v.dh.to_bytes(HASH_BYTES, "big") + v.dv.to_bytes(HASH_BYTES, "big") + v.color for v in variants)


def _unpack_variants(raw: bytes | None) -> tuple[Variant, ...] | None:
    """
    Function that reads again the variants packed by _pack_variants.

    :param raw: the bytes saved in the database.
    :return: the variants, or None if the block does not have the expected length.
    """


    if raw is None or len(raw) != VARIANT_COUNT * VARIANT_BYTES:
        return None
    # The variants read, one for each block of VARIANT_BYTES bytes.
    result = []

    for start in range(0, len(raw), VARIANT_BYTES):
        block = raw[start : start + VARIANT_BYTES]
        result.append(
            Variant(
                int.from_bytes(block[:HASH_BYTES], "big"),
                int.from_bytes(block[HASH_BYTES : 2 * HASH_BYTES], "big"),
                bytes(block[2 * HASH_BYTES :]),
            )
        )

    return tuple(result)


def _sidecars(path: Path) -> list[Path]:
    """
    Function that lists the files that SQLite may create next to a database.

    :param path: the path of the database.
    :return: the path of the database and of its journal files.
    """


    return [path] + [path.with_name(path.name + suffix) for suffix in ("-journal", "-wal", "-shm")]


def clear_cache(path: Path | str) -> bool:
    """
    Function that deletes the cache from the disk.

    @note It opens no connection, so it works also when the file is damaged. It must not be used while a cache is open,
    because some systems do not allow to delete an open file.

    :param path: the path of the file of the cache.
    :return: True if the cache is gone (also if it did not exist), False if a file could not be deleted.
    """


    # The result: False if some file could not be deleted.
    ok = True

    # delete the database and its journal files (f is the file being deleted)
    for f in _sidecars(Path(path)):
        try:
            f.unlink(missing_ok=True)
        except OSError:
            ok = False

    return ok


def cache_size(path: Path | str) -> int:
    """
    Function that measures the space used by the cache on the disk.

    :param path: the path of the file of the cache.
    :return: the size in bytes of the database and of its journal files, 0 if there is none.
    """


    # The total size so far.
    total = 0

    # add the size of each existing file (f is the file being measured)
    for f in _sidecars(Path(path)):
        try:
            total += f.stat().st_size
        except OSError:
            pass

    return total


class FingerprintCache:
    """
    Class that keeps the fingerprints of the images in an SQLite database, so that an image already seen and not
    modified is not decoded again.

    A result is valid only for the same path, size, modification time and version of the algorithm. The images that
    cannot be compared (too small, flat, not readable) are saved too, with the reason. It is only a cache, so it never
    raises errors: a damaged or old database is created again, and if it cannot be used at all the object does nothing
    (the available attribute is False) and the search works as without cache.

    The new results are collected and written every BATCH_SIZE, and by flush. The connection can be used by one thread
    at a time.
    """


    def __init__(self, path: Path | str) -> None:
        """
        Function that opens the cache, creating the database if needed.

        :param path: the path of the file of the cache.
        """


        # The path of the file of the cache.
        self.path = Path(path)
        # The lock that protects the connection and the list of the results to write.
        self._lock = threading.Lock()
        # The connection to the database, or None if the cache cannot be used.
        self._conn = None
        # The results waiting to be written, as rows of the table.
        self._queue = []

        # try twice: the second time with a database created again, if the first was damaged or too old
        for attempt in (1, 2):
            try:
                self._conn = self._connect()
                break
            except (sqlite3.Error, OSError):
                clear_cache(self.path)

    @property
    def available(self) -> bool:
        """
        Function that tells whether the cache can be used.

        :return: True if the database is open, False otherwise.
        """


        return self._conn is not None

    def _connect(self) -> sqlite3.Connection:
        """
        Function that connects to the database and prepares it: the table is created, or created again if the version of
        the structure is not the current one.

        @warning Raises sqlite3.Error if the file is not a valid database, and OSError if it cannot be created.

        :return: the connection to the database.
        """


        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, check_same_thread=False, timeout=5)
        try:
            # a cache does not need to survive a crash, so it is written without waiting for the disk
            conn.execute("PRAGMA journal_mode=MEMORY")
            conn.execute("PRAGMA synchronous=OFF")
            # The version of the structure written in the database, 0 for a new one.
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version != SCHEMA_VERSION:
                conn.execute("DROP TABLE IF EXISTS fingerprints")
                conn.execute(_CREATE)
                conn.execute(f"PRAGMA user_version = {int(SCHEMA_VERSION)}")
            else:
                # fails if the table is missing or damaged
                conn.execute("SELECT path FROM fingerprints LIMIT 1").fetchall()
            conn.commit()
        except Exception:
            conn.close()
            raise

        return conn

    def _fail(self) -> None:
        """
        Function that stops using the cache after an error of the database: the results waiting are lost.
        """


        self._queue = []
        if self._conn is not None:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
        self._conn = None

    @staticmethod
    def _row(path: Path, size: int, mtime_ns: int, result: Fingerprint | str) -> tuple:
        """
        Function that builds the row of the table for a result.

        :param path: the path of the image.
        :param size: the size of the file in bytes.
        :param mtime_ns: the modification time of the file, in nanoseconds.
        :param result: the fingerprint of the image, or the reason why it cannot be compared.
        :return: the values of the columns of the table.
        """


        # The first columns, which identify the file and its version.
        head = (os.fspath(path), size, mtime_ns, FINGERPRINT_VERSION)

        # an image that cannot be compared: only the reason
        if not isinstance(result, Fingerprint):
            return head + (result,) + (None,) * 8

        return head + (
            _OK, result.width, result.height,
            result.dh.to_bytes(HASH_BYTES, "big"), result.dv.to_bytes(HASH_BYTES, "big"), result.color,
            _pack_variants(result.variants), int(result.has_meta), result.taken,
        )

    def lookup(self, path: Path, size: int, mtime_ns: int) -> Fingerprint | str | None:
        """
        Function that looks for the result saved for an image.

        The result is valid only if the size, the modification time and the version of the algorithm are the same.

        :param path: the path of the image.
        :param size: the current size of the file in bytes.
        :param mtime_ns: the current modification time of the file, in nanoseconds.
        :return: the fingerprint, or the reason why the image cannot be compared, or None if there is no valid result.
        """


        with self._lock:
            if self._conn is None:
                return None
            try:
                # The row of the image, if there is one that is still valid.
                row = self._conn.execute(
                    "SELECT status, width, height, dh, dv, color, variants, has_meta, taken "
                    "FROM fingerprints WHERE path = ? AND size = ? AND mtime_ns = ? AND algo = ?",
                    (os.fspath(path), size, mtime_ns, FINGERPRINT_VERSION),
                ).fetchone()
            except sqlite3.Error:
                self._fail()
                return None

        if row is None:
            return None
        if row[0] != _OK:
            return row[0]
        # The turned and mirrored variants, or None if the row is damaged (the image is then read again).
        variants = _unpack_variants(row[6])
        if variants is None:
            return None

        return Fingerprint(
            width=row[1], height=row[2],
            dh=int.from_bytes(row[3], "big"), dv=int.from_bytes(row[4], "big"),
            color=bytes(row[5]), has_meta=bool(row[7]), taken=row[8], variants=variants,
        )

    def store(self, path: Path, size: int, mtime_ns: int, result: Fingerprint | str) -> None:
        """
        Function that saves the result of an image; it is written to the database when enough results are collected.

        :param path: the path of the image.
        :param size: the size of the file in bytes, read before the image was decoded.
        :param mtime_ns: the modification time of the file in nanoseconds, read before the image was decoded.
        :param result: the fingerprint of the image, or the reason why it cannot be compared.
        """


        with self._lock:
            if self._conn is None:
                return
            self._queue.append(self._row(path, size, mtime_ns, result))
            if len(self._queue) >= BATCH_SIZE:
                self._write()

    def flush(self) -> None:
        """
        Function that writes to the database the results collected so far.
        """


        with self._lock:
            self._write()

    def _write(self) -> None:
        """
        Function that writes the collected results in a single transaction.

        @warning The caller must hold the lock.
        """


        if self._conn is None or not self._queue:
            return
        try:
            self._conn.executemany(
                "INSERT OR REPLACE INTO fingerprints VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", self._queue
            )
            self._conn.commit()
            self._queue = []
        except sqlite3.Error:
            self._fail()

    def purge_missing(self, root: Path | str) -> int:
        """
        Function that removes the results of the files that no longer exist inside a folder, and the ones saved with
        another version of the algorithm.

        @note Only the files under the given folder are examined: the results of the other folders are not touched, even
        if they are of files that no longer exist.

        :param root: the folder that was searched.
        :return: the number of results removed.
        """


        # The beginning of the paths of the files inside the folder.
        prefix = os.path.join(os.fspath(root), "")
        self.flush()

        with self._lock:
            if self._conn is None:
                return 0
            try:
                # The paths saved for the folder, and the ones among them whose file is gone.
                saved = [
                    r[0] for r in self._conn.execute(
                        "SELECT path FROM fingerprints WHERE substr(path, 1, ?) = ?", (len(prefix), prefix)
                    )
                ]
                gone = [(p,) for p in saved if not os.path.exists(p)]
                self._conn.executemany("DELETE FROM fingerprints WHERE path = ?", gone)
                # the results of an older algorithm can never be used again
                old = self._conn.execute("DELETE FROM fingerprints WHERE algo != ?", (FINGERPRINT_VERSION,)).rowcount
                self._conn.commit()
            except sqlite3.Error:
                self._fail()
                return 0

        return len(gone) + max(old, 0)

    def count(self) -> int:
        """
        Function that counts the results saved in the cache.

        :return: the number of images in the cache, 0 if the cache cannot be used.
        """


        self.flush()

        with self._lock:
            if self._conn is None:
                return 0
            try:
                return self._conn.execute("SELECT COUNT(*) FROM fingerprints").fetchone()[0]
            except sqlite3.Error:
                self._fail()
                return 0

    def close(self) -> None:
        """
        Function that writes the collected results and closes the database.
        """


        self.flush()

        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except sqlite3.Error:
                    pass
                self._conn = None

    def __enter__(self) -> "FingerprintCache":
        """
        Function that lets the cache be used in a with block.

        :return: the cache itself.
        """


        return self

    def __exit__(self, *exc: object) -> None:
        """
        Function that closes the cache at the end of a with block.
        """


        self.close()
