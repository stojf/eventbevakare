from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import (
    STOCKHOLM_TZ,
    BaseScraper,
    Event,
    clean_whitespace,
    compute_event_id,
    normalize_time,
)

BASE_URL = "https://www.houseoffinance.se"

EN_MONTHS: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def _parse_shof_date(month_str: str, day_str: str, href: str, today: date) -> Optional[str]:
    m_num = EN_MONTHS.get(month_str.strip().lower())
    if not m_num:
        return None
    try:
        day = int(day_str.strip())
    except ValueError:
        return None

    m_year = re.search(r"/(202\d)/", href)
    if m_year:
        year = int(m_year.group(1))
    else:
        year = today.year
        try:
            cand = date(year, m_num, day)
        except ValueError:
            return None
        if (today - cand).days > 30:
            year += 1

    try:
        return date(year, m_num, day).isoformat()
    except ValueError:
        return None


class SHoFScraper(BaseScraper):
    source_id = "shof"
    organizer = "Swedish House of Finance"
    category = "Finans"
    url = "https://www.houseoffinance.se/"

    def _enrich_from_detail(self, detail_url: str, category_label: str) -> tuple[Optional[str], Optional[str], str, str]:
        start_time: Optional[str] = None
        end_time: Optional[str] = None
        location = "Handelshögskolan, Stockholm"

        cat_lower = category_label.lower()
        if "closed door" in cat_lower or "invitation" in cat_lower:
            access_note = "Endast inbjudna"
        elif "brown bag" in cat_lower or "academic" in cat_lower:
            access_note = "Akademiskt seminarium"
        else:
            access_note = "Öppet för alla"

        try:
            html = self.fetch_html(detail_url)
            soup = BeautifulSoup(html, "html.parser")
            main = soup.find("main") or soup
            text = clean_whitespace(main.get_text(" "))

            # Match patterns like "Time : 08:00 to 09:00" or "Time: 12:00 - 13:30" or "09:00 AM"
            m_time = re.search(
                r"\bTime\s*:?\s*(\d{1,2}[:.]\d{2})(?:\s*(?:to|-|–)\s*(\d{1,2}[:.]\d{2}))?",
                text,
                re.I,
            )
            if m_time:
                start_time = normalize_time(m_time.group(1))
                end_time = normalize_time(m_time.group(2)) if m_time.group(2) else None

            m_loc = re.search(
                r"\bLocation\s*:?\s*(.+?)(?=\s+(?:Register|Registration|Contact|Program|Agenda|Speakers|Time|Date|Organizers?)\b|$)",
                text,
            )
            if m_loc:
                cand = clean_whitespace(m_loc.group(1)).strip("., ")
                if cand and len(cand) < 140:
                    location = "Digitalt" if any(k in cand.lower() for k in ("online", "zoom", "digital", "webinar")) else cand

            lower = text.lower()
            if "closed door" in lower or "by invitation only" in lower:
                access_note = "Endast inbjudna"
            elif "fully booked" in lower or "sold out" in lower:
                access_note = "Fullbokat"
        except Exception:
            pass

        return start_time, end_time, location, access_note

    def scrape(self) -> list[Event]:
        html = self.fetch_html()
        soup = BeautifulSoup(html, "html.parser")
        today = datetime.now(STOCKHOLM_TZ).date()

        events: list[Event] = []
        seen_urls: set[str] = set()

        for item in soup.select("li.eventList-item"):
            link = item.select_one("a.eventList-itemLink[href]")
            if not link:
                continue
            href = str(link["href"])
            reg_url = urljoin(BASE_URL, href)
            if reg_url in seen_urls:
                continue
            seen_urls.add(reg_url)

            heading = item.select_one(".eventList-itemHeading")
            title = clean_whitespace(heading.get_text()) if heading else ""
            if not title:
                continue

            month_el = item.select_one(".eventList-itemMonth")
            day_el = item.select_one(".eventList-itemDay")
            if not month_el or not day_el:
                continue

            event_date = _parse_shof_date(month_el.get_text(), day_el.get_text(), href, today)
            if not event_date:
                continue

            cat_el = item.select_one(".eventList-itemCategory")
            cat_label = clean_whitespace(cat_el.get_text()) if cat_el else ""

            # Skip internal PhD/Department Brown Bag seminars unless they are industry/conferences
            if "brown bag" in title.lower():
                continue

            start_time, end_time, location, access_note = self._enrich_from_detail(reg_url, cat_label)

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
