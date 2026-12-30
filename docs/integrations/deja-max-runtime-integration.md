# DEJA MAX runtime integration: events, router and outbox

How the DEJA MAX bundle, the scenario router and the outbound event layer sit
inside the existing QuickVoice agent runtime. Nothing here replaces a runtime
component; each piece plugs into a path that already existed.

## 1. Event types and their real call sites

| event | emitted from | condition |
| --- | --- | --- |
| `call.started` | `main.py` entrypoint, immediately before `build_agent_instructions` and the agent session start | always when events are enabled; no-op when `DEJA_MAX_EVENTS_WEBHOOK_URL` is unset |
| `call.completed` | `main.py` entrypoint, right after `CallFinalizer.finalize` in unified shutdown | every finalised, non-preview call; carries `termination_reason` |
| `customer.inquiry` | `Assistant.call_http_tool` / `Assistant.call_mcp_tool` after a successful call | the tool name or its arguments match a scenario's `tool_patterns` and that scenario's `intent` is `customer_inquiry` |
| `booking.requested` | same two tool methods | matched scenario intent is `booking_requested`; `data.confirmed` is always `false` |
| `order.requested` | same two tool methods | matched scenario intent is `order_requested`; `data.confirmed` is always `false` |
| `follow_up.required` | same two tool methods | matched scenario intent is `follow_up_required` |
| `agent.error` | the `except` branch of both tool methods (`component` = `http_tool` / `mcp_tool`) | any exception from the tool call, re-raised to the model after the event is queued |

Rules that keep this honest:

- A tool call that matches no scenario emits nothing. There are no synthetic call sites.
- `data.captured` only carries the fields the matched scenario declares in `required_fields`,
  and the payload is scrubbed before it is written.
- No event ever claims a confirmed booking, order, payment or commitment: `confirmed` is
  hard-coded `false` and the router refuses commit-style actions outright.
- Emission is a local file write plus a background consumer. It never awaits the network
  inside the call loop.

## 2. Scenario router

`handlers/deja_max_intents.py` selects one of the six cafe scenarios by structured
signal, not by prompt wording:

1. explicit intent (`intent="booking_requested"`),
2. tool match: `tool_patterns` from the scenario pack, matched against the tool name and
   its arguments after Arabic normalisation (diacritics, alef/ya/ta-marbuta, definite
   article),
3. caller utterance keywords (`triggers`), when a transcript line is available,
4. safe default: the pack's `router.default_scenario` (`missing_information`).

Tenant isolation: a scenario may declare `tenants` and `clients`. A scenario that does not
list the caller's tenant is invisible to the router, including the default. When no
scenario is visible for that tenant the router returns no scenario and the runtime keeps
the base instructions rather than guessing.

Unsupported actions (`payment`, `refund`, `cancel_booking`, `cancel_order`, `discount`,
`confirm_booking`, `confirm_order`) are refused with a locale-aware handoff message.

New clients add scenarios in their own bundle
(`apps/ai/config/clients/<client_id>/agent.json` plus a scenario pack). No application
code changes.

## 3. Durable outbox

`handlers/deja_max_outbox.py`, same persistence style as the existing call-log and
post-call webhook queues: one JSON file per event, atomic write, claim by rename.

```
$DEJA_MAX_EVENTS_OUTBOX_DIR/          (default /var/lib/quickvoice/deja-max-events-outbox)
├── pending/    queued events, mode 0600
├── failed/     exhausted events, with attempts and error_code
└── delivered/  small markers, used to suppress re-queueing the same event id
```

- Enqueue happens before any send, so a restart cannot lose a queued event.
- Each flush attempts every pending event once; attempts are counted on disk.
- After `max_attempts` (default 5) the event moves to `failed/` with its error code and
  stays there. Retries are bounded per event; a replay counter caps deliberate replays at 3.
- Stale claims (`.processing` older than 5 minutes) are reclaimed, so a killed process does
  not strand a file.
- `list_outbox()` reports pending and failed ids without payloads. `replay_failed()` moves
  events back to pending deliberately.
- The consumer runs on a daemon thread started at worker boot, and is skipped entirely when
  events are disabled.

## 4. Security posture

- HTTPS only: a non-https webhook URL is rejected at configuration time.
- The webhook URL and the optional HMAC secret come from environment variables. Nothing is
  hardcoded, and no secret is written to a queue file, a log line or a test fixture.
- Credential-shaped keys are dropped from payloads at any depth, and credential assignments
  inside free text (`token=...`, `api_key: ...`) are replaced before the payload is stored.
- Contact details are masked in logs; they are kept in the event itself only when a scenario
  declares them as required fields.
- `Idempotency-Key` equals `event_id`; a duplicate is suppressed locally before any send.
- 4xx responses (except 408/429) are not retried, so a misconfigured webhook cannot be
  hammered.

## 5. Operating it

```bash
export DEJA_MAX_ENABLED=1
export VOICE_CATALOG_PATH=/srv/quickvoice/deja-max-catalog.json
export DEJA_MAX_EVENTS_WEBHOOK_URL=https://hook.example.com/xxxxx
export DEJA_MAX_EVENTS_OUTBOX_DIR=/var/lib/quickvoice/deja-max-events-outbox
```

Inspect and replay without touching payloads:

```bash
python -c "from handlers.deja_max_outbox import list_outbox; print(list_outbox())"
python -c "from handlers.deja_max_outbox import replay_failed; print(replay_failed())"
```

## 6. Still open

- A real ElevenLabs `ar-EG` voice id is required before the bundle validates as runtime ready.
- No live call, no provider call and no real webhook delivery has been executed from this
  repository. The Make scenario remains a template for the user to import.
