"""Orchestrates fetching from all platforms and scoring."""

import logging
from attn_owl.collectors import youtube, google_trends, bluesky, twitter
from attn_owl import database

log = logging.getLogger(__name__)


def run_default_collection():
    """Fetch trending content from all platforms and store it."""
    log.info("Starting default collection run...")
    all_items = []

    for name, fetcher in [
        ("YouTube", youtube.fetch_trending),
        ("Google Trends", google_trends.fetch_trending),
        ("Bluesky", bluesky.fetch_trending),
        ("Twitter", twitter.fetch_trending),
    ]:
        try:
            items = fetcher()
            all_items.extend(items)
            log.info("%s returned %d items", name, len(items))
        except Exception:
            log.exception("Failed to collect from %s", name)

    if all_items:
        database.insert_trending_items(all_items)
        database.update_virality_scores()
        log.info("Stored %d total items, scores updated", len(all_items))
    else:
        log.warning("No items collected from any platform")

    return len(all_items)


def run_tracker_collection():
    """Fetch content for all active custom trackers."""
    trackers = database.get_trackers()
    if not trackers:
        return

    for tracker in trackers:
        keywords = [k.strip() for k in tracker["keywords"].split(",") if k.strip()]
        if not keywords:
            continue

        log.info("Collecting for tracker '%s' with keywords: %s",
                 tracker["name"], keywords)
        all_items = []

        for name, searcher in [
            ("YouTube", youtube.search_keywords),
            ("Google Trends", google_trends.search_keywords),
            ("Bluesky", bluesky.search_keywords),
            ("Twitter", twitter.search_keywords),
        ]:
            try:
                items = searcher(keywords)
                all_items.extend(items)
            except Exception:
                log.exception("Tracker '%s' failed on %s", tracker["name"], name)

        if all_items:
            database.insert_tracker_results(tracker["id"], all_items)
            database.update_tracker_virality(tracker["id"])
            log.info("Tracker '%s': stored %d items", tracker["name"], len(all_items))


def run_all():
    """Run both default and tracker collections."""
    run_default_collection()
    run_tracker_collection()
