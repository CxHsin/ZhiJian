"""Independent Worker bootstrap for future semantic-index jobs."""

from __future__ import annotations

import argparse
import logging
import time

from app.config import get_settings
from app.runtime import initialize_runtime_dependencies

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("zhijian.worker")


def initialize_worker() -> None:
    settings = get_settings()
    initialize_runtime_dependencies(settings)
    logger.info("Worker dependency check passed")


def main() -> None:
    parser = argparse.ArgumentParser(description="Wayfinder independent Worker")
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate dependencies and exit without starting the polling loop",
    )
    args = parser.parse_args()
    initialize_worker()
    if args.check:
        return

    settings = get_settings()
    logger.info("Worker started; job polling seam is ready")
    try:
        while True:
            time.sleep(settings.worker_poll_interval_seconds)
    except KeyboardInterrupt:
        logger.info("Worker stopped")


if __name__ == "__main__":
    main()
