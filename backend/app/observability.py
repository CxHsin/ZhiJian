"""Aggregate-only runtime metrics for safe operations views."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from threading import RLock
from time import monotonic
from typing import Literal, Protocol

from .ai import Capability, FailureCategory
from .config import Settings


def _now() -> datetime:
    return datetime.now(UTC)


class RuntimeMetricsSink(Protocol):
    def record_http(self, status_code: int, elapsed_ms: float) -> None: ...

    def record_ai(
        self,
        capability: Capability,
        *,
        succeeded: bool,
        elapsed_ms: float,
        failure_category: FailureCategory | None = None,
        status: Literal["available", "unavailable"] | None = None,
        is_test: bool = False,
    ) -> None: ...

    def snapshot(self) -> dict[str, object]: ...


class RuntimeMetrics:
    """Keep bounded counters and timings without retaining request payloads."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._requests = 0
        self._successes = 0
        self._failures = 0
        self._latencies: list[float] = []
        self._capabilities: dict[Capability, dict[str, object]] = defaultdict(
            lambda: {
                "requests": 0,
                "successes": 0,
                "failures": 0,
                "latencies": [],
                "last_test_at": None,
                "last_status": None,
                "last_test_failure_category": None,
                "last_failure_category": None,
            }
        )

    @staticmethod
    def _add_latency(values: list[float], milliseconds: float) -> None:
        values.append(round(milliseconds, 3))
        if len(values) > 1000:
            del values[:-1000]

    def record_http(self, status_code: int, elapsed_ms: float) -> None:
        with self._lock:
            self._requests += 1
            if status_code < 400:
                self._successes += 1
            else:
                self._failures += 1
            self._add_latency(self._latencies, elapsed_ms)

    def record_ai(
        self,
        capability: Capability,
        *,
        succeeded: bool,
        elapsed_ms: float,
        failure_category: FailureCategory | None = None,
        status: Literal["available", "unavailable"] | None = None,
        is_test: bool = False,
    ) -> None:
        with self._lock:
            metrics = self._capabilities[capability]
            metrics["requests"] = int(metrics["requests"]) + 1
            key = "successes" if succeeded else "failures"
            metrics[key] = int(metrics[key]) + 1
            self._add_latency(metrics["latencies"], elapsed_ms)  # type: ignore[arg-type]
            metrics["last_failure_category"] = failure_category
            if is_test:
                metrics["last_test_at"] = _now().isoformat()
                metrics["last_status"] = status or (
                    "available" if succeeded else "unavailable"
                )
                metrics["last_test_failure_category"] = failure_category

    @staticmethod
    def _timing(values: list[float]) -> dict[str, object]:
        if not values:
            return {"count": 0, "average_ms": None, "max_ms": None}
        return {
            "count": len(values),
            "average_ms": round(sum(values) / len(values), 3),
            "max_ms": max(values),
        }

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "requests": self._requests,
                "successes": self._successes,
                "failures": self._failures,
                "latency": self._timing(self._latencies),
                "capabilities": {
                    capability: {
                        "requests": int(metrics["requests"]),
                        "successes": int(metrics["successes"]),
                        "failures": int(metrics["failures"]),
                        "latency": self._timing(metrics["latencies"]),  # type: ignore[arg-type]
                        "last_test_at": metrics["last_test_at"],
                        "last_status": metrics["last_status"],
                        "last_test_failure_category": metrics["last_test_failure_category"],
                        "last_failure_category": metrics["last_failure_category"],
                    }
                    for capability, metrics in sorted(self._capabilities.items())
                },
            }


class PostgresRuntimeMetrics:
    """Persist aggregate metrics so the API and independent Worker share one view."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover - covered by startup checks
            raise RuntimeError("database driver is unavailable") from exc
        return psycopg.connect(
            self._settings.database_url,
            connect_timeout=int(self._settings.db_connect_timeout_seconds),
        )

    def _record(
        self,
        scope: str,
        *,
        succeeded: bool,
        elapsed_ms: float,
        failure_category: FailureCategory | None = None,
        is_test: bool = False,
        status: Literal["available", "unavailable"] | None = None,
    ) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO app_runtime_metrics
                        (scope, requests, successes, failures, latency_count,
                         latency_total_ms, latency_max_ms, last_failure_category,
                         last_test_at, last_status, last_test_failure_category)
                    VALUES (%s, 1, %s, %s, 1, %s, %s, %s,
                            CASE WHEN %s THEN now() ELSE NULL END,
                            CASE WHEN %s THEN %s ELSE NULL END,
                            CASE WHEN %s THEN %s ELSE NULL END)
                    ON CONFLICT (scope) DO UPDATE SET
                        requests = app_runtime_metrics.requests + 1,
                        successes = app_runtime_metrics.successes + EXCLUDED.successes,
                        failures = app_runtime_metrics.failures + EXCLUDED.failures,
                        latency_count = app_runtime_metrics.latency_count + 1,
                        latency_total_ms = app_runtime_metrics.latency_total_ms
                            + EXCLUDED.latency_total_ms,
                        latency_max_ms = GREATEST(
                            app_runtime_metrics.latency_max_ms,
                            EXCLUDED.latency_max_ms
                        ),
                        last_failure_category = EXCLUDED.last_failure_category,
                        last_test_at = CASE
                            WHEN %s THEN EXCLUDED.last_test_at
                            ELSE app_runtime_metrics.last_test_at
                        END,
                        last_status = CASE
                            WHEN %s THEN EXCLUDED.last_status
                            ELSE app_runtime_metrics.last_status
                        END,
                        last_test_failure_category = CASE
                            WHEN %s THEN EXCLUDED.last_test_failure_category
                            ELSE app_runtime_metrics.last_test_failure_category
                        END,
                        updated_at = now()
                    """,
                    (
                        scope,
                        int(succeeded),
                        int(not succeeded),
                        float(elapsed_ms),
                        float(elapsed_ms),
                        failure_category,
                        is_test,
                        is_test,
                        status or ("available" if succeeded else "unavailable"),
                        is_test,
                        failure_category,
                        is_test,
                        is_test,
                        is_test,
                    ),
                )

    def record_http(self, status_code: int, elapsed_ms: float) -> None:
        self._record(
            "http",
            succeeded=status_code < 400,
            elapsed_ms=elapsed_ms,
        )

    def record_ai(
        self,
        capability: Capability,
        *,
        succeeded: bool,
        elapsed_ms: float,
        failure_category: FailureCategory | None = None,
        status: Literal["available", "unavailable"] | None = None,
        is_test: bool = False,
    ) -> None:
        self._record(
            capability,
            succeeded=succeeded,
            elapsed_ms=elapsed_ms,
            failure_category=failure_category,
            status=status,
            is_test=is_test,
        )

    @staticmethod
    def _timing(count: int, total_ms: float, maximum_ms: float | None) -> dict[str, object]:
        return {
            "count": count,
            "average_ms": round(total_ms / count, 3) if count else None,
            "max_ms": maximum_ms,
        }

    def snapshot(self) -> dict[str, object]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT scope, requests, successes, failures, latency_count,
                           latency_total_ms, latency_max_ms, last_test_at,
                           last_status, last_test_failure_category, last_failure_category
                    FROM app_runtime_metrics
                    WHERE scope = ANY(%s)
                    """,
                    (["http", "ocr", "embedding", "llm"],),
                )
                rows = cursor.fetchall()

        defaults = {
            "requests": 0,
            "successes": 0,
            "failures": 0,
            "latency_count": 0,
            "latency_total_ms": 0.0,
            "latency_max_ms": None,
            "last_test_at": None,
            "last_status": None,
            "last_test_failure_category": None,
            "last_failure_category": None,
        }
        values = {str(row[0]): dict(zip(defaults, row[1:], strict=True)) for row in rows}

        def summary(scope: str) -> dict[str, object]:
            value = {**defaults, **values.get(scope, {})}
            return {
                "requests": int(value["requests"]),
                "successes": int(value["successes"]),
                "failures": int(value["failures"]),
                "latency": self._timing(
                    int(value["latency_count"]),
                    float(value["latency_total_ms"]),
                    None
                    if value["latency_max_ms"] is None
                    else float(value["latency_max_ms"]),
                ),
            }

        return {
            **summary("http"),
            "capabilities": {
                capability: {
                    **summary(capability),
                    "last_test_at": values.get(capability, defaults)["last_test_at"],
                    "last_status": values.get(capability, defaults)["last_status"],
                    "last_test_failure_category": values.get(capability, defaults)[
                        "last_test_failure_category"
                    ],
                    "last_failure_category": values.get(capability, defaults)[
                        "last_failure_category"
                    ],
                }
                for capability in ("ocr", "embedding", "llm")
            },
        }


def elapsed_milliseconds(start: float) -> float:
    return (monotonic() - start) * 1000
