# DEJA MAX outbound events → Make (Custom Webhook)

QuickVoice sends structured, signed JSON events out. Make receives them on a Custom
Webhook and does whatever the client needs. Nothing in this flow reaches into Make:
the integration is one HTTPS POST per event, configured by environment variables.

Status: the QuickVoice side is implemented and unit-tested in this repository. The
Make side is **blocked** here — this environment has no Make connection, and no
scenario was created, edited or tested. The blueprint below is a template for the
user to import in their own Make account.

## 1. Configuration

| Variable | Required | Default | Meaning |
| --- | --- | --- | --- |
| `DEJA_MAX_EVENTS_WEBHOOK_URL` | yes, to enable | unset (events off) | Make Custom Webhook URL, must be `https://` |
| `DEJA_MAX_EVENTS_SIGNING_SECRET` | no | unset | When set, every request carries an HMAC-SHA256 signature |
| `DEJA_MAX_EVENTS_TIMEOUT_SECONDS` | no | `5` | Per-attempt HTTP timeout |
| `DEJA_MAX_EVENTS_MAX_ATTEMPTS` | no | `3` | Total attempts, 1–10 |
| `DEJA_MAX_EVENTS_BACKOFF_SECONDS` | no | `0.5` | Base for exponential backoff between attempts |
| `DEJA_MAX_EVENTS_DEDUPE_DIR` | no | `/var/lib/quickvoice/deja-max-events` | Where delivered event ids are remembered |

Events are off when the URL is unset, so an unconfigured deployment sends nothing.
Delivery runs on a daemon thread; a slow or broken webhook never blocks a call.

## 2. Event contract

Envelope, every event:

```json
{
  "schema_version": "1.0",
  "event_id": "b3f1c0d2e4a546f78b90c1d2e3f40516",
  "event_type": "booking.requested",
  "occurred_at": "2026-12-30T11:05:00.123Z",
  "tenant_id": "deja-max",
  "agent_id": "salma",
  "client_id": "deja-max-cairo-01",
  "call_id": "call-8f2a",
  "locale": "ar-EG",
  "source": "quickvoice",
  "data": {}
}
```

Types and their `data` payload:

| `event_type` | when | `data` fields |
| --- | --- | --- |
| `call.started` | agent session begins | `direction`, `room` |
| `customer.inquiry` | caller asked something answerable from business data | `topic`, `summary` |
| `booking.requested` | reservation details captured | `party_size`, `date_time`, `contact`, `confirmed` |
| `order.requested` | order captured | `items`, `fulfilment_method`, `contact`, `confirmed` |
| `call.completed` | call finalised | `termination_reason` |
| `follow_up.required` | handoff or callback needed | `reason`, `summary` |
| `agent.error` | tool or provider failure | `message`, `component` |

Rules enforced in code before anything leaves the process:

- Unknown `event_type`, missing `tenant_id` / `agent_id`, or a non-ISO `occurred_at` is rejected.
- Keys that look like credentials (`password`, `token`, `api_key`, `secret`, `authorization`,
  `otp`, `card_number`, …) are dropped from `data` at any depth.
- `Idempotency-Key` header equals `event_id`. A repeat of the same id is suppressed locally
  and never re-sent.
- 4xx responses (except 408/429) are not retried; 5xx, 429, timeouts and network errors are.
- Logs carry event type, event id, attempt and status only. No payload, no headers, no secret.

## 3. Make setup (user action, in his own account)

1. Make → **Scenarios → Create a new scenario**.
2. Add **Webhooks → Custom webhook**, click **Add**, name it `DEJA MAX QuickVoice events`,
   and copy the generated URL.
3. Set `DEJA_MAX_EVENTS_WEBHOOK_URL` to that URL in the AI service environment. Never commit it.
4. Click **Determine data structure** in Make and send the test payload from section 4
   (or wait for the first real event). Make will learn the fields.
5. Optional but recommended: add a **Data store** module keyed by `event_id` so a retried
   event is not processed twice on the Make side either.
6. Import `docs/integrations/deja-max-make-blueprint.json` as a scenario template, or rebuild
   it by hand: Custom Webhook → Data store Get record → Router (new vs duplicate) →
   Data store Add record → Webhook response 200.
7. Turn the scenario on. Keep the idempotency filter: `event_id` already present = stop.

Signature verification: Make has no built-in HMAC module, so the signature header is for
endpoints that can verify it (a small proxy, Cloudflare Worker, or n8n). For a pure Make
setup, treat the webhook URL as the secret and rely on the `event_id` data-store check.

## 4. Exact test payload (synthetic, no real customer data)

```bash
curl -X POST "$DEJA_MAX_EVENTS_WEBHOOK_URL" \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: test-event-0001' \
  -d '{
    "schema_version": "1.0",
    "event_id": "test-event-0001",
    "event_type": "booking.requested",
    "occurred_at": "2026-12-30T11:05:00.123Z",
    "tenant_id": "deja-max",
    "agent_id": "salma",
    "client_id": "test-client",
    "call_id": "test-call-0001",
    "locale": "ar-EG",
    "source": "quickvoice",
    "data": {
      "party_size": 4,
      "date_time": "2026-12-31T20:30:00+02:00",
      "contact": "+201000000000",
      "confirmed": false
    }
  }'
```

Send it twice. The first should be accepted, the second should be dropped by the
`event_id` filter. `+201000000000` is a placeholder, not a real number.

## 5. What stays unresolved

- No Make account is connected here; the scenario is a template, not a live object.
- Nothing has been sent to a real webhook from this environment.
- Provider credentials (LiveKit, Deepgram, ElevenLabs, Bedrock) are still required before
  any event can come from a real call.
