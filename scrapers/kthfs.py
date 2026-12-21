from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from .base import (
    STOCKHOLM_TZ,
    BaseScraper,
    Event,
    clean_whitespace,
    compute_event_id,
)

API_URL = "https://www.kthfinancesociety.org/api/events?limit=25&sort=-startDate"


def _extract_lexical_text(node: Any) -> str:
    """Recursively extract plain text from Payload CMS Lexical rich-text JSON."""
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        parts: list[str] = []
        if isinstance(node.get("text"), str):
            parts.append(node["text"])
        for key in ("root", "children"):
            if key in node:
                parts.append(_extract_lexical_text(node[key]))
        return " ".join(p for p in parts if p)
    if isinstance(node, list):
        return " ".join(_extract_lexical_text(item) for item in node)
    return ""


def _parse_iso_stockholm(iso_str: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    if not iso_str:
        return None, None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(STOCKHOLM_TZ)
        time_str = dt.strftime("%H:%M")
        # Payload stores date-only events as local midnight (00:00) or 23:59
        if time_str in ("00:00", "23:59"):
            return dt.date().isoformat(), None
        return dt.date().isoformat(), time_str
    except ValueError:
        return None, None


def _extract_access_note(title: str, description: str) -> str:
    combined = f"{title} {description}".lower()
    notes: list[str] = []

    if any(k in combined for k in ("female", "women", "kvinnor", "tjejer")):
        notes.append("Kvinnor / Women in Finance")
    if any(k in combined for k in ("apply", "application", "cv", "ansök", "selected students")):
        notes.append("Ansökan / Studenter")
    elif any(k in combined for k in ("kth students", "engineering students", "student")):
        notes.append("Studenter (KTH)")

    if any(k in combined for k in ("fullbokat", "sold out", "fully booked", "waitlist")):
        notes.append("Fullbokat")

    return " · ".join(notes) if notes else "Öppet för alla"


class KTHFinanceSocietyScraper(BaseScraper):
    source_id = "kthfs"
    organizer = "KTH Finance Society"
    category = "Finans"
    url = "https://www.kthfinancesociety.org/events"

    def scrape(self) -> list[Event]:
        resp = self.session.get(API_URL, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()

        events: list[Event] = []
        for doc in payload.get("docs", []):
            if doc.get("_status") and doc.get("_status") != "published":
                continue

            title = clean_whitespace(doc.get("title") or "")
            if not title:
                continue

            event_date, start_time = _parse_iso_stockholm(doc.get("startDate"))
            _, end_time = _parse_iso_stockholm(doc.get("endDate"))
            if not event_date:
                continue

            # If end_time equals start_time (placeholder), omit end_time
            if end_time == start_time:
                end_time = None

            desc_text = clean_whitespace(_extract_lexical_text(doc.get("description")))
            raw_location = clean_whitespace(doc.get("location") or "")
            if any(k in f"{raw_location} {desc_text}".lower() for k in ("digitalt", "online", "zoom", "webinar")):
                location = raw_location or "Digitalt"
            else:
                location = raw_location or "KTH / Stockholm"

            signup_url = clean_whitespace(doc.get("signupUrl") or "")
            reg_url = signup_url if signup_url.startswith("http") else self.url

            access_note = _extract_access_note(title, desc_text)

            events.append(
                Event(
                    id=compute_event_id(self.source_id, signup_url, title, event_date),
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
