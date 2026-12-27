# DEJA MAX — Voice Demo Preparation Handoff

**Date:** 2026-12-27  
**Repository:** https://github.com/hudooragency-byte/QuickVoice  
**Current gate:** **NO-GO for runtime execution** — Codespaces monthly free quota exhausted; no payment method/top-up approved.

## Prepared files

- [DEJA_MAX_SETUP.md](https://github.com/hudooragency-byte/QuickVoice/blob/main/DEJA_MAX_SETUP.md) — setup/readiness notes
- [deja_max_catalog.json](https://github.com/hudooragency-byte/QuickVoice/blob/main/deja_max_catalog.json) — language/model catalog draft (Voice ID placeholder)
- [.env.deja-max.example](https://github.com/hudooragency-byte/QuickVoice/blob/main/.env.deja-max.example) — blank environment-variable template
- [DEJA_MAX_SYSTEM_PROMPT_AR_EG.md](https://github.com/hudooragency-byte/QuickVoice/blob/main/DEJA_MAX_SYSTEM_PROMPT_AR_EG.md) — Egyptian cafe agent prompt and safety boundaries
- [DEJA_MAX_WEBRTC_MINIMUM_AND_BEDROCK_CHECKLIST.md](https://github.com/hudooragency-byte/QuickVoice/blob/main/DEJA_MAX_WEBRTC_MINIMUM_AND_BEDROCK_CHECKLIST.md) — service/env checklist and Bedrock checks
- [DEJA_MAX_VOICE_TEST_METRICS_TEMPLATE.csv](https://github.com/hudooragency-byte/QuickVoice/blob/main/DEJA_MAX_VOICE_TEST_METRICS_TEMPLATE.csv) — TTFA and usage/cost measurement sheet
- [DEJA_MAX_VOICE_TEST_METRICS_GUIDE.md](https://github.com/hudooragency-byte/QuickVoice/blob/main/DEJA_MAX_VOICE_TEST_METRICS_GUIDE.md) — metric definitions and test discipline
- [DEJA_MAX_CATALOG_COMPATIBILITY_REPORT.md](https://github.com/hudooragency-byte/QuickVoice/blob/main/DEJA_MAX_CATALOG_COMPATIBILITY_REPORT.md) — catalog compatibility findings and future code changes
- [DEJA_MAX_CAFE_SCENARIOS.md](https://github.com/hudooragency-byte/QuickVoice/blob/main/DEJA_MAX_CAFE_SCENARIOS.md) — four concise customer scenarios

## Recorded commits

- Setup notes: `a44b7d32a00142405c156349c9d7691aed99ffbf`
- Catalog JSON: `ba33a0b353e7acc0ad91017a73d7df029e2d8526`
- Blank env example: `19da4277efe019a7fc35e1947acea9ca9e200389`
- Compatibility report: `181a5e2c26a2078eaa7170b5bf49e2918c5da0a7`

The System Prompt, WebRTC/Bedrock checklist, metrics template/guide, and scenario/handoff files are linked above; their individual commit hashes should be read from GitHub history if needed. Do not infer hashes not recorded in the execution log.

## First three steps when execution is explicitly reopened

1. **Set a real ElevenLabs Voice ID** from the user's account; validate Arabic voice suitability and usage/commercial terms. Never use the blank placeholder.
2. **Set and verify `VOICE_CATALOG_PATH`** so the AI service can load the intended DEJA MAX catalog; test locale validation and resolve `ar-EG` / `ar-SA` / `ar-AE` handling with code changes only after approval.
3. **Provide an approved WebRTC/LiveKit environment** with verified CPU/RAM/disk, Docker support if required, network access, and provider credentials stored securely. Codespaces remains blocked until quota resets or a no-cost alternative is verified; no billing is authorized.

## Guardrails

No environment, Docker, LiveKit room, provider request, test call, telephony purchase, payment setup, or application-code edit has been performed/authorized by this handoff. Documentation and static review only.
