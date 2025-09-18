from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import List

import click

from .fetcher import get_rendered_html_sync
from .models import Event, event_fieldnames_for_csv, event_to_csv_row
from .parser import parse_events
from .playwright_extract import scrape_events as pw_scrape_events
from .playwright_extract import collect_event_urls
from .detail_scraper import scrape_detail_for_event


DEFAULT_URL = "https://luma.com/token2049"


@click.group()
def cli() -> None:
    pass


@cli.command()
@click.option("--url", "url", default=DEFAULT_URL, show_default=True, help="Page URL to scrape")
@click.option(
    "--format",
    "format_",
    type=click.Choice(["json", "csv", "jsonl"], case_sensitive=False),
    default="json",
    show_default=True,
    help="Primary output format",
)
@click.option(
    "--output",
    "output",
    default="-",
    show_default=True,
    help="Output file path or '-' for stdout",
)
@click.option("--headless/--no-headless", default=True, show_default=True, help="Run browser headless")
@click.option("--timeout", "timeout", default=120, show_default=True, help="Timeout seconds")
@click.option("--max-scrolls", "max_scrolls", default=40, show_default=True, help="Max scroll iterations (fallback)")
@click.option("--fallback-bs4", is_flag=True, default=False, help="Use HTML+BeautifulSoup parser instead of Playwright-native extractor")
@click.option("--deep", is_flag=True, default=False, help="Fetch each event's detail page for full info")
@click.option("--also-csv", is_flag=True, default=False, help="Also write a CSV file next to JSON output")
@click.option("--limit", type=int, default=0, show_default=True, help="Limit number of events (0 = no limit)")
@click.option("--per-item-dir", type=click.Path(file_okay=False), default=None, help="Directory to write one JSON per event")
@click.option("--concurrency", type=int, default=4, show_default=True, help="Number of parallel detail fetchers in deep mode")
def scrape(url: str, format_: str, output: str, headless: bool, timeout: int, max_scrolls: int, fallback_bs4: bool, deep: bool, also_csv: bool, limit: int, per_item_dir: str | None, concurrency: int) -> None:
    """Scrape events and export in the desired format."""
    # Step 1: collect events/cards from the listing page
    if not fallback_bs4:
        events: List[Event] = pw_scrape_events(url=url, headless=headless, timeout_seconds=timeout)
    else:
        html = get_rendered_html_sync(
            url,
            headless=headless,
            timeout_seconds=timeout,
            max_scrolls=max_scrolls,
        )
        events = parse_events(html)

    # If deep mode requested and we failed to collect cards, fallback to URL collection
    if deep and not events:
        candidate_urls = collect_event_urls(url=url, headless=headless, timeout_seconds=timeout)
        events = [Event(title="", url=u) for u in candidate_urls]

    # Apply limit before deep fetch
    if limit and limit > 0:
        events = events[:limit]

    # Step 2: deep scraping of detail pages
    if deep and events:
        events = run_deep(events, headless=headless, timeout_seconds=timeout, concurrency=max(1, concurrency))

    # Convert to serializable dicts
    records = [e.model_dump(mode="json") for e in events]
    if format_.lower() != "jsonl":
        for r in records:
            r.pop("raw_html", None)
            r.pop("description_html", None)

    # Optional per-item JSONs
    if per_item_dir:
        out_dir = Path(per_item_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for idx, e in enumerate(events, start=1):
            slug = None
            if e.url:
                try:
                    slug = str(e.url).rstrip("/").split("/")[-1]
                except Exception:
                    slug = None
            name = slug or (e.title[:50].strip().replace(" ", "_") or f"event_{idx}")
            filepath = out_dir / f"{idx:03d}_{name}.json"
            with filepath.open("w", encoding="utf-8") as f:
                json.dump(e.model_dump(mode="json"), f, ensure_ascii=False, indent=2)

    # Primary output
    if output == "-":
        _write_to_stream(sys.stdout, records, format_)
    else:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8", newline="") as f:
            _write_to_stream(f, records, format_)
        click.echo(f"Wrote {len(records)} events to {out_path}")

        # Optional CSV alongside JSON
        if also_csv:
            csv_path = out_path.with_suffix(".csv")
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                fieldnames = event_fieldnames_for_csv()
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for e in events:
                    writer.writerow(event_to_csv_row(e))
            click.echo(f"Also wrote CSV to {csv_path}")


def run_deep(events: List[Event], *, headless: bool, timeout_seconds: int, concurrency: int) -> List[Event]:
    import asyncio

    sem = asyncio.Semaphore(concurrency)

    async def _wrap(ev: Event) -> Event:
        async with sem:
            try:
                return await _async_scrape(ev)
            except Exception:
                return ev

    async def _async_scrape(ev: Event) -> Event:
        from .detail_scraper import scrape_detail_for_event as _scrape
        return await _scrape(ev, headless=headless, timeout_seconds=timeout_seconds)

    async def _runner() -> List[Event]:
        tasks = [asyncio.create_task(_wrap(ev)) for ev in events]
        return await asyncio.gather(*tasks)

    return asyncio.run(_runner())


def _write_to_stream(stream, records: List[dict], format_: str) -> None:
    fmt = format_.lower()
    if fmt == "json":
        json.dump(records, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    elif fmt == "jsonl":
        for r in records:
            stream.write(json.dumps(r, ensure_ascii=False) + "\n")
    elif fmt == "csv":
        fieldnames = event_fieldnames_for_csv()
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for r in records:
            row = {k: r.get(k) for k in fieldnames}
            if isinstance(row.get("organizers"), list):
                row["organizers"] = "; ".join(row["organizers"])  # pragma: no cover
            if isinstance(row.get("detail_organizers"), list):
                row["detail_organizers"] = "; ".join(row["detail_organizers"])  # pragma: no cover
            writer.writerow(row)
    else:
        raise click.UsageError(f"Unsupported format: {format_}")


if __name__ == "__main__":
    cli()
