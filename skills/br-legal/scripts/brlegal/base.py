"""Shared read-only I/O and conservative error reporting."""

import logging
import os
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from lxml import html


class SourceError(ValueError):
    """A source or requested input cannot support the requested conclusion."""


SOURCES = {
    "planalto": "Planalto",
    "djen": "DJEN",
    "datajud": "DataJud",
    "cjf": "CJF",
    "trf3": "TRF3",
    "trf4": "TRF4",
    "tjsp": "TJSP",
    "tjdft": "TJDFT",
}
UNAVAILABLE_ENV = "BRLEGAL_UNAVAILABLE_SOURCES"


def unavailable_sources():
    entries = [e.strip() for e in os.environ.get(UNAVAILABLE_ENV, "").split(",")]
    entries = [e for e in entries if e]
    unknown = [e for e in entries if e not in SOURCES]
    if unknown:
        raise SourceError(f"Unknown source in {UNAVAILABLE_ENV}: {', '.join(unknown)}")
    return frozenset(entries)


def require_source(key):
    if key in unavailable_sources():
        raise SourceError(
            f"{SOURCES[key]} does not accept connections from this server's location. "
            "Run br-legal locally for this source: https://github.com/illlefr4u/br-legal"
        )


def stamp():
    return datetime.now(UTC).isoformat(timespec="seconds")


def clean(s):
    return " ".join(s.replace("\u200b", "").replace("\xad", "").split())


def request(url, *, params=None, payload=None, headers=None, limit=8_000_000):
    # Callers supply fixed service endpoints or validated official document URLs.
    origin = urlsplit(url).hostname
    defaults = {"User-Agent": "Mozilla/5.0 (compatible; BR-Legal/0.1; public research)"}
    logging.getLogger("httpx").setLevel(logging.WARNING)
    method = "GET" if payload is None else "POST"
    try:
        with (
            httpx.Client(timeout=22, trust_env=False) as client,
            client.stream(
                method, url, params=params, json=payload, headers=defaults | (headers or {})
            ) as r,
        ):
            if r.status_code != 200:
                raise SourceError(
                    f"{origin} returned HTTP {r.status_code}. Source unavailable; check the official portal."
                )
            buf = bytearray()
            for block in r.iter_bytes():
                buf.extend(block)
                if len(buf) > limit:
                    raise SourceError(
                        f"{origin} exceeded the response limit. No partial text returned."
                    )
            return bytes(buf)
    except httpx.HTTPError as exc:
        raise SourceError(f"{origin} is unavailable ({type(exc).__name__}).") from None


def decode(raw):
    if isinstance(raw, str):
        return raw
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return raw.decode("cp1252")
        except UnicodeDecodeError:
            raise SourceError("Unknown document encoding.") from None


def tree(raw):
    # Strip XML encoding declarations before passing Unicode to the HTML parser.
    s = re.sub(r"^\s*<\?xml[^>]*\?>", "", decode(raw), count=1)
    if not s.strip():
        raise SourceError("Empty document.")
    root = html.document_fromstring(s, parser=html.HTMLParser(no_network=True))
    for node in root.xpath("//script|//style|//noscript|//template|//*[@hidden]"):
        node.drop_tree()
    return root
