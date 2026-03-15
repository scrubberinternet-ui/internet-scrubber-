"""APScheduler orchestration — runs the pipeline on schedule while PC is on."""

import logging
import sys
from pathlib import Path

import yaml
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger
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
    with open("config/settings.yaml") as f:
        return yaml.safe_load(f)


def job_reddit_fetch(config: dict):
    """Fetch new posts from Reddit."""
    db = Database(config["database"]["path"])
    job_id = db.start_job_run("reddit_fetch")
    try:
        scraper = RedditRSSScraper(db, config["reddit"])
        count = scraper.fetch()
        db.finish_job_run(job_id, items_fetched=count)
        logger.info(f"Reddit fetch job done: {count} new posts")
    except Exception as e:
        logger.error(f"Reddit fetch job failed: {e}", exc_info=True)
        db.finish_job_run(job_id, errors=str(e), status="failed")


def job_keyword_filter(config: dict):
    """Run keyword filtering on unprocessed content."""
    db = Database(config["database"]["path"])
    job_id = db.start_job_run("keyword_filter")
    try:
        kf = KeywordFilter(db, min_score=config["analysis"]["min_keyword_score"])
        total, passed = kf.process()
        db.finish_job_run(job_id, items_fetched=total, items_passed_tier1=passed)
        logger.info(f"Keyword filter job done: {total} processed, {passed} passed")
    except Exception as e:
        logger.error(f"Keyword filter job failed: {e}", exc_info=True)
        db.finish_job_run(job_id, errors=str(e), status="failed")


def job_claude_analysis(config: dict):
    """Run Claude deep analysis on filtered content."""
    db = Database(config["database"]["path"])
    job_id = db.start_job_run("claude_analysis")
    try:
        analyzer = DeepAnalyzer(db, config["analysis"])
        count = analyzer.analyze_batch()
        db.finish_job_run(job_id, items_passed_tier2=count)
        logger.info(f"Claude analysis job done: {count} analyzed")
    except Exception as e:
        logger.error(f"Claude analysis job failed: {e}", exc_info=True)
        db.finish_job_run(job_id, errors=str(e), status="failed")


def main():
    config = load_config()
    Path("data").mkdir(exist_ok=True)
    sched_config = config["scheduler"]

    scheduler = BlockingScheduler()

    # Reddit fetch every N minutes
    scheduler.add_job(
        job_reddit_fetch, args=[config],
        trigger=IntervalTrigger(minutes=sched_config["reddit_interval_minutes"]),
        id="reddit_fetch", name="Reddit Fetch",
        max_instances=1, coalesce=True
    )

    # Keyword filter every N minutes (runs shortly after reddit fetch)
    scheduler.add_job(
        job_keyword_filter, args=[config],
        trigger=IntervalTrigger(minutes=sched_config["analysis_interval_minutes"]),
        id="keyword_filter", name="Keyword Filter",
        max_instances=1, coalesce=True
    )

    # Claude batch analysis on cron schedule
    cron_parts = sched_config["claude_batch_cron"].split()
    scheduler.add_job(
        job_claude_analysis, args=[config],
        trigger=CronTrigger(
            minute=cron_parts[0], hour=cron_parts[1],
            day=cron_parts[2], month=cron_parts[3],
            day_of_week=cron_parts[4]
        ),
        id="claude_analysis", name="Claude Analysis",
        max_instances=1, coalesce=True
    )

    logger.info("Scheduler started. Jobs:")
    for job in scheduler.get_jobs():
        logger.info(f"  {job.name}: next run at {job.next_run_time}")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


if __name__ == "__main__":
    main()
