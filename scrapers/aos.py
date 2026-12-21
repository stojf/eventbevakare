from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Optional

from bs4 import BeautifulSoup

from .base import (
    STOCKHOLM_TZ,
    BaseScraper,
    Event,
    clean_whitespace,
    compute_event_id,
    normalize_time,
)

BASE_EVENT_URL = "https://www.aosstockholm.se/eventinformation-och-anm-lan/"


def _find_wix_event_lists(obj: Any) -> list[list[dict]]:
    found: list[list[dict]] = []
    if isinstance(obj, dict):
        if "events" in obj and isinstance(obj["events"], list):
            if obj["events"] and isinstance(obj["events"][0], dict) and "title" in obj["events"][0]:
                found.append(obj["events"])
        for v in obj.values():
            found.extend(_find_wix_event_lists(v))
    elif isinstance(obj, list):
        for v in obj:
            found.extend(_find_wix_event_lists(v))
    return found


def _parse_iso_to_stockholm(iso_str: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    if not iso_str:
        return None, None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(STOCKHOLM_TZ)
        return dt.date().isoformat(), dt.strftime("%H:%M")
    except ValueError:
        return None, None


class AOSScraper(BaseScraper):
    source_id = "aos"
    organizer = "AOS"
    category = "Försvar"
    url = "https://www.aosstockholm.se/"

    def scrape(self) -> list[Event]:
        html = self.fetch_html()
        soup = BeautifulSoup(html, "html.parser")

        warmup = soup.find("script", id="wix-warmup-data")
        if not warmup or not warmup.string:
            return []

        data = json.loads(warmup.string)
        event_lists = _find_wix_event_lists(data)

        events: list[Event] = []
        seen_slugs: set[str] = set()

        for ev_list in event_lists:
            for item in ev_list:
                slug = str(item.get("slug") or "")
                title = clean_whitespace(item.get("title") or "")
                if not title:
                    continue
                dedup_key = slug or title
                if dedup_key in seen_slugs:
                    continue
                seen_slugs.add(dedup_key)

                scheduling = item.get("scheduling") or {}
                cfg = scheduling.get("config") or {}
                event_date, start_time = _parse_iso_to_stockholm(cfg.get("startDate"))
                _, end_time = _parse_iso_to_stockholm(cfg.get("endDate"))

                # Prefer Wix formatted local times when endDateHidden is set
                if scheduling.get("startTimeFormatted"):
                    start_time = normalize_time(scheduling.get("startTimeFormatted")) or start_time
                if cfg.get("endDateHidden"):
                    end_time = None
                elif scheduling.get("endTimeFormatted"):
                    end_time = normalize_time(scheduling.get("endTimeFormatted")) or end_time

                if not event_date:
                    continue

                loc_obj = item.get("location") or {}
                loc_type = loc_obj.get("type")
                loc_name = clean_whitespace(loc_obj.get("name") or "")
                loc_addr = clean_whitespace(loc_obj.get("address") or "")
                if loc_type == 1 or any(k in loc_name.lower() for k in ("digital", "online", "zoom", "teams")):
                    location = "Digitalt"
                elif loc_name:
                    location = loc_name
                elif loc_addr:
                    location = loc_addr
                else:
                    location = "Stockholm"

                reg = item.get("registration") or {}
                external_url = (reg.get("external") or {}).get("registration")
                reg_url = external_url or (f"{BASE_EVENT_URL}{slug}" if slug else self.url)

                notes: list[str] = []
                if reg.get("restrictedTo") not in (None, 0):
                    notes.append("Medlemmar")
                ticketing = reg.get("ticketing") or {}
                if ticketing.get("soldOut") is True and item.get("status") != 2:
                    notes.append("Fullbokat")
                access_note = " · ".join(notes) if notes else "Öppet för alla"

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
