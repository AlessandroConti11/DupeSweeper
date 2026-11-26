from pathlib import Path


def fmt_size(n: int) -> str:
    """Function that formats a byte count into a human-readable size string.

    Uses binary steps of 1024 across B, KB, MB, GB, and TB, formatting bytes as
    an integer and larger units with one decimal place.

    :param n: the size in bytes to format.
    :return: the formatted size string with its unit.
    """


    # The current size value in bytes or scaled units.
    size = float(n)

    # scale down through units until fitting below 1024 or reaching TB
    for unit in ("B", "KB", "MB", "GB", "TB"):
        # The current size unit label being tested.
        unit = unit

        # return formatted size once within threshold or at the largest unit
        if size < 1024 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"

        size /= 1024


def file_size(p: Path) -> int:
    """Function that retrieves the byte size of a filesystem path.

    Returns 0 if the path does not exist, is inaccessible, or raises an
    operating system error during stat.

    :param p: the filesystem path whose size is queried.
    :return: the file size in bytes, or 0 if an OSError occurs.
    """

    
    # query filesystem metadata and return 0 on access or lookup failure
    try:
        return p.stat().st_size
    except OSError:
        return 0
