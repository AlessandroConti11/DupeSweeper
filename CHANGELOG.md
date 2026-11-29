# Changelog

All the notable changes to DupeSweeper are listed in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).


## [Unreleased]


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
[1.0.0]: https://github.com/AlessandroConti11/DupeSweeper/releases/tag/v1.0.0
