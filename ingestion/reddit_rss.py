"""Reddit scraper using public RSS feeds (no API key required)."""

import logging
import time
import xml.etree.ElementTree as ET
from html import unescape
from urllib.request import Request, urlopen
from urllib.error import URLError

from ingestion.base import BaseScraper
from storage.database import Database

logger = logging.getLogger(__name__)

USER_AGENT = "internet-scrubber/1.0 (business opportunity discovery)"


class RedditRSSScraper(BaseScraper):
    def __init__(self, db: Database, config: dict):
        super().__init__(db)
        self.config = config

    def get_source_name(self) -> str:
        return "reddit"

    def fetch(self) -> int:
        """Fetch new posts from configured subreddits via RSS."""
        new_count = 0
        subreddits = self.config.get("subreddits", [])
        sort = self.config.get("sort", "new")

        for sub_name in subreddits:
            try:
                url = f"https://www.reddit.com/r/{sub_name}/{sort}/.rss?limit=25"
                req = Request(url, headers={"User-Agent": USER_AGENT})
                with urlopen(req, timeout=15) as resp:
                    xml_data = resp.read().decode("utf-8")

                root = ET.fromstring(xml_data)
                ns = {"atom": "http://www.w3.org/2005/Atom"}

                for entry in root.findall("atom:entry", ns):
                    title = entry.findtext("atom:title", "", ns)
                    link_el = entry.find("atom:link", ns)
                    link = link_el.get("href", "") if link_el is not None else ""
                    author_el = entry.find("atom:author/atom:name", ns)
                    author = author_el.text if author_el is not None else "[unknown]"
                    content_el = entry.find("atom:content", ns)
                    body = unescape(content_el.text or "") if content_el is not None else ""
                    entry_id = entry.findtext("atom:id", "", ns)

                    # Strip HTML tags from body for cleaner text
                    body = _strip_html(body)

                    if len(title) + len(body) < 20:
                        continue

                    # Build a stable content_id from the entry id
                    content_id = f"reddit_{entry_id.split('/')[-1]}" if "/" in entry_id else f"reddit_{entry_id}"

                    metadata = {
                        "subreddit": sub_name,
                        "source_method": "rss",
                    }

                    row_id = self.db.insert_raw_content(
                        source="reddit",
                        content_id=content_id,
                        title=title,
                        body=body,
                        author=author.replace("/u/", ""),
                        url=link,
                        platform_metadata=metadata
                    )
                    if row_id is not None:
                        new_count += 1

                logger.info(f"r/{sub_name}: fetched via RSS, {new_count} new so far")

                # Be polite — small delay between subreddits
                time.sleep(1)

            except (URLError, ET.ParseError) as e:
                logger.error(f"Error fetching r/{sub_name} RSS: {e}")
            except Exception as e:
                logger.error(f"Unexpected error fetching r/{sub_name} RSS: {e}")

        logger.info(f"Reddit RSS fetch complete: {new_count} new posts stored")
        return new_count


def _strip_html(text: str) -> str:
    """Remove HTML tags from text."""
    import re
    clean = re.sub(r"<[^>]+>", " ", text)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean
