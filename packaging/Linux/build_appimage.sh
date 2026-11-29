#!/bin/bash


# stop at the first command that fails
set -e
# work from the folder of the script (packaging/Linux), wherever it is launched from
cd "$(dirname "$0")"


# The version of the package.
VERSION=1.0.0
# The folder the AppImage is created from.
APPDIR=DupeSweeper.AppDir
# The tool that creates the AppImage, expected in this folder.
TOOL=appimagetool-x86_64.AppImage
# The name of the AppImage to create.
OUTPUT=DupeSweeper-${VERSION}-x86_64.AppImage


# check that everything needed is present
if [ ! -f "$TOOL" ]; then
    echo "Error: $TOOL not found in $(pwd)."
    echo "Download it from https://github.com/AppImage/appimagetool/releases"
    exit 1
fi
if [ ! -d ../../dist/DupeSweeper ]; then
    echo "Error: dist/DupeSweeper not found. Build the executable with PyInstaller first."
    exit 1
fi

# copy the program and the icon into the AppDir
rm -rf $APPDIR/usr
mkdir -p $APPDIR/usr/bin
cp -r ../../dist/DupeSweeper/* $APPDIR/usr/bin/
cp ../../assets/dupe_sweeper.png $APPDIR/dupe_sweeper.png
chmod +x $APPDIR/AppRun $TOOL

# create the AppImage
ARCH=x86_64 ./$TOOL $APPDIR $OUTPUT

echo "Created: $(pwd)/$OUTPUT"
echo "To try it: ./$OUTPUT"