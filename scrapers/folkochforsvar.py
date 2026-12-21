from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from .base import (
    BaseScraper,
    Event,
    clean_whitespace,
    compute_event_id,
    normalize_time,
    parse_swedish_date,
)


class FolkOchForsvarScraper(BaseScraper):
    source_id = "folkochforsvar"
    organizer = "Folk och Försvar"
    category = "Försvar"
    url = "https://folkochforsvar.se/event/"

    def _parse_detail(self, detail_url: str, fallback_title: str) -> Optional[Event]:
        html = self.fetch_html(detail_url)
        soup = BeautifulSoup(html, "html.parser")

        h1 = soup.find("h1")
        title = clean_whitespace(h1.get_text()) if h1 else fallback_title
        if not title:
            return None

        cal_box = soup.select_one("div.cal-date-place")
        cal_text = clean_whitespace(cal_box.get_text(" ")) if cal_box else ""

        # Extract ISO date(s) from cal-date-place, e.g. "2027-01-10 - 2027-01-12" or "2027-02-15 12:00 - 13:00"
        event_date = parse_swedish_date(cal_text)
        if not event_date:
            # Fallback to article text
            article = soup.find("article")
            if article:
                event_date = parse_swedish_date(article.get_text(" "))
        if not event_date:
            return None

        # Extract start/end time if present
        times = re.findall(r"\b(\d{1,2}[:.]\d{2})\b", cal_text)
        start_time = normalize_time(times[0]) if len(times) >= 1 else None
        end_time = normalize_time(times[1]) if len(times) >= 2 else None

        content_el = soup.select_one("div.post-content")
        content_text = clean_whitespace(content_el.get_text(" ")) if content_el else ""
        if not start_time and content_text:
            m_t = re.search(r"\bkl\.?\s*(\d{1,2}[:.]\d{2})(?:\s*[-–]\s*(\d{1,2}[:.]\d{2}))?", content_text, re.I)
            if m_t:
                start_time = normalize_time(m_t.group(1))
                end_time = normalize_time(m_t.group(2)) if m_t.group(2) else None

        # Determine location
        location = "Stockholm"
        combined = f"{title} {cal_text} {content_text}".lower()
        if any(k in combined for k in ("digitalt", "webbinarium", "livesänd", "sänds live", "streamas")):
            location = "Digitalt"
        elif "norrbotten" in combined:
            location = "Norrbotten"
        elif "sälen" in combined or "rikskonferensen" in combined:
            location = "Sälen / Digitalt"
        elif "göteborg" in combined:
            location = "Göteborg"
        elif "malmö" in combined:
            location = "Malmö"
        elif "stockholm" in combined:
            location = "Stockholm"

        # Determine access note
        access_note = "Öppet för alla"
        if "fullbokat" in combined or "fullsatt" in combined:
            access_note = "Fullbokat"
        elif "endast för inbjudna" in combined or "inbjudna gäster" in combined:
            access_note = "Endast inbjudna"
        elif "ungdomsförbund" in combined and "alumner" in combined:
            access_note = "Inbjudna / Alumner"
        elif "medlemsorganisationer" in combined and "endast" in combined:
            access_note = "Medlemmar"

        return Event(
            id=compute_event_id(self.source_id, detail_url, title, event_date),
            title=title,
            organizer=self.organizer,
            category=self.category,
            date=event_date,
            start_time=start_time,
            end_time=end_time,
            location=location,
            access_note=access_note,
            registration_url=detail_url,
            source=self.source_id,
        )

    def scrape(self) -> list[Event]:
        html = self.fetch_html()
        soup = BeautifulSoup(html, "html.parser")

        candidates: list[tuple[str, str]] = []
        seen: set[str] = set()
        for article in soup.select("article.type-event"):
            a = article.select_one("div.post-title a[href]") or article.find("a", href=True)
            if not a:
                continue
            href = str(a["href"])
            if href in seen:
                continue
            seen.add(href)
            h2 = article.find("h2")
            title = clean_whitespace(h2.get_text()) if h2 else ""
            candidates.append((href, title))

        events: list[Event] = []
        for detail_url, fallback_title in candidates[:12]:
            try:
                ev = self._parse_detail(detail_url, fallback_title)
                if ev:
                    events.append(ev)
            except Exception:
                continue

        return events
