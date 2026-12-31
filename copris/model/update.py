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
    size: int = 0  # in bytes, or 0 if it is not known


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
    return Release(
        version,
        got.get("notes") or "",
        address,
        got["sha256"],
        int(got.get("size") or 0),
    )


def fetch(release, told=lambda *_: None):
    """Download the package and check that it arrived undamaged.

    Arguments:
    release -- the Release
    told -- called with how many bytes are there, and how many there will be
        (0 if that is not known)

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
            whole = int(r.headers.get("Content-Length") or release.size)
            with open(path, "wb") as f:
                while block := r.read(CHUNK):
                    f.write(block)
                    seen.update(block)
                    told(f.tell(), whole)
    except (OSError, ValueError) as e:
        raise NetError(say("update.no_download", why=str(e))) from None
    if seen.hexdigest() != release.checksum:
        path.unlink()
        raise NetError(say("update.damaged"))
    return path


def install(path, told=lambda _: None):
    """Install the package. The system asks the person for the password.

    Arguments:
    path -- the package
    told -- called with how far it is, in per cent. The first time is once
        the password was given.
    """
    if WINDOWS:
        return  # it can't replace a program that runs: see replace()
    # With Status-Fd apt says how far it is, between its other lines.
    command = ["pkexec", "apt-get", "-o", "APT::Status-Fd=1"]
    command += ["install", "-y", str(path)]
    try:
        with tempfile.TemporaryFile() as problems:
            with subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=problems
            ) as run:
                for line in run.stdout:
                    told(_percent(line.decode("utf-8", "replace")))
            problems.seek(0)
            said = problems.read().decode("utf-8", "replace")
    except OSError as e:
        raise NetError(say("update.failed", why=str(e))) from None
    if run.returncode in (126, 127):  # what pkexec gives without a password
        raise NetError(say("update.no_password"))
    if run.returncode:
        lines = said.strip().splitlines()
        why = lines[-1] if lines else ""
        raise NetError(say("update.failed", why=why))


def _percent(line):
    """Return how far apt is.

    Arguments:
    line -- "pmstatus:copris:40.0000:Installing copris", or another line

    Returns:
    40, or 0 if the line does not say.
    """
    # The name of a package can have a system in it: "libc6:amd64"
    m = re.match(r"pmstatus:.*?:(\d+(?:\.\d+)?):", line)
    return int(float(m[1])) if m else 0


def replace(path):
    """Start the installer on Windows. The app must close right after this.

    Arguments:
    path -- the package. It starts the new version when it is done.
    """
    subprocess.Popen([str(path), "/SILENT", "/FORCECLOSEAPPLICATIONS"])
