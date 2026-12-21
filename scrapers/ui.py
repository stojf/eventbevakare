from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import (
    BaseScraper,
    Event,
    clean_whitespace,
    compute_event_id,
    normalize_time,
    parse_swedish_date,
)

BASE_URL = "https://www.ui.se"


class UIScraper(BaseScraper):
    source_id = "ui"
    organizer = "UI"
    category = "Försvar"
    url = "https://www.ui.se/evenemang/kommande/"

    def _enrich_from_detail(self, detail_url: str) -> tuple[str, str]:
        """Fetch detail page to extract exact venue/location and access restrictions."""
        location = "Stockholm"
        access_note = "Öppet för alla"
        try:
            html = self.fetch_html(detail_url)
            soup = BeautifulSoup(html, "html.parser")
            text = clean_whitespace(soup.get_text(" "))

            # Look for structured Plats field on UI detail pages
            m_place = re.search(
                r"\bPlats\s+(.+?)(?=\s+(?:Språk|Övrig information|Dela|Registrering|Tid|Datum|Kontakt|Anmäl)\b|$)",
                text,
            )
            if m_place:
                cand = clean_whitespace(m_place.group(1))
                if cand and len(cand) < 160:
                    location = "Digitalt" if any(k in cand.lower() for k in ("digital", "online", "zoom", "stream")) else cand
            elif any(k in text.lower() for k in ("webbinarium", "digitalt evenemang", "livesänds via", "zoom")):
                location = "Digitalt"

            lower = text.lower()
            if "fullbokat" in lower or "fullsatt" in lower:
                access_note = "Fullbokat"
            elif "endast för medlemmar" in lower:
                access_note = "Medlemmar"
            elif "endast för inbjudna" in lower:
                access_note = "Endast inbjudna"
            elif "föranmälan krävs" in lower:
                access_note = "Öppet för alla (föranmälan)"
        except Exception:
            pass
        return location, access_note

    def scrape(self) -> list[Event]:
        html = self.fetch_html()
        soup = BeautifulSoup(html, "html.parser")
        container = soup.find(id="main-search-container") or soup

        events: list[Event] = []
        seen_urls: set[str] = set()

        for block in container.select("div.block"):
            link_tag = block.select_one("a.block-link[href]")
            if not link_tag:
                continue
            href = str(link_tag["href"])
            if "/evenemang/" not in href:
                continue
            reg_url = urljoin(BASE_URL, href)
            if reg_url in seen_urls:
                continue
            seen_urls.add(reg_url)

            h2 = block.find("h2")
            title = clean_whitespace(h2.get_text()) if h2 else ""
            if not title:
                continue

            time_tag = block.select_one("time.date")
            event_date: Optional[str] = None
            start_time: Optional[str] = None
            end_time: Optional[str] = None

            if time_tag:
                dt_attr = str(time_tag.get("datetime") or time_tag.get("content") or "")
                event_date = parse_swedish_date(dt_attr) or parse_swedish_date(time_tag.get_text(" "))
                time_text = clean_whitespace(time_tag.get_text(" "))
                times = re.findall(r"\b(\d{1,2}[:.]\d{2})\b", time_text)
                if len(times) >= 1:
                    start_time = normalize_time(times[0])
                if len(times) >= 2:
                    end_time = normalize_time(times[1])
                if not start_time and dt_attr:
                    m_t = re.search(r"\b(\d{2}:\d{2})", dt_attr)
                    if m_t and m_t.group(1) != "00:00":
                        start_time = m_t.group(1)

            if not event_date:
                continue

            location, access_note = self._enrich_from_detail(reg_url)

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
