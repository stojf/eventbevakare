from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from bs4 import BeautifulSoup

from .base import (
    STOCKHOLM_TZ,
    BaseScraper,
    Event,
    clean_whitespace,
    compute_event_id,
    normalize_time,
    parse_swedish_date,
)

EN_MONTHS: dict[str, int] = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def _parse_any_date(text: str, default_year: int) -> Optional[str]:
    sv = parse_swedish_date(text, default_year=default_year)
    if sv:
        return sv
    lower = text.lower()
    m = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(EN_MONTHS.keys()) + r")(?:,?\s+(\d{4}))?\b",
        lower,
    )
    if m:
        day = int(m.group(1))
        month = EN_MONTHS[m.group(2)]
        year = int(m.group(3)) if m.group(3) else default_year
        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            return None
    return None


class YATAScraper(BaseScraper):
    source_id = "yata"
    organizer = "YATA / Atlantkommittén"
    category = "Försvar"
    url = "https://atlantkommitten.se/evenemang/"

    def _parse_detail(self, detail_url: str, fallback_title: str) -> Optional[Event]:
        html = self.fetch_html(detail_url)
        soup = BeautifulSoup(html, "html.parser")
        article = soup.find("article") or soup.find("main") or soup

        h1 = article.find("h1")
        title = clean_whitespace(h1.get_text()) if h1 else fallback_title
        if not title:
            return None

        # Determine reference year from <time datetime="..."> or title
        default_year = datetime.now(STOCKHOLM_TZ).year
        m_yr = re.search(r"\b(202\d)\b", title)
        if m_yr:
            default_year = int(m_yr.group(1))
        else:
            tm = article.find("time", attrs={"datetime": True})
            if tm:
                m_ty = re.search(r"\b(202\d)\b", str(tm["datetime"]))
                if m_ty:
                    default_year = int(m_ty.group(1))

        body_text = clean_whitespace(article.get_text(" "))

        event_date = _parse_any_date(title, default_year) or _parse_any_date(body_text, default_year)
        if not event_date:
            tm = article.find("time", attrs={"datetime": True})
            if tm:
                event_date = parse_swedish_date(str(tm["datetime"]))
        if not event_date:
            return None

        # Extract start/end time
        start_time: Optional[str] = None
        end_time: Optional[str] = None
        m_t = re.search(
            r"\b(?:kl\.?|tid:?|at)\s*(\d{1,2}[:.]\d{2})(?:\s*[-–]\s*(\d{1,2}[:.]\d{2}))?",
            body_text,
            re.I,
        )
        if m_t:
            start_time = normalize_time(m_t.group(1))
            end_time = normalize_time(m_t.group(2)) if m_t.group(2) else None

        lower = f"{title} {body_text}".lower()
        if any(k in lower for k in ("webbinarium", "webinar", "webbkonferens", "digitalt", "zoom", "online")):
            location = "Digitalt"
        elif "försvarshögskolan" in lower:
            location = "Försvarshögskolan, Stockholm"
        elif "teatergatan" in lower:
            location = "Teatergatan 3, Stockholm"
        else:
            location = "Stockholm"

        access_note = "Öppet för alla"
        if "fullbokat" in lower or "fullsatt" in lower:
            access_note = "Fullbokat"
        elif "endast för medlemmar" in lower or "för medlemmar i sua" in lower:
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
        current_year = datetime.now(STOCKHOLM_TZ).year

        candidates: list[tuple[str, str]] = []
        seen: set[str] = set()
        for art in soup.find_all("article")[:10]:
            a = art.find("a", href=True)
            if not a:
                continue
            href = str(a["href"])
            if href in seen:
                continue
            seen.add(href)
            h = art.find(["h1", "h2", "h3"])
            title = clean_whitespace(h.get_text()) if h else clean_whitespace(a.get_text())
            # Skip obviously old articles whose title explicitly mentions a past year
            m_yr = re.search(r"\b(20\d{2})\b", title)
            if m_yr and int(m_yr.group(1)) < current_year:
                continue
            candidates.append((href, title))

        events: list[Event] = []
        for detail_url, fallback_title in candidates[:6]:
            try:
                ev = self._parse_detail(detail_url, fallback_title)
                if ev:
                    events.append(ev)
            except Exception:
                continue

        return events
