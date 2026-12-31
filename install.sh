#!/bin/sh
# Copris installer. In a terminal, from this folder:  sh install.sh
# Running it again updates or repairs the app. Your library is kept.
# The app was called Oxpecker before. That copy is replaced by this one.
set -e
cd "$(dirname "$0")"
[ -f copris/__main__.py ] || { echo "Run this from inside the unzipped copris folder."; exit 1; }

# On Debian, Ubuntu and Kubuntu the app is installed as a package, the same
# one as from the release page. Then there is one copy, and updates reach it.
if command -v apt-get >/dev/null 2>&1 && command -v dpkg-deb >/dev/null 2>&1; then
    OUT=$(mktemp -d)
    chmod 755 "$OUT"
    trap 'rm -rf "$OUT"' EXIT
    sh tools/build_deb.sh "$OUT"
    sudo apt-get install -y --reinstall "$OUT"/copris_*_all.deb
    echo "Done. Look for Copris in your application menu."
    exit 0
fi

# Other systems get a copy for this person only.
NEED=""
python3 -c "import PyQt6.QtWidgets" 2>/dev/null || NEED="python3-pyqt6"
python3 -c "import PyQt6.QtPdfWidgets" 2>/dev/null || NEED="$NEED python3-pyqt6.qtpdf"
python3 -c "import PyQt6.QtWebEngineCore" 2>/dev/null || NEED="$NEED python3-pyqt6.qtwebengine"
python3 -c "import PyQt6.QtQml" 2>/dev/null || NEED="$NEED python3-pyqt6.qtqml"
[ -d /usr/share/citation-style-language/styles ] || NEED="$NEED citation-style-language-styles citation-style-language-locales"
command -v pdftotext >/dev/null 2>&1 || NEED="$NEED poppler-utils"
if [ -n "$NEED" ]; then
    command -v apt-get >/dev/null 2>&1 || { echo "Please install these first: PyQt6 for Python 3 with its PDF module, and pdftotext (poppler)."; exit 1; }
    echo "Installing: $NEED"
    sudo apt-get install -y $NEED
fi

APP="$HOME/.local/share/copris-app"
MENU="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$APP" "$MENU" "$ICONS"
rm -rf "$APP/copris" "$HOME/.local/share/oxpecker-app" "$MENU/oxpecker.desktop" "$ICONS/oxpecker.svg"
cp -r copris "$APP/"
cp copris/resources/copris.svg "$ICONS/copris.svg"
cat > "$MENU/copris.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Copris
GenericName=Research papers
Comment=Find, check, read and review research papers
Exec=env "PYTHONPATH=$APP" python3 -m copris
Icon=copris
Terminal=false
Categories=Science;Education;
StartupWMClass=copris
EOF
update-desktop-database "$MENU" >/dev/null 2>&1 || true
echo "Done. Look for Copris in your application menu."
