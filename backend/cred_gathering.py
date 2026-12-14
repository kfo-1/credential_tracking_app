"""Scrape the credential table from a credential.net public transcript page.

The page is an Angular app, so the table is rendered client-side; we use
Playwright (headless Chromium) to render it, then parse the <table>.

Usage:
    python cred_gathering.py [URL] [-o credentials.json]
"""
import argparse
import json
import re
from datetime import datetime

from playwright.sync_api import sync_playwright

DEFAULT_URL = "https://www.credential.net/profile/kristianfoster836746/transcript"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# First match wins, so order matters (e.g. "Project Expert" before generic "Partner Training").
_TYPE_RULES = [
    (r"\bProject Expert\b", "project_expert"),
    (r"^Databricks Certified\b", "certification"),
    (r"\bBadge\b", "badge"),
    (r"\bSpecialization\b", "specialization"),
    (r"\bAccreditation\b", "accreditation"),
    (r"\bSummit\b", "event"),
    (r"^Partner Training - .+ - (Preparation|Assessment|Execution)$", "project_phase"),
    (r"^Partner Training\b", "partner_training"),
]


def _credential_type(name: str) -> str:
    """Classify a credential from its name; falls back to 'other'."""
    for pattern, label in _TYPE_RULES:
        if re.search(pattern, name, re.IGNORECASE):
            return label
    return "other"


def _iso_date(text: str) -> str:
    """Convert 'Jul 9, 2026' or 'July 9, 2028' to '2026-07-09'."""
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(f"Unrecognized date format: {text!r}")


def parse_expiry(body_text: str) -> str | None:
    """Expiry date (ISO) from a credential detail page's text, or None if it doesn't expire.

    Live credentials show an "EXPIRES ON" label (or "Does not expire", or nothing).
    Already-expired credentials drop that label and show an "EXPIRED ON <date>" banner.
    """
    m = re.search(r"EXPIRES ON\s*\n\s*(.+)", body_text) or re.search(r"EXPIRED ON\s+(.+)", body_text, re.IGNORECASE)
    if not m:
        return None
    value = _clean(m.group(1))
    return None if value.lower().startswith("does not expire") else _iso_date(value)


def _expiration(page, url: str) -> str | None:
    """Return the credential's expiration date, or None if it doesn't expire."""
    page.goto(url, wait_until="networkidle")
    page.wait_for_selector("text=ISSUED ON")
    return parse_expiry(page.locator("body").inner_text())


def _load_all_rows(page) -> None:
    """The table lazy-loads on scroll; keep scrolling until the row count stops growing."""
    rows = page.locator("table tbody tr")
    stable = 0
    count = rows.count()
    while stable < 3:
        rows.last.scroll_into_view_if_needed()
        page.wait_for_timeout(1000)
        new_count = rows.count()
        stable = stable + 1 if new_count == count else 0
        count = new_count


def scrape_transcript(url: str = DEFAULT_URL, known_count: int | None = None) -> list[dict] | None:
    """Return one dict per credential: employee_name, name, website, issued_on, expires_on.

    If ``known_count`` is given and the transcript has exactly that many rows,
    return None without visiting the (slow) per-credential detail pages.
    """
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector("table tbody tr")
            employee = _clean(page.locator("h1, h2").first.inner_text())
            _load_all_rows(page)
            if known_count is not None and page.locator("table tbody tr").count() == known_count:
                return None
            headers = [_clean(h).replace(" ", "_").lower() for h in page.locator("table thead th").all_inner_texts()]
            rows = []
            for tr in page.locator("table tbody tr").all():
                cells = [_clean(c) for c in tr.locator("td").all_inner_texts()]
                row = {"employee_name": employee, **dict(zip(headers, cells))}
                # The name cell carries a screen-reader-only "." after the title;
                # read just the visible title span and grab the detail-page link.
                link = tr.locator("td a.trailing-margin")
                row["issued_on"] = _iso_date(row["issued_on"])
                row["name"] = _clean(link.locator("span").first.inner_text())
                row["credential_type"] = _credential_type(row["name"])
                row["_href"] = link.evaluate("el => el.href")
                rows.append(row)

            detail = browser.new_page()
            for row in rows:
                row["expires_on"] = _expiration(detail, row.pop("_href"))
            return rows
        finally:
            browser.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url", nargs="?", default=DEFAULT_URL)
    ap.add_argument("-o", "--output", help="write JSON to this file instead of stdout")
    args = ap.parse_args()

    data = json.dumps(scrape_transcript(args.url), indent=2, ensure_ascii=False)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(data)
        print(f"Wrote {args.output}")
    else:
        print(data)


if __name__ == "__main__":
    main()
