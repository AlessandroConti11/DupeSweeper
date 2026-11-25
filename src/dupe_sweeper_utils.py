from pathlib import Path


def fmt_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
 
 
def file_size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0
