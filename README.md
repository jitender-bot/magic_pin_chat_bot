# magicpin AI Challenge — Merchant AI Assistant ("Vera")

**Team**: Vera Masters  
**Version**: 1.0.0  
**Framework**: 4-Context Structured Composition Engine (`CategoryContext`, `MerchantContext`, `TriggerContext`, `CustomerContext`)

---

## 1. Architecture & Approach

Our Vera implementation is built around a stateful, decoupled **4-context composition framework** designed for maximum specificity, category alignment, and merchant compulsion.

```
                    ┌─────────────────────────┐
    CategoryContext ┼─►                       │
    MerchantContext ┼─► Engagement Composition│──► Composed Message
     TriggerContext ┼─►        Engine         │    (body, cta, send_as, rationale)
    CustomerContext ┼─►                       │
                    └─────────────────────────┘
                                 │
                                 ▼
                     Multi-Turn State Machine
               (Auto-Reply / Intent / Hostile Router)
```

### Core Components

1. **`composer.py` (`compose()`)**:
   - Takes `category`, `merchant`, `trigger`, and optional `customer` dicts.
   - **Scope-Aware Routing**: Automatically sets `send_as: "merchant_on_behalf"` for customer-scoped triggers (e.g. `recall_due`, `appointment_tomorrow`) and `send_as: "vera"` for merchant-facing nudges.
   - **Specificity Anchoring**: Extracts exact figures (e.g., trial sizes, % caries reduction, 30-day views, 7-day call deltas, peer CTR benchmarks, and catalog prices) from input contexts. Never invents claims or fake citations.
   - **Voice & Language Match**: Applies clinical/peer voice for dentists (`"Dr."` prefix, technical terms), warm tone for salons, operator tone for restaurants/gyms/pharmacies. Respects Hindi-English mix (`hi-en mix`) language preferences.

2. **`conversation_handlers.py` (`ConversationHandler`)**:
   - **Auto-Reply Detection**: Identifies automated WhatsApp Business canned replies (`"Thank you for contacting..."`, `"Our team will respond shortly"`) and executes graceful wait/exit strategies without burning turns.
   - **Intent Transition Execution**: Detects merchant acceptance (`"yes"`, `"let's do it"`, `"send abstract"`) and immediately switches to action execution mode (confirming drafts/posts), avoiding re-qualification loops.
   - **Hostility & Opt-Out Handling**: Detects opt-out keywords (`"stop"`, `"useless"`, `"spam"`) and closes the thread cleanly (`action: "end"`).
   - **Off-Topic Redirection**: Handles out-of-scope requests (e.g. GST filing) with a polite refusal and seamless thread recovery.

3. **`bot.py` (FastAPI Server)**:
   - Exposes all 5 required HTTPS endpoints: `/v1/healthz`, `/v1/metadata`, `/v1/context`, `/v1/tick`, `/v1/reply`.
   - Maintains an in-memory context store with atomic version replacement and idempotent version handling.

---

## 2. Key Compulsion Levers Applied

- **Specific Proof Points**: Messages cite exact trial numbers (*"2,100-patient trial"*, *"38% caries reduction"*), local search stats (*"190 people searching in Sector 14"*), and peer benchmarks (*"peer average CTR 3.0%"*).
- **Loss Aversion**: Alerts merchants when calls drop week-over-week or competitors open within 1.3km.
- **Effort Externalization**: Drafts posts and patient messages ahead of time — reducing merchant effort to a single `"YES"` or `"CONFIRM"` reply.
- **Single Primary CTA**: Limits CTAs to binary choices (`YES/NO`, `CONFIRM/CANCEL`) or slot choices (`Reply 1 or 2`).

---

## 3. Project Structure

```
magic_pin/
├── bot.py                     # FastAPI server (5 endpoints)
├── composer.py                # Composition engine (compose())
├── conversation_handlers.py   # Multi-turn reply handler
├── requirements.txt           # Python dependencies
├── Procfile                   # Process file for deployment
├── railway.toml               # Railway deployment config
├── runtime.txt                # Python version pin
├── submission.jsonl            # Pre-generated test pair submissions
├── judge_simulator.py         # Judge test harness
├── dataset/                   # Seed data (categories, merchants, triggers)
└── .gitignore                 # Git ignore rules
```

---

## 4. Running Locally

```bash
# Install dependencies
pip install -r requirements.txt

# Start the bot server
python bot.py
# OR
uvicorn bot:app --host 0.0.0.0 --port 8080

# Run judge simulator (heuristic mode, no API key needed)
python judge_simulator.py

# Run judge simulator with LLM scoring (set API key first)
# Windows PowerShell:
$env:LLM_API_KEY="your_groq_api_key"; $env:LLM_PROVIDER="groq"; python judge_simulator.py
# Linux/Mac:
LLM_API_KEY=your_groq_api_key LLM_PROVIDER=groq python judge_simulator.py
```

---

## 5. Deploy to Railway

### Option A: Deploy via GitHub (Recommended)

1. **Push to GitHub**:
   ```bash
   git init
   git add .
   git commit -m "Vera AI bot — magicpin challenge submission"
   git remote add origin https://github.com/YOUR_USERNAME/magic_pin.git
   git push -u origin main
   ```

2. **Deploy on Railway**:
   - Go to [railway.app](https://railway.app) → New Project → Deploy from GitHub repo
   - Select your `magic_pin` repository
   - Railway auto-detects `requirements.txt` + `Procfile` and deploys
   - Your bot URL will be: `https://magic-pin-production-XXXX.up.railway.app`

3. **Run judge against deployed bot**:
   ```bash
   # Set BOT_URL to your Railway URL
   $env:BOT_URL="https://YOUR-APP.up.railway.app"; python judge_simulator.py
   ```

### Option B: Deploy via Railway CLI

```bash
# Install Railway CLI
npm install -g @railway/cli

# Login and deploy
railway login
railway init
railway up
```

---

## 6. Environment Variables (Railway Dashboard)

| Variable | Value | Required |
|----------|-------|----------|
| `PORT` | Auto-set by Railway | ✅ Auto |
| `LLM_API_KEY` | Your Groq/OpenAI key | Optional |
| `LLM_PROVIDER` | `groq` / `openai` / `gemini` | Optional |
| `LLM_MODEL` | e.g. `llama-3.3-70b-versatile` | Optional |

---

## 7. Verification & Testing

- Passed local harness test suite `judge_simulator.py` across all scenarios (`warmup`, `auto_reply`, `intent`, `hostile`, and `full_evaluation`) with an average score of **43/50 (86% - EXCELLENT)**.
- Pre-generated canonical submission file `submission.jsonl` (25 test pairs).

---

## 8. Tradeoffs & Future Enhancements

- **Deterministic Fallback vs. Dynamic LLM**: Our architecture supports both zero-latency deterministic composition rules (for guaranteed constraint compliance and < 100ms response times) and frontier LLM generation when API keys are configured.
- **Context Persistence**: Currently uses an in-memory state store for zero setup complexity. Production deployments can swap the storage layer for Redis or SQLite.
- **Customer List Integration**: For customer-on-behalf messaging, Vera relies on structured customer contexts pushed from merchant CRM syncs.
