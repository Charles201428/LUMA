from __future__ import annotations

import re
from typing import List, Optional
from bs4 import BeautifulSoup, Tag

from .models import Event


ORGANIZERS_PREFIX = re.compile(r"^By\s+", re.IGNORECASE)
ATTENDEE_COUNT_PATTERN = re.compile(r"\+(\d{1,6})\b")
PRICE_PATTERN = re.compile(r"\$\s*\d+|free", re.IGNORECASE)
STATUS_WORDS = {"sold out", "waitlist", "wait-listed", "wait listed"}


def _nearest_link_href(node: Tag) -> Optional[str]:
    # Walk up ancestors looking for an <a href>
    current: Optional[Tag] = node
    for _ in range(5):
        if current is None:
            break
        if current.name == "a" and current.get("href"):
            return current.get("href")
        current = current.parent if isinstance(current.parent, Tag) else None

    # Look among descendants
    link = node.find("a", href=True)
    return link.get("href") if link else None


def _extract_cover_image(container: Tag) -> tuple[Optional[str], Optional[str]]:
    img = container.find("img")
    if img:
        return img.get("alt"), img.get("src")
    return None, None


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _split_organizers(text: str) -> List[str]:
    text = ORGANIZERS_PREFIX.sub("", text).strip()
    # Split by common separators
    parts = re.split(r"\s*[,&|/]+\s+|\s+&\s+", text)
    organizers = [p.strip() for p in parts if p and p.strip().lower() != "by"]
    # Remove duplicates while preserving order
    seen = set()
    unique = []
    for org in organizers:
        low = org.lower()
        if low not in seen:
            seen.add(low)
            unique.append(org)
    return unique


def parse_events(html: str) -> List[Event]:
    soup = BeautifulSoup(html, "lxml")

    # Scope to the Events section if we can find it
    events_root = None
    for h2 in soup.find_all(["h2", "h3"]):
        if h2.get_text(strip=True).lower() == "events":
            # Use the closest container around this heading
            events_root = h2.find_parent()
            break
    if events_root is None:
        events_root = soup

    events: List[Event] = []

    # Titles appear as H3s under the listing
    for title_node in events_root.find_all("h3"):
        title = title_node.get_text(strip=True)
        if not title:
            continue

        # Event container is likely a couple ancestors up, but fall back to section near the title
        container: Tag = title_node
        for _ in range(4):
            if container.parent and isinstance(container.parent, Tag):
                container = container.parent
            else:
                break

        # Gather nearby textual lines to infer fields
        lines: List[str] = []
        for s in container.stripped_strings:
            lines.append(_normalize_whitespace(s))

        # Reduce lines to a small window around the title occurrence
        try:
            idx = lines.index(title)
        except ValueError:
            idx = 0
        window = lines[max(0, idx - 3) : idx + 8]

        organizers: List[str] = []
        location: Optional[str] = None
        status: Optional[str] = None
        price_text: Optional[str] = None
        attendees_count: Optional[int] = None

        for token in window:
            low = token.lower()
            if ORGANIZERS_PREFIX.match(token):
                organizers = _split_organizers(token)
                continue
            if any(w in low for w in STATUS_WORDS):
                status = token
                continue
            if PRICE_PATTERN.search(low):
                price_text = token
                continue
            m = ATTENDEE_COUNT_PATTERN.search(token)
            if m:
                try:
                    attendees_count = int(m.group(1))
                except Exception:
                    pass
                continue

        # Heuristic for location: first line after title that looks like a place and is not other fields
        if location is None:
            for token in window[1:]:
                low = token.lower()
                if ORGANIZERS_PREFIX.match(token):
                    continue
                if any(w in low for w in STATUS_WORDS):
                    continue
                if PRICE_PATTERN.search(low):
                    continue
                if ATTENDEE_COUNT_PATTERN.search(token):
                    continue
                # Avoid generic words
                if len(token) > 1:
                    location = token
                    break

        cover_alt, cover_src = _extract_cover_image(container)
        href = _nearest_link_href(container)

        event = Event(
            title=title,
            organizers=organizers,
            location=location,
            status=status,
            price_text=price_text,
            attendees_count=attendees_count,
            cover_image_alt=cover_alt,
            cover_image_url=cover_src,
            url=href if href else None,
            raw_html=str(container),
        )
        events.append(event)

    # Deduplicate by title + url
    unique: dict[tuple[str, Optional[str]], Event] = {}
    for ev in events:
        key = (ev.title.strip().lower(), (str(ev.url).lower() if ev.url else None))
        if key not in unique:
            unique[key] = ev

    return list(unique.values())
