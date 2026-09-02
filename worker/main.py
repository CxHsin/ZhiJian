"""Independent Worker bootstrap for future semantic-index jobs."""

from __future__ import annotations

import argparse
import logging
import time

from app.ai import build_adapters_for_user
from app.config import get_settings
from app.indexing import PostgresSemanticIndexStore, SemanticIndexWorker
from app.notes import PostgresNoteStore
from app.observability import PostgresRuntimeMetrics
from app.runtime import initialize_runtime_dependencies
from app.service_config import PostgresAIConfigStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("zhijian.worker")


def initialize_worker() -> SemanticIndexWorker:
    settings = get_settings()
    initialize_runtime_dependencies(settings)
    logger.info("Worker dependency check passed")

    note_store = PostgresNoteStore(settings)
    index_store = PostgresSemanticIndexStore(settings)
    config_store = PostgresAIConfigStore(settings)

    def adapter_for_user(user_id):
        return build_adapters_for_user(settings, user_id, config_store)["embedding"]

    def config_for_user(user_id):
        return config_store.get_service_config(user_id, "embedding")

    return SemanticIndexWorker(
        note_store,
        index_store,
        adapter_for_user=adapter_for_user,
        config_for_user=config_for_user,
        offline=False,
        runtime_metrics=PostgresRuntimeMetrics(settings),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Wayfinder independent Worker")
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate dependencies and exit without starting the polling loop",
    )
    args = parser.parse_args()
    worker = initialize_worker()
    if args.check:
        return

    settings = get_settings()
    logger.info("Worker started; job polling seam is ready")
    try:
        while True:
            processed = worker.drain()
            if processed:
                logger.info("Processed %s semantic-index job(s)", processed)
            time.sleep(settings.worker_poll_interval_seconds)
    except KeyboardInterrupt:
        logger.info("Worker stopped")


if __name__ == "__main__":
    main()
