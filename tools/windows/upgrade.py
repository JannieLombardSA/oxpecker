"""Checks that the last version called Oxpecker updates itself to this one.

Use: python tools/windows/upgrade.py <folder with 1.6.0> [<installer>]

GitHub runs this on Windows (see release.yml). It installs version 1.6.0, puts
a paper with a PDF in its library, leaves it open, and then does what the
button for updates does in that version, with the program code of that version.
With an installer, the answer of GitHub is imitated, so an installer can be
tried before it is published. Without one, the real newest release is used.
"""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
HOME = Path(os.environ["LOCALAPPDATA"])
RELEASES = "https://github.com/JannieLombardSA/oxpecker/releases/download"
FIRST = "Oxpecker-1.6.0-Windows-Setup.exe"
PAPER = {"title": "Browse of black rhinos", "doi": "10.1234/abc1", "id": "W1"}
WAIT = 300  # seconds for an installer


def must(is_good, words):
    """Stop with an error if something is not as it must be.

    Arguments:
    is_good -- whether it is
    words -- what was looked at
    """
    print("good:" if is_good else "WRONG:", words, flush=True)
    if not is_good:
        sys.exit(1)


def runs(name):
    """Return True if a program runs.

    Arguments:
    name -- for example "Copris.exe"
    """
    command = ["tasklist", "/FI", f"IMAGENAME eq {name}"]
    said = subprocess.run(command, capture_output=True, text=True, check=True)
    return name.lower() in said.stdout.lower()


def wait_until(check):
    """Wait until something is so.

    Arguments:
    check -- the function that looks

    Returns:
    False if it took too long.
    """
    end = time.monotonic() + WAIT
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(2)
    return False


def documents():
    """Return the folder with the person's documents."""
    place = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, place) as key:
        return Path(winreg.QueryValueEx(key, "Personal")[0])


def answer(installer, version):
    """Return what GitHub would say about a release with this installer.

    Arguments:
    installer -- its path
    version -- the version of the release
    """
    checksum = hashlib.sha256(installer.read_bytes()).hexdigest()
    return {
        "tag_name": f"v{version}",
        "body": "",
        "assets": [
            {
                "name": installer.name,
                "browser_download_url": (
                    f"{RELEASES}/v{version}/{installer.name}"
                ),
                "digest": f"sha256:{checksum}",
            }
        ],
    }


def main():
    """Install the old version, update it, and look at what is there."""
    old = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(old))
    # These are of version 1.6.0, not of this one.
    from oxpecker.model import update
    from oxpecker.model.store import Store

    text = (ROOT / "copris" / "__init__.py").read_text("utf-8")
    version = text.split('__version__ = "')[1].split('"')[0]

    for name in ("copris", "oxpecker"):  # left by an earlier trial
        must(not (HOME / name).exists(), f"there is no folder {name} yet")
    subprocess.run([old / FIRST, "/VERYSILENT"], check=True, timeout=WAIT)
    program = HOME / "Programs/Oxpecker/Oxpecker.exe"
    must(program.exists(), "version 1.6.0 is installed")
    wait_until(lambda: runs("Oxpecker.exe"))
    subprocess.run(["taskkill", "/F", "/IM", "Oxpecker.exe"], check=False)

    for name in ("Copris", "Oxpecker"):
        shutil.rmtree(documents() / name, ignore_errors=True)
    pdf = documents() / "Oxpecker/Ecology/Smit 2014.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(b"%PDF-1.4 a test")
    store = Store()
    paper = {"authors": ["Gerhard Smit"], "year": 2014, **PAPER}
    store.keep(paper)
    store.set_pdf(paper, pdf, "text")
    store.save_settings(email="someone@example.com", folder="")
    store.db.close()
    subprocess.Popen([program])
    must(wait_until(lambda: runs("Oxpecker.exe")), "version 1.6.0 is open")
    time.sleep(10)

    if len(sys.argv) > 2:
        installer = Path(sys.argv[2]).resolve()
        release = update.look(lambda _: answer(installer, version))
    else:
        release = update.look()
        must(release is not None, "version 1.6.0 finds the newest release")
        print("found:", release.version, release.address)
        installer = update.fetch(release)
        must(installer.exists(), "it was downloaded and the checksum is right")
        # A later release for Linux carries the last installer for Windows.
        version = installer.name.split("-")[1]
    must(release is not None, "version 1.6.0 accepts the release")
    update.replace(installer)
    must(wait_until(lambda: runs("Copris.exe")), "the new version opened")
    time.sleep(20)
    must(runs("Copris.exe"), "it stays open")
    must(not runs("Oxpecker.exe"), "the old version was closed")
    must(not program.exists(), "the old program is gone")

    where = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    where += r"\{6E0E7B52-6C1B-4B7E-9C55-0F2C6D3A9B41}_is1"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, where) as key:
        now = winreg.QueryValueEx(key, "DisplayVersion")[0]
        name = winreg.QueryValueEx(key, "DisplayName")[0]
    must(now == version, f"Windows lists {name} as version {now}")

    library = HOME / "copris/library"
    must((library / "library.db").exists(), "the library was brought along")
    db = sqlite3.connect(library / "library.db")
    rows = db.execute("SELECT paper, pdf FROM papers").fetchall()
    db.close()
    must(len(rows) == 1, "the paper is in it")
    must(json.loads(rows[0][0])["title"] == PAPER["title"], "with its title")
    must(Path(rows[0][1]).exists(), f"and its PDF: {rows[0][1]}")
    settings = json.loads((library / "settings.json").read_text("utf-8"))
    must(settings["email"] == "someone@example.com", "settings were kept")
    subprocess.run(["taskkill", "/F", "/IM", "Copris.exe"], check=False)


if __name__ == "__main__":
    main()
