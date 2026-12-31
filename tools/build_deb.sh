#!/bin/sh
# Builds the package that people install with a double-click.
# Use: sh tools/build_deb.sh [folder for the package]
set -e
cd "$(dirname "$0")/.."
OUT="${1:-.}"
VERSION=$(python3 -c "import copris; print(copris.__version__)")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
chmod 755 "$WORK"

SHARE="$WORK/usr/share"
mkdir -p "$WORK/DEBIAN" "$WORK/usr/bin" "$SHARE/copris" "$SHARE/applications" \
    "$SHARE/icons/hicolor/scalable/apps" "$SHARE/doc/copris"
cp -r copris "$SHARE/copris/"
find "$SHARE/copris" -name __pycache__ -prune -exec rm -rf {} +
cp README.md CHANGELOG.md "$SHARE/doc/copris/"
cp LICENSE "$SHARE/doc/copris/copyright"
cp copris/resources/copris.svg "$SHARE/icons/hicolor/scalable/apps/"

cat > "$WORK/usr/bin/copris" <<'EOF'
#!/usr/bin/python3
"""Starts Copris."""
import sys

sys.path.insert(0, "/usr/share/copris")
from copris.__main__ import main

main()
EOF

# The app was called Oxpecker before. A copy that is still open starts again
# with this command after the update.
ln -s copris "$WORK/usr/bin/oxpecker"

cat > "$SHARE/applications/copris.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Copris
GenericName=Research papers
Comment=Find, check, read and review research papers
Exec=copris
Icon=copris
Terminal=false
Categories=Science;Education;
StartupWMClass=copris
EOF

cat > "$WORK/DEBIAN/control" <<EOF
Package: copris
Version: $VERSION
Section: science
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-pyqt6, python3-pyqt6.qtpdf, python3-pyqt6.qtwebengine, python3-pyqt6.qtwebchannel, python3-pyqt6.qtqml, citation-style-language-styles, citation-style-language-locales, poppler-utils, pkexec | policykit-1
Conflicts: oxpecker
Replaces: oxpecker
Provides: oxpecker
Recommends: llama.cpp-tools, libggml0-backend-vulkan, qt6-svg-plugins | libqt6svg6
Maintainer: Jan Louis Lombard <JannieLombardSA@users.noreply.github.com>
Description: Find, check, read and review research papers
 Finds papers on a topic, shows whether they were retracted, reads and
 summarises them, keeps projects with notes and references, and guides you
 through a structured literature review.
EOF

# Versions before 1.0 were installed for one person, and their menu entry
# would hide this one. Only the old program goes. The library stays.
cat > "$WORK/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    for home in /home/*; do
        entry="$home/.local/share/applications/oxpecker.desktop"
        if grep -qs "oxpecker-app" "$entry"; then
            owner=$(stat -c %U "$home")
            runuser -u "$owner" -- rm -rf "$entry" "$home/.local/share/oxpecker-app" || true
        fi
    done
    # The installer in the zip file made a copy for one person, and its menu
    # entry hides this one, so updates seemed to do nothing. The copy now
    # points to this version: a window that is still open can start again.
    for home in /home/*; do
        entry="$home/.local/share/applications/copris.desktop"
        own="$home/.local/share/copris-app"
        if grep -qs "copris-app" "$entry" || [ -d "$own/copris" ]; then
            owner=$(stat -c %U "$home")
            runuser -u "$owner" -- rm -rf "$entry" "$own/copris" || true
            runuser -u "$owner" -- mkdir -p "$own" || true
            runuser -u "$owner" -- ln -sfn /usr/share/copris/copris "$own/copris" || true
        fi
    done
    python3 -m compileall -q /usr/share/copris || true
fi
EOF

cat > "$WORK/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
find /usr/share/copris -name __pycache__ -prune -exec rm -rf {} + || true
EOF

find "$WORK" -type d -exec chmod 755 {} +
find "$WORK/usr" -type f -exec chmod 644 {} +
chmod 755 "$WORK/usr/bin/copris" "$WORK/DEBIAN/postinst" "$WORK/DEBIAN/prerm"
dpkg-deb --root-owner-group --build "$WORK" "$OUT/copris_${VERSION}_all.deb"
