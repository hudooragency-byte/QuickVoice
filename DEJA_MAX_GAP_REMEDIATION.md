# DEJA MAX — Gap Remediation Plan

**Date:** 2026-12-27  
**Repository:** https://github.com/hudooragency-byte/QuickVoice  
**Current gate:** **NO-GO**. Documentation only; no environment/Docker/provider test and no application-code changes.

## A. Resolve outside code

| Gap | Affected file | Owner | Closure condition |
|---|---|---|---|
| Real Voice IDs missing for Egyptian/Shakir, Saudi and Emirati candidates | `deja_max_catalog.json`, `.env.deja-max.example` | You | Obtain exact provider-issued IDs; record source, supported model and locale; no blank/guessed IDs in approved runtime config |
| Shakir voice rights and commercial/demo permission unverified | Voice registry/catalog; provider account terms | Provider + You | Confirm voice provenance, permitted demo/client/commercial usage and any restrictions; document evidence |
| Provider access and regional/IAM readiness not verified (Deepgram, Bedrock, ElevenLabs) | `DEJA_MAX_PREFLIGHT_AUDIT.md`, env template | Provider + You | Confirm account access, region/model availability, credentials and usage terms; secrets remain outside Git |
| WebRTC/LiveKit execution environment not approved/available | `DEJA_MAX_WEBRTC_MINIMUM_AND_BEDROCK_CHECKLIST.md`, `.env.deja-max.example` | You | Identify suitable reachable environment, CPU/RAM/disk, runtime/Docker/network requirements and securely supplied config |
| Budget and funding path not approved; Codespaces quota exhausted | `DEJA_MAX_HANDOFF.md`, `DEJA_MAX_PREFLIGHT_AUDIT.md` | You | Establish explicit spending cap and acceptable no-surprise funding; verify free alternative or quota reset; no billing without approval |

## B. Software remediation — only after GO is explicitly opened

| Gap | Affected file | Owner | Closure condition |
|---|---|---|---|
| Built-in language ID `ar` conflicts with catalog locales `ar-EG`, `ar-SA`, `ar-AE`; resolver expects exact IDs except limited existing mappings | `apps/ai/handlers/voice_config_resolution.py`, potentially `apps/ai/handlers/voice_catalog.py`, `deja_max_catalog.json` | Code | Implement an approved approach: consistent locale normalization to runtime `ar` while preserving dialect selection, or explicit locale IDs with provider-specific runtime mapping. Add tests for all three locales and STT/TTS/voice validation |
| `VOICE_CATALOG_PATH` is blank in template; actual loader/deployment path not verified | `.env.deja-max.example`, `apps/ai/handlers/voice_catalog.py`, AI service deployment/startup config | Code + You | Document and configure path in the actual service environment; verify file exists, loader selects it, catalog endpoint returns intended content; test unset, missing, malformed and valid path cases |

## Gate discipline

- **Outside-code items** must be resolved and evidenced before runtime approval.
- **Software changes** are deferred until the user explicitly opens GO and approves code edits.
- A filled template or static review alone does not prove runtime readiness.
- No environment, Docker, LiveKit session, provider request, live call, billing setup or application-code edit is authorized by this document.

**Decision remains NO-GO until all applicable closure conditions are met and the user explicitly authorizes the next phase.**
