#!/bin/bash

# stop at the first command that fails
set -e
# work from the folder of the script (packaging/Linux), wherever it is launched from
cd "$(dirname "$0")"


# The version of the package.
VERSION=1.0.0
# The root folder of the package, whose content will end up inside the .deb.
PKG=build/DupeSweeper_${VERSION}_amd64


# remove the previous build and create the folders of the package
rm -rf build
mkdir -p $PKG/DEBIAN $PKG/opt/DupeSweeper $PKG/usr/bin $PKG/usr/share/applications $PKG/usr/share/icons/hicolor/256x256/apps $PKG/usr/share/metainfo

# install the application in /opt, the command in /usr/bin and the icon in the theme
cp -r ../../dist/DupeSweeper/* $PKG/opt/DupeSweeper/
ln -s /opt/DupeSweeper/DupeSweeper $PKG/usr/bin/DupeSweeper
cp ../../assets/dupe_sweeper.png $PKG/usr/share/icons/hicolor/256x256/apps/dupesweeper.png

# create the menu entry (StartupWMClass must match the WM_CLASS of the window)
cat > $PKG/usr/share/applications/DupeSweeper.desktop <<EOF
[Desktop Entry]
Type=Application
Name=DupeSweeper
Comment=Find and manage duplicate files
Exec=/opt/DupeSweeper/DupeSweeper
Icon=dupesweeper
Categories=Utility;
Terminal=false
StartupWMClass=DupeSweeper
EOF

# create the control file with the metadata of the package
cat > $PKG/DEBIAN/control <<EOF
Package: DupeSweeper
Version: $VERSION
Section: utils
Priority: optional
Architecture: amd64
Homepage: https://github.com/AlessandroConti11/DupeSweeper
Maintainer: Alessandro Conti <ing.conti.alessandro@proton.me>
Description: Find and manage duplicate files
 DupeSweeper finds duplicate files in a folder and lets you
 move or copy them away, keeping the one you choose.
EOF

# build the .deb with root as owner of all the files
dpkg-deb --build --root-owner-group $PKG