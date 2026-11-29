# DupeSweeper

**Find duplicate files and clean them up safely.**

![Version](https://img.shields.io/github/v/release/AlessandroConti11/DupeSweeper?cacheSeconds=60)
![License](https://img.shields.io/github/license/AlessandroConti11/DupeSweeper?cacheSeconds=60)
![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20Linux-blue)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

<p align="center">
  <img src="assets/screenshot.png" alt="DupeSweeper main window" width="800">
</p>


## What is DupeSweeper

DupeSweeper scans a folder, finds the files that are exactly the same, and lets
you decide which copy to keep. The duplicates are moved away, not deleted, so you
can always check them before getting rid of them for good.

It comes in two versions that share the same engine: a **graphical interface** for
everyday use and a **command line** version for the terminal.


## Features

- Finds duplicates by **content**, not by name: two files are duplicates only if
  they are really identical.
- Fast on large folders: it reads the whole file only when it is needed.
- **Filters**: search only some file types, exclude folders, ignore hidden files.
- **Preview** of the selected file in the graphical interface.
- You choose **which file to keep** in each group of duplicates, and you can
  **skip a group** to leave it untouched.
- Duplicates are **moved to a folder**, optionally copying there the file you keep,
  so nothing is lost by mistake.
- Progress bar and a **cancel** button for long operations.
- Customizable appearance: themes and text size.
- Translated interface (see [Supported languages](#supported-languages)).
- Command line version, with the same engine, for the terminal and for scripts.


## Download and installation

Ready-to-use packages are in the Releases page. No Python is needed. The changes of each version are listed in [CHANGELOG](CHANGELOG.md).


### Windows (installer)

1. Download `DupeSweeper-Setup-<version>.exe` from the latest release.
2. Run it and follow the wizard. Administrator rights are not required: if you
   do not have them, the program is installed for your user only.
3. Start DupeSweeper from the Start menu.

To update, run the new installer over the old one: it replaces the installed
version. To remove the program use **Settings → Apps**.

> Windows SmartScreen may warn about an unknown publisher, because the installer is
> not digitally signed. Click **More info → Run anyway**.

### Linux (.deb, AppImage)

**`.deb` package** (Debian, Ubuntu and derivatives): it adds DupeSweeper to the
applications menu with its icon.

```
sudo apt install ./dupesweeper_<version>_amd64.deb
```

To remove it: `sudo apt remove dupesweeper`.

**AppImage** (any distribution): a single file, nothing is installed.

```
chmod +x DupeSweeper-<version>-x86_64.AppImage
./DupeSweeper-<version>-x86_64.AppImage
```

If it does not start, install FUSE 2 (`sudo apt install libfuse2`; on Ubuntu 24.04
the package is `libfuse2t64`). To have it in the applications menu use
[AppImageLauncher](https://github.com/TheAssassin/AppImageLauncher) or the `.deb`.

### From source

Requirements: Python 3.10 or newer with Tkinter (on Debian/Ubuntu: `sudo apt
install python3-tk`).

```
git clone https://github.com/AlessandroConti11/DupeSweeper.git
cd DupeSweeper
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python3 -m babel.messages.frontend compile -d locale -D dupe_sweeper
```

The last command compiles the translations; without it the program starts only in
English.


## Quick start (GUI)

```
python3 src/GUI/dupe_sweeper_gui.py
```

(or open DupeSweeper from the menu if you installed it).

1. Choose the folder to scan.
2. Start the search and wait: you can cancel it at any time.
3. For each group of duplicates, check the preview and choose the file to keep.
   Skip the groups you want to leave as they are.
4. Apply: the duplicates are moved to the destination folder.


## Command line (CLI)

```
python3 src/CLI/dupe_sweeper_cli.py <folder>
```

For each group of duplicates the program asks which file to keep; answering `s`
(or `skip`) leaves the group untouched. With `--only-groups` only the groups you
list are processed.

All the options, with their description, are shown by:

```
python3 src/CLI/dupe_sweeper_cli.py --help
```

The command line version is in English only.


## How it works

To avoid reading every file completely, the search discards the files that cannot
be duplicates in three steps:

1. **Size:** files with a different size cannot be identical.
2. **Beginning of the file:** for large files only the first 64 KB are compared.
3. **Full hash:** the remaining files are compared by their SHA-256 hash.

Only files that pass all the steps are reported as duplicates. More details are in
the [developer documentation](src/README.md).


## Settings

The settings window (in the graphical interface) lets you change:

- the **appearance**: theme and text size;
- the **language**;
- the **scan options**: file types to search and hidden files;
- the **excluded folders** and names.

The settings are saved and loaded again at the next start. Press **Enter** to save
and close the window.


## Supported languages

The graphical interface is available in **Italian** and **English**. The language
of the system is used the first time; you can change it in the Settings.

The translations are standard gettext files, and adding a new language does not
need any programming. See [locale/README](locale/README.md): you are very
welcome to contribute one!


## Project structure

```
DupeSweeper/
├── assets/        icons and screenshots            (assets/README.md)
├── locale/        translations                     (locale/README.md)
├── packaging/     installers and packages          (packaging/README.md)
│   ├── Linux/     .deb and AppImage
│   └── Windows/   Inno Setup installer
├── src/           source code                      (src/README.md)
│   ├── CLI/       command line interface
│   └── GUI/       graphical interface
├── CHANGELOG.md   history of the versions
├── CODE_OF_CONDUCT.md
├── CONTRIBUTING.md
├── LICENSE
├── requirements.txt
└── requirements-dev.txt
```


## Contributing

Bug reports, ideas, code and translations are welcome. Read
[CONTRIBUTING](CONTRIBUTING.md) before opening an issue or a pull request.


## License

DupeSweeper is released under the [MIT License](LICENSE).


## Author

Created by **Alessandro Conti - [AlessandroConti11](https://github.com/AlessandroConti11)**.

Thanks to everyone who contributes with code, translations and feedback. The
program uses the open source projects [Pillow](https://python-pillow.org/),
[Babel](https://babel.pocoo.org/) and [PyInstaller](https://pyinstaller.org/), and
the installer is made with [Inno Setup](https://jrsoftware.org/isinfo.php).
