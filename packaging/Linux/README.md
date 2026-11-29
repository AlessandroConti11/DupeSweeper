# Building the Linux packages

This folder contains what is needed to package DupeSweeper on Linux in two
formats:

| Format | Output | Best for |
|---|---|---|
| `.deb` package | `build/dupesweeper_<version>_amd64.deb` | Debian, Ubuntu and derivatives: it installs the program in the menu with its icon |
| AppImage | `DupeSweeper-<version>-x86_64.AppImage` | Any distribution: a single file to download and run, with nothing to install |

For the common steps (virtual environment, translations, versioning, GitHub
release) see [../README.md](../README.md).


## Requirements

- **Linux.** PyInstaller does not cross-compile, so the Linux builds must be
  made on Linux. Build on the **oldest** distribution you want to support: a
  program built on a recent system may not start on an older one.
- **Python 3.10 or newer** with Tkinter (on Debian/Ubuntu: `sudo apt install
  python3-tk`), the dependencies of the project and **PyInstaller**. See
  [../README.md](../README.md#common-requirements).
- The compiled translations (`.mo`), see
  [locale/README.md](../../locale/README.md#compiling-the-mo-files).
- For the `.deb`: `dpkg-deb`, already present on Debian and Ubuntu.
- For the AppImage: `appimagetool`, see [AppImage](#appimage).


## Building the executable

Follow the Linux steps in [../README.md](../README.md#linux), run from the root
of the project.

The result is the folder `dist/DupeSweeper/`, which both packages use. Before
going on, start `dist/DupeSweeper/DupeSweeper` to check that the program works
and the languages are listed.

> The `--icon` option of PyInstaller is ignored on Linux. The icon of the window
> comes from the `.png` file bundled with `--add-data`, and the icon in the
> menu and in the dock comes from the `.desktop` file (see
> [Icon and StartupWMClass](#icon-and-startupwmclass)).


## `.deb` package

### Building

The script `build_deb.sh` creates the package. It can be launched from any
folder: it always works from `packaging/Linux`.

```
cd packaging/Linux
chmod +x build_deb.sh     # only the first time
./build_deb.sh
```

The package is created in:

```
packaging/Linux/build/dupesweeper_<version>_amd64.deb
```

The `build/` folder is generated and must not be committed.

What the script puts in the package:

| In the package | Content |
|---|---|
| `/opt/DupeSweeper/` | The program (the content of `dist/DupeSweeper/`) |
| `/usr/bin/DupeSweeper` | A link to the executable, to start it from a terminal |
| `/usr/share/applications/DupeSweeper.desktop` | The menu entry |
| `/usr/share/icons/hicolor/256x256/apps/dupesweeper.png` | The icon |
| `/usr/share/metainfo/dupesweeper.metainfo.xml` | The AppStream data (name, description, release) |
| `DEBIAN/control` | The metadata of the package |

The version is set at the top of the script (`VERSION`), see
[Versioning](../README.md#versioning).

> **Package name.** Debian package names must be lowercase: `dpkg-deb` converts
> `DupeSweeper` into `dupesweeper`. This is the name to use with `apt`.

The text shown by the software center when the `.deb` is opened comes from the
`control` file: `Description` (the first line is the title, the following lines,
which start with a space, are the long description), `Maintainer` (in the format
`Name <email>`) and `Homepage`. The AppStream data (screenshots, release notes)
is read only once the package is installed or when it comes from a repository.

### Installing and removing

```
sudo apt install ./build/dupesweeper_1.0.0_amd64.deb
```

The `./` is required: without it `apt` looks for a package with that name in the
repositories. Alternatively, double click the file to open it in the software
center.

To remove it:

```
sudo apt remove dupesweeper
```

To install a new version, install the new `.deb` over the old one: no need to
remove it first.


## AppImage

### AppDir structure

The AppImage is created from a folder called AppDir:

```
packaging/Linux/DupeSweeper.AppDir/
├── AppRun                  the script that starts the program
├── DupeSweeper.desktop     the menu entry
├── dupe_sweeper.png        the icon
└── usr/
    └── bin/                the program, generated (not committed)
```

- `AppRun` starts `usr/bin/DupeSweeper` from wherever the AppImage is mounted.
  It must be executable (`chmod +x`).
- `DupeSweeper.desktop` must contain `StartupWMClass=DupeSweeper`, and its `Icon`
  must match the name of the `.png` without the extension.
- `usr/` is created at every build by `build_appimage.sh`: it is listed in `.gitignore`.

### Building

The script `build_appimage.sh` creates the AppImage. Like `build_deb.sh`, it can
be launched from any folder: it always works from `packaging/Linux`.

1. Download `appimagetool` for your architecture from the
   [releases page](https://github.com/AppImage/appimagetool/releases) and save
   it **in `packaging/Linux`**, with this name:

   ```
   packaging/Linux/appimagetool-x86_64.AppImage
   ```

   The script checks that it is there and stops with a message if it is missing.
   Do not commit it.

2. Run the script:

   ```
   cd packaging/Linux
   chmod +x build_appimage.sh     # only the first time
   ./build_appimage.sh
   ```

The script copies the program (`dist/DupeSweeper/`) and the icon into the AppDir,
then runs `appimagetool`. The result is in `packaging/Linux`:

```
packaging/Linux/DupeSweeper-<version>-x86_64.AppImage
```

To try it:

```
./DupeSweeper-1.0.0-x86_64.AppImage
```

The version is set at the top of the script (`VERSION`), see
[Versioning](../README.md#versioning).

### Integration in the menu

An AppImage is a single file: it does **not** install anything, so by itself it
does not appear in the applications menu and the dock shows a generic icon.
To integrate it:

- install [AppImageLauncher](https://github.com/TheAssassin/AppImageLauncher):
  the first time an AppImage is opened it asks to add it to the menu, or
- use the `.deb` package, which registers the menu entry and the icon.


## Icon and StartupWMClass

On GNOME the icon in the dock and in the menu does not come from the window of
the program: it comes from a `.desktop` file that the system knows. The dock
links the open window to that `.desktop` file by comparing the **window class**
with the `StartupWMClass` line. For this reason:

- the program sets the class of its window to `DupeSweeper` (the `className`
  argument of the main window);
- the `.desktop` file has `StartupWMClass=DupeSweeper`.
