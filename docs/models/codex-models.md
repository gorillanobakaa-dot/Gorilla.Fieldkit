# OpenAI Codex and ChatGPT Model Table

**Checked:** 2026-12-01
**Sources:**
- Official OpenAI API pricing and docs: https://openai.com/api/pricing/, https://developers.openai.com/codex/models, https://chatgpt.com/pricing/
- Independent pricing and benchmark sources: https://reflektlab.ai/, https://www.cloudzero.com/, https://aihubmix.com/, https://ashna.ai/
- Live Codex CLI model catalog on this machine (`~/.codex/models_cache.json`, Codex CLI `0.171.0`, fetched `2026-12-01T18:30:03Z`) for exact `in Codex CLI?` and `reasoning levels`.

## Model Table

| model id (exact) | tiers that get it | in Codex CLI? | input $/1M | output $/1M | cached $/1M | reasoning levels | capability notes (coding benchmarks) | source URL |
|---|---|---|---:|---:|---:|---|---|---|
| `gpt-6-luna` | Free, Go, Plus, Pro, Business, API | Yes (`list`) | $0.10 | $0.50 | $0.01 | `none` (API), `low`, `medium`, `high`, `xhigh`, `max` | Ultra-low-cost, 1.05M context; ~64-66% DeepSWE v1.1 (~$0.22/task); half the price of `gpt-5.6-luna`; cheapest capable Codex CLI model | https://openai.com/api/pricing/ ; https://ashna.ai/ |
| `gpt-5.6-luna` | Plus, Pro, Business, API | Yes (`list`) | $0.20 | $1.20 | $0.02 | `low`, `medium`, `high`, `xhigh`, `max` | Legacy fast/low-cost Codex CLI model (replaced `gpt-5.4-mini`) | https://reflektlab.ai/ ; https://developers.openai.com/codex/models |
| `gpt-5-mini` | Free, Plus, Pro, Business, API (legacy) | No | $0.25 | $2.00 | $0.025 | `low`, `medium`, `high` | Earlier GPT-5 lightweight model; superseded by Luna line in Codex CLI | https://reflektlab.ai/ ; https://openai.com/api/pricing/ |
| `gpt-6.1-terra` | Plus, Pro, Business, API | Yes (`list`) | $1.00 | $5.00 | $0.05 | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Balanced middle tier; strong visual understanding and computer use (OSWorld); 50% cheaper than `gpt-5.6-terra` | https://openai.com/api/pricing/ ; https://aihubmix.com/ |
| `gpt-6.2-sol` | Plus, Pro, Business, API | Yes (`list`) | $2.00 | $10.00 | $0.10-$0.20 | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Fast go-to workhorse for everyday coding and multi-step agent tasks; 1/5 the token cost of Astra | https://openai.com/api/pricing/ ; https://www.cloudzero.com/ |
| `gpt-6.1-sol` | Plus, Pro, Business, API | Yes (`list`) | $2.00 | $10.00 | $0.10-$0.20 | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Previous-generation Sol coding/workhorse model | https://openai.com/api/pricing/ ; https://reflektlab.ai/ |
| `gpt-6-sol` | Plus, Pro, Business, API | Yes (`list`) | $2.00 | $10.00 | $0.10-$0.20 | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Legacy Sol coding/workhorse model | https://openai.com/api/pricing/ ; https://reflektlab.ai/ |
| `gpt-5.6-terra` | Plus, Pro, Business, API | Yes (`list`) | $2.00 | no public price | $0.20 | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Legacy balanced agentic coding model | https://reflektlab.ai/ ; https://developers.openai.com/codex/models |
| `gpt-5.6-sol` | Plus, Pro, Business, API | Yes (`list`) | $4.00 | $20.00 | $0.40 | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Legacy GPT-5.6 coding/everyday model | https://reflektlab.ai/ |
| `gpt-5.5` | Plus, Pro, Business, API (legacy) | No | $5.00 | $30.00 | $0.50 | `low`, `medium`, `high` | Legacy GPT-5 standard model; not listed in Codex CLI 0.171.0 | https://reflektlab.ai/ |
| `gpt-6-astra` | Pro, Business, API | Yes (`list`) | $8.00-$10.00 | $40.00-$50.00 | $0.40-$1.00 | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Previous-generation frontier flagship; **NEVER allowed in Economy policy** | https://reflektlab.ai/ ; https://www.cloudzero.com/ |
| `gpt-6.2-astra` | Plus (limited), Pro, Business, API | Yes (`list`) | $8.00-$10.00 | $40.00-$50.00 | $0.40-$1.00 | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Expensive frontier flagship for complex coding and computer use (SWE-bench Pro leader); **NEVER allowed in Economy policy** | https://openai.com/api/pricing/ ; https://www.cloudzero.com/ ; https://aihubmix.com/ |
| `gpt-reserve` | Internal / hidden Codex CLI | Yes (`hide`) | no public price | no public price | no public price | `low`, `medium`, `high`, `xhigh`, `max` | Hidden internal fast/affordable agentic coding model in Codex CLI cache | https://developers.openai.com/codex/models |
| `codex-auto-review` | Internal / hidden Codex CLI | Yes (`hide`) | no public price | no public price | no public price | `low`, `medium`, `high`, `xhigh`, `max` | Hidden internal automatic approval review model in Codex CLI cache | https://developers.openai.com/codex/models |

## ChatGPT Plan Tiers & Codex Access

| Plan | Monthly price (USD) | Codex access | Notes | Source URL |
|---|---|---|---|---|
| **Free** | $0 | Limited local desktop app (quick coding tasks; no cloud) | Basic models such as `gpt-6-luna` | https://chatgpt.com/pricing/ |
| **Go** | $8 | Lightweight local desktop app (no cloud) | Basic models such as `gpt-6-luna` | https://chatgpt.com/pricing/ |
| **Plus** | $20 | Web, CLI, IDE extensions, desktop, iOS, cloud | Shared allowance with ChatGPT Work; unlocks Sol/Terra/limited Astra | https://chatgpt.com/pricing/ |
| **Pro** | $100 / $200 / $500 | Full Codex + 5x to 20x+ Plus limits; Ultrafast mode on Pro 500 | Higher tiers remove 5-hour rolling limits | https://chatgpt.com/pricing/ |
| **Business** | ~$20-$25 / user | Team workspace, larger cloud VMs | Standard (capped) and Premium seats | https://chatgpt.com/pricing/ |

## Policy Selection (Economy Mode)

Allowed Codex CLI models, cheapest-capable first (`fieldkit/economy/policy.yaml`):
1. `gpt-6-luna` ($0.10 / $0.50 per 1M) — default written by `fieldkit economy apply codex`
2. `gpt-5.6-luna` ($0.20 / $1.20 per 1M)
3. `gpt-6.1-terra` ($1.00 / $5.00 per 1M)
4. `gpt-6.2-sol` ($2.00 / $10.00 per 1M)

Excluded: `gpt-6.2-astra`, `gpt-6-astra` ($8-$10 in / $40-$50 out per 1M), and legacy high-cost models (`gpt-5.6-sol`, `gpt-5.5`).
