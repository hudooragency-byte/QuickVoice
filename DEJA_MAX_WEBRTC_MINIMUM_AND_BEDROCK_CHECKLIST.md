# DEJA MAX — WebRTC / LiveKit Minimum Setup & Bedrock Checklist

**Status:** Static preparation based on repository files; no environment started, no runtime verification.  
**Scope:** Browser/WebRTC demo only. No SIP, PSTN, phone number, or outbound calling.

## Minimum components indicated by current repository

1. **LiveKit Server / Cloud project** — room transport and participant connection.
2. **QuickVoice AI service** — Python LiveKit agent worker and authenticated AI API.
3. **QuickVoice server/API** — provides agent configuration and internal API authentication; current AI config handler expects server URL + internal key unless explicit dev mode is enabled.
4. **Browser/client preview** — connects to a LiveKit room/session using the app's session flow.
5. **Provider services** — Deepgram STT, AWS Bedrock LLM, ElevenLabs TTS.
6. **Redis** — appears in the dev configuration and service stack; exact requirement for a minimal isolated WebRTC demo must be confirmed against the session broker and runtime readiness code before pruning dependencies.

## Minimum environment variable names to investigate/configure later

### LiveKit
- `LIVEKIT_URL`
- `LIVEKIT_API_KEY`
- `LIVEKIT_API_SECRET`
- `LIVEKIT_AGENT_NAME`
- `LIVEKIT_TURN_DOMAIN` (present in AI dev example; confirm whether required for chosen deployment)

### Provider keys / model settings
- `DEEPGRAM_API_KEY`
- `DEEPGRAM_DEFAULT_MODEL` (Nova-3)
- `DEEPGRAM_DEFAULT_LANGUAGE` (repository example currently defaults to English; Arabic demo needs explicit language behavior)
- `LLM_PROVIDER` (repository example: `bedrock_sdk`)
- `BEDROCK_MODEL_ID` (Claude Haiku 4.5 model ID already present in catalog)
- `BEDROCK_FALLBACK_MODEL_ID` (optional fallback; keep blank/disabled until selected and verified)
- `BEDROCK_TIMEOUT_MS`
- `AWS_REGION`
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `AWS_SESSION_TOKEN` (only for temporary credentials)
- `ELEVENLABS_API_KEY`
- `ELEVENLABS_DEFAULT_MODEL`
- `ELEVENLABS_DEFAULT_VOICE_ID` (must be a real ID from the user's account; do not invent)

### Voice catalog / internal API
- `VOICE_CATALOG_PATH`
- `AI_API_HOST`
- `AI_API_PORT`
- `SERVER_API_URL`
- `INTERNAL_API_KEY`
- `QUICKVOICE_BILLING_MODE` (example uses self-hosted; confirm permitted mode and reporting behavior)
- `REDIS_URL` (listed in dev environment; verify whether session/config path needs it)

**Important:** The example file `apps/ai/.env.dev.example` contains many additional variables for call logs, billing queues, webhooks, knowledge base, vector DB, S3, and embeddings. Do not copy the whole file blindly into a minimal demo. Determine required startup checks from `utils/runtime_readiness.py` and actual service wiring first.

## Bedrock checklist (before first request)

- [ ] AWS account and Bedrock access are enabled for the intended region.
- [ ] Claude Haiku 4.5 model ID is available in that region/account; confirm exact ID against AWS console/docs.
- [ ] Required model access / onboarding / Marketplace terms, if applicable, are completed.
- [ ] IAM principal has only required Bedrock invoke permissions for the chosen model (and streaming invoke if used).
- [ ] Region and credentials resolve correctly; temporary credentials include session token and expiry handling.
- [ ] QuickVoice provider adapter is configured for the repository's `LLM_PROVIDER=bedrock_sdk` path.
- [ ] `BEDROCK_MODEL_ID` matches the catalog's runtime model ID exactly.
- [ ] Streaming response mode is enabled/handled as expected by the adapter.
- [ ] Timeout, retry, and failure behavior are understood; no silent model fallback without logging.
- [ ] Verify request/response token usage fields and cost reporting from provider response.
- [ ] Use synthetic test prompts only; avoid sending customer personal data.
- [ ] Never commit AWS access keys or provider secrets to GitHub.
- [ ] Confirm account budget/alerts and test spend cap before any live request.

## Go / No-Go
GO only after a permitted runtime, credentials kept out of Git, Bedrock model access, LiveKit connection, and a real ElevenLabs voice ID are verified and explicitly approved. Until then, this is a preparation checklist only.
