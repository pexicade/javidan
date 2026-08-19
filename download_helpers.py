import os
import re
from urllib.parse import unquote, urlparse

URL_PATTERN = re.compile(r"^https?://[^\s/]+(?:/[^\s]*)?$", re.IGNORECASE)


def decode_url_filename(filename: str) -> str:
    return unquote(filename)


def ensure_extension(name: str, url: str) -> str:
    if os.path.splitext(name)[1]:
        return name

    basename = url.split("/")[-1].split("?")[0]
    decoded_basename = unquote(basename)
    ext = os.path.splitext(decoded_basename)[1]
    return name + ext if ext else name


def derive_default_filename(url: str) -> str:
    derived = url.split("/")[-1].split("?")[0] or "untitled"
    return decode_url_filename(derived)


def is_valid_url(url: str) -> bool:
    if not URL_PATTERN.match(url):
        return False
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def split_bulk_urls(text: str) -> tuple[list[str], list[str]]:
    """Return (valid_urls, invalid_lines) preserving first-seen order, skipping blanks."""
    valid: list[str] = []
    invalid: list[str] = []
    seen: set[str] = set()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if not is_valid_url(stripped):
            invalid.append(stripped)
            continue
        if stripped in seen:
            continue
        seen.add(stripped)
        valid.append(stripped)

    return valid, invalid
