from __future__ import annotations

import asyncio
import json
from typing import List, Optional

from playwright.async_api import async_playwright

from .models import Event


def _first(values: List[Optional[str]]) -> Optional[str]:
    for v in values:
        if v:
            return v
    return None


def _timezone_from_iso(dt: Optional[str]) -> Optional[str]:
    if not dt or "+" not in dt and "-" not in dt:
        return None
    # Expect formats like 2025-09-23T18:30:00.000+08:00 or ...-05:00
    try:
        offs = dt.split("T")[-1]
        if "+" in offs:
            sign = "+"
        elif "-" in offs:
            sign = "-"
        else:
            return None
        part = offs.split(sign, 1)[1]
        hhmm = part[:5]
        return f"GMT{sign}{hhmm}"
    except Exception:
        return None


async def scrape_detail_for_event(event: Event, *, headless: bool = True, timeout_seconds: int = 90) -> Event:
    if not event.url:
        return event

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(viewport={"width": 1280, "height": 1800})
        page = await context.new_page()
        await page.goto(str(event.url), wait_until="networkidle", timeout=timeout_seconds * 1000)
        await page.wait_for_load_state("networkidle")
        await page.wait_for_timeout(800)

        # 1) Try JSON-LD (application/ld+json)
        ld_title = None
        ld_desc = None
        ld_orgs: List[str] = []
        ld_start = None
        ld_end = None
        ld_location = None
        try:
            ldjson_texts = await page.eval_on_selector_all(
                'script[type="application/ld+json"]',
                'nodes => nodes.map(n => n.textContent)'
            )
            for txt in ldjson_texts:
                try:
                    data = json.loads(txt)
                except Exception:
                    continue
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    typ = item.get("@type") or item.get("type")
                    if isinstance(typ, list):
                        typ = typ[0]
                    if str(typ).lower() in ("event",):
                        ld_title = _first([item.get("name"), item.get("headline"), ld_title])
                        ld_desc = _first([item.get("description"), ld_desc])
                        start_date = item.get("startDate") or item.get("start_time")
                        end_date = item.get("endDate") or item.get("end_time")
                        if isinstance(start_date, str):
                            ld_start = start_date
                        if isinstance(end_date, str):
                            ld_end = end_date
                        organizer = item.get("organizer")
                        if organizer:
                            if isinstance(organizer, list):
                                for o in organizer:
                                    if isinstance(o, dict) and o.get("name"):
                                        ld_orgs.append(str(o.get("name")))
                            elif isinstance(organizer, dict) and organizer.get("name"):
                                ld_orgs.append(str(organizer.get("name")))
                        loc = item.get("location")
                        if isinstance(loc, dict):
                            ld_location = loc.get("name") or loc.get("address") or ld_location
                        elif isinstance(loc, str):
                            ld_location = loc
        except Exception:
            pass

        # 2) OpenGraph & meta
        og_title = None
        og_desc = None
        og_image = None
        try:
            og_title = await page.get_attribute('meta[property="og:title"]', 'content')
            og_desc = await page.get_attribute('meta[property="og:description"]', 'content')
            og_image = await page.get_attribute('meta[property="og:image"]', 'content')
        except Exception:
            pass

        # 3) Visible title
        visible_title = None
        try:
            visible_title = await page.get_by_role("heading", level=1).first.inner_text()
        except Exception:
            try:
                visible_title = await page.locator("h1").first.inner_text()
            except Exception:
                pass

        # 4) Organizer visible cues (English/Chinese)
        organizers: List[str] = []
        try:
            body_text = await page.locator("body").inner_text()
        except Exception:
            body_text = ""
        if body_text:
            import re
            m = re.search(r"^\s*By\s+(.+)$", body_text, flags=re.IGNORECASE | re.MULTILINE)
            if m:
                parts = re.split(r"\s*[,&|/、，]+\s*", m.group(1).strip())
                organizers.extend([p.strip() for p in parts if p.strip()])
            m2 = re.search(r"主办人[:：]\s*(.+)$", body_text, flags=re.MULTILINE)
            if m2:
                parts = re.split(r"\s*[,&|/、，]+\s*", m2.group(1).strip())
                organizers.extend([p.strip() for p in parts if p.strip()])

        # 5) Registration cues
        registration_required = None
        registration_status = None
        for token in ["Register", "Join", "报名", "申请加入", "Waitlist", "Sold Out", "需要审核"]:
            try:
                if await page.get_by_text(token).count() > 0:
                    registration_status = registration_status or token
                    if token in ("Register", "Join", "报名", "申请加入"):
                        registration_required = True
            except Exception:
                continue

        # 6) Description: main/article fallback
        description_text = None
        description_html = None
        try:
            main = page.locator("main").first
            description_html = await main.inner_html()
            description_text = await main.inner_text()
        except Exception:
            try:
                article = page.locator("article").first
                description_html = await article.inner_html()
                description_text = await article.inner_text()
            except Exception:
                pass

        await context.close()
        await browser.close()

    # Merge fields with sensible precedence
    event.detail_title = _first([ld_title, og_title, visible_title, event.detail_title, event.title])
    if not event.title and event.detail_title:
        event.title = event.detail_title

    combined_orgs = [*event.detail_organizers, *ld_orgs, *organizers]
    if combined_orgs:
        seen = set()
        dedup = []
        for o in combined_orgs:
            lo = o.strip()
            if lo and lo.lower() not in seen:
                seen.add(lo.lower())
                dedup.append(lo)
        event.detail_organizers = dedup
        if not event.organizers:
            event.organizers = dedup

    # Dates and timezone
    event.date_text = _first([ld_start, event.date_text])
    if ld_end:
        event.time_text = _first([f"{ld_start} -> {ld_end}", event.time_text])
    tz = _timezone_from_iso(ld_start) or _timezone_from_iso(ld_end)
    if tz:
        event.timezone_text = tz

    # Location
    event.location = _first([ld_location, event.location])

    # Registration/description
    event.registration_status = registration_status or event.registration_status
    if registration_required is not None:
        event.registration_required = registration_required
    event.description_text = _first([ld_desc, og_desc, description_text, event.description_text])
    event.description_html = description_html or event.description_html

    # Cover image
    if og_image and not event.cover_image_url:
        event.cover_image_url = og_image

    return event
