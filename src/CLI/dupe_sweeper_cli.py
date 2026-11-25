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
from dupe_sweeper_constants import IMAGE_EXTS, TK_NATIVE_IMAGE_EXTS, TEXT_EXTS, PDF_EXTS, OFFICE_EXTS, OLD_OFFICE_EXTS, ARCHIVE_EXTS, AUDIO_EXTS, VIDEO_EXTS, FILTER_PRESETS, PREVIEW_CHARS
from dupe_sweeper_utils import fmt_size, file_size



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


def choose_keep(group: list[Path], auto_keep: bool) -> Path | None:
    """Return the file to keep, or None to skip the whole group."""
    default = group[0]

    if auto_keep or len(group) < 2:
        return default

    print("\nChoose which file to keep:")
    for i, path in enumerate(group, start=1):
        marker = " [recommended]" if path == default else ""
        print(f"  {i}) {path}{marker}")

    while True:
        try:
            choice = input(
                f"Choice [1-{len(group)}, s to skip group, ENTER for 1]: "
            ).strip().lower()
        except EOFError:
            print("\nInput ended. Using recommended candidate.")
            return default

        if not choice:
            return default
        if choice in {"s", "skip"}:
            return None

        try:
            index = int(choice)
            if 1 <= index <= len(group):
                return group[index - 1]
        except ValueError:
            pass

        print(f"Invalid choice. Enter a number between 1 and {len(group)}, or 's' to skip.")

def display_group(index: int, group: list[Path], keep: Path, copy_keep: bool):
    """Display a duplicate group and the planned action."""
    print(f"\n=== Group {index}: {len(group)} identical files ===")
    for path in group:
        size = fmt_size(file_size(path))
        if keep is None:
            action = "SKIP"
        elif path == keep:
            action = "KEEP"
            if copy_keep:
                action += " + COPY"
        else:
            action = "MOVE"
        print(f"  {action:<14} {size:>10}  {path}")


def build_plan(groups, auto_keep: bool, copy_keep: bool, only=None):
    """Build the plan; skipped groups are not included."""
    plan = []
    skipped = 0
    for index, group in enumerate(groups, start=1):
        if only is not None and index not in only:
            keep = None  # not selected: skip without asking
        else:
            keep = choose_keep(group, auto_keep)
        display_group(index, group, keep, copy_keep)
        if keep is None:
            skipped += 1
            continue
        plan.append((keep, [path for path in group if path != keep]))
    return plan, skipped

def parse_group_selection(text: str, total: int) -> set:
    """Convert '1,3,5-7' into {1, 3, 5, 6, 7}; raise ValueError if invalid."""
    selected = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                lo, hi = int(a), int(b)
            else:
                lo = hi = int(part)
        except ValueError:
            raise ValueError(f"invalid group selection '{part}'") from None
        if lo < 1 or hi < lo or hi > total:
            raise ValueError(f"group selection '{part}' out of range (1-{total})")
        selected.update(range(lo, hi + 1))
    return selected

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
    parser.add_argument(
        "--only-groups",
        metavar="N",
        help="Apply only to these groups (e.g. 1,3,5-7), numbered as shown by "
             "--dry-run; all the others are skipped",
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
        
        only = None
        if args.only_groups:
            try:
                only = parse_group_selection(args.only_groups, len(groups))
            except ValueError as error:
                parser.error(str(error))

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
        plan, n_skipped = build_plan(
            groups,
            auto_keep=args.auto_keep,
            copy_keep=copy_keep,
            only=only,
        )

        if not plan:
            print("\nNo groups selected: nothing to do.")
            return 0

        total_copy = len(plan) if copy_keep else 0
        total_move = sum(len(dups) for _, dups in plan)

        print("\n" + "=" * 65)
        print(" OPERATION SUMMARY")
        print("=" * 65)
        print(f"Groups:                   {len(plan)}")
        if n_skipped:
            print(f"Groups skipped:           {n_skipped}")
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