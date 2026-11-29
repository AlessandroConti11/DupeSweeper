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

- The **core** finds the duplicate files and applies the chosen actions. It knows
  nothing about windows or terminals: it receives its inputs as arguments and
  reports the progress through callbacks.
- The **CLI** and the **GUI** are two independent front ends that use the same
  core. Neither of them imports the other.
- The code that both front ends need (constants, helpers) lives in small modules
  that depend on nothing else.


## Module map

```
src/
├── dupe_sweeper_core.py        core: search and apply
├── dupe_sweeper_constants.py   shared constants
├── dupe_sweeper_utils.py       shared helpers (fmt_size, file_size)
├── CLI/
│   └── dupe_sweeper_cli.py     command line interface
└── GUI/
    ├── dupe_sweeper_gui.py              main window (class App)
    ├── dupe_sweeper_i18n.py             translations (gettext)
    ├── dupe_sweeper_paths.py            where to find the resources (locale, assets)
    ├── dupe_sweeper_theme.py            colors and themes
    ├── dupe_sweeper_settings.py         load and save the settings
    ├── dupe_sweeper_previews.py         previews of the files
    ├── dupe_sweeper_settings_dialog.py  the Settings window
    ├── dupe_sweeper_preview_panel.py    mixin: preview panel of the main window
    ├── dupe_sweeper_results.py          mixin: results list, keep and skip
    └── dupe_sweeper_appearance.py       mixin: theme and text size
```

| Module | Responsibility |
|---|---|
| `dupe_sweeper_core` | Search for duplicates, apply the plan (move or copy), cancellation |
| `dupe_sweeper_constants` | Constants shared by the core and the front ends |
| `dupe_sweeper_utils` | Small functions with no dependencies, used by CLI and GUI |
| `dupe_sweeper_paths` | The base folders of the resources, both from the source and from a packaged program |
| `dupe_sweeper_cli` | Arguments, questions in the terminal, output |
| `dupe_sweeper_gui` | The `App` window: builds the interface and starts the worker |
| `dupe_sweeper_i18n` | Language catalogs, translation functions, language detection |
| `dupe_sweeper_theme` | The palettes of the themes |
| `dupe_sweeper_settings` | Read and write the settings file |
| `dupe_sweeper_previews` | Create the previews of images and files |
| `dupe_sweeper_settings_dialog` | The Settings window |
| `dupe_sweeper_preview_panel`, `_results`, `_appearance` | Parts of `App`, split into mixins to keep the main file readable |

> The exact position of some small modules (`paths`, `theme`, `settings`) may
> differ in your copy: what matters is the dependency order in the next section.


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
    plan: Sequence[tuple[Path, list[Path]]],
    copy_keep: bool = True,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    ignore_dir_name: str = IGNORE_DIR_NAME,
) -> tuple[int, int, list[str]]:
```

`plan` is a sequence of `(file to keep, [duplicates])`. The duplicates are moved
to a folder inside `root` and, if `copy_keep` is true, the kept file is copied
there too. It returns `(moved, copied, errors)`: the counters and the list of the
messages of the operations that failed. An error on one file does not stop the
others.

### Progress and cancellation

Both functions receive two optional callbacks:

- `progress(phase, done, total)`: called while working (the GUI uses it for the
  progress bar).
- `cancel()`: returns true when the user asked to stop. The core checks it with
  `_check`, which raises the exception `Cancelled`. The caller catches it.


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
| `App` | Creating the widgets, the menus, the bindings; starting the search and the apply in a worker thread; handling the messages from the thread |
| `ResultsMixin` | The list of the groups, choosing the file to keep, **skipping a group**, the summary text, the state of the buttons |
| `PreviewPanelMixin` | The panel with the preview of the selected file |
| `AppearanceMixin` | Applying the theme and the text size to the widgets |
| `SettingsDialog` | The Settings window; it applies the new settings through `App.apply_settings` |

Notes:

- **Threads.** The search and the apply run in a worker thread so the window does
  not freeze. The worker never touches the widgets: it sends messages that the
  main thread reads and applies.
- **Groups.** Each group is a dictionary with the keys `paths`, `keep` (the file
  to keep) and `skip` (true if the group must be left untouched). Skipped groups
  are ignored by the apply and stay in the list afterwards.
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


## Settings

The settings are handled by `dupe_sweeper_settings`:

- `load_settings()` reads the file and returns the settings, filling the missing
  values with the defaults.
- `save_settings(...)` writes the file and returns `None` on success or a
  message with the error. `App._persist_state` returns that message,
  `App.apply_settings` passes it on and `SettingsDialog._save` shows it in a
  warning if it is not `None`.

Adding a new setting means: a default value, reading and writing it in the
settings module, a widget in the Settings window (in the matching
`_build_..._section`), and applying it in `App.apply_settings`.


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
2. A virtual environment and the dependencies:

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
