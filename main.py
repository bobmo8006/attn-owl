#!/usr/bin/env python3
"""ATTN Owl - Trending content monitor.

Usage:
    python main.py              # Run once
    python main.py --loop       # Run every 60 minutes
    streamlit run dashboard.py  # Launch dashboard
"""

import argparse
import logging
import time
import schedule

from attn_owl.database import init_db
from attn_owl.collector import run_all
from attn_owl.config import FETCH_INTERVAL_MINUTES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("attn_owl")


def main():
    parser = argparse.ArgumentParser(description="ATTN Owl content monitor")
    parser.add_argument(
        "--loop", action="store_true",
        help=f"Run continuously every {FETCH_INTERVAL_MINUTES} minutes",
    )
    args = parser.parse_args()

    init_db()
    log.info("Database initialized")

    if args.loop:
        log.info("Running in loop mode every %d minutes", FETCH_INTERVAL_MINUTES)
        run_all()  # Run immediately on start
        schedule.every(FETCH_INTERVAL_MINUTES).minutes.do(run_all)
        while True:
            schedule.run_pending()
            time.sleep(30)
    else:
        run_all()
        log.info("Single run complete")


if __name__ == "__main__":
    main()
