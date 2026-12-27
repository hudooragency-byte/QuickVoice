# DEJA MAX Catalog Compatibility Report

**Date:** 2026-12-27  
**Repository:** https://github.com/hudooragency-byte/QuickVoice  
**Scope:** Static source/config review only. No environment, Docker, provider request, or runtime test was started. No application code was changed for this report.

## 1. Compatible as-is (with limits)

- The upstream static catalog includes **Deepgram Nova-3** (provider: deepgram, id: nova-3, runtime_model: nova-3) and **ElevenLabs Flash v2.5** (provider: elevenlabs, id: eleven_flash_v2_5, matching runtime and billing model fields).
- The upstream catalog also contains the selected **Bedrock Claude Haiku 4.5** model ID: us.anthropic.claude-haiku-4-5-20251001-v1:0.
- DEJA MAX JSON uses the expected top-level catalog sections: version, defaults, languages, timezones, stt_models, llm_models, tts_models, and voices; option entries use provider/id/runtime/billing metadata expected by the resolver.
- api.py imports load_voice_catalog() and exposes the catalog endpoint; config resolution and voice session creation also call the loader. The catalog loading path is wired into API routes.
- These findings establish structural alignment and presence of model entries, **not successful provider authentication, regional availability, or live inference**.

## 2. Confirmed conflicts and risks

- **Language IDs:** voice_catalog.py defines Arabic as ar; it does not list ar-EG, ar-SA, or ar-AE as separate language IDs in its built-in language list.
- **Resolver behavior:** voice_config_resolution.py normalizes only en-US → en and hi-IN → hi. Other locale strings pass through unchanged and must match a catalog language ID exactly. Therefore DEJA MAX locale IDs currently fail language validation against the built-in catalog unless the loaded catalog is replaced/extended accordingly.
- **STT language compatibility:** Resolver checks selected language against the chosen STT option's languages list. Nova-3 is present upstream, but the DEJA MAX locale identifiers are not automatically mapped to the upstream ar ID. The custom catalog's runtime_language: ar is metadata; it does not itself implement locale normalization in the resolver.
- **Voice ID placeholder:** DEJA MAX catalog has id: "" and runtime_voice: "". Resolver matches requested voice against id or runtime_voice, then checks model and language compatibility. An empty placeholder is not a usable selected voice and the voice sample endpoint requires a non-empty voiceId.
- **Path and deployment risk:** api.py calls load_voice_catalog(); actual custom-file selection depends on the loader's environment/path logic and deployment environment. Setting VOICE_CATALOG_PATH in a template alone does not prove that a deployed service sees the file or that the path resolves correctly.
- **Provider caveat:** model IDs in catalog are configuration strings only. Bedrock region/account model access, IAM permissions, Deepgram Arabic recognition behavior, ElevenLabs Arabic voice capability, commercial rights, and actual latency/cost remain unverified.

## 3. Code changes to consider later (not performed)

When execution is explicitly reopened, implement and test one of these approaches:

1. **Locale mapping (minimal compatibility path):**
   - In apps/ai/handlers/voice_config_resolution.py, add explicit locale normalization such as ar-EG, ar-SA, and ar-AE to the supported runtime catalog language ID ar, while preserving the requested locale separately if needed for agent prompt/voice behavior.
   - Ensure STT/TTS/voice language checks use the normalized catalog ID consistently.
   - Document how locale-specific dialect/prompt selection is retained; mapping all dialects to ar is not proof of dialect-level provider support.

2. **Independent locale IDs (richer catalog path):**
   - Extend apps/ai/handlers/voice_catalog.py language definitions and sample text with the three locale IDs.
   - Update apps/ai/handlers/voice_config_resolution.py to validate those IDs and apply provider-specific runtime language mapping (e.g., Deepgram runtime ar where required) rather than assuming catalog ID equals provider language code.
   - Update/validate custom catalog entries and tests so STT model, TTS model, and voice language arrays agree on accepted locale IDs.

3. **Voice placeholder enforcement:**
   - Keep the placeholder out of runtime selections; add explicit validation or a setup-time check requiring a non-empty real ElevenLabs Voice ID before TTS/sample/session creation.
   - Add unit tests for blank, unknown, and valid voice IDs.

4. **Catalog loader configuration:**
   - Inspect/update apps/ai/handlers/voice_catalog.py loader behavior and the AI service startup/config handling so VOICE_CATALOG_PATH is documented, validated, and points to the deployed DEJA MAX JSON file.
   - Add tests for unset path, missing file, malformed JSON, and valid custom catalog.

## 4. Readiness matrix

| Item | Status | Notes |
|---|---|---|
| Nova-3 catalog entry | Ready for config review | Present upstream; Arabic locale mapping still needed |
| ElevenLabs Flash v2.5 catalog entry | Ready for config review | Present upstream; actual voice ID/provider access unverified |
| Bedrock Claude Haiku 4.5 model ID | Needs provider verification | Confirm region access, IAM and exact model availability |
| Catalog top-level schema | Ready for static review | Expected sections and option metadata are present |
| load_voice_catalog() API wiring | Ready for static review | API routes call loader; deployed path not runtime-tested |
| ar language ID | Ready for config review | Existing upstream ID |
| ar-EG, ar-SA, ar-AE | Needs code change | No automatic locale mapping; exact ID validation |
| ElevenLabs Voice ID | Needs provider/config verification | Placeholder blank; must be replaced with real account ID |
| End-to-end WebRTC/LiveKit | Needs runtime/provider verification | No environment or call tested |

## 5. Gate

**CURRENT STATUS: NO-GO FOR RUNTIME EXECUTION.**

Remain documentation/config-only until locale handling is implemented and tested, a real permitted voice ID is selected, provider access and deployment path are verified, and the user explicitly authorizes environment startup. No billing, Codespaces, Docker, LiveKit session, or live call is authorized by this report.
