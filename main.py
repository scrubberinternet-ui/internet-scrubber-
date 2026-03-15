"""CLI entry point — run one full fetch → filter → analyze cycle."""

import argparse
import logging
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

from storage.database import Database
from ingestion.reddit_rss import RedditRSSScraper
from analysis.keyword_filter import KeywordFilter
from analysis.deep_analysis import DeepAnalyzer

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("data/scrubber.log", mode="a"),
    ]
)
logger = logging.getLogger(__name__)


def load_config() -> dict:
    config_path = Path("config/settings.yaml")
    with open(config_path) as f:
        return yaml.safe_load(f)


def run_cycle(config: dict, skip_claude: bool = False, use_api: bool = False):
    """Run one full pipeline cycle."""
    db = Database(config["database"]["path"])

    # --- Tier 0: Fetch ---
    job_id = db.start_job_run("full_cycle")
    items_fetched = 0
    items_tier1 = 0
    items_tier2 = 0

    try:
        # Reddit
        if use_api:
            from ingestion.reddit_scraper import RedditScraper
            reddit = RedditScraper(db, config["reddit"])
        else:
            reddit = RedditRSSScraper(db, config["reddit"])
            logger.info("Using RSS feeds (no API key needed). Use --use-api to switch to PRAW.")
        items_fetched += reddit.fetch()

        # YouTube (if enabled)
        if config.get("youtube", {}).get("enabled"):
            from ingestion.youtube_scraper import YouTubeScraper
            yt = YouTubeScraper(db, config["youtube"])
            items_fetched += yt.fetch()

        # --- Tier 1: Keyword Filter ---
        kf = KeywordFilter(db, min_score=config["analysis"]["min_keyword_score"])
        _, items_tier1 = kf.process()

        # --- Tier 2: Claude Deep Analysis ---
        if not skip_claude:
            analyzer = DeepAnalyzer(db, config["analysis"])
            items_tier2 = analyzer.analyze_batch()
        else:
            logger.info("Skipping Claude analysis (--skip-claude)")

        db.finish_job_run(job_id, items_fetched, items_tier1, items_tier2)
        stats = db.get_funnel_stats()
        logger.info(f"Cycle complete. Funnel: {stats}")

    except Exception as e:
        logger.error(f"Cycle failed: {e}", exc_info=True)
        db.finish_job_run(job_id, items_fetched, items_tier1, items_tier2,
                          errors=str(e), status="failed")
        raise


def main():
    parser = argparse.ArgumentParser(description="Internet Scrubber — Business Opportunity Discovery")
    parser.add_argument("--skip-claude", action="store_true",
                        help="Skip Claude analysis (fetch + keyword filter only)")
    parser.add_argument("--stats", action="store_true",
                        help="Print funnel stats and exit")
    parser.add_argument("--use-api", action="store_true",
                        help="Use Reddit API (PRAW) instead of RSS feeds")
    args = parser.parse_args()

    config = load_config()
    Path("data").mkdir(exist_ok=True)

    if args.stats:
        db = Database(config["database"]["path"])
        stats = db.get_funnel_stats()
        print(f"Raw content:     {stats['raw_content']}")
        print(f"Keyword matches: {stats['keyword_matches']}")
        print(f"Opportunities:   {stats['opportunities']}")
        return

    run_cycle(config, skip_claude=args.skip_claude, use_api=args.use_api)


if __name__ == "__main__":
    main()
