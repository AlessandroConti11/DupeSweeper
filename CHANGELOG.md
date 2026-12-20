# Changelog

All the notable changes to DupeSweeper are listed in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).


## [Unreleased]


## [1.4.0] - 2026-12-20

### Added

- The images turned by 90, 180 or 270 degrees are always found in the search
  of the similar images (the ones turned by 180 degrees were missing in 1.3.0).
- Mirrored images (flipped left to right or top to bottom, and the two diagonal
  reflections, also when resized) are found too when the new option "Also find
  mirrored images" is on in the Settings. It is off by default because it makes
  the comparison slower.

### Changed

- The cache of the similar images keeps more data for each image (about 110 MB
  every 100,000 images instead of about 31 MB), so the images are read again
  once after the update.
- When the criteria that choose the image to keep, or the option of the mirrored
  images, are changed in the Settings, the groups already shown are made again
  at once, without reading the files, and the choices already made are kept in
  the groups that did not change.
- The settings file has a new key (`find_mirrored`); an existing file is still
  valid and the missing key takes its default value.

### Known limitations

- Cropped images are not recognized as similar.
- The command line version does not search for similar images yet.


## [1.3.0] - 2026-12-20

### Added

- Search for similar images, in the GUI: choose "Similar images" in the new
  "Search for" row to find pictures that look the same even if they are not
  identical (resized, recompressed, saved in another format, slightly
  brightened, turned by 90 degrees). All the image formats are supported (for
  GIF and ICO only the first frame is compared) and the file types filter is
  hidden, because every image format is searched.
- Similarity threshold, in bits out of 256, with three presets ("Almost
  identical", "Similar", "Wide") and a slider. Moving it makes the groups again
  at once, without reading the files again, and the choices already made are
  kept in the groups that did not change.
- Every group of similar images is made of images that are close to its first
  one and to all the others, so a chain of slightly different images does not
  end up in a single group. The GUI shows the resolution of each image and its
  distance from the first one.
- Order of the criteria that choose the image to keep (resolution, metadata,
  weight, oldest), in the new "Similar images" section of the Settings. The
  weight is compared only between files of the same format.
- Cache of the images already examined, in a single file next to the settings
  file, so that a second search in the same folder is much faster. It is
  updated when files change or disappear and it can be emptied from the
  Settings.
- Images that cannot be compared (too small, flat or unreadable) are counted
  and reported in the status line.
- The search of similar images needs the Pillow library; without it the mode is
  disabled and the rest of the program works as before.

### Changed

- In a group of identical images the file proposed to keep is now the oldest
  one (the shortest path decides between files with the same date), instead of
  the one with the shortest path. The other groups are not changed.
- The recoverable space shown in the summary is the sum of the sizes of the files
  that will be moved, since in a group of similar images the files can have
  different sizes.
- The settings file has three new keys (`keep_criteria`, `similar_threshold`,
  `last_search_mode`); an existing file is still valid and the missing keys take
  their default value.

### Known limitations

- Cropped images are not recognized as similar.
- The command line version does not search for similar images yet.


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
[1.4.0]: https://github.com/AlessandroConti11/DupeSweeper/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/AlessandroConti11/DupeSweeper/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/AlessandroConti11/DupeSweeper/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/AlessandroConti11/DupeSweeper/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/AlessandroConti11/DupeSweeper/releases/tag/v1.0.0
