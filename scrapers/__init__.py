from __future__ import annotations

from typing import Type

from .aos import AOSScraper
from .base import BaseScraper
from .financialstockholm import FinancialStockholmScraper
from .folkochforsvar import FolkOchForsvarScraper
from .kthfs import KTHFinanceSocietyScraper
from .nordnet import NordnetScraper
from .shof import SHoFScraper
from .ui import UIScraper
from .yata import YATAScraper

# Modulärt register för alla aktiva scrapers.
# För att lägga till en ny källa (t.ex. Unga Aktiesparare, Aktiespararna, AFF, KSAK, SFF):
# 1. Skapa en ny fil i scrapers/<namn>.py som ärver från BaseScraper.
# 2. Importera klassen här och lägg till den i SCRAPERS-listan.
SCRAPERS: list[Type[BaseScraper]] = [
    NordnetScraper,
    FinancialStockholmScraper,
    SHoFScraper,
    KTHFinanceSocietyScraper,
    UIScraper,
    FolkOchForsvarScraper,
    AOSScraper,
    YATAScraper,
]
