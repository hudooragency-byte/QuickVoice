"""Structured intent classification and scenario routing for DEJA MAX.

Routing is data-driven: intents, tool patterns, tenants and the safe default all
live in the scenario pack, never in this module. The router only reads the pack
and returns a decision, so a new client adds scenarios in its own bundle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

EVENT_BY_INTENT = {
    "customer_inquiry": "customer.inquiry",
    "booking_requested": "booking.requested",
    "order_requested": "order.requested",
    "follow_up_required": "follow_up.required",
}

_DIACRITICS = re.compile(r"[\u064B-\u0652\u0670\u0640]")
_ALEF = re.compile(r"[أإآ]")
_TATWEEL_SPACES = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    text = str(value or "").lower()
    text = _DIACRITICS.sub("", text)
    text = _ALEF.sub("ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه")
    return _TATWEEL_SPACES.sub(" ", text).strip()


@dataclass
class RouteResult:
    scenario: dict[str, Any] | None
    reason: str
    intent: str = ""
    refused: bool = False
    refusal_message: str = ""
    confirmed: bool = False
    alternatives: list[str] = field(default_factory=list)

    @property
    def scenario_id(self) -> str:
        return str((self.scenario or {}).get("id") or "")


def _contains(haystack: str, needle: str) -> bool:
    """Substring match that tolerates the Arabic definite article."""
    if not needle:
        return False
    if needle in haystack:
        return True
    stripped = needle[2:] if needle.startswith("ال") and len(needle) > 4 else ""
    return bool(stripped) and stripped in haystack


def _scenario_visible(scenario: dict[str, Any], tenant_id: str, client_id: str | None) -> bool:
    tenants = scenario.get("tenants")
    if tenants and tenant_id not in tenants:
        return False
    clients = scenario.get("clients")
    if clients and client_id not in clients:
        return False
    return True


def _router_config(pack: dict[str, Any]) -> dict[str, Any]:
    return pack.get("router") or {}


def route_by_intent(pack: dict[str, Any], intent: str, *, tenant_id: str,
                    client_id: str | None = None) -> RouteResult:
    matches = [
        scenario for scenario in pack.get("scenarios") or []
        if scenario.get("intent") == intent and _scenario_visible(scenario, tenant_id, client_id)
    ]
    if not matches:
        return RouteResult(scenario=None, reason="no scenario for intent", intent=intent,
                           alternatives=[s.get("id", "") for s in pack.get("scenarios") or []])
    chosen = matches[0]
    return RouteResult(scenario=chosen, reason="intent match", intent=intent,
                       confirmed=bool(chosen.get("confirmed", False)))


def classify_tool_intent(pack: dict[str, Any], tool_name: str,
                         arguments: dict[str, Any] | None = None) -> str:
    """Map a real tool invocation to a scenario intent using configured patterns."""
    haystack = normalize_text(" ".join([str(tool_name or ""), " ".join(
        f"{key} {value}" for key, value in (arguments or {}).items())]))
    best: tuple[int, str] = (0, "")
    for scenario in pack.get("scenarios") or []:
        for pattern in scenario.get("tool_patterns") or []:
            needle = normalize_text(pattern)
            if _contains(haystack, needle) and len(needle) > best[0]:
                best = (len(needle), str(scenario.get("intent") or ""))
    return best[1]


def classify_utterance(pack: dict[str, Any], text: str) -> str:
    haystack = normalize_text(text)
    threshold = int(_router_config(pack).get("min_keyword_score") or 1)
    best: tuple[int, str] = (0, "")
    for scenario in pack.get("scenarios") or []:
        score = sum(1 for trigger in scenario.get("triggers") or []
                    if _contains(haystack, normalize_text(trigger)))
        if score >= threshold and score > best[0]:
            best = (score, str(scenario.get("intent") or ""))
    return best[1]


def route(
    pack: dict[str, Any],
    *,
    tenant_id: str,
    client_id: str | None = None,
    intent: str = "",
    utterance: str = "",
    tool_name: str = "",
    arguments: dict[str, Any] | None = None,
) -> RouteResult:
    """Choose a scenario. Never invents intent and always lands on a safe default."""
    config = _router_config(pack)
    resolved = intent or (classify_tool_intent(pack, tool_name, arguments) if tool_name else "")
    reason = "explicit intent" if intent else "tool match" if resolved else ""
    if not resolved and utterance:
        resolved = classify_utterance(pack, utterance)
        reason = "utterance match" if resolved else reason
    if resolved:
        result = route_by_intent(pack, resolved, tenant_id=tenant_id, client_id=client_id)
        if result.scenario is not None:
            result.reason = reason or result.reason
            return result
    default_id = str(config.get("default_scenario") or "")
    for scenario in pack.get("scenarios") or []:
        if scenario.get("id") == default_id and _scenario_visible(scenario, tenant_id, client_id):
            return RouteResult(scenario=scenario, reason="safe default", intent=str(scenario.get("intent") or ""))
    return RouteResult(scenario=None, reason="no visible default scenario")


def is_unsupported_action(pack: dict[str, Any], action: str) -> bool:
    blocked = {normalize_text(item) for item in _router_config(pack).get("unsupported_actions") or []}
    return normalize_text(action) in blocked


def refuse_unsupported(pack: dict[str, Any], action: str, *, locale: str = "ar-EG") -> RouteResult:
    """Refuse an action the agent must never commit to on its own."""
    if not is_unsupported_action(pack, action):
        return RouteResult(scenario=None, reason="action is supported")
    message = {
        "ar-EG": "مش أقدر أنفذ الخطوة دي بنفسي. هحوّلك لموظف يكمّلها معاك.",
        "ar-SA": "ما أقدر أنفذ هالخطوة بنفسي. أحوّلك لموظف يكمّلها معك.",
        "ar-AE": "ما أقدر أنفذ هالخطوة بروحي. بحوّلك لموظف يكمّلها وياك.",
    }.get(locale, "I cannot complete that step myself. I will hand you to a staff member.")
    return RouteResult(scenario=None, reason=f"unsupported action: {action}", refused=True,
                       refusal_message=message, confirmed=False)


def event_type_for_intent(intent: str) -> str:
    return EVENT_BY_INTENT.get(intent, "")
