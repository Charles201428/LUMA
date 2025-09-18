import asyncio
from playwright.async_api import async_playwright

URL = "https://luma.com/token2049"


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        ctx = await browser.new_context(viewport={"width": 1440, "height": 2000})
        page = await ctx.new_page()
        await page.goto(URL, wait_until="networkidle", timeout=120_000)
        await page.wait_for_timeout(1500)

        # Scroll a bit to load
        for _ in range(6):
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await page.wait_for_timeout(400)

        # Print sample anchor hrefs
        hrefs = await page.eval_on_selector_all(
            "a",
            "els => els.slice(0, 200).map(a => a.href)",
        )
        print("total_anchors_sample=", len(hrefs))
        for h in hrefs[:50]:
            print("ANCHOR:", h)

        # For each h3, find closest and descendant anchors
        h3_info = await page.evaluate(
            """
            () => {
              const hs = Array.from(document.querySelectorAll('h3'));
              return hs.slice(0, 50).map(h => {
                const text = (h.textContent||'').trim();
                const closestA = h.closest('a');
                const descA = h.querySelector('a');
                return { text, closest: closestA ? closestA.href : null, desc: descA ? descA.href : null };
              })
            }
            """
        )
        for i, info in enumerate(h3_info):
            print(f"H3[{i}]: {info}")

        await ctx.close()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
