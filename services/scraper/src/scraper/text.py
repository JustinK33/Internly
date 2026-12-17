"""String and URL helpers, ported from the `String` extension in Sources/Internly/Models.swift.

`canonical` is the service's dedupe key. It is never sent to the app, so it only has to agree with
Swift on real job URLs. Swift re-encodes the path and query through URLComponents, and the safe
character sets below reproduce that (checked against tests/fixtures/rules_golden.json).
"""

import re
import unicodedata
from urllib.parse import quote, unquote, urlsplit

from scraper.rules import has

_PATH_SAFE = "/:@!$&'()*+,;=-._~"
_QUERY_SAFE = "/:@!$'()*+,;?-._~"
_TRACKING = r"^(utm_.*|source|ref|gh_src|trackingId|src|lever-source)$"


def key(text: str) -> str:
    """Lowercased letters, marks and digits only. Compares names that differ in punctuation."""
    # Lowercase one character at a time, like Swift. str.lower() on a whole word turns a final
    # capital sigma into a different letter than Swift does.
    return "".join(c for ch in text for c in ch.lower() if unicodedata.category(c)[0] in "LMN")


def web(text: str) -> str | None:
    """The URL if it is https and has a host, with illegal characters percent-encoded."""
    s = text.strip()
    if not s.startswith("https://"):
        return None
    rest = s[len("https://") :]
    authority = re.split(r"[/?#]", rest, maxsplit=1)[0]
    host = authority.rsplit("@", 1)[-1]
    host = host if host.startswith("[") else host.split(":")[0]
    if not host or re.search(r"\s", authority):
        return None
    remainder = rest[len(authority) :]
    path, qmark, tail = re.match(r"([^?#]*)(\??)(.*)", remainder, re.DOTALL).groups()  # type: ignore[union-attr]
    query, hash_, fragment = tail.partition("#") if qmark else ("", "", "")
    if not qmark:
        path, hash_, fragment = remainder.partition("#")
    return (
        "https://"
        + authority
        + quote(path, safe=_PATH_SAFE + "%")
        + (qmark + quote(query, safe=_QUERY_SAFE + "&=%") if qmark else "")
        + hash_
        + fragment
    )


def canonical(text: str) -> str:
    """Same posting, same string: no fragment, tracking params, /apply suffix or trailing slash."""
    url = web(text)
    if url is None:
        return ""
    parts = urlsplit(url)
    path = re.sub(r"(/application|/apply)?/?$", "", unquote(parts.path))
    items: list[tuple[str, bool, str]] = []
    if parts.query:
        for segment in parts.query.split("&"):
            name, equals, value = segment.partition("=")
            name = unquote(name)
            if not has(_TRACKING, name):
                items.append((name, bool(equals), unquote(value)))
    items.sort(key=lambda item: item[0])
    query = "&".join(
        quote(name, safe=_QUERY_SAFE) + ("=" + quote(value, safe=_QUERY_SAFE) if equals else "")
        for name, equals, value in items
    )
    return f"https://{parts.netloc}{quote(path, safe=_PATH_SAFE)}" + (f"?{query}" if query else "")
