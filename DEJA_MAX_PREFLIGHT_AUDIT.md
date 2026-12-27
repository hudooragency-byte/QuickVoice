# DEJA MAX — Final Preflight Audit

**Date:** 2026-12-27  
**Repository:** https://github.com/hudooragency-byte/QuickVoice  
**Scope:** Static file review only. No environment, Docker, LiveKit, provider request, or test call. No application-code changes.  
**Gate:** **NO-GO for runtime execution** — Codespaces included quota is exhausted; no payment/top-up or runtime authorization.

## 1. File consistency review

Reviewed: `DEJA_MAX_HANDOFF.md`, `.env.deja-max.example`, `deja_max_catalog.json`, `DEJA_MAX_CATALOG_COMPATIBILITY_REPORT.md`.

- **Repository and file names/paths:** consistent; handoff links point to the expected root-level files.
- **NO-GO:** consistent in handoff and compatibility report. Env template is blank configuration only and does not claim GO.
- **Catalog ↔ env:** catalog uses Deepgram Nova-3, Bedrock Claude Haiku 4.5, ElevenLabs Flash v2.5; matching provider/model env fields exist. `VOICE_CATALOG_PATH` is present but blank, as expected for a template.
- **Recorded commit references:** handoff lists setup `a44b7d32a00142405c156349c9d7691aed99ffbf`, catalog `ba33a0b353e7acc0ad91017a73d7df029e2d8526`, env `19da4277efe019a7fc35e1947acea9ca9e200389`, compatibility report `181a5e2c26a2078eaa7170b5bf49e2918c5da0a7`. These are recorded commits, not current file blob SHAs.
- **Gap, not a contradiction:** handoff does not list individual commit hashes for the scenarios or handoff document; it says to retrieve them from GitHub history. The catalog still has an empty voice ID/runtime voice, and compatibility report correctly flags it as unusable until filled.
- **Locale risk remains:** catalog offers `ar`, `ar-EG`, `ar-SA`, `ar-AE`; built-in resolver behavior reviewed in the compatibility report supports exact `ar` only without added mapping. No runtime locale fix has been made.

## 2. Voice Gate — candidate registry

Do not enter guessed IDs or claim verification. Fill each row only from the provider account and actual listening/rights checks.

| Candidate | Provider | Required voice ID | Language/dialect | Rights check | Status |
|---|---|---|---|---|---|
| Egyptian — Shakir | To verify | **Pending; real ID required** | Arabic / Egyptian (`ar-EG`) | Pending: usage + commercial terms | Unverified |
| Saudi | To select/verify | **Pending; real ID required** | Arabic / Saudi (`ar-SA`) | Pending: usage + commercial terms | Unverified |
| Emirati | To select/verify | **Pending; real ID required** | Arabic / Emirati (`ar-AE`) | Pending: usage + commercial terms | Unverified |

For every candidate, record provider account/source, exact `voice_id`, supported TTS model, locale/dialect evidence, permission for client demos and commercial use, and listening-test result. A label/name alone is not a voice ID or rights confirmation.

## 3. Environment & Budget Gate — NO-GO → GO conditions

GO only after **all** are confirmed and user explicitly authorizes startup:

- Approved WebRTC/LiveKit environment with adequate CPU/RAM/disk, required Docker/runtime support, network access, and a reachable LiveKit URL.
- Credentials are available and stored securely; no secrets committed to the repository.
- `VOICE_CATALOG_PATH` is set in the actual AI service environment and resolves to the intended DEJA MAX catalog; loader behavior and catalog endpoint are verified.
- Locale conflict is resolved and tested: either map `ar-EG`/`ar-SA`/`ar-AE` consistently to catalog/runtime `ar` while preserving dialect prompt selection, or add and validate explicit locale IDs plus provider-specific runtime mapping. Do not assume `runtime_language: ar` alone performs normalization.
- Real non-empty ElevenLabs Voice ID is selected; STT/TTS/Bedrock access, region/IAM, provider terms, and estimated costs are checked.
- Budget has an explicit no-surprise cap and acceptable funding method. Codespaces remains NO-GO until free quota resets or a verified no-cost environment is chosen; no payment method or top-up is approved.
- Static checks and planned config/code changes are reviewed; user approval precedes code edits, environment launch, provider usage, or calls.

## 4. First voice test — 3-point plan

1. **Baseline:** run one approved short cafe scenario in `ar-EG`; record locale, models, voice ID, network/region, turn count, TTFA and component/total latency in `DEJA_MAX_VOICE_TEST_METRICS_TEMPLATE.csv`.
2. **Quality:** listen to the full exchange; record 1–5 quality score, transcription errors, interruptions, dialect/pronunciation issues and notes. Do not score a voice without actually hearing it.
3. **Cost & comparison:** record STT audio seconds, LLM input/output tokens, TTS characters, provider cost sources and estimated per-test total; compare candidates only with the same scenario and measurement conditions.

**Final decision: NO-GO.** Documentation is prepared; locale compatibility, real voice IDs/rights, provider access, deployed catalog path, environment and budget remain gates. No runtime activity or application-code edit was performed.
