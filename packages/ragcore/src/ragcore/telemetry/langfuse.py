"""Langfuse tracing helper.

Wraps the orchestrator with span/trace creation. No-op when keys aren't set,
so dev environments don't need a Langfuse instance.
"""

from __future__ import annotations

from typing import Any

from ragcore.logging import get_logger
from ragcore.settings import get_settings

log = get_logger(__name__)

_client: Any = None


def get_langfuse_client() -> Any | None:
    """Return a configured Langfuse client or ``None`` if unconfigured."""
    global _client
    if _client is not None:
        return _client
    s = get_settings()
    if not s.langfuse_public_key or not s.langfuse_secret_key or not s.langfuse_host:
        return None
    try:
        from langfuse import Langfuse

        _client = Langfuse(
            public_key=s.langfuse_public_key.get_secret_value(),
            secret_key=s.langfuse_secret_key.get_secret_value(),
            host=s.langfuse_host,
        )
        log.info("langfuse.enabled")
        return _client
    except Exception as e:  # pragma: no cover
        log.warning("langfuse.init_failed", error=str(e))
        return None


def trace_event(
    *,
    name: str,
    metadata: dict[str, Any] | None = None,
    input: Any = None,
    output: Any = None,
) -> None:
    """Fire-and-forget event. Safe to call from any code path."""
    client = get_langfuse_client()
    if client is None:
        return
    try:
        client.event(name=name, metadata=metadata or {}, input=input, output=output)
    except Exception as e:  # pragma: no cover
        log.warning("langfuse.event_failed", error=str(e))
