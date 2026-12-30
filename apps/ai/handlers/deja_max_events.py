"""DEJA MAX outbound event interface.

One place that turns call lifecycle facts into signed JSON events and delivers
them to an automation webhook (Make Custom Webhook or any HTTPS endpoint).

Design notes:
- Delivery reuses ``utils.safe_http.safe_https_request`` so URL policy, size caps
  and redirect handling match the rest of the runtime.
- The endpoint comes from the environment only. No URL and no secret is ever
  hardcoded, and nothing here invents provider capabilities.
- Payloads are filtered before they leave the process: keys that look like
  credentials are dropped and contact details are masked, so an event can never
  carry a secret to a third party.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request

from utils.logger import logger, redact_sensitive
from utils.safe_http import safe_https_request

SCHEMA_VERSION = "1.0"
WEBHOOK_URL_ENV = "DEJA_MAX_EVENTS_WEBHOOK_URL"
TIMEOUT_ENV = "DEJA_MAX_EVENTS_TIMEOUT_SECONDS"
MAX_ATTEMPTS_ENV = "DEJA_MAX_EVENTS_MAX_ATTEMPTS"
BACKOFF_ENV = "DEJA_MAX_EVENTS_BACKOFF_SECONDS"
SIGNING_SECRET_ENV = "DEJA_MAX_EVENTS_SIGNING_SECRET"
DEDUPE_DIR_ENV = "DEJA_MAX_EVENTS_DEDUPE_DIR"

DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_SECONDS = 0.5
DEFAULT_DEDUPE_DIR = "/var/lib/quickvoice/deja-max-events"
DEFAULT_DEDUPE_TTL_SECONDS = 24 * 60 * 60

EVENT_TYPES = (
    "call.started",
    "customer.inquiry",
    "booking.requested",
    "order.requested",
    "call.completed",
    "follow_up.required",
    "agent.error",
)

REQUIRED_ENVELOPE_FIELDS = ("event_id", "event_type", "occurred_at", "tenant_id", "agent_id", "schema_version")

_SECRET_KEY = re.compile(r"(password|passcode|secret|token|api[_-]?key|authorization|credential|otp|cvv|card_number)", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_PHONE_FIELDS = {"contact", "phone", "from_number", "to_number", "customer_phone", "caller_number", "msisdn"}


class EventValidationError(ValueError):
    """Raised when an event does not match the outbound contract."""


class EventConfigError(ValueError):
    """Raised when the environment configuration for events is invalid."""


def _iso(value: datetime | None = None) -> str:
    moment = value or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def mask_contact(value: str) -> str:
    text = str(value)
    if _EMAIL.search(text):
        text = _EMAIL.sub("[REDACTED_EMAIL]", text)
    return _PHONE.sub("[REDACTED_PHONE]", text)


def scrub_payload(value: Any, *, mask: bool = False) -> Any:
    """Drop credential-shaped keys; optionally mask contact data for logs."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if _SECRET_KEY.search(str(key)):
                continue
            if mask and str(key).lower() in _PHONE_FIELDS and item:
                cleaned[key] = "[REDACTED_CONTACT]"
                continue
            cleaned[key] = scrub_payload(item, mask=mask)
        return cleaned
    if isinstance(value, list):
        return [scrub_payload(item, mask=mask) for item in value]
    if mask and isinstance(value, str):
        return mask_contact(value)
    return value


def validate_event(event: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(event, dict):
        return ["event must be an object"]
    for name in REQUIRED_ENVELOPE_FIELDS:
        if not event.get(name):
            errors.append(f"{name} is required")
    if event.get("event_type") and event["event_type"] not in EVENT_TYPES:
        errors.append(f"event_type is not supported: {event['event_type']}")
    occurred = event.get("occurred_at")
    if occurred:
        try:
            datetime.fromisoformat(str(occurred).replace("Z", "+00:00"))
        except ValueError:
            errors.append("occurred_at must be an ISO-8601 timestamp")
    if event.get("schema_version") and str(event["schema_version"]) != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    data = event.get("data")
    if data is not None and not isinstance(data, dict):
        errors.append("data must be an object")
    return errors


def build_event(
    event_type: str,
    *,
    tenant_id: str,
    agent_id: str,
    call_id: str | None = None,
    client_id: str | None = None,
    locale: str | None = None,
    data: dict[str, Any] | None = None,
    occurred_at: datetime | None = None,
    event_id: str | None = None,
) -> dict[str, Any]:
    if event_type not in EVENT_TYPES:
        raise EventValidationError(f"event_type is not supported: {event_type}")
    if not tenant_id or not agent_id:
        raise EventValidationError("tenant_id and agent_id are required")
    event = {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id or uuid.uuid4().hex,
        "event_type": event_type,
        "occurred_at": _iso(occurred_at),
        "tenant_id": str(tenant_id),
        "agent_id": str(agent_id),
        "client_id": client_id,
        "call_id": call_id,
        "locale": locale,
        "source": "quickvoice",
        "data": scrub_payload(data or {}),
    }
    errors = validate_event(event)
    if errors:
        raise EventValidationError("; ".join(errors))
    return event


@dataclass
class EventConfig:
    webhook_url: str = ""
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    backoff_seconds: float = DEFAULT_BACKOFF_SECONDS
    signing_secret: str = ""
    dedupe_dir: str = DEFAULT_DEDUPE_DIR
    dedupe_ttl_seconds: int = DEFAULT_DEDUPE_TTL_SECONDS

    @property
    def enabled(self) -> bool:
        return bool(self.webhook_url)


def load_event_config(env: dict[str, str] | None = None) -> EventConfig:
    source = os.environ if env is None else env
    url = (source.get(WEBHOOK_URL_ENV) or "").strip()
    if not url:
        return EventConfig()
    if not url.lower().startswith("https://"):
        raise EventConfigError(f"{WEBHOOK_URL_ENV} must be an https URL")
    try:
        timeout = float(source.get(TIMEOUT_ENV) or DEFAULT_TIMEOUT_SECONDS)
        backoff = float(source.get(BACKOFF_ENV) or DEFAULT_BACKOFF_SECONDS)
        attempts = int(source.get(MAX_ATTEMPTS_ENV) or DEFAULT_MAX_ATTEMPTS)
    except ValueError as error:
        raise EventConfigError(f"event delivery settings must be numbers: {error}") from error
    if timeout <= 0 or backoff < 0:
        raise EventConfigError("timeout must be positive and backoff must not be negative")
    if attempts < 1 or attempts > 10:
        raise EventConfigError("max attempts must be between 1 and 10")
    return EventConfig(
        webhook_url=url,
        timeout_seconds=timeout,
        max_attempts=attempts,
        backoff_seconds=backoff,
        signing_secret=(source.get(SIGNING_SECRET_ENV) or "").strip(),
        dedupe_dir=(source.get(DEDUPE_DIR_ENV) or DEFAULT_DEDUPE_DIR),
    )


class MemoryIdempotencyStore:
    """Process-local store used by tests and by single-process deployments."""

    def __init__(self, ttl_seconds: int = DEFAULT_DEDUPE_TTL_SECONDS, clock: Callable[[], float] = time.time):
        self.ttl_seconds = ttl_seconds
        self._clock = clock
        self._seen: dict[str, float] = {}

    def seen(self, key: str) -> bool:
        self._prune()
        return key in self._seen

    def record(self, key: str) -> None:
        self._seen[key] = self._clock()

    def _prune(self) -> None:
        cutoff = self._clock() - self.ttl_seconds
        for key in [name for name, stamp in self._seen.items() if stamp < cutoff]:
            self._seen.pop(key, None)


class FileIdempotencyStore:
    """Durable store: one small file per delivered event, pruned by TTL."""

    def __init__(self, directory: str | Path | None = None,
                 ttl_seconds: int = DEFAULT_DEDUPE_TTL_SECONDS, clock: Callable[[], float] = time.time):
        self.directory = Path(directory or os.getenv(DEDUPE_DIR_ENV) or DEFAULT_DEDUPE_DIR)
        self.ttl_seconds = ttl_seconds
        self._clock = clock

    def _path(self, key: str) -> Path:
        return self.directory / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def seen(self, key: str) -> bool:
        path = self._path(key)
        if not path.exists():
            return False
        if self._clock() - path.stat().st_mtime > self.ttl_seconds:
            path.unlink(missing_ok=True)
            return False
        return True

    def record(self, key: str) -> None:
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self._path(key)
        temporary = path.with_suffix(f".{os.getpid()}.tmp")
        temporary.write_text(json.dumps({"key_hash": path.stem, "at": self._clock()}), encoding="utf-8")
        os.replace(temporary, path)


@dataclass
class DeliveryResult:
    status: str
    attempts: int = 0
    event_id: str = ""
    error_code: str = ""
    detail: str = ""
    response_status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)


def _default_sender(url: str, body: bytes, headers: dict[str, str], timeout: float) -> None:
    safe_https_request(
        Request(url, data=body, headers=headers, method="POST"),
        timeout=timeout,
        max_response_bytes=16_384,
        read_response_body=False,
    )


def _signature_headers(config: EventConfig, body: bytes, timestamp: str) -> dict[str, str]:
    if not config.signing_secret:
        return {}
    digest = hmac.new(config.signing_secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return {"X-QuickVoice-Timestamp": timestamp, "X-QuickVoice-Signature": f"sha256={digest}"}


def dispatch_event(
    event: dict[str, Any],
    config: EventConfig,
    *,
    store: MemoryIdempotencyStore | FileIdempotencyStore | None = None,
    sender: Callable[[str, bytes, dict[str, str], float], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> DeliveryResult:
    """Validate, de-duplicate and deliver one event. Never raises for delivery faults."""
    errors = validate_event(event)
    if errors:
        raise EventValidationError("; ".join(errors))
    event_id = str(event["event_id"])
    if not config.enabled:
        return DeliveryResult(status="disabled", event_id=event_id,
                              detail="no webhook configured; event was not sent")

    active_store = store if store is not None else FileIdempotencyStore(config.dedupe_dir, config.dedupe_ttl_seconds)
    if active_store.seen(event_id):
        logger.info("[deja-max:events] duplicate suppressed type={} event_id={}", event["event_type"], event_id)
        return DeliveryResult(status="duplicate", event_id=event_id,
                              detail="event id was already delivered")

    body = json.dumps(event, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Idempotency-Key": event_id,
        "X-QuickVoice-Event": str(event["event_type"]),
    }
    headers.update(_signature_headers(config, body, str(int(time.time()))))
    send = sender or _default_sender

    attempts = 0
    last_error = ""
    last_status: int | None = None
    while attempts < config.max_attempts:
        attempts += 1
        try:
            send(config.webhook_url, body, headers, config.timeout_seconds)
        except HTTPError as error:
            last_status = int(getattr(error, "code", 0) or 0)
            last_error = f"http_{last_status}"
            if 400 <= last_status < 500 and last_status not in (408, 429):
                logger.warning("[deja-max:events] rejected type={} event_id={} status={}",
                               event["event_type"], event_id, last_status)
                return DeliveryResult(status="failed", attempts=attempts, event_id=event_id,
                                      error_code=last_error, response_status=last_status,
                                      detail="webhook rejected the event; not retried")
            logger.warning("[deja-max:events] retryable status type={} event_id={} status={} attempt={}",
                           event["event_type"], event_id, last_status, attempts)
        except (URLError, TimeoutError, OSError) as error:
            last_error = "timeout" if isinstance(error, TimeoutError) else "network_error"
            logger.warning("[deja-max:events] delivery fault type={} event_id={} code={} attempt={} detail={}",
                           event["event_type"], event_id, last_error, attempts,
                           redact_sensitive(str(error))[:200])
        else:
            active_store.record(event_id)
            logger.info("[deja-max:events] delivered type={} event_id={} attempts={}",
                        event["event_type"], event_id, attempts)
            return DeliveryResult(status="delivered", attempts=attempts, event_id=event_id,
                                  response_status=last_status, headers=headers)
        if attempts < config.max_attempts:
            sleep(config.backoff_seconds * (2 ** (attempts - 1)))

    return DeliveryResult(status="failed", attempts=attempts, event_id=event_id,
                          error_code=last_error or "unknown", response_status=last_status,
                          detail="delivery failed after all attempts")


def emit_event(event_type: str, config: EventConfig, **kwargs: Any) -> DeliveryResult:
    """Build and dispatch in one call; used by the call lifecycle hooks."""
    build_kwargs = {key: kwargs.pop(key) for key in
                    ("tenant_id", "agent_id", "call_id", "client_id", "locale", "data",
                     "occurred_at", "event_id") if key in kwargs}
    event = build_event(event_type, **build_kwargs)
    return dispatch_event(event, config, **kwargs)


def emit_call_event(
    event_type: str,
    runtime_config: dict[str, Any],
    call_context: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    *,
    event_config: EventConfig | None = None,
    store: MemoryIdempotencyStore | FileIdempotencyStore | None = None,
) -> DeliveryResult | None:
    """Build one event from the call context and deliver it. Returns None when disabled."""
    active = event_config or load_event_config()
    if not active.enabled:
        return None
    context = call_context or {}
    tenant_id = str(runtime_config.get("tenant_id") or (runtime_config.get("tenant") or {}).get("tenant_id")
                    or "deja-max")
    agent_id = str(context.get("agent_id") or runtime_config.get("agent_id") or "unassigned")
    call_id = context.get("call_id") or context.get("room_name")
    event = build_event(
        event_type,
        tenant_id=tenant_id,
        agent_id=agent_id,
        call_id=call_id,
        client_id=runtime_config.get("client_id"),
        locale=runtime_config.get("agent_language"),
        data=data,
    )
    return dispatch_event(event, active, store=store)


def _deliver_in_background(event_type: str, runtime_config: dict[str, Any],
                           call_context: dict[str, Any] | None, data: dict[str, Any] | None,
                           event_config: EventConfig) -> None:
    try:
        emit_call_event(event_type, runtime_config, call_context, data, event_config=event_config)
    except Exception as error:  # never let an automation hook break a call
        logger.warning("[deja-max:events] background delivery failed type={} detail={}",
                       event_type, redact_sensitive(str(error))[:200])


def emit_event_background(
    event_type: str,
    runtime_config: dict[str, Any],
    call_context: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    *,
    event_config: EventConfig | None = None,
) -> threading.Thread | None:
    """Fire-and-forget delivery on a daemon thread so the call loop never blocks."""
    try:
        active = event_config or load_event_config()
    except EventConfigError as error:
        logger.warning("[deja-max:events] configuration rejected: {}", redact_sensitive(str(error)))
        return None
    if not active.enabled:
        return None
    thread = threading.Thread(
        target=_deliver_in_background,
        args=(event_type, runtime_config, call_context, data, active),
        name=f"deja-max-event-{event_type}",
        daemon=True,
    )
    thread.start()
    return thread
