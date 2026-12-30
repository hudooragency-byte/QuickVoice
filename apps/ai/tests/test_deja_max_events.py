import hashlib
import hmac
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from handlers.deja_max_config import (  # noqa: E402
    client_bundle_path,
    load_agent_config,
    tenant_id_for,
)
from handlers.deja_max_events import (  # noqa: E402
    EventConfig,
    EventConfigError,
    EventValidationError,
    FileIdempotencyStore,
    MemoryIdempotencyStore,
    build_event,
    dispatch_event,
    emit_call_event,
    emit_event_background,
    load_event_config,
    mask_contact,
    scrub_payload,
    validate_event,
)

SECRET = "sk-test-do-not-log-123"


class FakeSender:
    def __init__(self, outcomes=None):
        self.calls = []
        self.outcomes = list(outcomes or [])

    def __call__(self, url, body, headers, timeout):
        self.calls.append({"url": url, "body": body, "headers": headers, "timeout": timeout})
        if self.outcomes:
            outcome = self.outcomes.pop(0)
            if outcome is not None:
                raise outcome
        return None


def http_error(code):
    return HTTPError("https://hooks.example.invalid/x", code, "boom", {}, None)


class EventContractTests(unittest.TestCase):
    def test_build_event_produces_full_envelope(self):
        event = build_event("call.started", tenant_id="deja-max", agent_id="salma",
                            call_id="call-1", locale="ar-EG", data={"direction": "inbound"})
        self.assertEqual(event["schema_version"], "1.0")
        self.assertEqual(event["source"], "quickvoice")
        self.assertTrue(event["event_id"])
        self.assertTrue(event["occurred_at"].endswith("Z"))
        self.assertEqual(validate_event(event), [])

    def test_unknown_event_type_is_rejected(self):
        with self.assertRaises(EventValidationError):
            build_event("call.exploded", tenant_id="t", agent_id="a")

    def test_missing_tenant_is_rejected(self):
        with self.assertRaises(EventValidationError):
            build_event("call.started", tenant_id="", agent_id="a")

    def test_all_contract_event_types_are_supported(self):
        for event_type in ("call.started", "customer.inquiry", "booking.requested",
                           "order.requested", "call.completed", "follow_up.required",
                           "agent.error"):
            self.assertEqual(validate_event(build_event(event_type, tenant_id="t", agent_id="a")), [])

    def test_validate_flags_bad_timestamp_and_payload_type(self):
        event = build_event("call.completed", tenant_id="t", agent_id="a")
        event["occurred_at"] = "yesterday"
        event["data"] = ["nope"]
        errors = validate_event(event)
        self.assertTrue(any("occurred_at" in item for item in errors))
        self.assertTrue(any("data" in item for item in errors))

    def test_credential_keys_are_dropped_from_payload(self):
        event = build_event("agent.error", tenant_id="t", agent_id="a", data={
            "message": "provider failed",
            "api_key": SECRET,
            "nested": {"password": "hunter2", "token": "abc", "detail": "kept"},
        })
        body = json.dumps(event, ensure_ascii=False)
        self.assertNotIn(SECRET, body)
        self.assertNotIn("hunter2", body)
        self.assertEqual(event["data"]["nested"]["detail"], "kept")

    def test_contact_masking(self):
        self.assertEqual(mask_contact("call +201234567890 now"), "call [REDACTED_PHONE] now")
        self.assertEqual(mask_contact("mail a@b.com"), "mail [REDACTED_EMAIL]")
        masked = scrub_payload({"contact": "+201234567890", "note": "ok"}, mask=True)
        self.assertEqual(masked["contact"], "[REDACTED_CONTACT]")
        self.assertEqual(scrub_payload({"contact": "+201234567890"}, mask=False)["contact"], "+201234567890")


class EventConfigTests(unittest.TestCase):
    def test_missing_url_means_disabled(self):
        config = load_event_config({})
        self.assertFalse(config.enabled)

    def test_plain_http_url_is_rejected(self):
        with self.assertRaises(EventConfigError):
            load_event_config({"DEJA_MAX_EVENTS_WEBHOOK_URL": "http://hooks.example.com/x"})

    def test_non_numeric_timeout_is_rejected(self):
        with self.assertRaises(EventConfigError):
            load_event_config({"DEJA_MAX_EVENTS_WEBHOOK_URL": "https://hooks.example.com/x",
                               "DEJA_MAX_EVENTS_TIMEOUT_SECONDS": "soon"})

    def test_attempt_bounds_are_enforced(self):
        with self.assertRaises(EventConfigError):
            load_event_config({"DEJA_MAX_EVENTS_WEBHOOK_URL": "https://hooks.example.com/x",
                               "DEJA_MAX_EVENTS_MAX_ATTEMPTS": "99"})

    def test_env_is_read_completely(self):
        config = load_event_config({
            "DEJA_MAX_EVENTS_WEBHOOK_URL": "https://hooks.example.com/x",
            "DEJA_MAX_EVENTS_TIMEOUT_SECONDS": "2.5",
            "DEJA_MAX_EVENTS_MAX_ATTEMPTS": "4",
            "DEJA_MAX_EVENTS_BACKOFF_SECONDS": "0",
            "DEJA_MAX_EVENTS_SIGNING_SECRET": "s3cret",
        })
        self.assertTrue(config.enabled)
        self.assertEqual(config.timeout_seconds, 2.5)
        self.assertEqual(config.max_attempts, 4)
        self.assertEqual(config.signing_secret, "s3cret")


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.config = EventConfig(webhook_url="https://hooks.example.com/x", max_attempts=3,
                                  backoff_seconds=0, timeout_seconds=1)
        self.event = build_event("call.completed", tenant_id="deja-max", agent_id="salma",
                                 call_id="call-9", data={"termination_reason": "completed"})

    def test_disabled_config_does_not_send(self):
        sender = FakeSender()
        result = dispatch_event(self.event, EventConfig(), sender=sender)
        self.assertEqual(result.status, "disabled")
        self.assertEqual(sender.calls, [])

    def test_successful_delivery_sends_once(self):
        sender = FakeSender()
        result = dispatch_event(self.event, self.config, sender=sender,
                                store=MemoryIdempotencyStore())
        self.assertEqual(result.status, "delivered")
        self.assertEqual(result.attempts, 1)
        self.assertEqual(len(sender.calls), 1)
        headers = sender.calls[0]["headers"]
        self.assertEqual(headers["Idempotency-Key"], self.event["event_id"])
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(json.loads(sender.calls[0]["body"]), self.event)

    def test_duplicate_event_is_suppressed(self):
        sender = FakeSender()
        store = MemoryIdempotencyStore()
        first = dispatch_event(self.event, self.config, sender=sender, store=store)
        second = dispatch_event(self.event, self.config, sender=sender, store=store)
        self.assertEqual(first.status, "delivered")
        self.assertEqual(second.status, "duplicate")
        self.assertEqual(len(sender.calls), 1)

    def test_server_error_is_retried_then_succeeds(self):
        sender = FakeSender([http_error(500), None])
        sleeps = []
        result = dispatch_event(self.event, self.config, sender=sender,
                                store=MemoryIdempotencyStore(), sleep=sleeps.append)
        self.assertEqual(result.status, "delivered")
        self.assertEqual(result.attempts, 2)
        self.assertEqual(len(sleeps), 1)

    def test_client_error_is_not_retried(self):
        sender = FakeSender([http_error(400)])
        result = dispatch_event(self.event, self.config, sender=sender,
                                store=MemoryIdempotencyStore())
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.error_code, "http_400")
        self.assertEqual(len(sender.calls), 1)

    def test_rate_limit_is_retried(self):
        sender = FakeSender([http_error(429), None])
        result = dispatch_event(self.event, self.config, sender=sender,
                                store=MemoryIdempotencyStore(), sleep=lambda _: None)
        self.assertEqual(result.status, "delivered")
        self.assertEqual(result.attempts, 2)

    def test_timeout_exhausts_attempts(self):
        sender = FakeSender([TimeoutError("timeout"), TimeoutError("timeout"), TimeoutError("timeout")])
        result = dispatch_event(self.event, self.config, sender=sender,
                                store=MemoryIdempotencyStore(), sleep=lambda _: None)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.attempts, 3)
        self.assertEqual(result.error_code, "timeout")

    def test_network_error_is_retried(self):
        sender = FakeSender([URLError("dns"), None])
        result = dispatch_event(self.event, self.config, sender=sender,
                                store=MemoryIdempotencyStore(), sleep=lambda _: None)
        self.assertEqual(result.status, "delivered")
        self.assertEqual(result.attempts, 2)

    def test_failed_delivery_is_not_recorded_as_delivered(self):
        store = MemoryIdempotencyStore()
        sender = FakeSender([http_error(500), http_error(500), http_error(500)])
        result = dispatch_event(self.event, self.config, sender=sender, store=store,
                                sleep=lambda _: None)
        self.assertEqual(result.status, "failed")
        self.assertFalse(store.seen(self.event["event_id"]))

    def test_signature_is_hmac_sha256_of_timestamp_and_body(self):
        config = EventConfig(webhook_url="https://hooks.example.com/x", signing_secret="s3cret")
        sender = FakeSender()
        dispatch_event(self.event, config, sender=sender, store=MemoryIdempotencyStore())
        headers = sender.calls[0]["headers"]
        expected = hmac.new(b"s3cret", headers["X-QuickVoice-Timestamp"].encode() + b"." +
                            sender.calls[0]["body"], hashlib.sha256).hexdigest()
        self.assertEqual(headers["X-QuickVoice-Signature"], f"sha256={expected}")

    def test_no_signature_headers_without_secret(self):
        sender = FakeSender()
        dispatch_event(self.event, self.config, sender=sender, store=MemoryIdempotencyStore())
        self.assertNotIn("X-QuickVoice-Signature", sender.calls[0]["headers"])

    def test_arabic_payload_is_utf8_not_escaped(self):
        event = build_event("customer.inquiry", tenant_id="deja-max", agent_id="salma",
                            data={"summary": "استفسار عن المنيو"})
        sender = FakeSender()
        dispatch_event(event, self.config, sender=sender, store=MemoryIdempotencyStore())
        self.assertIn("استفسار".encode("utf-8"), sender.calls[0]["body"])

    def test_invalid_event_is_rejected_before_sending(self):
        sender = FakeSender()
        with self.assertRaises(EventValidationError):
            dispatch_event({"event_type": "call.started"}, self.config, sender=sender)
        self.assertEqual(sender.calls, [])


class StoreTests(unittest.TestCase):
    def test_file_store_survives_a_new_instance(self):
        directory = tempfile.mkdtemp()
        try:
            FileIdempotencyStore(directory).record("evt-1")
            self.assertTrue(FileIdempotencyStore(directory).seen("evt-1"))
            self.assertFalse(FileIdempotencyStore(directory).seen("evt-2"))
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_memory_store_expires_by_ttl(self):
        now = [1000.0]
        store = MemoryIdempotencyStore(ttl_seconds=60, clock=lambda: now[0])
        store.record("evt-1")
        self.assertTrue(store.seen("evt-1"))
        now[0] += 61
        self.assertFalse(store.seen("evt-1"))


class CallHookTests(unittest.TestCase):
    def test_emit_call_event_is_noop_when_disabled(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(emit_call_event("call.started", {}, {}))
            self.assertIsNone(emit_event_background("call.started", {}, {}))

    def test_emit_call_event_uses_tenant_and_call_context(self):
        sender = FakeSender()
        config = EventConfig(webhook_url="https://hooks.example.com/x")
        with patch("handlers.deja_max_events._default_sender", sender):
            result = emit_call_event(
                "call.started",
                {"tenant": {"tenant_id": "deja-max"}, "agent_language": "ar-EG"},
                {"call_id": "call-42", "agent_id": "salma"},
                {"direction": "inbound"},
                event_config=config,
                store=MemoryIdempotencyStore(),
            )
        self.assertEqual(result.status, "delivered")
        body = json.loads(sender.calls[0]["body"])
        self.assertEqual(body["tenant_id"], "deja-max")
        self.assertEqual(body["call_id"], "call-42")
        self.assertEqual(body["agent_id"], "salma")
        self.assertEqual(body["locale"], "ar-EG")


class ClientBundleTests(unittest.TestCase):
    def test_shipped_bundle_has_tenant_id(self):
        self.assertEqual(tenant_id_for(load_agent_config()), "deja-max")

    def test_unknown_client_falls_back_to_shared_bundle(self):
        root = tempfile.mkdtemp()
        try:
            shared = Path(root) / "apps" / "ai" / "config" / "deja_max" / "agent.json"
            shared.parent.mkdir(parents=True)
            shared.write_text("{}", encoding="utf-8")
            self.assertEqual(client_bundle_path("new-cafe", root=root), shared)
            client = Path(root) / "apps" / "ai" / "config" / "clients" / "new-cafe" / "agent.json"
            client.parent.mkdir(parents=True)
            client.write_text("{}", encoding="utf-8")
            self.assertEqual(client_bundle_path("new-cafe", root=root), client)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
