# Eventbevakare – Finans, Försvar & Flyg (Stockholm)

Automatiserad eventbevakare med ett rent, responsivt webbgränssnitt som hämtar kommande lunch- och kvällsevenemang i Stockholm (samt digitala event), strukturerar dem kronologiskt och markerar nya händelser.

## Teknikstack

Efter inspektion av de 4 primära källorna visade det sig att samtliga levererar sin eventdata direkt i serverrenderad HTML eller inbäddad JSON (`data-contentful-*` på Nordnet, `wix-warmup-data` på AOS, och ren SSR-HTML på UI och Folk och Försvar). Ingen headless browser (Playwright) behövs i v1:

- **Scrapers & Pipeline:** Python 3 (`requests` + `beautifulsoup4`)
- **Datalager:** `data/events.json` (kommande) & `data/archive.json` (passerade)
- **Schemaläggning:** GitHub Actions mån/ons/fre kl. 08:00 CET (`0 7 * * 1,3,5` UTC)
- **Frontend:** Statisk HTML/CSS/JS (`index.html`, `styles.css`, `app.js`) – noll byggsteg, redo för GitHub Pages

## Primära källor (v1)

| Källa | Kategori | Modul | Metod |
| :--- | :--- | :--- | :--- |
| **Nordnet** | Finans | `scrapers/nordnet.py` | Contentful SSR-markup (`data-contentful-*`), extraherar begränsningar (*Private Banking*, *Nordnet Female Network*, *Fullbokat*, *Få platser kvar*) |
| **Financial Stockholm** | Finans | `scrapers/financialstockholm.py` | WordPress REST API (`categories=8`), fångar öppna *"Investera som Proffsen"*-kvällar i Stockholm |
| **Swedish House of Finance (SHoF)** | Finans | `scrapers/shof.py` | SSR-HTML + detaljsida för branschseminarier, finanspaneler och konferenser i Stockholm (märker *Closed Door* som *Endast inbjudna*) |
| **KTH Finance Society** | Finans | `scrapers/kthfs.py` | Payload CMS JSON API (`/api/events`), extraherar datum, tid, plats, anmälningslänk och student-/ansökningskrav |
| **Utrikespolitiska institutet (UI)** | Försvar | `scrapers/ui.py` | SSR-HTML + detaljsida för exakt plats och registreringskrav |
| **Folk och Försvar** | Försvar | `scrapers/folkochforsvar.py` | WordPress SSR-HTML + detaljsida för verkligt eventdatum, tid och plats |
| **AOS Stockholm** | Försvar | `scrapers/aos.py` | Wix SSR `wix-warmup-data` JSON med exakta tider, plats och extern/intern anmälningslänk |
| **YATA / Svenska Atlantkommittén** | Försvar | `scrapers/yata.py` | WordPress SSR-HTML (`atlantkommitten.se/evenemang/`) + detaljsida för YATA Sweden / SUA & Atlantkommittén |

## Kom igång lokalt

```bash
# 1. Skapa virtuell miljö och installera beroenden
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. Kör scrapern och uppdatera data/events.json
.venv/bin/python scripts/update_events.py

# 3. Öppna webbgränssnittet lokalt
python3 -m http.server 8000
```

Öppna sedan `http://localhost:8000` i webbläsaren.

## Publicera via GitHub Pages

1. Pusha repot till GitHub.
2. Gå till **Settings → Pages** och välj **Deploy from a branch** → `main` / `/ (root)`.
3. GitHub Actions-flödet `.github/workflows/update-events.yml` uppdaterar `data/events.json` automatiskt måndag, onsdag och fredag kl. 08:00 CET (kan även triggas manuellt via **Actions → Uppdatera event → Run workflow**).

## Så lägger du till fler källor (v2)

Arkitekturen är modulär så att sekundära källor enkelt kan läggas till (t.ex. Unga Aktiesparare, Aktiespararna, SUA, Allmänna Försvarsföreningen, KSAK och SFF Stockholm):

1. **Skapa en ny scraper-fil**, t.ex. `scrapers/ksak.py`, som ärver från `BaseScraper` i `scrapers/base.py`:

```python
from .base import BaseScraper, Event, compute_event_id


class KSAKScraper(BaseScraper):
    source_id = "ksak"
    organizer = "KSAK"
    category = "Flyg"  # "Finans" | "Försvar" | "Flyg"
    url = "https://ksak.se/event/"

    def scrape(self) -> list[Event]:
        html = self.fetch_html()
        # Parsa HTML/JSON och returnera en lista med Event-objekt:
        events: list[Event] = []
        # events.append(Event(
        #     id=compute_event_id(self.source_id, reg_url, title, event_date),
        #     title=title,
        #     organizer=self.organizer,
        #     category=self.category,
        #     date=event_date,       # YYYY-MM-DD
        #     start_time=start_time, # HH:MM eller None
        #     end_time=end_time,     # HH:MM eller None
        #     location=location,     # t.ex. "Stockholm" eller "Digitalt"
        #     access_note="Öppet för alla",
        #     registration_url=reg_url,
        #     source=self.source_id,
        # ))
        return events
```

2. **Registrera klassen** i `scrapers/__init__.py`:

```python
from .ksak import KSAKScraper

SCRAPERS = [
    NordnetScraper,
    UIScraper,
    FolkOchForsvarScraper,
    AOSScraper,
    KSAKScraper,
]
```

3. **Verifiera lokalt** genom att köra `.venv/bin/python scripts/update_events.py`.
   - Deduplicering, `time_slot`-klassificering (`Lunch` 11:00–13:30 / `Kväll` 16:00–21:00 / `Övrigt`), `first_seen_at`, felisolering, arkivering och UI-filter (inklusive arrangörsfilter och statusprick) hanteras automatiskt!

## Projektstruktur

```text
.
├── .github/workflows/update-events.yml  # Schemalagd körning mån/ons/fre 08:00 CET
├── data/
│   ├── events.json                      # Kommande normaliserade event + källstatus
│   └── archive.json                     # Arkiverade passerade event
├── scrapers/
│   ├── __init__.py                      # Modulärt scraper-register
│   ├── base.py                          # Datamodell (Event), BaseScraper & hjälpfunktioner
│   ├── nordnet.py                       # Nordnet (Finans)
│   ├── ui.py                            # Utrikespolitiska institutet (Försvar)
│   ├── folkochforsvar.py                # Folk och Försvar (Försvar)
│   └── aos.py                           # AOS Stockholm (Försvar)
├── scripts/
│   └── update_events.py                 # Pipeline: hämtning, deduplicering, arkivering
├── index.html                           # Webbgränssnitt
├── styles.css                           # Responsiv styling
├── app.js                               # Filtrering, "NY"-badges, .ics & Google Calendar
├── requirements.txt
└── README.md
```
