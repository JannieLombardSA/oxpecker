"""MODEL: look for a newer version of the app on GitHub, and install it."""

import hashlib
import re
import subprocess
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .. import __version__
from .net import NetError, NotFound, get_json
from .system import WINDOWS
from .words import say

# The package may only come from here. The app was called Oxpecker before, and
# GitHub sends the old address on when the project gets its new name.
_PLACES = tuple(
    f"https://github.com/JannieLombardSA/{name}/releases/"
    for name in ("oxpecker", "copris")
)
SYSTEM = "windows" if WINDOWS else "linux"
# A small file that is part of every release (see tools/newest.py). GitHub
# allows only 60 questions an hour to its other service, and people with a
# mobile connection often share one address.
NEWEST = f"{_PLACES[0]}latest/download/newest-{SYSTEM}.json"
KIND = ".exe" if WINDOWS else ".deb"  # the package for this system
CHUNK = 1 << 16  # bytes read at a time


@dataclass
class Release:
    """A version that can be downloaded."""

    version: str
    notes: str
    address: str  # of the package
    checksum: str  # SHA-256 in small letters


def _numbers(version):
    """Return a version so that it can be compared.

    Arguments:
    version -- "v1.10.2"

    Returns:
    (1, 10, 2)
    """
    return tuple(int(n) for n in re.findall(r"\d+", version))


def look(fetch=get_json):
    """Ask GitHub for the newest version.

    Arguments:
    fetch -- the function that asks (tests replace it)

    Returns:
    A Release, or None if this one is the newest.
    """
    try:
        got = fetch(NEWEST)
    except NotFound:
        return None  # the newest release has no package for this system yet
    version, address = got["version"], got["address"]
    if _numbers(version) <= _numbers(__version__):
        return None
    if not address.startswith(_PLACES) or not address.endswith(KIND):
        raise NetError(say("update.no_package"))
    return Release(version, got.get("notes") or "", address, got["sha256"])


def fetch(release):
    """Download the package and check that it arrived undamaged.

    Arguments:
    release -- the Release

    Returns:
    Its path.
    """
    folder = Path(tempfile.mkdtemp(prefix="copris-update-"))
    if not WINDOWS:
        folder.chmod(0o755)  # the installer reads it as another user
    path = folder / release.address.rsplit("/", 1)[1]
    seen = hashlib.sha256()
    try:
        with urllib.request.urlopen(release.address, timeout=60) as r:
            with open(path, "wb") as f:
                while block := r.read(CHUNK):
                    f.write(block)
                    seen.update(block)
    except (OSError, ValueError) as e:
        raise NetError(say("update.failed", why=str(e))) from None
    if seen.hexdigest() != release.checksum:
        path.unlink()
        raise NetError(say("update.damaged"))
    return path


def install(path):
    """Install the package. The system asks the person for the password.

    Arguments:
    path -- the package
    """
    if WINDOWS:
        return  # it can't replace a program that runs: see replace()
    command = ["pkexec", "apt-get", "install", "-y", str(path)]
    try:
        done = subprocess.run(command, capture_output=True, check=False)
    except OSError as e:
        raise NetError(say("update.failed", why=str(e))) from None
    if done.returncode:
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
        why = lines[-1] if lines else ""
        raise NetError(say("update.failed", why=why))


def replace(path):
    """Start the installer on Windows. The app must close right after this.

    Arguments:
    path -- the package. It starts the new version when it is done.
    """
    subprocess.Popen([str(path), "/SILENT", "/FORCECLOSEAPPLICATIONS"])
