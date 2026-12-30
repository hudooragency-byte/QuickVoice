"""Durable outbox for DEJA MAX outbound events.

Same persistence style as the existing call-log and post-call webhook queues in
this service: one small JSON file per event, atomic writes, claims by rename,
attempts counted on disk. No new database and no new service is introduced.

Guarantees:
- an event survives a process restart because it is on disk before any send;
- retries are bounded per event and spread across flushes, never infinite;
- exhausted events land in a failed/ folder with their error code, stay
  inspectable by id and can be replayed deliberately;
- nothing logs a payload, a header or a credential.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

from utils.logger import logger, redact_sensitive

from handlers.deja_max_events import (
    EventConfig,
    FileIdempotencyStore,
    dispatch_event,
    load_event_config,
)

OUTBOX_DIR_ENV = "DEJA_MAX_EVENTS_OUTBOX_DIR"
DEFAULT_OUTBOX_DIR = "/var/lib/quickvoice/deja-max-events-outbox"
DEFAULT_MAX_DELIVERY_ATTEMPTS = 5
CLAIM_TTL_SECONDS = 300
MAX_REPLAYS = 3


def _root(queue_dir: str | Path | None = None) -> Path:
    return Path(queue_dir or os.getenv(OUTBOX_DIR_ENV) or DEFAULT_OUTBOX_DIR)


def _pending_dir(root: Path) -> Path:
    return root / "pending"


def _failed_dir(root: Path) -> Path:
    return root / "failed"


def _delivered_dir(root: Path) -> Path:
    return root / "delivered"


def _ensure_dirs(root: Path) -> None:
    for directory in (root, _pending_dir(root), _failed_dir(root), _delivered_dir(root)):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)


def _atomic_write(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w",
                       encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _event_path(root: Path, event_id: str) -> Path:
    safe = "".join(character for character in str(event_id) if character.isalnum() or character in "-_")[:80]
    return _pending_dir(root) / f"{safe}.json"


def enqueue_event(event: dict[str, Any], queue_dir: str | Path | None = None) -> dict[str, Any]:
    """Persist an event before delivery. Returns where it landed and whether it was new."""
    root = _root(queue_dir)
    _ensure_dirs(root)
    event_id = str(event.get("event_id") or "")
    if not event_id:
        raise ValueError("event_id is required")
    path = _event_path(root, event_id)
    delivered = _delivered_dir(root) / path.name
    if delivered.exists() or path.exists():
        return {"path": str(path), "queued": False, "reason": "already queued or delivered"}
    _atomic_write(path, {"event": event, "attempts": 0, "replays": 0, "enqueued_at": time.time()})
    return {"path": str(path), "queued": True, "reason": "new event"}


def _reclaim_stale_claims(root: Path, now: float | None = None) -> int:
    moment = now if now is not None else time.time()
    reclaimed = 0
    for claimed in _pending_dir(root).glob("*.processing"):
        try:
            if moment - claimed.stat().st_mtime > CLAIM_TTL_SECONDS:
                claimed.rename(claimed.with_suffix(""))
                reclaimed += 1
        except OSError:
            continue
    return reclaimed


def list_outbox(queue_dir: str | Path | None = None) -> dict[str, Any]:
    """Inspect the outbox without reading payloads into logs or reports."""
    root = _root(queue_dir)
    pending = sorted(path.stem for path in _pending_dir(root).glob("*.json")) if _pending_dir(root).exists() else []
    failed: list[dict[str, Any]] = []
    if _failed_dir(root).exists():
        for path in sorted(_failed_dir(root).glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                failed.append({"event_id": path.stem, "attempts": -1, "error_code": "unreadable"})
                continue
            failed.append({
                "event_id": str((record.get("event") or {}).get("event_id") or path.stem),
                "event_type": str((record.get("event") or {}).get("event_type") or ""),
                "attempts": int(record.get("attempts") or 0),
                "error_code": str(record.get("error_code") or ""),
            })
    return {"pending": pending, "pending_count": len(pending), "failed": failed,
            "failed_count": len(failed)}


def flush_outbox(
    queue_dir: str | Path | None = None,
    *,
    event_config: EventConfig | None = None,
    sender: Callable[[str, bytes, dict[str, str], float], None] | None = None,
    store: Any = None,
    max_attempts: int = DEFAULT_MAX_DELIVERY_ATTEMPTS,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, int]:
    """Deliver queued events once each. Safe to call from a background thread."""
    root = _root(queue_dir)
    _ensure_dirs(root)
    _reclaim_stale_claims(root)
    config = event_config or load_event_config()
    stats = {"delivered": 0, "failed": 0, "retried": 0, "duplicate": 0, "skipped": 0}
    if not config.enabled:
        stats["skipped"] = len(list(_pending_dir(root).glob("*.json")))
        return stats
    attempt_config = replace(config, max_attempts=1, backoff_seconds=0)
    active_store = store if store is not None else FileIdempotencyStore(config.dedupe_dir,
                                                                       config.dedupe_ttl_seconds)
    for path in sorted(_pending_dir(root).glob("*.json")):
        claimed = path.with_name(f"{path.name}.processing")
        try:
            path.rename(claimed)
        except (FileNotFoundError, OSError):
            continue
        try:
            record = json.loads(claimed.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            claimed.unlink(missing_ok=True)
            stats["failed"] += 1
            continue
        event = record.get("event") or {}
        event_id = str(event.get("event_id") or claimed.stem)
        try:
            result = dispatch_event(event, attempt_config, store=active_store, sender=sender, sleep=sleep)
        except Exception as error:  # validation or unexpected fault: never lose the file silently
            record["attempts"] = int(record.get("attempts") or 0) + 1
            record["error_code"] = "dispatch_error"
            logger.warning("[deja-max:outbox] dispatch error event_id={} detail={}",
                           event_id, redact_sensitive(str(error))[:200])
            result = None
        if result is not None and result.status in ("delivered", "duplicate"):
            _atomic_write(_delivered_dir(root) / path.name, {"event_id": event_id, "at": time.time()})
            claimed.unlink(missing_ok=True)
            stats["delivered" if result.status == "delivered" else "duplicate"] += 1
            continue
        attempts = int(record.get("attempts") or 0) + 1
        record["attempts"] = attempts
        record["error_code"] = getattr(result, "error_code", "") or record.get("error_code", "")
        if attempts >= max_attempts:
            _atomic_write(_failed_dir(root) / path.name, record)
            claimed.unlink(missing_ok=True)
            stats["failed"] += 1
            logger.warning("[deja-max:outbox] giving up event_id={} attempts={} code={}",
                           event_id, attempts, record["error_code"])
        else:
            _atomic_write(path, record)
            claimed.unlink(missing_ok=True)
            stats["retried"] += 1
    return stats


def replay_failed(event_id: str | None = None, queue_dir: str | Path | None = None) -> dict[str, int]:
    """Move failed events back to pending. Deliberate, bounded and auditable."""
    root = _root(queue_dir)
    _ensure_dirs(root)
    moved = 0
    skipped = 0
    for path in sorted(_failed_dir(root).glob("*.json")):
        if event_id and path.stem != str(event_id):
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            skipped += 1
            continue
        replays = int(record.get("replays") or 0)
        if replays >= MAX_REPLAYS:
            skipped += 1
            continue
        record["replays"] = replays + 1
        record["attempts"] = 0
        _atomic_write(_pending_dir(root) / path.name, record)
        path.unlink(missing_ok=True)
        moved += 1
    return {"replayed": moved, "skipped": skipped}


def run_outbox_consumer(*, queue_dir: str | Path | None = None, interval_seconds: float = 5.0,
                        stop_event: Any = None, flush: Callable[..., dict[str, int]] = flush_outbox) -> None:
    """Blocking consumer loop, meant for a daemon thread in the worker process."""
    while stop_event is None or not stop_event.is_set():
        try:
            flush(queue_dir=queue_dir)
        except Exception as error:  # keep the loop alive; the files are still on disk
            logger.warning("[deja-max:outbox] flush failed: {}", redact_sensitive(str(error))[:200])
        if stop_event is not None and stop_event.wait(interval_seconds):
            break
        if stop_event is None:
            time.sleep(interval_seconds)


def start_outbox_consumer_thread(interval_seconds: float = 5.0) -> Any:
    import threading

    thread = threading.Thread(target=run_outbox_consumer,
                              kwargs={"interval_seconds": interval_seconds},
                              name="deja-max-events-outbox", daemon=True)
    thread.start()
    return thread
