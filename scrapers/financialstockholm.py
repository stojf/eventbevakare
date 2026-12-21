from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from bs4 import BeautifulSoup

from .base import (
    STOCKHOLM_TZ,
    SWEDISH_MONTHS,
    BaseScraper,
    Event,
    clean_whitespace,
    compute_event_id,
    normalize_time,
)

WP_API_URL = "https://financialstockholm.com/wp-json/wp/v2/posts?categories=8&per_page=15"

KNOWN_VENUES = [
    ("sheraton", "Sheraton Stockholm Hotel"),
    ("scandic continental", "Scandic Continental, Stockholm"),
    ("anglais", "Hotel Anglais, Stureplan, Stockholm"),
    ("at six", "Hotel At Six, Stockholm"),
    ("grand hôtel", "Grand Hôtel, Stockholm"),
    ("grand hotel", "Grand Hôtel, Stockholm"),
    ("waterfront", "Stockholm Waterfront"),
    ("berns", "Berns, Stockholm"),
]


def _parse_event_date(text: str, published_iso: str) -> Optional[str]:
    """Extract event date from title/content, inferring year from post publication date."""
    pub_year = datetime.now(STOCKHOLM_TZ).year
    pub_date: Optional[date] = None
    if published_iso and len(published_iso) >= 10:
        try:
            pub_date = date.fromisoformat(published_iso[:10])
            pub_year = pub_date.year
        except ValueError:
            pass

    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if iso:
        return f"{iso.group(1)}-{iso.group(2)}-{iso.group(3)}"

    lower = text.lower()
    m = re.search(
        r"\b(\d{1,2})\s+(" + "|".join(SWEDISH_MONTHS.keys()) + r")\.?(?:\s+(\d{4}))?\b",
        lower,
    )
    if not m:
        return None

    day = int(m.group(1))
    month = SWEDISH_MONTHS[m.group(2)]
    if m.group(3):
        year = int(m.group(3))
    else:
        year = pub_year
        if pub_date:
            try:
                cand = date(year, month, day)
                # If an invitation is published in Dec for a Jan/Feb event, roll to next year
                if (pub_date - cand).days > 45:
                    year += 1
            except ValueError:
                return None

    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _extract_location(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("webbinarium", "digitalt", "livesänd", "online")):
        return "Digitalt"
    for kw, label in KNOWN_VENUES:
        if kw in lower:
            return label
    return "Stockholm"


class FinancialStockholmScraper(BaseScraper):
    source_id = "financialstockholm"
    organizer = "Financial Stockholm"
    category = "Finans"
    url = "https://financialstockholm.com/"

    def scrape(self) -> list[Event]:
        resp = self.session.get(WP_API_URL, timeout=self.timeout)
        resp.raise_for_status()
        posts = resp.json()

        events: list[Event] = []
        for post in posts:
            raw_title = (post.get("title") or {}).get("rendered") or ""
            title = clean_whitespace(BeautifulSoup(raw_title, "html.parser").get_text())
            if not title:
                continue

            lower_title = title.lower()
            # Skip post-event recap/recording articles
            if any(k in lower_title for k in ("se inspelning", "inspelningar från", "från investeringsmötet")):
                continue

            raw_content = (post.get("content") or {}).get("rendered") or ""
            content_text = clean_whitespace(BeautifulSoup(raw_content, "html.parser").get_text(" "))
            published = str(post.get("date") or "")

            event_date = _parse_event_date(title, published) or _parse_event_date(content_text, published)
            if not event_date:
                continue

            # Extract time if present
            times = re.findall(r"\bkl\.?\s*(\d{1,2}[:.]\d{2})\b", content_text, re.I)
            if not times:
                times = re.findall(r"\b(\d{1,2}:\d{2})\b", content_text)
            start_time = normalize_time(times[0]) if len(times) >= 1 else None
            end_time = normalize_time(times[1]) if len(times) >= 2 else None

            combined = f"{title} {content_text}"
            location = _extract_location(combined)
            access_note = "Fullbokat" if "fullbokat" in combined.lower() else "Öppet för alla"
            reg_url = str(post.get("link") or self.url)

            events.append(
                Event(
                    id=compute_event_id(self.source_id, reg_url, title, event_date),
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
