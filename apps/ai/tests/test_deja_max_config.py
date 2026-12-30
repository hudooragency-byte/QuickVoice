import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from handlers.deja_max_config import (  # noqa: E402
    DejaMaxConfigError,
    build_deja_max_instructions,
    compose_instructions,
    is_placeholder_voice_id,
    load_deja_max_bundle,
    resolve_deja_max_voice,
    validate_catalog,
)
from handlers.voice_config_resolution import resolve_voice_config  # noqa: E402

REPO_ROOT = Path(ROOT).parents[1]
BUNDLE = REPO_ROOT / "apps" / "ai" / "config" / "deja_max"
MOCK_VOICE_ID = "test-voice-ar-eg-0001"


def _mock_catalog(source: dict) -> dict:
    """Copy the shipped catalog and give it a fake, clearly non-provider voice id."""
    catalog = json.loads(json.dumps(source))
    catalog["defaults"]["tts"]["voice"] = MOCK_VOICE_ID
    for voice in catalog["voices"]:
        voice["id"] = MOCK_VOICE_ID
        voice["runtime_voice"] = MOCK_VOICE_ID
        voice["label"] = "Test voice (mock, not a provider id)"
    return catalog


class DejaMaxBundleTests(unittest.TestCase):
    def setUp(self):
        self.shipped = load_deja_max_bundle()

    def test_shipped_bundle_loads_and_blocks_on_placeholder_voice(self):
        self.assertFalse(self.shipped["runtime_ready"])
        codes = {issue["code"] for issue in self.shipped["blocking_issues"]}
        self.assertIn("voice_id_missing", codes)
        self.assertIn("runtime_voice_missing", codes)

    def test_persona_sections_are_present_and_separated(self):
        sections = self.shipped["persona"]["sections"]
        for name in ("identity", "personality", "conversation", "safety", "escalation", "closing"):
            self.assertIn(name, sections)
            self.assertGreater(len(sections[name]), 40, name)
        self.assertNotEqual(sections["identity"], sections["safety"])
        self.assertIn("سلمى", sections["identity"])
        self.assertIn("OTP", sections["safety"])

    def test_scenario_pack_covers_core_cafe_flows(self):
        scenarios = {item["id"]: item for item in self.shipped["scenarios"]["scenarios"]}
        for expected in ("menu_inquiry", "reservation", "order", "follow_up",
                         "missing_information", "human_handoff"):
            self.assertIn(expected, scenarios)
            self.assertTrue(scenarios[expected]["guidance_ar"].strip())
        self.assertIn("contact", scenarios["reservation"]["required_fields"])
        self.assertIn("explicit_human_request", scenarios["human_handoff"]["handoff_when"])

    def test_locale_targets_and_default(self):
        locale = self.shipped["config"]["locale"]
        self.assertEqual(locale["default"], "ar-EG")
        self.assertEqual(locale["targets"], ["ar-EG", "ar-SA", "ar-AE"])

    def test_instructions_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(build_deja_max_instructions({}), "")

    def test_instructions_compose_persona_scenarios_and_handoff(self):
        text = compose_instructions(self.shipped, "ar-EG")
        self.assertIn("[IDENTITY]", text)
        self.assertIn("[SAFETY]", text)
        self.assertIn("[SCENARIOS]", text)
        self.assertIn("menu_inquiry", text)
        self.assertIn("HANDOFF TRIGGERS", text)
        self.assertIn("ar-EG", text)

    def test_locale_selection_changes_dialect_note(self):
        egyptian = compose_instructions(self.shipped, "ar-EG")
        saudi = compose_instructions(self.shipped, "ar-SA")
        self.assertIn("لهجة مصرية", egyptian)
        self.assertIn("لهجة سعودية", saudi)
        self.assertNotEqual(egyptian.split("\n")[3], saudi.split("\n")[3])

    def test_resolver_refuses_placeholder_voice(self):
        with self.assertRaises(DejaMaxConfigError):
            resolve_deja_max_voice(self.shipped, "ar-EG")

    def test_non_target_locale_is_rejected_by_resolver(self):
        with self.assertRaises(DejaMaxConfigError):
            resolve_deja_max_voice(self.shipped, "fr-FR")


class DejaMaxTempBundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp)
        (self.root / "persona").mkdir()
        (self.root / "scenarios").mkdir()
        shutil.copy(BUNDLE / "persona" / "salma.ar.md", self.root / "persona" / "salma.ar.md")
        shutil.copy(BUNDLE / "scenarios" / "cafe.ar.json", self.root / "scenarios" / "cafe.ar.json")
        catalog = json.loads((REPO_ROOT / "deja_max_catalog.json").read_text(encoding="utf-8"))
        self.catalog = _mock_catalog(catalog)
        (self.root / "catalog.json").write_text(json.dumps(self.catalog), encoding="utf-8")
        self.config = {
            "version": "test-bundle",
            "agent_id": "deja-max-salma-test",
            "root": str(self.root),
            "locale": {"default": "ar-EG", "targets": ["ar-EG", "ar-SA", "ar-AE"],
                       "timezone": "Africa/Cairo"},
            "paths": {"voice_catalog": "catalog.json", "persona": "persona/salma.ar.md",
                      "scenarios": "scenarios/cafe.ar.json"},
            "handoff": {"enabled": True, "triggers": ["missing_information"]},
        }
        self.write_config()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_config(self, config=None):
        path = self.root / "agent.json"
        path.write_text(json.dumps(config or self.config), encoding="utf-8")
        self.config_path = path

    def test_mock_voice_makes_bundle_runtime_ready(self):
        bundle = load_deja_max_bundle(self.config_path)
        self.assertTrue(bundle["runtime_ready"], bundle["blocking_issues"])
        resolved = resolve_deja_max_voice(bundle, "ar-SA")
        self.assertEqual(resolved["language"], "ar-SA")
        self.assertEqual(resolved["tts"]["voice"], MOCK_VOICE_ID)
        self.assertIn("billing_model", resolved["stt"])

    def test_existing_resolver_accepts_catalog(self):
        resolved = resolve_voice_config({"language": "ar-EG", "timezone": "Africa/Cairo"},
                                        self.catalog)
        self.assertEqual(resolved["language"], "ar-EG")
        self.assertEqual(resolved["tts"]["voice"], MOCK_VOICE_ID)

    def test_unknown_locale_target_is_reported(self):
        config = json.loads(json.dumps(self.config))
        config["locale"]["targets"] = ["ar-EG", "fr-FR"]
        self.write_config(config)
        bundle = load_deja_max_bundle(self.config_path)
        self.assertFalse(bundle["runtime_ready"])
        self.assertIn("locale_not_targeted", {i["code"] for i in bundle["blocking_issues"]})

    def test_locale_missing_from_catalog_is_reported(self):
        config = json.loads(json.dumps(self.config))
        config["locale"]["targets"] = ["ar-EG", "ar-MA"]
        config["locale"]["default"] = "ar-EG"
        self.write_config(config)
        bundle = load_deja_max_bundle(self.config_path)
        codes = {i["code"] for i in bundle["blocking_issues"]}
        self.assertIn("locale_not_targeted", codes)

    def test_voice_locale_mismatch_is_reported(self):
        catalog = json.loads(json.dumps(self.catalog))
        catalog["voices"][0]["languages"] = ["en"]
        (self.root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        bundle = load_deja_max_bundle(self.config_path)
        self.assertIn("voice_locale_missing", {i["code"] for i in bundle["blocking_issues"]})

    def test_unknown_tts_model_is_reported(self):
        catalog = json.loads(json.dumps(self.catalog))
        catalog["voices"][0]["tts_models"] = ["eleven_does_not_exist"]
        (self.root / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
        bundle = load_deja_max_bundle(self.config_path)
        self.assertIn("voice_tts_model_unknown", {i["code"] for i in bundle["blocking_issues"]})

    def test_missing_persona_section_is_reported(self):
        persona = (self.root / "persona" / "salma.ar.md").read_text(encoding="utf-8")
        persona = persona.split("## safety")[0]
        (self.root / "persona" / "salma.ar.md").write_text(persona, encoding="utf-8")
        bundle = load_deja_max_bundle(self.config_path)
        codes = {i["code"] for i in bundle["blocking_issues"]}
        self.assertIn("persona_section_missing", codes)

    def test_missing_persona_file_is_reported(self):
        (self.root / "persona" / "salma.ar.md").unlink()
        bundle = load_deja_max_bundle(self.config_path)
        self.assertIn("persona_unloadable", {i["code"] for i in bundle["blocking_issues"]})

    def test_duplicate_scenario_id_is_reported(self):
        pack = json.loads((self.root / "scenarios" / "cafe.ar.json").read_text(encoding="utf-8"))
        pack["scenarios"].append(dict(pack["scenarios"][0]))
        (self.root / "scenarios" / "cafe.ar.json").write_text(json.dumps(pack), encoding="utf-8")
        bundle = load_deja_max_bundle(self.config_path)
        self.assertIn("scenario_duplicate_id", {i["code"] for i in bundle["blocking_issues"]})

    def test_enabled_bundle_produces_instructions(self):
        with patch.dict(os.environ, {"DEJA_MAX_ENABLED": "1",
                                     "DEJA_MAX_CONFIG_PATH": str(self.config_path)}, clear=True):
            text = build_deja_max_instructions({"agent_language": "ar-SA"})
        self.assertIn("[IDENTITY]", text)
        self.assertIn("ar-SA", text)
        self.assertIn("لهجة سعودية", text)

    def test_strict_mode_raises_for_invalid_bundle(self):
        config = json.loads(json.dumps(self.config))
        config["locale"]["targets"] = ["fr-FR"]
        config["locale"]["default"] = "fr-FR"
        self.write_config(config)
        with patch.dict(os.environ, {"DEJA_MAX_ENABLED": "1"}, clear=True):
            with self.assertRaises(DejaMaxConfigError):
                build_deja_max_instructions({"deja_max": {"config_path": str(self.config_path)}},
                                            strict=True)

    def test_placeholder_detection(self):
        for value in ("", None, "  ", "PENDING", "todo"):
            self.assertTrue(is_placeholder_voice_id(value), value)
        self.assertFalse(is_placeholder_voice_id(MOCK_VOICE_ID))

    def test_catalog_without_voices_is_reported(self):
        catalog = json.loads(json.dumps(self.catalog))
        catalog["voices"] = []
        codes = {i["code"] for i in validate_catalog(catalog, ["ar-EG"])}
        self.assertIn("voice_catalog_empty", codes)


if __name__ == "__main__":
    unittest.main()
