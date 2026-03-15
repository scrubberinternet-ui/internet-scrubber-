"""YouTube comment scraper using YouTube Data API v3. (Phase 3)"""

import logging
import os

from googleapiclient.discovery import build

from ingestion.base import BaseScraper
from storage.database import Database

logger = logging.getLogger(__name__)


class YouTubeScraper(BaseScraper):
    def __init__(self, db: Database, config: dict):
        super().__init__(db)
        self.config = config
        api_key = os.getenv("YOUTUBE_API_KEY")
        if api_key:
            self.youtube = build("youtube", "v3", developerKey=api_key)
        else:
            self.youtube = None
            logger.warning("YOUTUBE_API_KEY not set — YouTube scraper disabled")

    def get_source_name(self) -> str:
        return "youtube"

    def fetch(self) -> int:
        if not self.youtube:
            return 0

        new_count = 0
        queries = self.config.get("search_queries", [])
        max_results = self.config.get("max_results_per_query", 20)

        for query in queries:
            try:
                search_resp = self.youtube.search().list(
                    q=query, part="snippet", type="video",
                    maxResults=max_results, order="date"
                ).execute()

                for item in search_resp.get("items", []):
                    video_id = item["id"]["videoId"]
                    new_count += self._fetch_comments(video_id, item["snippet"])

            except Exception as e:
                logger.error(f"YouTube search error for '{query}': {e}")

        logger.info(f"YouTube fetch complete: {new_count} new comments stored")
        return new_count

    def _fetch_comments(self, video_id: str, video_snippet: dict) -> int:
        new_count = 0
        try:
            comments_resp = self.youtube.commentThreads().list(
                videoId=video_id, part="snippet",
                maxResults=50, order="relevance", textFormat="plainText"
            ).execute()

            for thread in comments_resp.get("items", []):
                comment = thread["snippet"]["topLevelComment"]["snippet"]
                text = comment.get("textDisplay", "")
                if len(text) < 20:
                    continue

                metadata = {
                    "video_id": video_id,
                    "video_title": video_snippet.get("title"),
                    "channel_title": video_snippet.get("channelTitle"),
                    "like_count": comment.get("likeCount", 0),
                    "published_at": comment.get("publishedAt"),
                }

                row_id = self.db.insert_raw_content(
                    source="youtube",
                    content_id=f"yt_{thread['id']}",
                    title=video_snippet.get("title", ""),
                    body=text,
                    author=comment.get("authorDisplayName", ""),
                    url=f"https://youtube.com/watch?v={video_id}",
                    platform_metadata=metadata
                )
                if row_id is not None:
                    new_count += 1

        except Exception as e:
            logger.error(f"Error fetching comments for video {video_id}: {e}")

        return new_count
