from __future__ import annotations

import asyncio
from urllib.parse import urlparse
from typing import List, Optional, Set

from playwright.async_api import async_playwright, ElementHandle

from .models import Event


DEFAULT_URL = "https://luma.com/token2049"

RESERVED_PATH_PREFIXES = {
    "discover",
    "signin",
    "token2049",
    "crypto",
    "signal",
    "start",
    "map",
    "about",
    "help",
}


def _is_luma_event_like_href(href: Optional[str]) -> bool:
    if not href:
        return False
    try:
        u = urlparse(href)
    except Exception:
        return False
    if u.netloc not in ("luma.com", "www.luma.com"):
        return False
    path = u.path.strip("/")
    if not path:
        return False
    # Only single-segment slugs (e.g., /yxvop86t or /CoinFerenceXSG)
    if "/" in path:
        return False
    # Exclude reserved paths
    for pref in RESERVED_PATH_PREFIXES:
        if path.lower().startswith(pref):
            return False
    # Exclude social and external (already handled by domain check)
    return True


async def collect_event_urls_async(url: str = DEFAULT_URL, *, headless: bool = True, timeout_seconds: int = 180) -> List[str]:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(viewport={"width": 1440, "height": 2000})
        page = await context.new_page()
        await page.goto(url, wait_until="networkidle", timeout=timeout_seconds * 1000)
        await page.wait_for_load_state("networkidle")
        await page.wait_for_timeout(1200)

        # Click Upcoming tab if exists
        try:
            upcoming = page.get_by_text("Upcoming")
            if await upcoming.count() > 0:
                await upcoming.first.click(timeout=3000)
                await page.wait_for_timeout(600)
        except Exception:
            pass

        hrefs: Set[str] = set()
        stagnant_rounds = 0
        for _ in range(300):
            # Collect anchors on the page
            batch = await page.eval_on_selector_all(
                "a",
                "els => Array.from(els).map(a => a.href)",
            )
            new_count = 0
            for h in batch:
                if _is_luma_event_like_href(h):
                    if h not in hrefs:
                        hrefs.add(h)
                        new_count += 1

            if new_count == 0:
                stagnant_rounds += 1
            else:
                stagnant_rounds = 0
            if stagnant_rounds >= 6:
                break

            await page.evaluate("window.scrollBy(0, Math.floor(window.innerHeight * 0.9))")
            await page.wait_for_timeout(500)
            await page.wait_for_load_state("networkidle")

        await context.close()
        await browser.close()
        return sorted(hrefs)


def collect_event_urls(url: str = DEFAULT_URL, *, headless: bool = True, timeout_seconds: int = 180) -> List[str]:
    return asyncio.run(collect_event_urls_async(url=url, headless=headless, timeout_seconds=timeout_seconds))


# Existing card-based scraper remains below

def _is_event_href(href: Optional[str]) -> bool:
    if not href:
        return False
    href = href.lower()
    return "/event/" in href or "/e/" in href


async def _ascend_container(el: ElementHandle, max_levels: int = 10) -> ElementHandle:
    current = el
    for _ in range(max_levels):
        parent = await current.evaluate_handle(
            """
            (node) => {
                if (!node) return null;
                const root = node.getRootNode();
                if (node.parentElement) return node.parentElement;
                if (root && root.host) return root.host; // cross shadow root
                return null;
            }
            """
        )
        try:
            is_null = await parent.evaluate("n => n === null")
        except Exception:
            is_null = True
        if is_null:
            break
        current = parent  # type: ignore[assignment]
    return current


async def _extract_from_container(container: ElementHandle) -> Optional[Event]:
    title = await container.evaluate(
        "c => { const h3 = c.querySelector('h3'); return h3 ? h3.textContent.trim() : ''; }"
    )
    url = await container.evaluate(
        "c => \n            { const h3 = c.querySelector('h3');\n            let a = h3 ? h3.closest('a') : null;\n            if (!a) a = c.querySelector('a');\n            return a && a.href ? a.href : null;\n        }"
    )
    organizers_text = await container.evaluate(
        "c => {\n            const candidates = Array.from(c.querySelectorAll('*'))\n              .map(n => (n.textContent||'').trim())\n              .filter(t => /^By\\s+/i.test(t));\n            return candidates.length ? candidates[0] : null;\n        }"
    )
    organizers: List[str] = []
    if organizers_text:
        text = str(organizers_text)
        text = text.replace("By ", "").strip()
        import re
        parts = re.split(r"\\s*[,&|/]+\\s+|\\s+&\\s+", text)
        organizers = [p.strip() for p in parts if p.strip()]

    location = await container.evaluate(
        "c => {\n            const all = Array.from(c.querySelectorAll('*'))\n              .map(n => (n.textContent||'').trim())\n              .filter(t => t);\n            const title = c.querySelector('h3')?.textContent?.trim() || '';\n            const idx = all.indexOf(title);\n            const window = all.slice(Math.max(0, idx+1), idx+8);\n            const isPrice = t => /\\$\\s*\\d+|free/i.test(t);\n            const isCount = t => /\\+\\d{1,6}\\b/.test(t);\n            const isStatus = t => /(sold out|waitlist|wait-listed|wait listed)/i.test(t);\n            for (const t of window) {\n                if (/^By\\s+/i.test(t)) continue;\n                if (isPrice(t) || isCount(t) || isStatus(t)) continue;\n                if (t.length > 1) return t;\n            }\n            return null;\n        }"
    )

    status = await container.evaluate(
        "c => {\n            const all = Array.from(c.querySelectorAll('*'))\n              .map(n => (n.textContent||'').trim());\n            for (const t of all) {\n                if (/(sold out|waitlist|wait-listed|wait listed)/i.test(t)) return t;\n            }\n            return null;\n        }"
    )

    price_text = await container.evaluate(
        "c => {\n            const all = Array.from(c.querySelectorAll('*'))\n              .map(n => (n.textContent||'').trim());\n            for (const t of all) {\n                if (/\\$\\s*\\d+|free/i.test(t)) return t;\n            }\n            return null;\n        }"
    )

    attendees_count = await container.evaluate(
        "c => {\n            const all = Array.from(c.querySelectorAll('*'))\n              .map(n => (n.textContent||''));\n            for (const t of all) {\n                const m = t.match(/\\+(\\d{1,6})\\b/);\n                if (m) return parseInt(m[1], 10);\n            }\n            return null;\n        }"
    )

    cover_alt = await container.evaluate(
        "c => { const img = c.querySelector('img'); return img ? (img.getAttribute('alt') || null) : null; }"
    )
    cover_src = await container.evaluate(
        "c => { const img = c.querySelector('img'); return img ? (img.getAttribute('src') || null) : null; }"
    )

    ev = Event(
        title=title or "",
        organizers=organizers,
        location=location or None,
        status=status or None,
        price_text=price_text or None,
        attendees_count=attendees_count if isinstance(attendees_count, int) else None,
        cover_image_alt=cover_alt or None,
        cover_image_url=cover_src or None,
        url=(url or None),
    )
    return ev


async def scrape_events_async(url: str = DEFAULT_URL, *, headless: bool = True, timeout_seconds: int = 180) -> List[Event]:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(viewport={"width": 1440, "height": 2000})
        page = await context.new_page()
        await page.goto(url, wait_until="networkidle", timeout=timeout_seconds * 1000)
        await page.wait_for_load_state("networkidle")
        await page.wait_for_timeout(1500)

        try:
            upcoming = page.get_by_text("Upcoming")
            if await upcoming.count() > 0:
                await upcoming.first.click(timeout=3000)
                await page.wait_for_timeout(600)
        except Exception:
            pass

        collected: dict[tuple[str, Optional[str]], Event] = {}
        stagnant_rounds = 0
        for _ in range(300):
            # Collect via anchors first
            anchors = await page.eval_on_selector_all("a", "els => els.map(a => a.href)")
            for href in anchors:
                if _is_luma_event_like_href(href):
                    # Construct minimal event with URL; title to be filled from container lookup if possible
                    key = ("", href.lower())
                    if key not in collected:
                        collected[key] = Event(title="", url=href)

            # Also try card containers near h3s
            headings = page.locator("h3")
            try:
                count = await headings.count()
            except Exception:
                count = 0
            for i in range(count):
                h = headings.nth(i)
                handle = await h.element_handle()
                if handle is None:
                    continue
                container = await _ascend_container(handle, max_levels=8)
                try:
                    ev = await _extract_from_container(container)
                    if ev:
                        key = (ev.title.strip().lower(), (str(ev.url).lower() if ev.url else None))
                        if key not in collected:
                            collected[key] = ev
                except Exception:
                    continue

            before = len(collected)
            await page.evaluate("window.scrollBy(0, Math.floor(window.innerHeight * 0.9))")
            await page.wait_for_timeout(500)
            await page.wait_for_load_state("networkidle")
            after = len(collected)
            if after == before:
                stagnant_rounds += 1
            else:
                stagnant_rounds = 0
            if stagnant_rounds >= 6:
                break

        await context.close()
        await browser.close()
        # Return only entries that have at least a URL
        return [ev for ev in collected.values() if ev.url]


def scrape_events(url: str = DEFAULT_URL, *, headless: bool = True, timeout_seconds: int = 180) -> List[Event]:
    return asyncio.run(scrape_events_async(url=url, headless=headless, timeout_seconds=timeout_seconds))
