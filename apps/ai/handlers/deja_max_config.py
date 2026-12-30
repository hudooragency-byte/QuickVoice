"""DEJA MAX / SALMA agent bundle: configuration, persona, scenarios and voice catalog.

The bundle is loaded from files, validated, and turned into system instructions for
the existing agent initialization path. Nothing here talks to a provider: model and
voice selection are resolved against the voice catalog through the existing
``voice_config_resolution`` helpers, so this module adds configuration and
validation only, never a second runtime.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from handlers.voice_catalog import load_voice_catalog
from handlers.voice_config_resolution import VoiceConfigValidationError, resolve_voice_config

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_AGENT_CONFIG_PATH = PROJECT_ROOT / "apps" / "ai" / "config" / "deja_max" / "agent.json"

TARGET_LOCALES = ("ar-EG", "ar-SA", "ar-AE")
REQUIRED_PERSONA_SECTIONS = (
    "identity",
    "personality",
    "conversation",
    "safety",
    "escalation",
    "closing",
)
REQUIRED_SCENARIO_KEYS = ("id", "title_ar", "triggers", "required_fields", "guidance_ar")
# A voice entry carrying one of these is a documented placeholder, never a real voice.
PLACEHOLDER_VOICE_IDS = frozenset({"", "pending", "pending_provider_id", "todo", "tbd"})

ERROR = "error"
WARNING = "warning"


class DejaMaxConfigError(ValueError):
    """Raised when a DEJA MAX bundle is required at runtime but is not usable."""


def _issue(code: str, severity: str, path: str, message: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "path": path, "message": message}


def is_placeholder_voice_id(value: Any) -> bool:
    return str(value or "").strip().lower() in PLACEHOLDER_VOICE_IDS


def _read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def parse_markdown_sections(text: str) -> dict[str, str]:
    """Split a persona document into ``## section`` blocks keyed by slug."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            current = re.sub(r"[^a-z0-9]+", "_", heading.group(1).strip().lower()).strip("_")
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    return {key: "\n".join(value).strip() for key, value in sections.items()}


def load_agent_config(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else Path(os.getenv("DEJA_MAX_CONFIG_PATH") or DEFAULT_AGENT_CONFIG_PATH)
    if not config_path.is_absolute():
        config_path = PROJECT_ROOT / config_path
    config = _read_json(config_path)
    config["_config_path"] = str(config_path)
    # Paths inside agent.json are relative to the repository root unless the
    # config states its own root (used by tests and by out-of-tree deployments).
    config["_root"] = str(config.get("root") or os.getenv("DEJA_MAX_ROOT") or PROJECT_ROOT)
    return config


def _bundle_root(config: dict[str, Any]) -> Path:
    return Path(config.get("_root") or PROJECT_ROOT)


def client_bundle_path(client_id: str, *, root: str | os.PathLike[str] | None = None) -> Path:
    """Resolve a client-specific bundle without copying the application.

    Every client gets ``<client_config_dir>/<client_id>/agent.json`` and may
    override persona, scenarios and voice catalog in its own bundle. Missing
    client bundles fall back to the shared DEJA MAX bundle, so a new client is
    configuration only, never a fork of the runtime.
    """
    base = Path(root or PROJECT_ROOT)
    shared = base / "apps" / "ai" / "config" / "deja_max" / "agent.json"
    if not client_id:
        return shared
    candidate = base / "apps" / "ai" / "config" / "clients" / client_id / "agent.json"
    return candidate if candidate.is_file() else shared


def tenant_id_for(config: dict[str, Any]) -> str:
    tenant = config.get("tenant") or {}
    return str(tenant.get("tenant_id") or "deja-max")


def load_persona(config: dict[str, Any]) -> dict[str, Any]:
    relative = (config.get("paths") or {}).get("persona")
    if not relative:
        raise DejaMaxConfigError("agent config has no paths.persona")
    path = _bundle_root(config) / relative
    if not path.is_file():
        raise DejaMaxConfigError(f"persona file not found: {path}")
    text = path.read_text(encoding="utf-8")
    header = {}
    for line in text.splitlines():
        match = re.match(r"^([a-z_]+):\s*(.+)$", line)
        if match:
            header[match.group(1)] = match.group(2).strip()
    return {"path": str(path), "version": header.get("version"), "source": header.get("source"),
            "sections": parse_markdown_sections(text)}


def load_scenarios(config: dict[str, Any]) -> dict[str, Any]:
    relative = (config.get("paths") or {}).get("scenarios")
    if not relative:
        raise DejaMaxConfigError("agent config has no paths.scenarios")
    path = _bundle_root(config) / relative
    if not path.is_file():
        raise DejaMaxConfigError(f"scenario pack not found: {path}")
    pack = _read_json(path)
    pack["_path"] = str(path)
    return pack


def load_catalog(config: dict[str, Any]) -> dict[str, Any]:
    relative = (config.get("paths") or {}).get("voice_catalog")
    if relative:
        path = _bundle_root(config) / relative
        if not path.is_file():
            raise DejaMaxConfigError(f"voice catalog not found: {path}")
        catalog = _read_json(path)
        catalog["_path"] = str(path)
        return catalog
    return load_voice_catalog()


def validate_agent_config(config: dict[str, Any]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for key in ("version", "agent_id", "locale", "paths"):
        if not config.get(key):
            issues.append(_issue("config_key_missing", ERROR, key, f"agent config is missing {key}"))
    locale = config.get("locale") or {}
    default = locale.get("default")
    targets = locale.get("targets") or []
    if not targets:
        issues.append(_issue("locale_targets_missing", ERROR, "locale.targets", "no target locales declared"))
    if default and targets and default not in targets:
        issues.append(_issue("locale_default_not_target", ERROR, "locale.default",
                             f"default locale {default} is not in locale.targets"))
    for target in targets:
        if target not in TARGET_LOCALES:
            issues.append(_issue("locale_not_targeted", ERROR, "locale.targets",
                                 f"{target} is outside the supported DEJA MAX targets {TARGET_LOCALES}"))
    if not locale.get("timezone"):
        issues.append(_issue("timezone_missing", ERROR, "locale.timezone", "no timezone declared"))
    if not config.get("handoff"):
        issues.append(_issue("handoff_missing", WARNING, "handoff", "no human handoff policy declared"))
    return issues


def validate_persona(persona: dict[str, Any]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    sections = persona.get("sections") or {}
    for name in REQUIRED_PERSONA_SECTIONS:
        body = (sections.get(name) or "").strip()
        if not body:
            issues.append(_issue("persona_section_missing", ERROR, f"persona.{name}",
                                 f"persona section '{name}' is missing or empty"))
        elif len(body) < 40:
            issues.append(_issue("persona_section_thin", WARNING, f"persona.{name}",
                                 f"persona section '{name}' looks too short to steer behaviour"))
    if not (sections.get("locale_notes") or "").strip():
        issues.append(_issue("persona_locale_notes_missing", WARNING, "persona.locale_notes",
                             "no per-locale dialect notes; Arabic targets will share one register"))
    return issues


def validate_scenarios(pack: dict[str, Any]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    scenarios = pack.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        return [_issue("scenarios_missing", ERROR, "scenarios", "scenario pack has no scenarios")]
    seen: set[str] = set()
    for index, scenario in enumerate(scenarios):
        where = f"scenarios[{index}]"
        for key in REQUIRED_SCENARIO_KEYS:
            if key not in scenario:
                issues.append(_issue("scenario_key_missing", ERROR, where, f"scenario is missing '{key}'"))
        scenario_id = scenario.get("id")
        if scenario_id in seen:
            issues.append(_issue("scenario_duplicate_id", ERROR, where, f"duplicate scenario id '{scenario_id}'"))
        seen.add(scenario_id)
        if isinstance(scenario.get("triggers"), list) and not scenario["triggers"]:
            issues.append(_issue("scenario_triggers_empty", WARNING, where,
                                 f"scenario '{scenario_id}' has no trigger phrases"))
        if not isinstance(scenario.get("required_fields"), list):
            issues.append(_issue("scenario_fields_not_list", ERROR, where,
                                 f"scenario '{scenario_id}' required_fields must be a list"))
        handoff = scenario.get("handoff_when", [])
        if not isinstance(handoff, list):
            issues.append(_issue("scenario_handoff_not_list", ERROR, where,
                                 f"scenario '{scenario_id}' handoff_when must be a list"))
    return issues


def validate_catalog(catalog: dict[str, Any], targets: tuple[str, ...] | list[str]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    languages = {item.get("id"): item for item in catalog.get("languages") or [] if isinstance(item, dict)}
    for target in targets:
        if target not in languages:
            issues.append(_issue("locale_not_in_catalog", ERROR, "catalog.languages",
                                 f"target locale {target} is missing from the voice catalog"))
            continue
        for group in ("stt_models", "tts_models"):
            options = [item for item in catalog.get(group) or [] if isinstance(item, dict)]
            if not any(target in (item.get("languages") or []) for item in options):
                issues.append(_issue(f"{group}_locale_missing", ERROR, f"catalog.{group}",
                                     f"no {group} option lists {target}"))
    defaults = catalog.get("defaults") or {}
    default_language = defaults.get("language")
    if default_language and default_language not in languages:
        issues.append(_issue("catalog_default_language_unknown", ERROR, "catalog.defaults.language",
                             f"default language {default_language} is not in catalog.languages"))
    voices = [item for item in catalog.get("voices") or [] if isinstance(item, dict)]
    if not voices:
        issues.append(_issue("voice_catalog_empty", ERROR, "catalog.voices", "catalog lists no voices"))
    for index, voice in enumerate(voices):
        where = f"catalog.voices[{index}]"
        if is_placeholder_voice_id(voice.get("id")):
            issues.append(_issue("voice_id_missing", ERROR, where,
                                 "voice id is a placeholder; a provider-issued voice id is required before runtime"))
        if is_placeholder_voice_id(voice.get("runtime_voice")):
            issues.append(_issue("runtime_voice_missing", ERROR, where,
                                 "runtime_voice is empty; the runtime cannot select this voice"))
        for target in targets:
            if target not in (voice.get("languages") or []):
                issues.append(_issue("voice_locale_missing", ERROR, where,
                                     f"voice does not declare {target}"))
        known_tts = {item.get("id") for item in catalog.get("tts_models") or [] if isinstance(item, dict)}
        for model_id in voice.get("tts_models") or []:
            if model_id not in known_tts:
                issues.append(_issue("voice_tts_model_unknown", ERROR, where,
                                     f"voice references unknown tts model '{model_id}'"))
    configured_voice = (defaults.get("tts") or {}).get("voice")
    if configured_voice is not None and not any(
        configured_voice in {voice.get("id"), voice.get("runtime_voice")} for voice in voices
    ):
        issues.append(_issue("default_voice_unresolved", ERROR, "catalog.defaults.tts.voice",
                             "default tts voice does not match any catalog voice"))
    return issues


def load_deja_max_bundle(config_path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Load and validate the whole bundle. Never raises for content problems."""
    issues: list[dict[str, str]] = []
    config = load_agent_config(config_path)
    issues.extend(validate_agent_config(config))
    persona: dict[str, Any] = {}
    scenarios: dict[str, Any] = {}
    catalog: dict[str, Any] = {}
    try:
        persona = load_persona(config)
        issues.extend(validate_persona(persona))
    except DejaMaxConfigError as error:
        issues.append(_issue("persona_unloadable", ERROR, "paths.persona", str(error)))
    try:
        scenarios = load_scenarios(config)
        issues.extend(validate_scenarios(scenarios))
    except (DejaMaxConfigError, json.JSONDecodeError) as error:
        issues.append(_issue("scenarios_unloadable", ERROR, "paths.scenarios", str(error)))
    targets = tuple((config.get("locale") or {}).get("targets") or TARGET_LOCALES)
    try:
        catalog = load_catalog(config)
        issues.extend(validate_catalog(catalog, targets))
    except (DejaMaxConfigError, json.JSONDecodeError) as error:
        issues.append(_issue("catalog_unloadable", ERROR, "paths.voice_catalog", str(error)))
    errors = [item for item in issues if item["severity"] == ERROR]
    return {
        "config": config,
        "persona": persona,
        "scenarios": scenarios,
        "catalog": catalog,
        "issues": issues,
        "runtime_ready": not errors,
        "blocking_issues": errors,
        "targets": targets,
    }


def resolve_deja_max_voice(bundle: dict[str, Any], locale: str | None = None,
                           voice_id: str | None = None) -> dict[str, Any]:
    """Resolve stt/llm/tts through the existing resolver, for one target locale."""
    config = bundle.get("config") or {}
    catalog = bundle.get("catalog") or {}
    target = locale or (config.get("locale") or {}).get("default")
    if target not in (bundle.get("targets") or TARGET_LOCALES):
        raise DejaMaxConfigError(f"locale is not a DEJA MAX target: {target}")
    client_config: dict[str, Any] = {
        "language": target,
        "timezone": (config.get("locale") or {}).get("timezone"),
    }
    if voice_id:
        client_config["tts"] = {"voice": voice_id}
    try:
        resolved = resolve_voice_config(client_config, catalog)
    except VoiceConfigValidationError as error:
        raise DejaMaxConfigError(str(error)) from error
    if is_placeholder_voice_id((resolved.get("tts") or {}).get("voice")):
        raise DejaMaxConfigError(
            "voice is unresolved: the catalog still carries a placeholder voice id; "
            "set a provider-issued voice id before starting a session"
        )
    return resolved


def compose_instructions(bundle: dict[str, Any], locale: str | None = None) -> str:
    config = bundle.get("config") or {}
    persona = (bundle.get("persona") or {}).get("sections") or {}
    pack = bundle.get("scenarios") or {}
    target = locale or (config.get("locale") or {}).get("default")
    business = config.get("business") or {}
    lines = [
        "DEJA MAX agent configuration (generated from the repository bundle; follow it exactly).",
        f"Agency: {business.get('agency', 'DEJA MAX')} ({business.get('agency_ar', 'ديجا ماكس')}).",
        f"Active locale: {target}.",
    ]
    if target and persona.get("locale_notes"):
        note = next((line.strip("- ").strip() for line in persona["locale_notes"].splitlines()
                     if line.strip().startswith("-") and line.strip().lstrip("- ").startswith(str(target))), None)
        if note:
            lines.append(f"Dialect: {note}")
    for name in REQUIRED_PERSONA_SECTIONS:
        body = (persona.get(name) or "").strip()
        if body:
            lines.append(f"\n[{name.upper()}]\n{body}")
    handoff = config.get("handoff") or {}
    if handoff.get("triggers"):
        lines.append("\n[HANDOFF TRIGGERS]\n" + ", ".join(str(item) for item in handoff["triggers"]))
    shared = pack.get("shared_rules") or []
    if shared:
        lines.append("\n[SHARED RULES]\n" + "\n".join(f"- {rule}" for rule in shared))
    scenarios = pack.get("scenarios") or []
    if scenarios:
        blocks = []
        for scenario in scenarios:
            fields = ", ".join(scenario.get("required_fields") or []) or "none"
            triggers = ", ".join(scenario.get("triggers") or []) or "none"
            blocks.append(
                f"### {scenario.get('id')} — {scenario.get('title_ar')}\n"
                f"Triggers: {triggers}\nRequired fields: {fields}\n"
                f"{scenario.get('guidance_ar')}"
            )
        lines.append("\n[SCENARIOS]\n" + "\n\n".join(blocks))
    return "\n".join(lines).strip()


def _enabled(config: dict[str, Any]) -> bool:
    if config.get("deja_max"):
        return True
    if str(os.getenv("DEJA_MAX_ENABLED", "")).strip().lower() in {"1", "true", "yes", "on"}:
        return True
    return bool(os.getenv("DEJA_MAX_CONFIG_PATH"))


def build_deja_max_instructions(config: dict[str, Any], language: str | None = None,
                                strict: bool = False) -> str:
    """Instructions for the existing agent initialization path.

    Returns an empty string unless DEJA MAX is explicitly configured, so default
    behaviour of the shared runtime is unchanged.
    """
    if not _enabled(config):
        return ""
    override = config.get("deja_max") if isinstance(config.get("deja_max"), dict) else {}
    bundle = load_deja_max_bundle(override.get("config_path"))
    if language is None:
        voice_config = config.get("voice_config") if isinstance(config.get("voice_config"), dict) else {}
        language = config.get("agent_language") or voice_config.get("language")
    locale = language if language in (bundle.get("targets") or ()) else None
    if not bundle["runtime_ready"]:
        codes = ", ".join(sorted({item["code"] for item in bundle["blocking_issues"]}))
        message = f"DEJA MAX bundle is not runtime ready: {codes}"
        if strict:
            raise DejaMaxConfigError(message)
        logger.warning(message)
        return ""
    return compose_instructions(bundle, locale)
