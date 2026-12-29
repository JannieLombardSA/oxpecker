#!/bin/sh
# Builds the package that people install with a double-click.
# Use: sh tools/build_deb.sh [folder for the package]
set -e
cd "$(dirname "$0")/.."
OUT="${1:-.}"
VERSION=$(python3 -c "import oxpecker; print(oxpecker.__version__)")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
chmod 755 "$WORK"

SHARE="$WORK/usr/share"
mkdir -p "$WORK/DEBIAN" "$WORK/usr/bin" "$SHARE/oxpecker" "$SHARE/applications" \
    "$SHARE/icons/hicolor/scalable/apps" "$SHARE/doc/oxpecker"
cp -r oxpecker "$SHARE/oxpecker/"
find "$SHARE/oxpecker" -name __pycache__ -prune -exec rm -rf {} +
cp README.md CHANGELOG.md "$SHARE/doc/oxpecker/"
cp LICENSE "$SHARE/doc/oxpecker/copyright"
cp oxpecker/resources/oxpecker.svg "$SHARE/icons/hicolor/scalable/apps/"

cat > "$WORK/usr/bin/oxpecker" <<'EOF'
#!/usr/bin/python3
"""Starts Oxpecker."""
import sys

sys.path.insert(0, "/usr/share/oxpecker")
from oxpecker.__main__ import main

main()
EOF

cat > "$SHARE/applications/oxpecker.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Oxpecker
GenericName=Research papers
Comment=Find, check, read and review research papers
Exec=oxpecker
Icon=oxpecker
Terminal=false
Categories=Science;Education;
StartupWMClass=oxpecker
EOF

cat > "$WORK/DEBIAN/control" <<EOF
Package: oxpecker
Version: $VERSION
Section: science
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-pyqt6, python3-pyqt6.qtpdf, python3-pyqt6.qtwebengine, python3-pyqt6.qtqml, citation-style-language-styles, citation-style-language-locales, poppler-utils, pkexec | policykit-1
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
    python3 -m compileall -q /usr/share/oxpecker || true
fi
EOF

cat > "$WORK/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
find /usr/share/oxpecker -name __pycache__ -prune -exec rm -rf {} + || true
EOF

find "$WORK" -type d -exec chmod 755 {} +
find "$WORK/usr" -type f -exec chmod 644 {} +
chmod 755 "$WORK/usr/bin/oxpecker" "$WORK/DEBIAN/postinst" "$WORK/DEBIAN/prerm"
dpkg-deb --root-owner-group --build "$WORK" "$OUT/oxpecker_${VERSION}_all.deb"
