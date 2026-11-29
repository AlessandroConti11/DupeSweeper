# Building the Windows installer

This folder contains the [Inno Setup](https://jrsoftware.org/isinfo.php) script
that turns the PyInstaller output into a single setup file,
`DupeSweeper-Setup-<version>.exe`.

For the common steps (virtual environment, translations, versioning, GitHub
release) see [../README.md](../README.md).


## Requirements

- **Windows.** PyInstaller does not cross-compile, so the Windows build must be
  made on Windows.
- **Python 3.10 or newer** with the dependencies of the project, **PyInstaller**
  and **Pillow** (see [../README.md](../README.md#common-requirements)).
- **Inno Setup 6 or newer**, downloaded from <https://jrsoftware.org/isdl.php>.
- The compiled translations (`.mo`), see
  [locale/README.md](../../locale/README.md#compiling-the-mo-files).


## Building the executable

Follow the Windows steps in
[../README.md](../README.md#windows-powershell), run from the root of the project.

The result is the folder `dist\DupeSweeper\`, which contains `DupeSweeper.exe`.
It is the folder the installer packs, so it must exist before building the
installer. Before going on, start `dist\DupeSweeper\DupeSweeper.exe` to check
that the program works, the icon is shown and the languages are listed.


## Building the installer

The script is `DupeSweeper.iss`. All the paths inside it are relative to this
folder, so it works wherever the compiler is launched from.

### With the Inno Setup IDE

1. Open `packaging\Windows\DupeSweeper.iss` with Inno Setup.
2. Press **Build → Compile** (`Ctrl+F9`).


## Output

The setup file is created in `packaging\Windows\build\`:

```
packaging\Windows\build\DupeSweeper-Setup-<version>.exe
```

The `build\` folder is generated and must not be committed. This is the
file to publish in the GitHub release.

### What the installer does

- Installs the program in `Program Files`, or in the folder of the user if the
  user does not have administrator rights: at the start the user can choose
  with a dialog.
- Creates an entry in the Start menu and, if the user ticks the option, an icon
  on the desktop.
- Offers to start DupeSweeper when the installation ends.
- Registers an uninstaller in the Windows list of the installed apps.


## Updates and uninstalling

**Update.** Run the new setup over the installed version: there is no need to
uninstall first. The installer recognizes the existing installation thanks to the
`AppId` in the script, closes the running program if needed and replaces the
files.

> **Never change the `AppId`.** If it changes, Windows sees a different program
> and installs a second copy next to the old one.

**Uninstall.** Use **Settings → Apps → Installed apps → DupeSweeper →
Uninstall**, or the uninstaller in the installation folder. The uninstaller
removes the files installed by the setup. Files created later by the program, such
as its settings file, are not part of the installation and may remain.
