# Changelog

All the notable changes to DupeSweeper are listed in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).


## [Unreleased]


## [1.2.0] - 2026-12-18

### Added

- Undo of the last operation: every run writes a journal in the destination folder
  (`.ignore/.journal`) and the new button "Undo last operation" in the GUI, or
  `--undo` in the CLI (also with `--dry-run` and `--yes`), moves the duplicates back
  to their original place. A file is never overwritten: if its original place is
  occupied, or it is no longer in the destination folder, it is skipped and the
  reason is shown. The copies of the kept files are left in the destination folder.

### Fixed

- In the GUI, choosing a file in a group where keeping it would keep every file
  (for example a group of two files) now makes it the only file kept, instead of
  being refused.


## [1.1.0] - 2026-12-18

### Added

- Possibility to keep more than one file in each group of duplicates. In the GUI,
  double-clicking a file (or using the preview button) keeps or unkeeps it; in the
  CLI, the choice accepts several files, e.g. `1,3` or `1-2`. All the kept files
  are copied to the destination folder when the copy option is active.

### Changed

- A group must keep at least one file and move at least one file: keeping every
  file of a group is refused, use "skip" to leave it untouched.
- The summary in the GUI and in the CLI counts the files that will actually be
  moved, according to the files kept in each group.
- `apply_plan` in the core now takes `(files to keep, duplicates)` tuples instead
  of `(file to keep, duplicates)`.
- Updated hint and button text in the GUI, and the Italian translation.


## [1.0.0] - 2026-11-29

First public release.

### Added

- Search for duplicate files by content, in three steps (size, first 64 KB, full
  SHA-256 hash) to avoid reading every file completely.
- Filters for the search: file types, excluded folders and names, hidden files.
- Graphical interface (Tkinter) with the list of the groups of duplicates, the
  preview of the selected file, a progress bar and a cancel button.
- Choice of the file to keep in each group of duplicates.
- Option to skip a group of duplicates, to leave it untouched (in the GUI and in
  the CLI, where the answer `s` or `skip` skips a group).
- Option `--only-groups` in the CLI to process only some groups.
- Duplicates moved to a folder instead of being deleted, with the option to copy
  the kept file there too.
- Settings window (the Enter key saves and closes it), with themes and text size.
- Translation of the GUI with gettext, in Italian and English, with the language
  detected from the system and selectable in the Settings. New languages can be
  added with no programming (see `locale/README.md`).
- Window and application icon (`.ico` on Windows, `.png` on Linux).
- Windows installer (Inno Setup), with the wizard in many languages.
- Linux packages: `.deb` package and AppImage.
- Documentation: README files for the project, the source code, the
  translations, the packaging, the assets, and a contributing guide.


[Unreleased]: https://github.com/AlessandroConti11/DupeSweeper/compare/v1.0.0...HEAD
[1.2.0]: https://github.com/AlessandroConti11/DupeSweeper/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/AlessandroConti11/DupeSweeper/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/AlessandroConti11/DupeSweeper/releases/tag/v1.0.0
