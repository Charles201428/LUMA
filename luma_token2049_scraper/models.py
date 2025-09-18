from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, HttpUrl, Field


class Event(BaseModel):
    """Structured representation of a Luma TOKEN2049 event card and details.

    Many fields are best-effort due to evolving DOM structures.
    """

    # Card-level fields
    title: str
    organizers: List[str] = Field(default_factory=list)
    location: Optional[str] = None
    status: Optional[str] = None  # e.g., "Sold Out", "Waitlist"
    price_text: Optional[str] = None  # e.g., "$49", "Free"
    attendees_count: Optional[int] = None  # e.g., 693

    cover_image_alt: Optional[str] = None
    cover_image_url: Optional[str] = None
    url: Optional[HttpUrl] = None

    # Deep detail fields (optional)
    detail_title: Optional[str] = None
    detail_organizers: List[str] = Field(default_factory=list)
    date_text: Optional[str] = None
    time_text: Optional[str] = None
    timezone_text: Optional[str] = None
    registration_status: Optional[str] = None  # e.g., Registration required / Waitlist / Sold Out
    registration_required: Optional[bool] = None

    description_text: Optional[str] = None
    description_html: Optional[str] = None

    raw_html: Optional[str] = None  # raw container HTML (debugging)


def event_fieldnames_for_csv() -> List[str]:
    return [
        "title",
        "organizers",
        "location",
        "status",
        "price_text",
        "attendees_count",
        "cover_image_alt",
        "cover_image_url",
        "url",
        # Deep fields
        "detail_title",
        "detail_organizers",
        "date_text",
        "time_text",
        "timezone_text",
        "registration_status",
        "registration_required",
        "description_text",
    ]


def event_to_csv_row(event: Event) -> dict:
    row = event.model_dump(mode="json")
    # Flatten lists
    row["organizers"] = "; ".join(event.organizers)
    row["detail_organizers"] = "; ".join(event.detail_organizers or [])
    # Exclude heavy fields
    row.pop("description_html", None)
    row.pop("raw_html", None)
    return row
