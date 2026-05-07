"""Prometheus metrics — histograms + counters per query stage.

Used by the orchestrator (via setters) and exposed at ``/metrics``.
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram

QUERIES_TOTAL = Counter(
    "rag_queries_total",
    "Total queries received.",
    labelnames=("status",),  # success | refused | error
)

STAGE_LATENCY_MS = Histogram(
    "rag_stage_latency_ms",
    "Latency per pipeline stage in ms.",
    labelnames=("stage",),
    buckets=(20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 30000),
)

QUERY_COST_USD = Histogram(
    "rag_query_cost_usd",
    "Per-query cost in USD.",
    buckets=(0.0001, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0),
)

INGEST_DOCS_TOTAL = Counter(
    "rag_ingest_docs_total",
    "Documents inserted by the ingest pipeline.",
    labelnames=("source",),
)

INGEST_FAILURES_TOTAL = Counter(
    "rag_ingest_failures_total",
    "Documents that failed to ingest.",
    labelnames=("source", "stage"),
)
