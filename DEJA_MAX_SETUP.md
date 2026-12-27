# DEJA MAX — QuickVoice Setup & Readiness Notes

**Status: READ-ONLY REVIEW COMPLETE / EXECUTION NO-GO (Codespaces quota exhausted)**  
**Prepared:** 2026-12-27  
**Repository fork:** https://github.com/hudooragency-byte/QuickVoice  
**Upstream:** https://github.com/allgpt-co/QuickVoice

This document records the current evaluation and future setup path. It does not authorize or imply that any service has been started.

## 1. Current decision

- The fork exists under the DEJA MAX GitHub account.
- GitHub Codespaces reports the included monthly usage has been exhausted.
- No payment method or wallet top-up will be added now.
- **Do not create, start, or resume a Codespace while the quota block remains.**
- No Docker containers, server, LiveKit room, browser call, or telephony number has been started or purchased.
- Keep this fork as a source-review and documentation workspace until a no-cost runtime path is verified.

GitHub documents that personal accounts receive included Codespaces compute and storage; after either allowance is exhausted, creating or opening billable environments is blocked without billing. Waiting for the next monthly reset is an official option. See: https://docs.github.com/en/codespaces/troubleshooting/troubleshooting-included-usage

## 2. What QuickVoice requires

Repository README and package configuration indicate the standard local development route is Linux-based and orchestrated with Go Task:

- Node.js `^22.23.4 || >=24.22.1` and Corepack
- pnpm `9.0.0`
- Bash `>=4`
- Python 3 (Python 3.12 aligns with CI / AI runtime)
- Docker with Compose v2
- Go Task

The documented development entry point is:

```bash
task up:dev
```

The local stack includes the marketing website, customer console, Express API, Python AI service/worker, Postgres, Redis, and supporting services. This is not a lightweight browser-only voice demo; a full local run needs an environment that can handle the monorepo and containers.

## 3. Voice demo plan — not configured yet

Initial DEJA MAX browser/WebRTC proof-of-concept direction:

- Voice runtime: ElevenLabs (provisional)
- STT: QuickVoice catalog currently supports Deepgram or Sarvam
- LLM: AWS Bedrock path in the current README
- Voice transport / agent runtime: LiveKit
- Telephony: out of scope for the first browser demo; no phone number purchase
- Egyptian voice: ZVOICE AI Shakir remains a candidate pending confirmation of public API availability and commercial/resale/bundling permissions
- Saudi and Emirati ElevenLabs audition selections were listened to; actual Voice IDs must be copied from the user's own provider account, never guessed.

The repository's example environment lists provider credentials such as LiveKit URL/API credentials, AWS credentials, Deepgram API key, ElevenLabs API key and voice ID, and Sarvam API key. **Do not put real secrets in this document, commits, issues, or public repository files.** Use ignored local env files or a verified secrets manager later.

## 4. Safe no-cost work that can continue

Until a runtime is available, keep work to:

1. Read repository docs and inspect code paths in GitHub's web UI.
2. Document the desired demo architecture, provider choices, and required environment variables without values.
3. Prepare a test checklist and a minimal Egyptian Arabic call script.
4. Check whether the next GitHub included-usage reset makes Codespaces available again.
5. Evaluate browser-based JavaScript tools only for source review or small isolated tests; do not assume they can run this full Docker + Python + LiveKit stack.

## 5. Go / No-Go gates

### GO only after all are confirmed

- A no-cost or explicitly approved budgeted environment is available.
- Its CPU, RAM, disk, Docker support, Python and Node versions are verified.
- LiveKit and chosen model-provider access are available.
- ElevenLabs API access and commercial usage terms are checked.
- Actual provider Voice IDs are copied from the account.
- A plan exists to keep secrets out of Git.
- The user explicitly approves starting the environment and running the demo.

### NO-GO items right now

- Codespaces creation/start/resume
- Docker or container launch
- LiveKit room or worker start
- Any real or test phone call
- Phone number purchase or telephony configuration
- Adding payment method, billing budget, or wallet top-up
- Editing application code or committing credentials

## 6. First future validation sequence

When the environment is approved, verify prerequisites first, then follow the repository's own setup and health-check instructions. Do not treat a successful local boot as proof that provider integrations or live calls work. Test in stages: configuration validation → service health → browser session → voice output/input → cleanup. Keep telephony as a separate later gate.

## 7. Source files reviewed

- `README.md` — Quick Start, host prerequisites, service topology, voice provider runtime and setup boundaries
- `.env.dev.example` — root orchestration ports and local service flags
- `package.json` — Node engine, pnpm version and available build/test scripts
- `docker-compose.dev.yml` — local Postgres, Redis, Qdrant and optional Mailpit containers

This is a setup/readiness note, not a security audit, dependency audit, or successful runtime test.
