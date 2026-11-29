# Assets

Images and icons of DupeSweeper.


## Contents of the folder

| File | Used for |
|---|---|
| `dupe_sweeper.ico` | Windows: icon of the `.exe` (`--icon` of PyInstaller), of the installer (`SetupIconFile` in the `.iss`) and of the window of the program |
| `dupe_sweeper.png` | Linux: icon of the window of the program, of the `.deb` package and of the AppImage. It is the source of the `.ico` |

Where they are used by the build:

- PyInstaller bundles them with `--add-data` (see
  [packaging/README.md](../packaging/README.md#building-the-executable)), so the
  program finds them at run time.
- `packaging/Linux/build_deb.sh` and `packaging/Linux/build_appimage.sh` copy
  `dupe_sweeper.png` into the package.
- `packaging/Windows/DupeSweeper.iss` reads `dupe_sweeper.ico`.

If you rename or move a file, update all these places.


## Icon formats and sizes

**`dupe_sweeper.png`**

- Square, with a transparent background.
- **256 × 256 pixels**, which is the size the Linux packages expect (the `.deb`
  installs it in `hicolor/256x256`).
- The name of the file without the extension (`dupe_sweeper`) must match the
  `Icon=` line of the `.desktop` file of the AppImage.

**`dupe_sweeper.ico`**

- It must be a **real multi-size `.ico` file**, not a renamed image: PyInstaller
  and Inno Setup reject it otherwise (`icon exists but is not in the correct
  format`).
- It should contain these sizes: 16, 24, 32, 48, 64, 128 and 256 pixels, so Windows
  can choose the best one for the title bar, the taskbar, the Explorer and the
  Start menu.

To see which sizes a file contains:

```
python3 -c "from PIL import Image; im = Image.open('assets/dupe_sweeper.ico'); print(im.info.get('sizes'))"
```


## Regenerating the `.ico` from the `.png`

When the icon changes, edit `dupe_sweeper.png` and generate the `.ico` from it, so
the two files always show the same image. It needs **Pillow** (`pip install
pillow`). From the root of the project:

```
python3 -c "from PIL import Image; img = Image.open('assets/dupe_sweeper.png').convert('RGBA'); img.save('assets/dupe_sweeper.ico', sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])"
```

On Windows use `python` instead of `python3`. The command works both in
PowerShell and in a Linux terminal.

The `.png` should be at least 256 × 256 pixels, otherwise the largest sizes are
blurry. After regenerating the icon, rebuild the program: PyInstaller and the
installer read the file at build time.


## License and origin of the images

| File | Author / source | License |
|---|---|---|
| `dupe_sweeper.png` | Created by Alessandro Conti with Google Gemini (AI image generator), from text prompts | Same as the project (see [LICENSE](../LICENSE)) |
| `dupe_sweeper.ico` | Generated from `dupe_sweeper.png` | Same as `dupe_sweeper.png` |
| `screenshot.png` | Screenshot of DupeSweeper | Same as the project |

The icon was generated with an AI tool: its use is governed by the terms of
service of that tool, and the copyright protection of AI-generated images depends
on the country. Do not add images whose origin or license is unknown, and credit
the author of any image that was not made for this project if its license
requires it.