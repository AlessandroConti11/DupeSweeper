import argparse
import sys
from pathlib import Path

# The root folder of the project, i.e. the parent of the folder that contains this script.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
  sys.path.insert(0, str(ROOT_DIR))

import dupe_sweeper_core as core
import dupe_sweeper_undo as undo
from dupe_sweeper_constants import FILTER_PRESETS
from dupe_sweeper_utils import fmt_size, file_size


def progress(stage: str, done: int, total: int) -> None:
    """
    Function that displays the progress of an operation on a single console line, consistently with the core stages.

    @note The stages other than "scan", "hash" and "apply" are ignored and nothing is printed.

    :param stage: the stage reported by the core, one of "scan", "hash" and "apply".
    :param done: the number of items already processed.
    :param total: the total number of items to process (not used by the "scan" stage).
    """


    # build the message of the current stage
    if stage == "scan":
        # The text to show for the current stage.
        message = f"Scanning: {done} files examined"
    elif stage == "hash":
        message = f"Calculating hashes: {done}/{total}"
    elif stage == "apply":
        message = f"Applying plan: {done}/{total}"
    elif stage == "undo":
        message = f"Restoring files: {done}/{total}"
    else:
        return

    # overwrite the current console line with the message
    print(f"\r{message:<65}", end="", flush=True)


def choose_keep(group: list[Path], auto_keep: bool) -> list[Path] | None:
    """
    Function that chooses the files to keep in a group of identical files.

    The recommended file is the first of the group. If auto_keep is False and the group has at least two files, the
    user is asked to choose one or more files (e.g. "1,3" or "1-2"), to skip the group, or to press ENTER for the
    recommended one.

    @note When the input ends (EOF) the recommended file is returned.

    @note At least one file must be moved, so keeping every file of the group is not accepted (use skip instead).

    :param group: the group of identical files, sorted so that the first is the recommended one.
    :param auto_keep: True to keep the recommended file without asking, False to ask the user.
    :return: the list of the files to keep, or None to skip the whole group.
    """


    # The recommended file to keep.
    default = group[0]

    # no question needed: keep the recommended file
    if auto_keep or len(group) < 2:
        return [default]

    # show the candidates (i is the number shown to the user, path the candidate file)
    print("\nChoose which files to keep:")
    for i, path in enumerate(group, start=1):
        # The tag that marks the recommended file.
        marker = " [recommended]" if path == default else ""
        print(f"  {i}) {path}{marker}")

    # ask until a valid answer is given
    while True:
        try:
            # The answer of the user, without spaces and lowercase.
            choice = input(
                f"Choice [1-{len(group)}, e.g. 1,3 or 1-2, s to skip group, ENTER for 1]: "
            ).strip().lower()
        except EOFError:
            print("\nInput ended. Using recommended candidate.")
            return [default]

        # empty answer: recommended file
        if not choice:
            return [default]
        # skip the whole group
        if choice in {"s", "skip"}:
            return None

        # numeric answer: the file at that position
        try:
            # The positions chosen by the user, starting from 1 (a single number, a list or a range).
            selected = parse_group_selection(choice, len(group))
        except ValueError:
            print(f"Invalid choice. Enter numbers between 1 and {len(group)} (e.g. 1,3 or 1-2), or 's' to skip.")
            continue

        # keeping every file would leave nothing to move
        if len(selected) == len(group):
            print("You selected every file: there would be nothing to move. Use 's' to skip the group.")
            continue

        # the chosen files, in the order of the group
        return [group[i - 1] for i in sorted(selected)]


def display_group(index: int, group: list[Path], keep: list[Path] | None, copy_keep: bool) -> None:
    """
    Function that displays a group of duplicate files together with the action planned for each file.

    The actions are KEEP (with + COPY if the kept file is also copied), MOVE for the duplicates and SKIP for every
    file when the group is skipped.

    :param index: the number of the group, starting from 1.
    :param group: the group of identical files.
    :param keep: the files to keep, or None if the group is skipped.
    :param copy_keep: True if the kept file is also copied into the destination folder, False otherwise.
    """


    print(f"\n=== Group {index}: {len(group)} identical files ===")

    # show one line per file (path is the file being shown)
    for path in group:
        # The size of the file, formatted for the user.
        size = fmt_size(file_size(path))
        # The action planned for the file.
        if keep is None:
            action = "SKIP"
        elif path in keep:
            action = "KEEP"
            if copy_keep:
                action += " + COPY"
        else:
            action = "MOVE"
        print(f"  {action:<14} {size:>10}  {path}")


def build_plan(
    groups: list[list[Path]], auto_keep: bool, copy_keep: bool, only: set[int] | None = None
) -> tuple[list[tuple[list[Path], list[Path]]], int]:
    """
    Function that builds the deduplication plan from the groups of duplicates.

    Every group is displayed with the planned action. The skipped groups, either chosen by the user or not selected
    through only, are not included in the plan.

    :param groups: the groups of identical files found by the core.
    :param auto_keep: True to keep the recommended file of each group without asking, False to ask the user.
    :param copy_keep: True if the kept files are also copied into the destination folder, False otherwise.
    :param only: the numbers of the groups to process (starting from 1), or None to process all of them.
    :return: the tuple (plan as a list of (files to keep, list of duplicates), number of skipped groups).
    """


    # The list of (files to keep, duplicates to move), one item per processed group.
    plan = []
    # The number of skipped groups.
    skipped = 0

    # examine each group (index is the number of the group, group its files)
    for index, group in enumerate(groups, start=1):
        if only is not None and index not in only:
            # The files to keep in the group, or None if the group is skipped.
            keep = None  # not selected: skip without asking
        else:
            keep = choose_keep(group, auto_keep)
        display_group(index, group, keep, copy_keep)

        # skipped groups do not enter the plan
        if keep is None:
            skipped += 1
            continue
        plan.append((keep, [path for path in group if path not in keep]))

    return plan, skipped


def parse_group_selection(text: str, total: int) -> set[int]:
    """
    Function that converts a group selection such as "1,3,5-7" into the set of the selected group numbers.

    @warning Raises ValueError if a part is not a number or a range, or if it is outside the range 1-total.

    :param text: the selection, as comma-separated numbers or ranges.
    :param total: the total number of groups, the highest number allowed.
    :return: the set of the selected group numbers, e.g. {1, 3, 5, 6, 7}.
    """


    # The set of the selected group numbers.
    selected = set()

    # examine each comma-separated part (part is the number or range being processed)
    for part in text.split(","):
        part = part.strip()
        # skip the empty parts
        if not part:
            continue
        try:
            # a range gives its first and last number, a single number gives the same value twice
            if "-" in part:
                a, b = part.split("-", 1)
                # The first and the last group number of the part.
                lo, hi = int(a), int(b)
            else:
                lo = hi = int(part)
        except ValueError:
            raise ValueError(f"invalid group selection '{part}'") from None
        # reject empty, reversed or out of range selections
        if lo < 1 or hi < lo or hi > total:
            raise ValueError(f"group selection '{part}' out of range (1-{total})")
        selected.update(range(lo, hi + 1))

    return selected


def confirm_apply() -> bool:
    """
    Function that asks the user to confirm the move and copy operations.

    @note When the input ends (EOF) the operation is not confirmed.

    :return: True if the user answered "y" or "yes", False otherwise.
    """


    try:
        # The answer of the user, without spaces and lowercase.
        answer = input("\nConfirm operation? [y/N]: ").strip().lower()
    except EOFError:
        return False

    return answer in {"y", "yes"}


def run_undo(root: Path, dry_run: bool, yes: bool) -> int:
    """
    Function that undoes the last operation done in the folder, moving the duplicates back to their original place.

    A summary is shown first; with dry_run nothing is changed. The copies of the kept files are left in the destination
    folder.

    :param root: the starting folder, which contains the destination folder.
    :param dry_run: True to show the summary without modifying files.
    :param yes: True to restore the files without asking for the confirmation.
    :return: the exit code: 0 on success or when there is nothing to do, 1 if some files were skipped.
    """


    # What the undo would do, or None if there is nothing to undo.
    preview = undo.undo_preview(root)

    if preview is None:
        print("\nNothing to undo.")
        return 0

    # show the summary of the undo
    print("\n" + "=" * 65)
    print(" UNDO LAST OPERATION")
    print("=" * 65)
    print(f"Operation:                {preview.run_id}")
    print(f"Files to restore:         {preview.restorable}")
    if preview.missing:
        print(f"Not in destination:       {preview.missing}")
    if preview.blocked:
        print(f"Original place occupied:  {preview.blocked}")
    if preview.kept_copies:
        print(f"Copies left in place:     {preview.kept_copies}")

    if preview.restorable == 0:
        print("\nNothing can be restored.")
        return 0
    if dry_run:
        print("\n[dry-run] No changes made.")
        return 0
    if not yes and not confirm_apply():
        print("\nOperation cancelled by user.")
        return 0

    print("\nRestoring files...\n")
    # The number of files restored, of files skipped and the notes, in this order.
    restored, skipped, notes = undo.undo_last(root, progress=progress)

    print("\n\n" + "=" * 65)
    print(" UNDO COMPLETED")
    print("=" * 65)
    print(f"Files restored:           {restored}")
    print(f"Files skipped:            {skipped}")

    # show the details of the notes, if any
    if notes:
        print("\nDetails:")
        for note in notes:
            print(f"  [NOTE] {note}")

    return 1 if skipped else 0


def parse_extensions(ext_arg: str) -> set[str]:
    """
    Function that converts a comma-separated string of extensions into a normalized set.

    Each extension is stripped, lowercased and prefixed with a dot when missing; empty values are dropped.

    :param ext_arg: the comma-separated extensions, e.g. "jpg, .PNG".
    :return: the set of the normalized extensions, e.g. {".jpg", ".png"}.
    """


    # The set of normalized extensions.
    extensions = set()

    # clean each extension (item is the extension being processed)
    for item in ext_arg.split(","):
        item = item.strip().lower()
        # skip the empty values
        if not item:
            continue
        # add the leading dot if missing
        if not item.startswith("."):
            item = "." + item
        extensions.add(item)

    return extensions


def main() -> int:
    """
    Function that runs the command line tool: it parses the options, searches the duplicates, builds the plan and
    applies it.

    The flow is: search the duplicates, show the results, build the plan, stop if --dry-run, ask the confirmation
    (unless --yes) and apply the plan.

    @note The options are --dry-run, --no-copy-keep, --auto-keep, --yes, --filter, --exclude and --only-groups.

    @warning The kept files are copied into the destination folder, and the duplicates are moved there, so the files
    are modified unless --dry-run is used.

    :return: the exit code: 0 on success or when there is nothing to do, 1 if there were errors, 130 if the operation
        was cancelled or interrupted.
    """


    # The parser of the command line options.
    parser = argparse.ArgumentParser(
        description="Find and manage duplicate files using the unified core."
    )

    # define the command line options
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
    parser.add_argument(
        "--undo",
        action="store_true",
        help="Undo the last operation: move the duplicates back to their original place "
             "(can be used with --dry-run and --yes)",
    )

    # The parsed command line options.
    args = parser.parse_args()
    # The absolute path of the starting folder.
    root = args.folder.expanduser().resolve()

    # the starting folder must exist
    if not root.is_dir():
        parser.error(f"'{root}' is not a valid directory.")

    # undo the last operation instead of searching
    if args.undo:
        try:
            return run_undo(root, args.dry_run, args.yes)
        except core.Cancelled:
            print("\nOperation cancelled.")
            return 130
        except KeyboardInterrupt:
            print("\n\nOperation interrupted by user.")
            return 130

    # The set of extensions to search, or None for all the files.
    extensions = None

    # Resolution of filters consistent with core specifications
    if args.filter:
        # The filter without spaces and lowercase.
        filter_lower = args.filter.strip().lower()
        if filter_lower in FILTER_PRESETS:
            extensions = FILTER_PRESETS[filter_lower]
        else:
            extensions = parse_extensions(args.filter)
            if not extensions:
                parser.error("The specified filter does not contain valid extensions.")

    # The folders to exclude, without the empty values.
    excluded_folders = [item.strip() for item in args.exclude if item.strip()]

    # True if the kept files are also copied into the destination folder.
    copy_keep = not args.no_copy_keep
    # The destination folder of the duplicates.
    ignore_dir = root / core.IGNORE_DIR_NAME


    # show the configuration of the run
    print("=" * 65)
    print(" DUPESWEEPER CLI - Duplicate file search")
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
        # The groups of identical files found.
        groups = core.find_duplicates(
            root,
            progress=progress,
            extensions=extensions,
            excluded_folders=excluded_folders,
        )
        print("\n")

        # nothing to do without duplicates
        if not groups:
            print("No duplicate files found.")
            return 0

        # The numbers of the groups to process, or None for all of them.
        only = None
        # read the group selection, if given
        if args.only_groups:
            try:
                only = parse_group_selection(args.only_groups, len(groups))
            except ValueError as error:
                parser.error(str(error))

        # The number of groups of identical files.
        n_groups = len(groups)
        # The number of duplicate files, i.e. every file except one per group.
        n_duplicates = sum(len(group) - 1 for group in groups)
        # The space that can be recovered, in bytes.
        saved = sum(file_size(group[0]) * (len(group) - 1) for group in groups)

        # show the results of the search
        print("=" * 65)
        print(" RESULTS")
        print("=" * 65)
        print(f"Groups identified:        {n_groups}")
        print(f"Duplicate files:          {n_duplicates}")
        print(f"Recoverable space:        {fmt_size(saved)}")

        # 2. Plan construction
        print("\nPreparing deduplication plan...")
        # The plan to apply and the number of skipped groups, in this order.
        plan, n_skipped = build_plan(
            groups,
            auto_keep=args.auto_keep,
            copy_keep=copy_keep,
            only=only,
        )

        # nothing to do if every group was skipped
        if not plan:
            print("\nNo groups selected: nothing to do.")
            return 0

        # The number of files to copy.
        total_copy = sum(len(keeps) for keeps, _ in plan) if copy_keep else 0
        # The number of files to move.
        total_move = sum(len(dups) for _, dups in plan)

        # show the summary of the operation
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
        # The number of moved files, of copied files and the error messages, in this order.
        moved, copied, errors = core.apply_plan(
            root,
            plan,
            copy_keep=copy_keep,
            progress=progress,
        )

        # show the outcome of the operation
        print("\n\n" + "=" * 65)
        print(" OPERATION COMPLETED")
        print("=" * 65)
        print(f"Files moved:              {moved}")
        print(f"Files copied:             {copied}")
        print(f"Errors:                   {len(errors)}")

        # show the details of the errors, if any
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