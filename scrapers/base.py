from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

import requests

STOCKHOLM_TZ = ZoneInfo("Europe/Stockholm")

SWEDISH_MONTHS: dict[str, int] = {
    "januari": 1, "jan": 1,
    "februari": 2, "feb": 2,
    "mars": 3, "mar": 3,
    "april": 4, "apr": 4,
    "maj": 5,
    "juni": 6, "jun": 6,
    "juli": 7, "jul": 7,
    "augusti": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "okt": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
}


def compute_event_id(
    source: str,
    registration_url: str = "",
    title: str = "",
    event_date: str = "",
) -> str:
    """Stable deduplication hash based on source + registration_url (fallback: source + title + date)."""
    clean_url = (registration_url or "").strip().rstrip("/")
    if clean_url:
        key = f"{source.lower()}|{clean_url.lower()}"
    else:
        key = f"{source.lower()}|{title.strip().lower()}|{event_date.strip()}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def classify_time_slot(start_time: Optional[str]) -> str:
    """Derive Lunch (11:00-13:30), Kväll (16:00-21:00), or Övrigt."""
    if not start_time:
        return "Övrigt"
    m = re.match(r"^(\d{1,2}):(\d{2})$", start_time.strip())
    if not m:
        return "Övrigt"
    minutes = int(m.group(1)) * 60 + int(m.group(2))
    if 11 * 60 <= minutes <= 13 * 60 + 30:
        return "Lunch"
    if 16 * 60 <= minutes <= 21 * 60:
        return "Kväll"
    return "Övrigt"


def normalize_time(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    m = re.search(r"(\d{1,2})[:.](\d{2})", raw)
    if not m:
        return None
    h, mn = int(m.group(1)), int(m.group(2))
    if 0 <= h <= 23 and 0 <= mn <= 59:
        return f"{h:02d}:{mn:02d}"
    return None


def parse_swedish_date(text: str, default_year: Optional[int] = None) -> Optional[str]:
    """Parse dates like '19 januari 2027', '2 december', '2027-01-19' -> 'YYYY-MM-DD'."""
    if not text:
        return None
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if iso:
        return f"{iso.group(1)}-{iso.group(2)}-{iso.group(3)}"

    lower = text.lower()
    m = re.search(
        r"\b(\d{1,2})\s+(" + "|".join(SWEDISH_MONTHS.keys()) + r")\.?(?:\s+(\d{4}))?\b",
        lower,
    )
    if m:
        day = int(m.group(1))
        month = SWEDISH_MONTHS[m.group(2)]
        year = int(m.group(3)) if m.group(3) else (default_year or datetime.now(STOCKHOLM_TZ).year)
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    return None


def clean_whitespace(text: Optional[str]) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Event:
    id: str
    title: str
    organizer: str
    category: str  # "Finans" | "Försvar" | "Flyg"
    date: str  # YYYY-MM-DD
    start_time: Optional[str] = None  # HH:MM
    end_time: Optional[str] = None  # HH:MM
    time_slot: str = "Övrigt"  # "Lunch" | "Kväll" | "Övrigt"
    location: str = "Stockholm"
    access_note: str = "Öppet för alla"
    registration_url: str = ""
    first_seen_at: str = ""
    source: str = ""

    def __post_init__(self) -> None:
        self.title = clean_whitespace(self.title)
        self.location = clean_whitespace(self.location) or "Stockholm"
        self.access_note = clean_whitespace(self.access_note) or "Öppet för alla"
        self.start_time = normalize_time(self.start_time)
        self.end_time = normalize_time(self.end_time)
        self.time_slot = classify_time_slot(self.start_time)
        if not self.id:
            self.id = compute_event_id(
                self.source or self.organizer,
                self.registration_url,
                self.title,
                self.date,
            )

    def to_dict(self) -> dict:
        return asdict(self)


class BaseScraper(ABC):
    source_id: str = ""
    organizer: str = ""
    category: str = ""
    url: str = ""

    def __init__(self, timeout: int = 20) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)

    def fetch_html(self, url: Optional[str] = None) -> str:
        target = url or self.url
        resp = self.session.get(target, timeout=self.timeout)
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text

    @abstractmethod
    def scrape(self) -> list[Event]:
        """Fetch and return normalized Event objects for this source."""
        raise NotImplementedError
