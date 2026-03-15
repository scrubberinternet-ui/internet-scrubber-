"""Reddit scraper using PRAW."""

import logging
import os

import praw

from ingestion.base import BaseScraper
from storage.database import Database

logger = logging.getLogger(__name__)


class RedditScraper(BaseScraper):
    def __init__(self, db: Database, config: dict):
        super().__init__(db)
        self.config = config
        self.reddit = praw.Reddit(
            client_id=os.getenv("REDDIT_CLIENT_ID"),
            client_secret=os.getenv("REDDIT_CLIENT_SECRET"),
            username=os.getenv("REDDIT_USERNAME"),
            password=os.getenv("REDDIT_PASSWORD"),
            user_agent="internet-scrubber/1.0 (business opportunity discovery)"
        )

    def get_source_name(self) -> str:
        return "reddit"

    def fetch(self) -> int:
        """Fetch new posts from configured subreddits."""
        new_count = 0
        subreddits = self.config.get("subreddits", [])
        posts_per = self.config.get("posts_per_subreddit", 25)
        sort = self.config.get("sort", "new")
        time_filter = self.config.get("time_filter", "day")

        for sub_name in subreddits:
            try:
                subreddit = self.reddit.subreddit(sub_name)

                if sort == "new":
                    posts = subreddit.new(limit=posts_per)
                elif sort == "hot":
                    posts = subreddit.hot(limit=posts_per)
                elif sort == "top":
                    posts = subreddit.top(time_filter=time_filter, limit=posts_per)
                else:
                    posts = subreddit.new(limit=posts_per)

                for post in posts:
                    body = post.selftext or ""
                    # Skip very short posts and link-only posts
                    if len(post.title) + len(body) < 20:
                        continue

                    metadata = {
                        "subreddit": sub_name,
                        "score": post.score,
                        "num_comments": post.num_comments,
                        "upvote_ratio": post.upvote_ratio,
                        "created_utc": post.created_utc,
                        "is_self": post.is_self,
                        "link_flair_text": post.link_flair_text,
                    }

                    row_id = self.db.insert_raw_content(
                        source="reddit",
                        content_id=f"reddit_{post.id}",
                        title=post.title,
                        body=body,
                        author=str(post.author) if post.author else "[deleted]",
                        url=f"https://reddit.com{post.permalink}",
                        platform_metadata=metadata
                    )
                    if row_id is not None:
                        new_count += 1

                logger.info(f"r/{sub_name}: fetched posts, {new_count} new so far")

            except Exception as e:
                logger.error(f"Error fetching r/{sub_name}: {e}")

        logger.info(f"Reddit fetch complete: {new_count} new posts stored")
        return new_count
