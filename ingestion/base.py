"""Abstract base class for all scrapers."""

from abc import ABC, abstractmethod
from storage.database import Database


class BaseScraper(ABC):
    def __init__(self, db: Database):
        self.db = db

    @abstractmethod
    def fetch(self) -> int:
        """Fetch posts from the platform. Returns count of new items stored."""
        pass

    @abstractmethod
    def get_source_name(self) -> str:
        pass
