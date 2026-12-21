#!/usr/bin/env python3
"""Pipeline som hämtar, normaliserar, deduplicerar och lagrar kommande event."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scrapers import SCRAPERS
from scrapers.base import STOCKHOLM_TZ

DATA_DIR = ROOT_DIR / "data"
EVENTS_FILE = DATA_DIR / "events.json"
ARCHIVE_FILE = DATA_DIR / "archive.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("eventbevakare")


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Kunde inte läsa %s (%s), använder tom struktur.", path, exc)
        return default


def run_pipeline() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.isoformat().replace("+00:00", "Z")
    today_sthlm = datetime.now(STOCKHOLM_TZ).date().isoformat()

    existing_payload = load_json(EVENTS_FILE, {"events": [], "sources": {}})
    existing_events: dict[str, dict] = {
        ev["id"]: ev for ev in existing_payload.get("events", []) if ev.get("id")
    }
    archive_payload = load_json(ARCHIVE_FILE, {"events": []})
    archived_by_id: dict[str, dict] = {
        ev["id"]: ev for ev in archive_payload.get("events", []) if ev.get("id")
    }

    source_statuses: dict[str, dict] = {}
    merged_upcoming: dict[str, dict] = {}
    failed_sources: set[str] = set()

    for scraper_cls in SCRAPERS:
        scraper = scraper_cls()
        sid = scraper.source_id
        logger.info("Hämtar %s (%s)...", scraper.organizer, scraper.url)
        try:
            fetched = scraper.scrape()
            upcoming_count = 0
            for ev in fetched:
                ev_dict = ev.to_dict()
                ev_id = ev_dict["id"]

                # Bevara first_seen_at om eventet redan är känt
                prev = existing_events.get(ev_id) or archived_by_id.get(ev_id)
                ev_dict["first_seen_at"] = (prev.get("first_seen_at") if prev else None) or now_iso

                if ev_dict["date"] < today_sthlm:
                    archived_by_id[ev_id] = ev_dict
                else:
                    merged_upcoming[ev_id] = ev_dict
                    upcoming_count += 1

            source_statuses[sid] = {
                "organizer": scraper.organizer,
                "category": scraper.category,
                "url": scraper.url,
                "status": "ok",
                "fetched_total": len(fetched),
                "upcoming_count": upcoming_count,
                "error": None,
                "checked_at": now_iso,
            }
            logger.info(
                "  ✓ %s: %d hämtade (%d kommande)",
                scraper.organizer,
                len(fetched),
                upcoming_count,
            )
        except Exception as exc:
            failed_sources.add(sid)
            source_statuses[sid] = {
                "organizer": scraper.organizer,
                "category": scraper.category,
                "url": scraper.url,
                "status": "error",
                "fetched_total": 0,
                "upcoming_count": 0,
                "error": f"{type(exc).__name__}: {exc}",
                "checked_at": now_iso,
            }
            logger.error("  ✗ %s misslyckades: %s: %s", scraper.organizer, type(exc).__name__, exc)

    # Behåll kända kommande event från källor som tillfälligt misslyckades,
    # och arkivera passerade event från befintlig events.json.
    for ev_id, prev_ev in existing_events.items():
        ev_date = prev_ev.get("date", "")
        if ev_date and ev_date < today_sthlm:
            archived_by_id[ev_id] = prev_ev
        elif prev_ev.get("source") in failed_sources and ev_id not in merged_upcoming:
            merged_upcoming[ev_id] = prev_ev
            sid = prev_ev["source"]
            if sid in source_statuses:
                source_statuses[sid]["upcoming_count"] += 1

    # Sortera kronologiskt
    upcoming_list = sorted(
        merged_upcoming.values(),
        key=lambda e: (e.get("date", "9999-99-99"), e.get("start_time") or "99:99", e.get("title", "")),
    )
    archive_list = sorted(
        archived_by_id.values(),
        key=lambda e: (e.get("date", ""), e.get("start_time") or ""),
        reverse=True,
    )

    output = {
        "last_updated": now_iso,
        "today": today_sthlm,
        "total_upcoming": len(upcoming_list),
        "sources": source_statuses,
        "events": upcoming_list,
    }

    EVENTS_FILE.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ARCHIVE_FILE.write_text(
        json.dumps({"last_updated": now_iso, "events": archive_list}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    logger.info(
        "Klart! %d kommande event sparade i %s (%d arkiverade i %s).",
        len(upcoming_list),
        EVENTS_FILE.relative_to(ROOT_DIR),
        len(archive_list),
        ARCHIVE_FILE.relative_to(ROOT_DIR),
    )

    # Returnera 0 så länge minst en källa fungerade (så GitHub Actions ändå committar fungerande källor)
    if len(failed_sources) == len(SCRAPERS):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(run_pipeline())
