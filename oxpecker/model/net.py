"""MODEL: asks questions and downloads files over the internet."""

import gzip
import http.client
import json
import time
import urllib.error
import urllib.request

from .. import __version__
from . import websites
from .words import say


class NetError(Exception):
    """The service could not be reached or refused to answer."""


class NotFound(NetError):
    """The service answered, but does not know this record."""


MAX_PDF = 150_000_000  # bytes; no paper is this large


def get_bytes(url, email="", timeout=60):
    """Download one file.

    Arguments:
    url -- its web address
    email -- the person's address, so the site knows who asks, or empty
    timeout -- seconds to wait

    Returns:
    The content. A refusal by the site is final: this never tries to get
    around it.
    """
    if not url.lower().startswith(("https://", "http://")):
        raise NetError(say("net.address"))
    agent = f"Oxpecker/{__version__}" + (f" (mailto:{email})" if email else "")
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": agent,
                "Accept": "application/pdf,*/*;q=0.5",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if not websites.known(r.url):  # it was passed on
                raise NetError(say("net.address"))
            data = r.read(MAX_PDF + 1)
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise NetError(say("net.download", why=type(e).__name__)) from None
    if len(data) > MAX_PDF:
        raise NetError(say("net.large"))
    return data


def get_json(url, email="", tries=3, timeout=25):
    """Ask a service a question and read its JSON answer.

    Arguments:
    url -- the web address with the question
    email -- the person's address, or an empty text
    tries -- how often to try when the service is busy
    timeout -- seconds to wait each time

    Returns:
    The answer as dictionaries and lists.
    """
    agent = f"Oxpecker/{__version__}" + (f" (mailto:{email})" if email else "")
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        },
    )
    host = url.split("/")[2]
    for attempt in range(tries):
        last = attempt == tries - 1
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if (
                    r.headers.get("Content-Encoding") == "gzip"
                ):  # several times less to download
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise NotFound(say("net.not_found", host=host)) from None
            if e.code in (429, 500, 502, 503, 504) and not last:
                try:
                    wait = float(e.headers.get("Retry-After", ""))
                except ValueError:
                    wait = 2**attempt
                time.sleep(max(0.5, min(wait, 15)))
                continue
            key = "net.busy" if e.code == 429 else "net.error"
            raise NetError(say(key, host=host, code=e.code)) from None
        except (OSError, ValueError, EOFError, http.client.HTTPException) as e:
            if last:
                raise NetError(
                    say("net.unreachable", host=host, why=str(e))
                ) from None
            time.sleep(1 + attempt)
