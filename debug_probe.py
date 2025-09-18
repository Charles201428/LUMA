import asyncio
from playwright.async_api import async_playwright

URL = "https://luma.com/token2049"


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(viewport={"width": 1440, "height": 2000})
        page = await context.new_page()
        await page.goto(URL, wait_until="networkidle", timeout=90000)
        await page.wait_for_load_state("networkidle")
        await page.wait_for_timeout(3000)

        # Count h3 headings using accessible role
        h3_locator = page.get_by_role("heading", level=3)
        try:
            h3_count = await h3_locator.count()
        except Exception:
            h3_count = -1
        print(f"h3_count={h3_count}")
        if h3_count and h3_count > 0:
            texts = await h3_locator.all_inner_texts()
            print("sample_h3=", texts[:10])

        # Try to find texts that look like organizers or badges
        for token in ["By ", "Waitlist", "Sold Out", "+1", "Singapore"]:
            try:
                loc = page.get_by_text(token).first
                await loc.wait_for(timeout=5000)
                text = await loc.inner_text()
                print(f"found_token='{token}': {text[:120]!r}")
            except Exception:
                print(f"token_not_found='{token}'")

        await page.screenshot(path="page.png", full_page=True)
        print("Saved screenshot to page.png")

        await context.close()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
