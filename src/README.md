# DupeSweeper source code

This document is for developers. It explains how the code is organized, how the modules depend on each other, and the rules to follow when changing it.

For the user documentation see the [README of the project](../README.md); for translations see [locale/README.md](../locale/README.md); for the packaging see [packaging/README.md](../packaging/README.md).


## Architecture overview

DupeSweeper is made of three layers:

```
   GUI (Tkinter)         CLI (terminal)
        \                   /
         \                 /
          core  (no user interface)
```

- The **core** finds the duplicate files, applies the chosen actions and undoes
  them. It knows nothing about windows or terminals: it receives its inputs as
  arguments and reports the progress through callbacks. It also contains the
  search of the similar images, which needs Pillow, but only in its own modules:
  the plain core works without it.
- The **CLI** and the **GUI** are two independent front ends that use the same
  core. Neither of them imports the other. The search of the similar images is
  used by the GUI only.
- The code that both front ends need (constants, helpers) lives in small modules
  that depend on nothing else.


## Module map

```
src/
├── dupe_sweeper_core.py        core: search and apply
├── dupe_sweeper_cache.py       cache of the fingerprints of the images
├── dupe_sweeper_constants.py   shared constants
├── dupe_sweeper_criteria.py    criteria that choose the file to keep
├── dupe_sweeper_journal.py     journal of the operations, written by apply
├── dupe_sweeper_similarity.py  search of the similar images
├── dupe_sweeper_undo.py        undo of the last operation
├── dupe_sweeper_utils.py       shared helpers (fmt_size, file_size)
├── CLI/
│   └── dupe_sweeper_cli.py     command line interface
└── GUI/
    ├── dupe_sweeper_gui.py              main window (class App)
    └── dupe_sweeper_appearance.py       mixin: theme and text size
    ├── dupe_sweeper_i18n.py             translations (gettext)
    ├── dupe_sweeper_paths.py            where to find the resources (locale, assets)
    ├── dupe_sweeper_previews.py         previews of the files
    ├── dupe_sweeper_preview_panel.py    mixin: preview panel of the main window
    ├── dupe_sweeper_results.py          mixin: results list, keep and skip
    ├── dupe_sweeper_settings.py         load and save the settings
    ├── dupe_sweeper_settings_dialog.py  the Settings window
    ├── dupe_sweeper_theme.py            colors and themes
```

| Module | Responsibility |
|---|---|
| `dupe_sweeper_core` | Search for identical files, apply the plan (move or copy), cancellation |
| `dupe_sweeper_journal` | Write the journal of an operation, read it back |
| `dupe_sweeper_undo` | Preview and run the undo of the last operation |
| `dupe_sweeper_criteria` | The order of the criteria (resolution, metadata, weight, oldest) that choose the file to keep |
| `dupe_sweeper_similarity` | Fingerprints of the images, groups of similar images, regrouping with another threshold, choices carried over |
| `dupe_sweeper_cache` | SQLite file with the fingerprints already computed |
| `dupe_sweeper_constants` | Constants shared by the core and the front ends |
| `dupe_sweeper_utils` | Small functions with no dependencies, used by CLI and GUI |
| `dupe_sweeper_paths` | The base folders of the resources, both from the source and from a packaged program |
| `dupe_sweeper_cli` | Arguments, questions in the terminal, output |
| `dupe_sweeper_gui` | The `App` window: builds the interface and starts the worker |
| `dupe_sweeper_i18n` | Language catalogs, translation functions, language detection |
| `dupe_sweeper_theme` | The palettes of the themes |
| `dupe_sweeper_settings` | Read and write the settings file, path of the cache file |
| `dupe_sweeper_previews` | Create the previews of images and files |
| `dupe_sweeper_settings_dialog` | The Settings window |
| `dupe_sweeper_preview_panel`, `_results`, `_appearance` | Parts of `App`, split into mixins to keep the main file readable |

> The exact position of some small modules (`paths`, `theme`, `settings`) may
> differ in your copy: what matters is the dependency order in the next section.


## Dependency order

A module may import only the ones that come before it. Imports that go the other
way would make a cycle.

```
dupe_sweeper_constants, dupe_sweeper_utils        (depend on nothing)
        |
dupe_sweeper_journal
        |
dupe_sweeper_core  <------ dupe_sweeper_undo      (core: journal; undo: journal, core)
        |
dupe_sweeper_criteria                             (core, constants)
        |
dupe_sweeper_similarity                           (core, criteria, constants)
        |
dupe_sweeper_cache                                (similarity)
        |
GUI modules                                       (all of the above)
```

Two details are easy to break:

- `dupe_sweeper_cache` imports `dupe_sweeper_similarity` (it saves its
  `Fingerprint`), so `dupe_sweeper_similarity` imports the cache **only inside
  `find_similar_images`** (and under `TYPE_CHECKING` for the annotations).
- The cache module receives the path of its file as an argument and does not know
  the settings. The path is chosen by `similar_cache_path()` in
  `dupe_sweeper_settings`.


## Core (`dupe_sweeper_core`)

### Searching: `find_duplicates`

```python
def find_duplicates(
    root: Path | str,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    extensions: Iterable[str] | None = None,
    excluded_folders: Iterable[str] | None = None,
    ignore_hidden: bool = False,
    ignore_dir_name: str = IGNORE_DIR_NAME,
) -> list[list[Path]]:
```

It returns the groups of identical files. To avoid reading every file completely,
it works in three stages, each one discarding the files that cannot be
duplicates:

1. **Size:** files with a different size cannot be identical (`_list_files`).
2. **Head:** for the sizes above a threshold, the first 64 KB are hashed to
   discard most of the large files (`_discard_by_head`).
3. **Full hash:** the survivors are compared with SHA-256 (`_group_by_hash`).

The filters (extensions, excluded folders and names, hidden files, the folder
with the name `ignore_dir_name`) are applied while listing the files. A folder
that contains a file named `ignore_dir_name` is skipped.

### Applying: `apply_plan`

```python
def apply_plan(
    root: Path | str,
    plan: Sequence[tuple[Sequence[Path], list[Path]]],
    copy_keep: bool = True,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    ignore_dir_name: str = IGNORE_DIR_NAME,
) -> tuple[int, int, list[str]]:
```

`plan` is a sequence of `([files to keep], [duplicates])`: a group can keep more
than one file. The duplicates are moved to a folder inside `root` and, if
`copy_keep` is true, the kept files are copied there too. It returns
`(moved, copied, errors)`: the counters and the list of the messages of the
operations that failed. An error on one file does not stop the others.

### Journal and undo

Every call to `apply_plan` writes a journal, a text file in the JSON Lines format,
in `<destination folder>/.journal/run-<timestamp>.jsonl`: one line with the header
of the run, then one line for every `move`, `copy` and (written by the undo)
`restore`. The module `dupe_sweeper_journal` writes and reads it.

If the journal cannot be written, `apply_plan` goes on and adds a warning to the
errors it returns: the user loses the undo of that run, not the operation.

`dupe_sweeper_undo` works on the **last run only**:

- `undo_preview(root, ignore_dir_name)` says what the undo would do (how many
  files can be restored, how many are missing or blocked), or `None` if there is
  nothing to undo. It reads the disk, and the GUI calls it when the button is
  clicked, not before.
- `undo_last(root, progress, cancel, ignore_dir_name)` moves the files back, in
  the reverse order, and returns `(restored, skipped, notes)`.

Rules of the undo: it never overwrites a file, it skips a file that is not in the
destination folder any more or whose original place is occupied (and tells it in
the notes), and it leaves in the destination folder the copies of the kept files.

### Progress and cancellation

Every long function receives two optional callbacks:

- `progress(phase, done, total)`: called while working (the GUI uses it for the
  progress bar). The phases are `"scan"`, `"hash"`, `"fingerprint"`, `"group"`,
  `"apply"` and `"undo"`.
- `cancel()`: returns true when the user asked to stop. The code checks it with
  `_check`, which raises the exception `Cancelled`. The caller catches it.


## Similar images

The search is in `dupe_sweeper_similarity` and works in four steps. The first
three are done once for a folder; the last one can be repeated at will.

1. **Scan.** `find_similar_images` lists the images (all the formats that Pillow
   can open, with the same filters of the search of the identical files).
2. **Fingerprints.** `compute_fingerprints` reads every image once, in a pool of
   threads, and builds a `Fingerprint`: the size after the EXIF rotation, a
   horizontal and a vertical 256-bit difference hash, a 4 x 4 color signature, the
   same data (`variants`) for the image turned by 90 and by 180 degrees and for its
   four reflections, whether it has EXIF data, and when it was taken. Images that
   are too small, flat or unreadable are not compared: they are counted in
   `SimilarResult.skipped`, by reason.
3. **Cache.** If a cache file is given, the fingerprints already known (same path,
   modification time, size and `FINGERPRINT_VERSION`) are not computed again, and
   the entries of the files that disappeared are removed.
4. **Groups.** `group_with_criteria` builds the groups from the fingerprints, with
   no access to the files.

The result is a `SimilarResult`; its method `regroup(threshold, criteria,
mirrors, ...)` makes the groups again with other parameters **without reading any
file**: the slider of the GUI relies on it.

```python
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
```

### How the groups are made

- The **threshold** is the maximum distance in bits, from `THRESHOLD_MIN` to
  `THRESHOLD_MAX`, out of `HASH_BITS` (256). The distance of two images is the
  larger of the distances of their two hashes; the color signature must also be
  close. `PRESETS` holds the three presets used by the GUI.
- To compare the images quickly, only the ones with a similar aspect ratio (and
  the inverse one, because of the turned images) are examined, using a sorted list
  and a binary search. The first hash is checked before the other data.
- The groups are **greedy and not chained**: an image enters a group only if it is
  similar to the first image of the group (the reference) **and** to every other
  member. A chain of images that change a little each time does not end in one
  group.
- The images turned by 90, 180 or 270 degrees are always compared. The mirrored
  ones only with `mirrors=True`, because it makes the comparison slower. Each
  reflection is its own inverse, so one direction of comparison is enough; 270
  degrees is the other image turned by 90.
- The first image of a group is the one that the criteria prefer (see below), and
  `SimilarGroup.distances` holds the distance of each image from it.
- **Cropped images are not recognized.** The difference hash depends on the whole
  frame: a crop of even 2% moves the content and changes most of the bits.

### Changing the fingerprint

`FINGERPRINT_VERSION` (and the schema of the cache, `SCHEMA_VERSION`) must be
**increased whenever the fingerprint changes**: a new hash, another size of the
grid, another way to reduce the image, a new variant. The cache then ignores the
old entries. Forgetting it makes the program compare data that were computed in
different ways.

### Cache (`dupe_sweeper_cache`)

A single SQLite file, next to the settings file. It never raises an exception: if
it cannot be opened or written, it disables itself and the search goes on without
it. The key is the path, with the modification time, the size and the version of
the fingerprint. The writes are grouped in batches and `flush()` is called also
when the search is cancelled, so the work done is not lost. `clear_cache` and
`cache_size` are used by the Settings window.

### Choosing the file to keep (`dupe_sweeper_criteria`)

The user orders four criteria (`CRITERIA_KEYS`): resolution, metadata, weight and
oldest; the first one decides and the next ones break the ties, with the path as
the last. The weight is compared only when all the files of the group have the
same format (a JPEG and a PNG of the same picture have very different sizes for
reasons that have nothing to do with quality), so the order is decided for each
group after the grouping. The date used by "oldest" is the one in the EXIF data, or
the older between the modification and the creation time of the file.

`order_exact_groups` applies the criteria also to the groups of **identical**
images found by `find_duplicates`; there only the date counts, because the other
criteria are equal.

### Choices carried over (`carry_over_choices`)

When the threshold changes, the groups change. `carry_over_choices(previous,
groups)` gives back the new groups in the format of the window and keeps the choices
(`keeps` and `skip`) that the user made, in the groups that still have **exactly the
same files**. The groups the user did not touch take the new proposal. It also
returns how many choices of the user were lost, so that the window can say it.


## GUI (modules and mixins)

The GUI is a Tkinter application. The window is the class `App`
(`dupe_sweeper_gui.py`), which is built from a few mixins so that no file is too
long:

```python
class App(AppearanceMixin, PreviewPanelMixin, ResultsMixin, tk.Tk):
    ...
```

(The exact list of bases is the one in the source.)

| Part | What it contains |
|---|---|
| `App` | Creating the widgets, the menus, the bindings; the search mode, the threshold and the slider; starting the search, the apply and the undo in a worker thread; handling the messages from the thread |
| `ResultsMixin` | The list of the groups (identical files and similar images), adding and removing the files to keep, **skipping a group**, the summary text, the state of the buttons |
| `PreviewPanelMixin` | The panel with the preview of the selected file |
| `AppearanceMixin` | Applying the theme and the text size to the widgets, refreshing the texts after a change of language |
| `SettingsDialog` | The Settings window; it applies the new settings through `App.apply_settings` |

Notes:

- **Threads.** The search, the apply, the undo and the regrouping run in a worker
  thread (`_start_worker(kind, fn)`) so the window does not freeze. The worker
  never touches the widgets: it sends messages that the main thread reads in
  `_handle(kind, data)`. The kinds are `scan`, `similar`, `regroup`, `apply`,
  `undo`, `cancelled` and `error`.
- **Modes.** The window searches for identical files or for similar images
  (`mode_var`). In the second mode the filter of the file types is hidden, the
  similarity row (presets and slider) is shown, and the tree has two more columns,
  resolution and distance.
- **Groups.** Each group is a dictionary with the keys `paths`, `keeps` (the set of
  the files to keep) and `skip` (true if the group must be left untouched). A group
  keeps at least one file and moves at least one. The groups of similar images also
  have `distances` and `resolutions`, one item for each file. Skipped groups are
  ignored by the apply and stay in the list afterwards.
- **Slider.** While it moves, only the text changes; 300 ms after it stops,
  `_regroup` calls `SimilarResult.regroup` in the worker, and the result is shown
  with `carry_over_choices`. `_search_options` returns the options that decide the
  groups (threshold, mirrored images, criteria): if they change, also from the
  Settings, the groups are made again. After an apply the result of the search is
  dropped, because the files were moved: a new search is needed (it is fast with
  the cache).
- **Themes.** The colors come from the palettes in the theme module; a new
  color is added to every palette.
- **Previews.** They are created on request and kept out of the main window code.


## CLI

`src/CLI/dupe_sweeper_cli.py` is a command line front end for the same core. It
asks, for each group of duplicates, which file to keep, and then applies the plan.

- The answer `s` (or `skip`) leaves a group untouched: `choose_keep` returns
  `None` for it.
- `build_plan(groups, auto_keep, copy_keep, only=None)` builds the plan and
  returns it together with the skipped groups.
- With `--only-groups` only the chosen groups are processed
  (`parse_group_selection` reads the list of numbers).
- The CLI is **English only**: it does not use gettext.
- It does not search for similar images and does not undo yet.


## Settings

The settings are handled by `dupe_sweeper_settings`:

- `load_settings()` reads the file and returns the settings, filling the missing
  values with the defaults. A value of the wrong type falls back to the default;
  the list of the criteria is cleaned (`normalize_criteria`), the threshold is
  limited to its range and an unknown search mode becomes `"exact"`.
- `save_settings(...)` writes the file and returns `None` on success or a
  message with the error. `App._persist_state` returns that message,
  `App.apply_settings` passes it on and `SettingsDialog._save` shows it in a
  warning if it is not `None`.
- `similar_cache_path()` gives the path of the cache file, in the folder of the
  settings file.

The settings of the similar images are `keep_criteria` (the order of the
criteria), `find_mirrored`, `similar_threshold` and `last_search_mode`. The last
two are set by the main window, not by the Settings window.

Adding a new setting means: a default value, reading and writing it in the
settings module (with a check of its value if only some values are valid), a
widget in the Settings window (in the matching `_build_..._section`, and in
`_restore_defaults` and `_save`), and applying it in `App.apply_settings`. A
setting that is a list needs a copy in `load_settings`, so the default is not
shared.


## Internationalization in the code

Only the GUI is translated, with `gettext` (see
[locale/README.md](../locale/README.md) for the work of the translators).

All the translation functions are in `dupe_sweeper_i18n`:

| Function | Use |
|---|---|
| `_("text")` | Translate a text |
| `ngettext("one", "many", n)` | Texts with a plural |
| `pgettext("context", "text")` | The same word with different meanings |
| `N_("text")` | Mark a text to be extracted but translate it later (for texts defined at the top of a module, before the language is chosen) |

Rules:

- **The texts in the code are in English.** They are the `msgid` of the catalogs.
  English needs no catalog.
- **Import the functions, not the module variable.** The active language is stored
  in a variable of `dupe_sweeper_i18n` that changes when the user switches
  language: use `from dupe_sweeper_i18n import _, ngettext`, never a copy of the
  internal variable.
- **Never join pieces of text.** Use one text with placeholders
  (`_("Moved {n} files.").format(n=n)`), so the translators can change the word
  order.
- **Add a comment for the translators** when the meaning is not obvious, on the
  line before the text: `# TRANSLATORS: ...`.
- **Text defined at module level** (so before the language is set) is marked with
  `N_()` and translated with `_()` when it is shown.
- **Texts that the window shows again** after a change of language are set in
  `AppearanceMixin._refresh_texts`: a new widget with a text must be added there
  too. A text used in two places (the hint, the text of a button) comes from one
  method, so the two cannot differ.
- The list of the languages (`available_languages`) is built from the catalogs
  found in the `locale` folders: the one bundled in the program and the one next
  to the executable, which has the priority.
- When a text of the GUI is added or changed, update the catalogs as explained in
  [locale/README.md](../locale/README.md#updating-an-existing-translation).
  A new source file with translatable texts must be added to
  `locale/babel.cfg`.


## Development environment

1. Python 3.10 or newer, with Tkinter (on Debian/Ubuntu: `sudo apt install
   python3-tk`).
2. A virtual environment and the dependencies (Pillow is needed for the previews
   and the search of the similar images):

   ```
   python3 -m venv .venv
   source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   pip install -r requirements-dev.txt
   ```

3. Compile the translations, see
   [locale/README.md](../locale/README.md#compiling-the-mo-files).
4. Run from the root of the project:

   ```
   python3 src/GUI/dupe_sweeper_gui.py     # graphical interface
   python3 src/CLI/dupe_sweeper_cli.py     # command line
   ```

Style of the code: every function has type annotations and a docstring in the
format `Function that ...` with `:param:` and `:return:`; every variable has a
comment `# The ...` above it. Messages of the commits follow Conventional Commits
(`feat:`, `fix:`, `docs:`, `refactor:`, ...).
