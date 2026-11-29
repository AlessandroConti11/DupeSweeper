# Packaging DupeSweeper

This folder contains everything needed to turn the Python source into something an end user can install: 
- Windows installer,
- Linux `.deb` package,
- Linux AppImage.


## Overview

The process has two steps, the same on every platform:

1. **Build the executable** with PyInstaller. It produces the folder
   `dist/DupeSweeper/`, with the program and everything it needs (Python,
   libraries, translations, icon).
2. **Wrap it** in the format of the platform, using the files in the
   subfolders:

| Platform | Output | Folder | Guide |
|---|---|---|---|
| Windows | `DupeSweeper-Setup-<version>.exe` (Inno Setup installer) | `Windows/` | [Windows/README.md](Windows/README.md) |
| Linux | `dupesweeper_<version>_amd64.deb` | `Linux/` | [Linux/README.md](Linux/README.md) |
| Linux | `DupeSweeper-<version>-x86_64.AppImage` | `Linux/` | [Linux/README.md](Linux/README.md) |
 
> **Note:** PyInstaller does not cross-compile. The Windows build must be made
> on Windows and the Linux builds on Linux.


## Common requirements

- Python 3.10 or newer.
- The dependencies of the project and the build tools. It is recommended to use
  a virtual environment:

  ```
  python3 -m venv .venv
  ```

  Activate it (`source .venv/bin/activate` on Linux, `.venv\Scripts\Activate.ps1`
  on Windows PowerShell), then from the root of the project:

  ```
  pip install -r requirements.txt
  pip install -r requirements-dev.txt
  ```

- The compiled translations (`locale/<lang>/LC_MESSAGES/dupe_sweeper.mo`).
  They are not kept in the repository, so compile them before building: see
  [locale/README.md](../locale/README.md#compiling-the-mo-files).


## Building the executable

All the commands are run **from the root of the project**.


### Windows (PowerShell)

```
python -m PyInstaller --clean --noconfirm --onedir --noconsole --name DupeSweeper --paths "src" --icon "assets\dupe_sweeper.ico" --add-data "locale;locale" --add-data "assets\dupe_sweeper.ico;." --add-data "assets\dupe_sweeper.png;assets" .\src\GUI\dupe_sweeper_gui.py
```

### Linux

```
python3 -m PyInstaller --clean --noconfirm --onedir --noconsole --name DupeSweeper --paths src --add-data "locale:locale" --add-data "assets/dupe_sweeper.png:assets" ./src/GUI/dupe_sweeper_gui.py
```

### What the options do

| Option | Meaning |
|---|---|
| `--onedir` | Creates a folder with the executable and its files (faster to start than a single file) |
| `--noconsole` | Does not open a terminal window together with the GUI |
| `--name DupeSweeper` | Name of the executable and of the output folder |
| `--paths src` | Lets PyInstaller find the modules in `src/` |
| `--add-data "source<sep>destination"` | Copies the translations and the icons inside the build. The separator `<sep>` is `;` on Windows and `:` on Linux |
| `--icon` | Icon of the `.exe`. It works only on Windows and needs a real `.ico` file |

The result is in `dist/DupeSweeper/`. The folders `build/` and `dist/`, and the
`.spec` file, are generated: they are not committed.


## Versioning

The version number is written in more than one place. When you publish a new
version, update all of them with the same value:

| File | What to change |
|---|---|
| `packaging/Windows/DupeSweeper.iss` | `#define AppVersion` |
| `packaging/Linux/build_deb.sh` | `VERSION` |
| `packaging/Linux/build_appimage.sh` | `VERSION` |
| `CHANGELOG.md` | a new section for the version |

The version follows [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`
(for example `1.0.0` → `1.0.1` for a fix, `1.1.0` for a new feature).

> **Do not change** the `AppId` in the `.iss` file: it is what lets a new
> installer upgrade the installed version instead of installing a second copy.


## Platform guides

- [Windows](Windows/README.md): Inno Setup installer.
- [Linux](Linux/README.md): `.deb` package and AppImage.


## Publishing a release on GitHub

1. Update the version (see above), commit and push.
2. Build the executable and the packages on each platform.
3. Test them on a machine without Python installed (at least start the program,
   check the icon and the language list).
4. Create a tag and push it:
   ```
   git tag v1.0.0
   git push origin v1.0.0
   ```

5. On GitHub, open **Releases → Draft a new release**, choose the tag, write the
   release notes (they can be copied from `CHANGELOG.md`) and attach the files:
   - `DupeSweeper-Setup-<version>.exe`
   - `dupesweeper_<version>_amd64.deb`
   - `DupeSweeper-x86_64.AppImage`

6. Publish the release.

Upload only the installers and the packages. Do not upload the `dist/` folder,
the `.mo` files or the generated folders.
