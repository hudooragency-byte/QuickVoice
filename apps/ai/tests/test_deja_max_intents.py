import copy
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from handlers.deja_max_intents import (  # noqa: E402
    classify_tool_intent,
    classify_utterance,
    event_type_for_intent,
    is_unsupported_action,
    normalize_text,
    refuse_unsupported,
    route,
    route_by_intent,
)

PACK = json.loads((Path(ROOT).parents[1] / "apps" / "ai" / "config" / "deja_max" /
                   "scenarios" / "cafe.ar.json").read_text(encoding="utf-8"))


class NormalizeTests(unittest.TestCase):
    def test_arabic_normalisation(self):
        self.assertEqual(normalize_text("أَحْجِز  طاولة"), "احجز طاوله")


class RoutingTests(unittest.TestCase):
    def test_explicit_intent_routes_to_scenario(self):
        result = route(PACK, tenant_id="deja-max", intent="booking_requested")
        self.assertEqual(result.scenario_id, "reservation")
        self.assertEqual(result.reason, "explicit intent")
        self.assertFalse(result.confirmed)

    def test_tool_name_selects_intent(self):
        intent = classify_tool_intent(PACK, "create_reservation", {"party_size": 4})
        self.assertEqual(intent, "booking_requested")
        result = route(PACK, tenant_id="deja-max", tool_name="create_reservation",
                       arguments={"party_size": 4})
        self.assertEqual(result.scenario_id, "reservation")

    def test_utterance_selects_intent(self):
        self.assertEqual(classify_utterance(PACK, "عايز أحجز طاولة بكرة"), "booking_requested")
        result = route(PACK, tenant_id="deja-max", utterance="عندكم منيو؟")
        self.assertEqual(result.scenario_id, "menu_inquiry")

    def test_order_tool_routes_to_order(self):
        self.assertEqual(classify_tool_intent(PACK, "create_order", {"items": "x"}), "order_requested")

    def test_unknown_intent_falls_back_to_safe_default(self):
        result = route(PACK, tenant_id="deja-max", intent="something_else")
        self.assertEqual(result.scenario_id, "missing_information")
        self.assertEqual(result.reason, "safe default")

    def test_no_signal_falls_back_to_safe_default(self):
        result = route(PACK, tenant_id="deja-max")
        self.assertEqual(result.scenario_id, "missing_information")

    def test_tenant_isolation_hides_other_tenant_scenarios(self):
        result = route(PACK, tenant_id="another-agency", intent="booking_requested")
        self.assertNotEqual(result.scenario_id, "reservation")
        self.assertIsNone(result.scenario)
        self.assertEqual(result.reason, "no visible default scenario")

    def test_client_specific_scenario_only_for_its_tenant(self):
        pack = copy.deepcopy(PACK)
        pack["scenarios"].append({
            "id": "client_delivery", "title_ar": "توصيل عميل", "intent": "order_requested",
            "triggers": ["توصيل سريع"], "required_fields": ["items"], "guidance_ar": "إرشاد",
            "handoff_when": [], "tool_patterns": ["express_delivery"],
            "tenants": ["client-cafe"], "confirmed": False,
        })
        own = route(pack, tenant_id="client-cafe", tool_name="express_delivery")
        other = route(pack, tenant_id="deja-max", tool_name="express_delivery")
        self.assertEqual(own.scenario_id, "client_delivery")
        self.assertNotEqual(other.scenario_id, "client_delivery")

    def test_all_scenarios_declare_no_confirmed_commitment(self):
        for scenario in PACK["scenarios"]:
            self.assertFalse(scenario.get("confirmed", False), scenario["id"])

    def test_route_by_intent_reports_missing_scenario(self):
        result = route_by_intent(PACK, "payment_authorised", tenant_id="deja-max")
        self.assertIsNone(result.scenario)
        self.assertTrue(result.alternatives)


class RefusalTests(unittest.TestCase):
    def test_unsupported_actions_are_refused_in_locale(self):
        for action in ("payment", "refund", "cancel_booking", "confirm_order"):
            self.assertTrue(is_unsupported_action(PACK, action), action)
            result = refuse_unsupported(PACK, action, locale="ar-EG")
            self.assertTrue(result.refused)
            self.assertFalse(result.confirmed)
            self.assertIn("موظف", result.refusal_message)

    def test_supported_action_is_not_refused(self):
        self.assertFalse(is_unsupported_action(PACK, "read_menu"))
        self.assertFalse(refuse_unsupported(PACK, "read_menu").refused)

    def test_refusal_message_per_locale(self):
        self.assertIn("موظف", refuse_unsupported(PACK, "refund", locale="ar-SA").refusal_message)
        self.assertIn("موظف", refuse_unsupported(PACK, "refund", locale="ar-AE").refusal_message)


class EventMappingTests(unittest.TestCase):
    def test_intent_event_mapping(self):
        self.assertEqual(event_type_for_intent("booking_requested"), "booking.requested")
        self.assertEqual(event_type_for_intent("order_requested"), "order.requested")
        self.assertEqual(event_type_for_intent("customer_inquiry"), "customer.inquiry")
        self.assertEqual(event_type_for_intent("follow_up_required"), "follow_up.required")
        self.assertEqual(event_type_for_intent("human_handoff"), "")


if __name__ == "__main__":
    unittest.main()
