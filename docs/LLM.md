# LLM workers (Phase 3)

A **worker** is one model on one free tier, with its own quota. A **cat** is a job. Several cats can share a worker, and a job can fall back to another worker. Everything is in `config/llm.yaml`; limits were read from the provider pages on 2026-12-24.

## Capacity (free tiers, before our 80% safety margin)
| Provider | Workers | Requests/day each | Tokens/min each |
|---|---|---|---|
| Groq | gpt-oss-120b, gpt-oss-20b, qwen3.8-27b | 100 (200K tokens/day) | 8K |
| Gemini | 3.5 Flash Lite, 3.1 Flash Lite | 500 | 250K |
| Gemini (Gemma) | Gemma 4 31B, Gemma 4 26B | 14,400 | 16K |
| Gemini (senior slots) | 3.6 Flash, 3.8 Flash, 3 Flash | 20 | 250K |

At 3,000 tokens a call, Groq's 200K tokens/day allows about 66 calls per Groq model, so tokens bind before requests.

## Jobs (roles) and their order of workers
| Job | First choice, then fallbacks | Why |
|---|---|---|
| analyst | Gemini 3.5 Flash Lite, 3.1 Flash Lite, Groq 20B, Gemma 31B | roomy prompts, 500 a day |
| skeptic | Groq 120B, Groq Qwen, Gemini 3.1 Flash Lite, Gemma 31B | a different provider from the Analyst on purpose |
| senior_review | Gemini 3.6 Flash, 3.8 Flash, 3 Flash, Groq 120B | 20 a day each, kept for the few biggest bets |
| desk_writeup | Gemma 31B, Gemma 26B, Groq 20B | plain-language reason, high volume |
| bettor_note | Gemma 26B, Gemma 31B, Groq 20B | short notes |
| postmortem | Gemini 3.1 Flash Lite, Gemma 31B, Groq Qwen | once a day |

## Rules the gateway enforces (`src/office/llm/gateway.py`)
- Every call is checked against the model's per-minute and per-day budget (80% of the limit) and logged in `budget_ledger`.
- Priority 0 (bet-critical) may use the last 25% of a model's day; everything else may not.
- Identical prompts within 6 h come from `llm_cache` and cost nothing.
- The Skeptic is called with `avoid=(analyst_model,)` so it never reviews its own work.
- If every worker in a chain is used up, `LLMUnavailable` is raised and the caller makes no bet (rule-based fallback).
- Keys are read from the environment (`.env` locally, GitHub secrets in Actions), sent in a header, never logged.

## Not allowed
One account per provider. Never create extra accounts or keys to multiply a free quota.
