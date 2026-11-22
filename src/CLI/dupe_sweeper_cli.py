#!/usr/bin/env python3
"""
Dedupe CLI - duplicate file search and management.

Uses dupe_sweeper_core for all deduplication logic,
supporting extension filters, dry-runs, auto-keep, and copying of kept files.
"""

import argparse
import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
  sys.path.insert(0, str(ROOT_DIR))

import dupe_sweeper_core as core 

# Predefined extensions imported from gui for consistency (optional but useful)
PDF_EXTS = {".pdf"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico", ".heic", ".heif"}
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".css", ".js", ".py",
    ".log", ".ini", ".cfg", ".conf", ".yml", ".yaml", ".toml", ".sql", ".sh", ".bat",
    ".c", ".h", ".cpp", ".java", ".ts", ".rtf", ".srt",
}
OFFICE_EXTS = {".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm"}
OLD_OFFICE_EXTS = {".doc", ".xls", ".ppt"}
ARCHIVE_EXTS = {".zip", ".tar", ".tgz", ".gz", ".bz2", ".xz"}
AUDIO_EXTS = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wav", ".wma", ".aif", ".aiff"}
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v", ".mpeg", ".mpg"}

FILTER_PRESETS = {
    "pdf": PDF_EXTS,
    "images": IMAGE_EXTS,
    "office": OFFICE_EXTS | OLD_OFFICE_EXTS,
    "text": TEXT_EXTS,
    "audio": AUDIO_EXTS,
    "video": VIDEO_EXTS,
    "archives": ARCHIVE_EXTS,
}


def fmt_size(n: int) -> str:
    """Format a size expressed in bytes."""
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def file_size(path: Path) -> int:
    """Return the size of a file."""
    try:
        return path.stat().st_size
    except OSError:
        return 0


def progress(stage: str, done: int, total: int):
    """Display operation progress consistently with core states."""
    if stage == "scan":
        message = f"Scanning: {done} files examined"
    elif stage == "hash":
        message = f"Calculating hashes: {done}/{total}"
    elif stage == "apply":
        message = f"Applying plan: {done}/{total}"
    else:
        return

    print(f"\r{message:<65}", end="", flush=True)


def choose_keep(group: list[Path], auto_keep: bool) -> Path:
    """Allow choosing which file to keep in the group."""
    default = group[0]

    if auto_keep or len(group) < 2:
        return default

    print("\nChoose which file to keep:")
    for i, path in enumerate(group, start=1):
        marker = " [recommended]" if path == default else ""
        print(f"  {i}) {path}{marker}")

    while True:
        try:
            choice = input(f"Choice [1-{len(group)}, ENTER for 1]: ").strip()
        except EOFError:
            print("\nInput ended. Using recommended candidate.")
            return default

        if not choice:
            return default

        try:
            index = int(choice)
            if 1 <= index <= len(group):
                return group[index - 1]
        except ValueError:
            pass

        print(f"Invalid choice. Enter a number between 1 and {len(group)}.")


def display_group(index: int, group: list[Path], keep: Path, copy_keep: bool):
    """Display a duplicate group and the planned action."""
    print(f"\n=== Group {index}: {len(group)} identical files ===")
    for path in group:
        size = fmt_size(file_size(path))
        if path == keep:
            action = "KEEP"
            if copy_keep:
                action += " + COPY"
        else:
            action = "MOVE"
        print(f"  {action:<14} {size:>10}  {path}")


def build_plan(groups: list[list[Path]], auto_keep: bool, copy_keep: bool):
    """Build the deduplication plan by interacting with the user."""
    plan = []
    for index, group in enumerate(groups, start=1):
        keep = choose_keep(group, auto_keep)
        duplicates = [path for path in group if path != keep]
        display_group(index, group, keep, copy_keep)
        plan.append((keep, duplicates))
    return plan


def confirm_apply() -> bool:
    """Request confirmation before proceeding with move/copy."""
    try:
        answer = input("\nConfirm operation? [y/N]: ").strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes"}


def parse_extensions(ext_arg: str) -> set:
    """Convert a comma-separated extension string into a normalized set."""
    extensions = set()
    for item in ext_arg.split(","):
        item = item.strip().lower()
        if not item:
            continue
        if not item.startswith("."):
            item = "." + item
        extensions.add(item)
    return extensions


def main():
    parser = argparse.ArgumentParser(
        description="Find and manage duplicate files using the unified core."
    )
    parser.add_argument(
        "folder",
        type=Path,
        help="Starting folder",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the plan without modifying files",
    )
    parser.add_argument(
        "--no-copy-keep",
        action="store_true",
        help="Do not copy kept files to .ignore",
    )
    parser.add_argument(
        "--auto-keep",
        action="store_true",
        help="Automatically keep the suggested candidate",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Apply the plan without asking for final confirmation",
    )
    parser.add_argument(
        "--filter",
        type=str,
        help="Filter by preset (e.g. pdf, images, office, text, audio, video, archives) "
             "or custom comma-separated extensions (e.g. .jpg,.png)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="FOLDER",
        help="Folder to exclude from search: a name (e.g. node_modules, .git), valid at "
             "any level, or a path (absolute or relative to starting folder). "
             "Can be repeated: --exclude .git --exclude node_modules",
    )

    args = parser.parse_args()
    root = args.folder.expanduser().resolve()

    if not root.is_dir():
        parser.error(f"'{root}' is not a valid directory.")

    # Resolution of filters consistent with core specifications
    extensions = None
    if args.filter:
        filter_lower = args.filter.strip().lower()
        if filter_lower in FILTER_PRESETS:
            extensions = FILTER_PRESETS[filter_lower]
        else:
            extensions = parse_extensions(args.filter)
            if not extensions:
                parser.error("The specified filter does not contain valid extensions.")

    excluded_folders = [item.strip() for item in args.exclude if item.strip()]

    copy_keep = not args.no_copy_keep
    ignore_dir = root / core.IGNORE_DIR_NAME

    print("=" * 65)
    print(" DEDUPE CLI - Duplicate file search")
    print("=" * 65)
    print(f"\nFolder: {root}")
    print(f"Destination: {ignore_dir}")
    print(f"Copy kept files: {'Yes' if copy_keep else 'No'}")
    if extensions is not None:
        print(f"Extension filter: {', '.join(sorted(extensions))}")
    else:
        print("Extension filter: All files")
    if excluded_folders:
        print(f"Excluded folders: {', '.join(excluded_folders)}")

    try:
        # 1. Search duplicates using the updated core
        print("\nSearching for duplicates...\n")
        groups = core.find_duplicates(
            root,
            progress=progress,
            extensions=extensions,
            excluded_folders=excluded_folders,
        )
        print("\n")

        if not groups:
            print("No duplicate files found.")
            return 0

        n_groups = len(groups)
        n_duplicates = sum(len(group) - 1 for group in groups)
        saved = sum(file_size(group[0]) * (len(group) - 1) for group in groups)

        print("=" * 65)
        print(" RESULTS")
        print("=" * 65)
        print(f"Groups identified:        {n_groups}")
        print(f"Duplicate files:          {n_duplicates}")
        print(f"Recoverable space:        {fmt_size(saved)}")

        # 2. Plan construction
        print("\nPreparing deduplication plan...")
        plan = build_plan(
            groups,
            auto_keep=args.auto_keep,
            copy_keep=copy_keep,
        )

        total_copy = len(plan) if copy_keep else 0
        total_move = sum(len(dups) for _, dups in plan)

        print("\n" + "=" * 65)
        print(" OPERATION SUMMARY")
        print("=" * 65)
        print(f"Groups:                   {n_groups}")
        print(f"Files to move:            {total_move}")
        print(f"Files to copy:            {total_copy}")
        print(f"Destination:              {ignore_dir}")

        # 3. Dry-run
        if args.dry_run:
            print("\n[dry-run] No changes made.")
            return 0

        # 4. Confirmation
        if not args.yes and not confirm_apply():
            print("\nOperation cancelled by user.")
            return 0

        # 5. Plan application via core
        print("\nApplying plan...\n")
        moved, copied, errors = core.apply_plan(
            root,
            plan,
            copy_keep=copy_keep,
            progress=progress,
        )

        print("\n\n" + "=" * 65)
        print(" OPERATION COMPLETED")
        print("=" * 65)
        print(f"Files moved:              {moved}")
        print(f"Files copied:             {copied}")
        print(f"Errors:                   {len(errors)}")

        if errors:
            print("\nError details:")
            for error in errors:
                print(f"  [ERROR] {error}")

        return 1 if errors else 0

    except core.Cancelled:
        print("\nOperation cancelled.")
        return 130
    except KeyboardInterrupt:
        print("\n\nOperation interrupted by user.")
        return 130
    except OSError as error:
        print(f"\n[ERROR] {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())