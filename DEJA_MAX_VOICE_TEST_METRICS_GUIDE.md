# DEJA MAX — Voice Test Metrics Template Guide

Use `DEJA_MAX_VOICE_TEST_METRICS_TEMPLATE.csv` when a runtime test is eventually approved. This is a blank measurement template, not measured performance or a price quote.

## Metric definitions
- **TTFA (ms):** elapsed time from the end of the user's utterance (or finalized user-turn event, consistently chosen) until the first audible byte/frame of the agent's response reaches the browser. Record the chosen event boundaries in `ttfa_definition`. Do not mix “first model token” with “first audible response.”
- **STT latency:** end of user speech to final transcript available.
- **LLM first-token latency:** final transcript/LLM request start to first streamed model token.
- **TTS first-audio latency:** text available to TTS request until first audio chunk received.
- **Total response latency:** end of user utterance until full response playback ends; keep separate from TTFA.
- **Estimated cost:** compute each provider's cost using actual metered usage and the provider's price sheet on test date. Record source/date in `cost_source`; do not hardcode stale rates.
- **Quality score:** use a consistent 1–5 rubric; 1 = unusable, 3 = understandable with noticeable issues, 5 = natural and accurate.
- **Interruptions / transcription errors:** count observable barge-ins, missed words, wrong item/quantity/price, or other failure modes.

## Recommended test discipline
- Use identical scripted utterances across voices/models, 3–5 repeats per scenario.
- Record locale, browser/device, network conditions, and test timestamp.
- Use fictional orders and avoid customer personal data.
- Report median and p95 TTFA, per-test cost, and error rate after enough samples; a single run is not representative.
- No environment, call, provider request, or billing activity is authorized by this template.
