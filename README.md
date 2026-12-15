# magicpin AI Challenge — Merchant AI Assistant ("Vera")

**Candidate**: Jitender (`jitender_ug23@nsut.ac.in`)  
**Version**: 1.1.0  
**Framework**: Deterministic 4-Context Structured Composition Engine (`CategoryContext`, `MerchantContext`, `TriggerContext`, `CustomerContext`)

---

## 1. Architecture & Approach

Our Vera implementation uses a stateful, deterministic **4-context composition engine** (`bot.py` + `composer.py` + `conversation_handlers.py`) optimized for strict grounding, zero hallucination, category-accurate voice, and sub-50ms latency.

```
    CategoryContext ──┐
    MerchantContext ──┼─► composer.compose() ──► Grounded Message
     TriggerContext ──┤                          (body, cta, send_as, suppression_key, rationale)
    CustomerContext ──┘
                                 │
                                 ▼
                    ConversationHandler State Machine
          (Opt-Out / Auto-Reply Exit / Intent Handoff / Off-Topic Redirect)
```

### Core Components

1. **`composer.py` (`compose()`)**:
   - **Strict Grounding (Zero Fabrication)**: Extracts verified metrics, digest citations, regulatory deadlines, batch numbers, active merchant offers vs. category catalog suggestions, and booking slots directly from the 4 pushed contexts.
   - **Scope-Aware Attribution**: Uses `send_as: "merchant_on_behalf"` for customer-scoped triggers (`recall_due`, `appointment_tomorrow`, `chronic_refill_due`, `wedding_package_followup`, `customer_lapsed_hard`, `trial_followup`) and `send_as: "vera"` for merchant-facing triggers.
   - **Category Voice & Language Matching**: Applies peer-clinical tone for dentists (avoiding `"Dr. Dr."` duplication), warm-practical tone for salons, operator nuances for restaurants (e.g., weekend vs. weeknight IPL insights), coaching tone for gyms, and precise recall/refill copy for pharmacies. Respects Hindi-English (`hi`) code-mix preferences and category taboo/URL scrubbing.

2. **`conversation_handlers.py` (`ConversationHandler`)**:
   - **Auto-Reply Detection & Exit**: Detects canned WhatsApp Business auto-replies and 3x verbatim repeats; sends one owner-flagging prompt on turn 1, backs off (`wait`) on repeat 2, and cleanly ends (`action: "end"`) on repeat 3+.
   - **Intent Commitment Transition**: Detects explicit commitment (`"yes"`, `"let's do it"`, `"send abstract"`, `"confirm"`, `"1"`/`"2"`) and switches immediately to context-grounded execution without re-qualifying.
   - **Opt-Out, Hostility & Off-Topic Routing**: Closes immediately on explicit opt-outs or pure abuse (and suppresses future ticks for that merchant/customer), while politely declining off-topic asks (e.g. GST filing) and redirecting back to the active engagement thread.
   - **Anti-Repetition**: Tracks previously sent bodies per `conversation_id` to prevent verbatim repeats.

3. **`bot.py` (FastAPI Server)**:
   - Exposes `/v1/healthz`, `/v1/metadata`, `/v1/context`, `/v1/tick`, `/v1/reply`, and optional `/v1/teardown`.
   - Enforces strict version idempotency on `/v1/context` (`409` on same or older versions, atomic replace on higher version, `400` on invalid scope/body).
   - Enforces `expires_at`, customer `reminder_opt_in` consent, cross-tick deduplication (`suppression_key`), urgency prioritization, max 2 actions per merchant per tick, and the 20-action-per-tick cap in `/v1/tick`.

---

## 2. Tradeoffs & What Additional Context Would Help

- **Deterministic Rules vs. External LLM Calls**: Choosing a deterministic 4-context rule engine guarantees `<50ms` response time (well under the 30s timeout), zero API cost/quota risk during the 60-minute evaluation window, identical repeatability for the same inputs, and zero invented facts. The tradeoff is less open-ended prose creativity on novel, unstructured merchant follow-up questions compared to a frontier LLM.
- **In-Memory State Store**: Zero-dependency in-memory storage is fast and sufficient for single-instance evaluation; production scale across multiple workers would swap it for Redis/PostgreSQL.
- **Additional Context That Would Help Most**: Richer per-merchant appointment calendar availability (exact open slots on `MerchantContext`) and itemized customer purchase/prescription history would eliminate slot/refill edge cases.

---

## 3. Running Locally & Testing

```bash
# Install dependencies
pip install -r requirements.txt

# Start the bot server
uvicorn bot:app --host 0.0.0.0 --port 8080

# Run LLM-powered judge simulator (requires LLM_API_KEY in judge_simulator.py)
python judge_simulator.py
```

---

## 4. Deploy to Railway

1. Push the repository to GitHub (`requirements.txt`, `Procfile`, `railway.toml`, `runtime.txt` are included).
2. In Railway: **New Project → Deploy from GitHub repo** (auto-detects `uvicorn bot:app --host 0.0.0.0 --port ${PORT:-8080}` and healthcheck `/v1/healthz`).
3. Update `BOT_URL` in `judge_simulator.py` to your public HTTPS URL and run `python judge_simulator.py` before submitting the URL.
