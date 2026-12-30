#!/bin/sh
# Removes the app. Your library and settings are kept.
rm -rf "$HOME/.local/share/copris-app"
rm -f "$HOME/.local/share/applications/copris.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/copris.svg"
echo "Copris removed. Your library is still in ~/.local/share/copris and settings in ~/.config/copris."
