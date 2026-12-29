"""Makes the icon for Windows from the drawing of the app.

Use: python tools/windows/make_icon.py build/oxpecker.ico
"""

import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PIL import Image
from PyQt6.QtCore import QSize
from PyQt6.QtGui import QGuiApplication, QIcon

app = QGuiApplication([])
target = Path(sys.argv[1])
drawing = QIcon("oxpecker/resources/oxpecker.svg")
picture = target.with_suffix(".png")
drawing.pixmap(QSize(256, 256)).save(str(picture))
sizes = [(n, n) for n in (16, 24, 32, 48, 64, 128, 256)]
Image.open(picture).save(target, sizes=sizes)
