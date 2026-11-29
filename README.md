README


python3 -m babel.messages.frontend extract -F locale/babel.cfg -k N_ --add-comments=TRANSLATORS: --no-location -o locale/dupe_sweeper.pot . && python3 -m babel.messages.frontend update -i locale/dupe_sweeper.pot -d locale -D dupe_sweeper --ignore-obsolete && python3 -m babel.messages.frontend compile -d locale -D dupe_sweeper --statistics

modificare il .pot e il .po





LINUX:
COMPILARE GUI
python3 -m PyInstaller --clean --noconfirm --onedir --noconsole --name DupeSweeper --paths src --add-data "locale:locale" --add-data "assets/dupe_sweeper.png:assets" ./src/GUI/dupe_sweeper_gui.py
CREARE .deb
./packaging/Linux/build_deb.sh



COME CREARE .AppImage
download https://github.com/AppImage/appimagetool/releases --> appimagetool-x86_64.AppImage

APPDIR=packaging/Linux/DupeSweeper.AppDir
rm -rf $APPDIR/usr
mkdir -p $APPDIR/usr/bin
cp -r dist/DupeSweeper/* $APPDIR/usr/bin/
cp assets/dupe_sweeper.png $APPDIR/dupe_sweeper.png
chmod +x $APPDIR/AppRun

chmod +x appimagetool-x86_64.AppImage
ARCH=x86_64 ./appimagetool-x86_64.AppImage packaging/Linux/DupeSweeper.AppDir DupeSweeper-x86_64.AppImage

chmod +x DupeSweeper-x86_64.AppImage
./DupeSweeper-x86_64.AppImage