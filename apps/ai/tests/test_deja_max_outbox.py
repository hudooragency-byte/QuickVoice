import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from handlers.deja_max_events import EventConfig, build_event  # noqa: E402
from handlers.deja_max_outbox import (  # noqa: E402
    enqueue_event,
    flush_outbox,
    list_outbox,
    replay_failed,
    run_outbox_consumer,
)
from handlers.deja_max_runtime import (  # noqa: E402
    emit_agent_error,
    emit_lifecycle_event,
    emit_tool_activity,
    reset_runtime_cache,
)

PACK = json.loads((Path(ROOT).parents[1] / "apps" / "ai" / "config" / "deja_max" /
                   "scenarios" / "cafe.ar.json").read_text(encoding="utf-8"))
SECRET = "sk-live-should-never-appear"


class FakeSender:
    def __init__(self, outcomes=None):
        self.calls = []
        self.outcomes = list(outcomes or [])

    def __call__(self, url, body, headers, timeout):
        self.calls.append({"url": url, "body": body, "headers": headers})
        if self.outcomes:
            outcome = self.outcomes.pop(0)
            if outcome is not None:
                raise outcome


def http_error(code):
    return HTTPError("https://hooks.example.invalid/x", code, "boom", {}, None)


class OutboxBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.queue = Path(self.tmp) / "outbox"
        self.dedupe = Path(self.tmp) / "dedupe"
        self.config = EventConfig(webhook_url="https://hooks.example.com/x",
                                  dedupe_dir=str(self.dedupe))
        self.event = build_event("call.started", tenant_id="deja-max", agent_id="salma",
                                 call_id="call-1", data={"direction": "inbound"})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class EnqueueTests(OutboxBase):
    def test_enqueue_persists_event_to_disk(self):
        result = enqueue_event(self.event, self.queue)
        self.assertTrue(result["queued"])
        path = Path(result["path"])
        self.assertTrue(path.is_file())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["attempts"], 0)

    def test_second_enqueue_of_same_event_is_not_queued(self):
        enqueue_event(self.event, self.queue)
        again = enqueue_event(self.event, self.queue)
        self.assertFalse(again["queued"])
        self.assertEqual(list_outbox(self.queue)["pending_count"], 1)

    def test_enqueue_requires_event_id(self):
        with self.assertRaises(ValueError):
            enqueue_event({"event_type": "call.started"}, self.queue)


class FlushTests(OutboxBase):
    def test_flush_delivers_and_clears_pending(self):
        enqueue_event(self.event, self.queue)
        sender = FakeSender()
        stats = flush_outbox(self.queue, event_config=self.config, sender=sender)
        self.assertEqual(stats["delivered"], 1)
        self.assertEqual(len(sender.calls), 1)
        self.assertEqual(list_outbox(self.queue)["pending_count"], 0)

    def test_flush_is_skipped_when_events_disabled(self):
        enqueue_event(self.event, self.queue)
        stats = flush_outbox(self.queue, event_config=EventConfig(), sender=FakeSender())
        self.assertEqual(stats["skipped"], 1)
        self.assertEqual(list_outbox(self.queue)["pending_count"], 1)

    def test_failure_keeps_event_pending_and_counts_attempt(self):
        enqueue_event(self.event, self.queue)
        stats = flush_outbox(self.queue, event_config=self.config,
                             sender=FakeSender([http_error(500)]))
        self.assertEqual(stats["retried"], 1)
        pending = list_outbox(self.queue)["pending"]
        self.assertEqual(len(pending), 1)
        record = json.loads((self.queue / "pending" / f"{pending[0]}.json").read_text(encoding="utf-8"))
        self.assertEqual(record["attempts"], 1)

    def test_exhaustion_moves_event_to_failed_with_code(self):
        enqueue_event(self.event, self.queue)
        for _ in range(3):
            flush_outbox(self.queue, event_config=self.config, sender=FakeSender([http_error(500)]),
                         max_attempts=3)
        listing = list_outbox(self.queue)
        self.assertEqual(listing["pending_count"], 0)
        self.assertEqual(listing["failed_count"], 1)
        self.assertEqual(listing["failed"][0]["error_code"], "http_500")
        self.assertEqual(listing["failed"][0]["attempts"], 3)
        self.assertNotIn("payload", json.dumps(listing))

    def test_retries_are_bounded_and_never_infinite(self):
        enqueue_event(self.event, self.queue)
        sender = FakeSender([http_error(500)] * 50)
        for _ in range(20):
            flush_outbox(self.queue, event_config=self.config, sender=sender, max_attempts=4)
        self.assertLessEqual(len(sender.calls), 4)
        self.assertEqual(list_outbox(self.queue)["failed_count"], 1)

    def test_idempotency_survives_repeated_flushes(self):
        enqueue_event(self.event, self.queue)
        sender = FakeSender()
        flush_outbox(self.queue, event_config=self.config, sender=sender)
        enqueue_event(self.event, self.queue)
        stats = flush_outbox(self.queue, event_config=self.config, sender=sender)
        self.assertEqual(len(sender.calls), 1)
        self.assertEqual(stats["delivered"], 0)

    def test_restart_durability_across_processes(self):
        code = (
            "import sys;sys.path.insert(0,%r);"
            "from handlers.deja_max_events import build_event;"
            "from handlers.deja_max_outbox import enqueue_event;"
            "e=build_event('call.completed',tenant_id='deja-max',agent_id='salma',call_id='call-9');"
            "print(enqueue_event(e, %r)['queued'])" % (ROOT, str(self.queue))
        )
        completed = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stdout.strip(), "True")
        sender = FakeSender()
        stats = flush_outbox(self.queue, event_config=self.config, sender=sender)
        self.assertEqual(stats["delivered"], 1)
        self.assertEqual(json.loads(sender.calls[0]["body"])["call_id"], "call-9")

    def test_replay_moves_failed_back_to_pending(self):
        enqueue_event(self.event, self.queue)
        flush_outbox(self.queue, event_config=self.config, sender=FakeSender([http_error(500)]),
                     max_attempts=1)
        self.assertEqual(list_outbox(self.queue)["failed_count"], 1)
        result = replay_failed(queue_dir=self.queue)
        self.assertEqual(result["replayed"], 1)
        self.assertEqual(list_outbox(self.queue)["pending_count"], 1)

    def test_replay_is_capped(self):
        enqueue_event(self.event, self.queue)
        flush_outbox(self.queue, event_config=self.config, sender=FakeSender([http_error(500)]),
                     max_attempts=1)
        for _ in range(5):
            replay_failed(queue_dir=self.queue)
            flush_outbox(self.queue, event_config=self.config,
                         sender=FakeSender([http_error(500)]), max_attempts=1)
        self.assertEqual(replay_failed(queue_dir=self.queue)["replayed"], 0)

    def test_consumer_loop_stops_on_event(self):
        import threading
        stop = threading.Event()
        calls = []

        def fake_flush(**kwargs):
            calls.append(1)
            stop.set()
            return {}

        run_outbox_consumer(interval_seconds=0.01, stop_event=stop, flush=fake_flush)
        self.assertEqual(len(calls), 1)


class RuntimeHelperTests(OutboxBase):
    def setUp(self):
        super().setUp()
        reset_runtime_cache()
        self.env = {"DEJA_MAX_EVENTS_WEBHOOK_URL": "https://hooks.example.com/x"}

    def test_lifecycle_event_is_enqueued(self):
        with patch.dict(os.environ, self.env, clear=False):
            result = emit_lifecycle_event("call.started", {"tenant": {"tenant_id": "deja-max"}},
                                          {"call_id": "call-7", "agent_id": "salma"},
                                          {"direction": "inbound"}, queue_dir=self.queue)
        self.assertTrue(result["queued"])
        self.assertEqual(list_outbox(self.queue)["pending_count"], 1)

    def test_tool_activity_maps_real_tool_to_event(self):
        with patch.dict(os.environ, self.env, clear=False):
            result = emit_tool_activity(
                {"tenant": {"tenant_id": "deja-max"}, "agent_language": "ar-EG"},
                {"call_id": "call-7", "agent_id": "salma"},
                tool_name="create_reservation",
                arguments={"party_size": 4, "date_time": "2026-12-31T20:30:00+02:00",
                           "contact": "+201000000000", "api_key": SECRET},
                result={"ok": True}, pack=PACK, queue_dir=self.queue,
            )
        self.assertTrue(result["queued"])
        stored = json.loads((Path(result["path"])).read_text(encoding="utf-8"))["event"]
        self.assertEqual(stored["event_type"], "booking.requested")
        self.assertEqual(stored["data"]["scenario_id"], "reservation")
        self.assertFalse(stored["data"]["confirmed"])
        self.assertNotIn("api_key", stored["data"]["captured"])
        self.assertNotIn(SECRET, json.dumps(stored))

    def test_tool_activity_ignores_unrelated_tools(self):
        with patch.dict(os.environ, self.env, clear=False):
            result = emit_tool_activity({"tenant": {"tenant_id": "deja-max"}}, {"call_id": "c"},
                                        tool_name="get_weather", arguments={}, pack=PACK,
                                        queue_dir=self.queue)
        self.assertIsNone(result)
        self.assertEqual(list_outbox(self.queue)["pending_count"], 0)

    def test_agent_error_is_recorded_without_secret(self):
        with patch.dict(os.environ, self.env, clear=False):
            result = emit_agent_error({"tenant": {"tenant_id": "deja-max"}}, {"call_id": "c"},
                                      component="mcp_tool", error=f"boom token={SECRET}",
                                      queue_dir=self.queue)
        stored = json.loads(Path(result["path"]).read_text(encoding="utf-8"))["event"]
        self.assertEqual(stored["event_type"], "agent.error")
        self.assertNotIn(SECRET, json.dumps(stored))

    def test_events_disabled_means_no_files(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(emit_lifecycle_event("call.started", {}, {}, {}, queue_dir=self.queue))
            self.assertIsNone(emit_tool_activity({}, {}, tool_name="create_order", pack=PACK,
                                                 queue_dir=self.queue))
        self.assertFalse((self.queue / "pending").exists())


if __name__ == "__main__":
    unittest.main()
