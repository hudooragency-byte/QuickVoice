"""Runtime glue between the call lifecycle, the scenario router and the outbox.

Everything here is failure-tolerant: a broken bundle, a full disk or a disabled
webhook must never break a live call, so every helper returns None instead of
raising into the voice session.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from utils.logger import logger, redact_sensitive

from handlers.deja_max_config import load_deja_max_bundle
from handlers.deja_max_events import EventConfig, build_event, load_event_config, scrub_payload
from handlers.deja_max_intents import event_type_for_intent, route_by_intent, classify_tool_intent
from handlers.deja_max_outbox import enqueue_event, start_outbox_consumer_thread

_BUNDLE_CACHE: dict[str, dict[str, Any]] = {}


def _pack() -> dict[str, Any]:
    key = os.getenv("DEJA_MAX_CONFIG_PATH") or "default"
    if key not in _BUNDLE_CACHE:
        bundle = load_deja_max_bundle()
        _BUNDLE_CACHE[key] = bundle.get("scenarios") or {}
    return _BUNDLE_CACHE[key]


def reset_runtime_cache() -> None:
    _BUNDLE_CACHE.clear()


def _tenant(runtime_config: dict[str, Any]) -> str:
    return str(runtime_config.get("tenant_id")
               or (runtime_config.get("tenant") or {}).get("tenant_id") or "deja-max")


def _ids(runtime_config: dict[str, Any], call_context: dict[str, Any] | None) -> dict[str, Any]:
    context = call_context or {}
    return {
        "tenant_id": _tenant(runtime_config),
        "agent_id": str(context.get("agent_id") or runtime_config.get("agent_id") or "unassigned"),
        "call_id": context.get("call_id") or context.get("room_name"),
        "client_id": runtime_config.get("client_id"),
        "locale": runtime_config.get("agent_language"),
    }


def _enqueue(event: dict[str, Any], event_config: EventConfig | None, queue_dir: str | Path | None) -> dict[str, Any] | None:
    active = event_config or load_event_config()
    if not active.enabled:
        return None
    return enqueue_event(event, queue_dir)


def emit_lifecycle_event(event_type: str, runtime_config: dict[str, Any],
                         call_context: dict[str, Any] | None = None,
                         data: dict[str, Any] | None = None, *,
                         event_config: EventConfig | None = None,
                         queue_dir: str | Path | None = None) -> dict[str, Any] | None:
    try:
        event = build_event(event_type, **_ids(runtime_config, call_context), data=data)
        return _enqueue(event, event_config, queue_dir)
    except Exception as error:
        logger.warning("[deja-max:runtime] lifecycle event failed type={} detail={}",
                       event_type, redact_sensitive(str(error))[:200])
        return None


def emit_tool_activity(runtime_config: dict[str, Any],
                       call_context: dict[str, Any] | None,
                       *,
                       tool_name: str,
                       arguments: dict[str, Any] | None = None,
                       result: dict[str, Any] | None = None,
                       event_config: EventConfig | None = None,
                       queue_dir: str | Path | None = None,
                       pack: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Turn a real, successful tool call into one event. No match, no event."""
    try:
        scenario_pack = pack if pack is not None else _pack()
        intent = classify_tool_intent(scenario_pack, tool_name, arguments)
        event_type = event_type_for_intent(intent)
        if not event_type:
            return None
        ids = _ids(runtime_config, call_context)
        routed = route_by_intent(scenario_pack, intent, tenant_id=ids["tenant_id"],
                                 client_id=ids["client_id"])
        scenario = routed.scenario or {}
        allowed = {str(field) for field in scenario.get("required_fields") or []}
        captured = {key: value for key, value in (arguments or {}).items() if key in allowed}
        data = {
            "tool_name": str(tool_name),
            "intent": intent,
            "scenario_id": routed.scenario_id,
            "confirmed": False,
            "captured": scrub_payload(captured),
            "succeeded": True,
        }
        if isinstance(result, dict) and result.get("error"):
            data["succeeded"] = False
        event = build_event(event_type, **ids, data=data)
        return _enqueue(event, event_config, queue_dir)
    except Exception as error:
        logger.warning("[deja-max:runtime] tool event failed tool={} detail={}",
                       tool_name, redact_sensitive(str(error))[:200])
        return None


def emit_agent_error(runtime_config: dict[str, Any],
                     call_context: dict[str, Any] | None,
                     *,
                     component: str,
                     error: BaseException | str,
                     event_config: EventConfig | None = None,
                     queue_dir: str | Path | None = None) -> dict[str, Any] | None:
    try:
        ids = _ids(runtime_config, call_context)
        event = build_event("agent.error", **ids, data={
            "component": str(component),
            "message": redact_sensitive(str(error))[:200],
        })
        return _enqueue(event, event_config, queue_dir)
    except Exception as failure:
        logger.warning("[deja-max:runtime] error event failed component={} detail={}",
                       component, redact_sensitive(str(failure))[:200])
        return None


def start_deja_max_outbox(interval_seconds: float = 5.0):
    """Start the durable outbox consumer unless events are disabled."""
    try:
        if not load_event_config().enabled:
            return None
        return start_outbox_consumer_thread(interval_seconds)
    except Exception as error:
        logger.warning("[deja-max:runtime] outbox consumer not started: {}", redact_sensitive(str(error))[:200])
        return None
