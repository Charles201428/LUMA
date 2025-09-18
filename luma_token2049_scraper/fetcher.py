from __future__ import annotations

import asyncio
from typing import Optional

from playwright.async_api import async_playwright


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


async def get_rendered_html(
    url: str,
    *,
    headless: bool = True,
    timeout_seconds: int = 60,
    max_scrolls: int = 50,
) -> str:
    """Load a page with Playwright and return the rendered HTML.

    Scrolls the page to load lazy/infinite content up to `max_scrolls` times
    or until the document height stops increasing for several iterations.
    """
    timeout_ms = timeout_seconds * 1000

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(
            viewport={"width": 1440, "height": 2000},
            user_agent=DEFAULT_USER_AGENT,
            locale="en-US",
        )
        page = await context.new_page()
        await page.goto(url, wait_until="networkidle", timeout=timeout_ms)

        # Ensure network is calm and give scripts time
        await page.wait_for_load_state("networkidle")
        await page.wait_for_timeout(2000)

        # Prefer waiting for a semantic element if possible
        content_ready = False
        try:
            await page.locator("h3").first.wait_for(timeout=8000)
            content_ready = True
        except Exception:
            pass
        if not content_ready:
            # Fallback to visible text tokens seen in event cards
            for token in ["By ", "Waitlist", "Sold Out", "+1"]:
                try:
                    await page.get_by_text(token).first.wait_for(timeout=3000)
                    content_ready = True
                    break
                except Exception:
                    continue
        if not content_ready:
            await page.wait_for_timeout(2000)

        # Scroll loop: require stability for a few iterations to break
        previous_height: Optional[int] = None
        stable_rounds = 0
        for _ in range(max_scrolls):
            current_height = await page.evaluate("document.body.scrollHeight")
            if previous_height is not None and current_height <= previous_height:
                stable_rounds += 1
            else:
                stable_rounds = 0
            if stable_rounds >= 3:
                break
            previous_height = current_height

            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_load_state("networkidle")
            await page.wait_for_timeout(1200)

        html = await page.content()
        await context.close()
        await browser.close()
        return html


def get_rendered_html_sync(
    url: str,
    *,
    headless: bool = True,
    timeout_seconds: int = 60,
    max_scrolls: int = 50,
) -> str:
    """Synchronous wrapper for get_rendered_html."""
    return asyncio.run(
        get_rendered_html(
            url,
            headless=headless,
            timeout_seconds=timeout_seconds,
            max_scrolls=max_scrolls,
        )
    )
