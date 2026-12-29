#!/bin/sh
# Removes the app. Your library and settings are kept.
rm -rf "$HOME/.local/share/oxpecker-app"
rm -f "$HOME/.local/share/applications/oxpecker.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/oxpecker.svg"
echo "Oxpecker removed. Your library is still in ~/.local/share/oxpecker and settings in ~/.config/oxpecker."
