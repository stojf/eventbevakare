from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .base import (
    STOCKHOLM_TZ,
    SWEDISH_MONTHS,
    BaseScraper,
    Event,
    clean_whitespace,
    compute_event_id,
    normalize_time,
)

BASE_URL = "https://www.nordnet.se"


def _infer_upcoming_date(raw_time: str, today: date) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Parse Nordnet startTime strings like 'Dag och tid: 2 december 17:15' or '15 januari 2027 12:00-13:00'."""
    text = clean_whitespace(raw_time)
    if not text:
        return None, None, None

    # Extract times (e.g. 17:15 or 12:00 - 13:00 or 12.00–13.00)
    times = re.findall(r"\b(\d{1,2}[:.]\d{2})\b", text)
    start_time = normalize_time(times[0]) if len(times) >= 1 else None
    end_time = normalize_time(times[1]) if len(times) >= 2 else None

    # Explicit ISO date
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if iso:
        return f"{iso.group(1)}-{iso.group(2)}-{iso.group(3)}", start_time, end_time

    lower = text.lower()
    m = re.search(
        r"\b(\d{1,2})\s+(" + "|".join(SWEDISH_MONTHS.keys()) + r")\.?(?:\s+(\d{4}))?\b",
        lower,
    )
    if not m:
        return None, start_time, end_time

    day = int(m.group(1))
    month = SWEDISH_MONTHS[m.group(2)]
    if m.group(3):
        year = int(m.group(3))
    else:
        year = today.year
        try:
            candidate = date(year, month, day)
        except ValueError:
            return None, start_time, end_time
        # For upcoming events without explicit year, wrap to next year if date is >30 days in the past
        if (today - candidate).days > 30:
            year += 1

    try:
        return date(year, month, day).isoformat(), start_time, end_time
    except ValueError:
        return None, start_time, end_time


def _extract_access_note(title: str, description: str, url: str) -> str:
    combined = f"{title} {description} {url}".lower()
    notes: list[str] = []

    if "private banking" in combined:
        notes.append("Private Banking")
    if "female network" in combined or "femalenetwork" in combined:
        notes.append("Nordnet Female Network")
    if "active trading" in combined:
        notes.append("Active Trading")
    if "endast för inbjudna" in combined or "exklusivt för medlemmar" in combined:
        notes.append("Medlemmar")

    if any(k in combined for k in ("fullbokat", "slutsålt", "väntelista", "inga platser kvar")):
        notes.append("Fullbokat")
    elif any(
        k in combined
        for k in (
            "få platser kvar",
            "snart fullbokat",
            "begränsat antal platser",
            "antalet platser är begränsat",
            "platserna brukar gå åt snabbt",
        )
    ):
        notes.append("Få platser kvar")

    return " · ".join(notes) if notes else "Öppet för alla"


def _extract_location(title: str, description: str, url: str) -> str:
    combined = f"{title} {description} {url}".lower()

    if any(k in combined for k in ("digitalt", "webbinarium", "webinar", "youtube", "livesänd", "online", "teams", "zoom")):
        return "Digitalt"

    known_places = [
        ("nalen", "Nalen, Stockholm"),
        ("berns", "Berns, Stockholm"),
        ("nasdaq", "Nasdaq, Stockholm"),
        ("stockholm", "Stockholm"),
        ("malmö", "Malmö"),
        ("göteborg", "Göteborg"),
        ("umeå", "Umeå"),
        ("uppsala", "Uppsala"),
        ("linköping", "Linköping"),
        ("almedalen", "Almedalen, Visby"),
        ("visby", "Visby"),
    ]
    for kw, label in known_places:
        if kw in combined:
            return label

    return "Stockholm"


class NordnetScraper(BaseScraper):
    source_id = "nordnet"
    organizer = "Nordnet"
    category = "Finans"
    url = "https://www.nordnet.se/events"

    def scrape(self) -> list[Event]:
        html = self.fetch_html()
        soup = BeautifulSoup(html, "html.parser")
        main = soup.find("main") or soup

        # Nordnet renders upcoming events before the "Tidigare event" heading.
        # Stop collecting once we reach the "Tidigare event" section.
        past_heading = None
        for h in main.find_all(["h1", "h2", "h3"]):
            if "tidigare event" in clean_whitespace(h.get_text()).lower():
                past_heading = h
                break

        # Collect entry containers that appear BEFORE past_heading
        upcoming_entry_ids: list[str] = []
        entry_elements: dict[str, list[Tag]] = {}

        for el in main.descendants:
            if el is past_heading:
                break
            if isinstance(el, Tag) and el.has_attr("data-contentful-entry-id"):
                eid = str(el["data-contentful-entry-id"])
                if eid not in entry_elements:
                    upcoming_entry_ids.append(eid)
                    entry_elements[eid] = []
                entry_elements[eid].append(el)

        today = datetime.now(STOCKHOLM_TZ).date()
        events: list[Event] = []

        for eid in upcoming_entry_ids:
            fields: dict[str, Tag] = {}
            card_link: Optional[str] = None
            for tag in entry_elements[eid]:
                fid = tag.get("data-contentful-field-id")
                if fid:
                    fields[str(fid)] = tag
                if not card_link:
                    # Look for enclosing <a> or child <a> pointing to /events/...
                    parent_a = tag.find_parent("a", href=True)
                    if parent_a and "/events" in parent_a["href"]:
                        card_link = parent_a["href"]
                    else:
                        child_a = tag.find("a", href=True)
                        if child_a and "/events" in child_a["href"]:
                            card_link = child_a["href"]

            title = clean_whitespace(fields["name"].get_text()) if "name" in fields else ""
            raw_time = clean_whitespace(fields["startTime"].get_text()) if "startTime" in fields else ""
            description = clean_whitespace(fields["description"].get_text(" ")) if "description" in fields else ""

            if not title:
                continue

            event_date, start_time, end_time = _infer_upcoming_date(raw_time, today)
            if not event_date:
                continue

            reg_url = urljoin(BASE_URL, card_link) if card_link else self.url
            access_note = _extract_access_note(title, description, reg_url)
            location = _extract_location(title, description, reg_url)

            events.append(
                Event(
                    id=compute_event_id(self.source_id, reg_url if card_link else "", title, event_date),
                    title=title,
                    organizer=self.organizer,
                    category=self.category,
                    date=event_date,
                    start_time=start_time,
                    end_time=end_time,
                    location=location,
                    access_note=access_note,
                    registration_url=reg_url,
                    source=self.source_id,
                )
            )

        return events
