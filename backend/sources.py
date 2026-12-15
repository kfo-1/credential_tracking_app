"""A roster row can list several transcript URLs (one per site). Helpers to split them and label the site."""
from __future__ import annotations

import re
from urllib.parse import urlparse


def split_urls(text: str | None) -> list[str]:
    """'a | b' (also whitespace, ';' or ',' separated) -> ['a', 'b'], de-duplicated, order kept."""
    out: list[str] = []
    for u in re.split(r"[\s|;,]+", text or ""):
        if u and u not in out:
            out.append(u)
    return out


def join_urls(urls: list[str]) -> str:
    return " | ".join(urls)


def source_label(url: str | None) -> str:
    """Site name shown in the UI: the hostname without 'www.' (credential.net, credentials.databricks.com)."""
    host = urlparse(url or "").hostname or ""
    return host.removeprefix("www.") or "unknown"
