"""Connects an assistant on Windows. PyInstaller makes CoprisLink.exe."""

import sys

from copris.model.link_relay import run

run(sys.argv[2] if len(sys.argv) > 2 else None)
