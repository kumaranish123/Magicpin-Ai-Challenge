# Vera Bot — magicpin AI Challenge

Hey! This is my submission for the magicpin AI Challenge. I built a WhatsApp chatbot that acts as **Vera** — magicpin's AI assistant that helps local merchants (dentists, salons, restaurants, gyms, pharmacies) grow their business.

The bot receives real-time context about merchants, customers, and triggers, then composes smart, personalized WhatsApp messages. It also handles multi-turn conversations — detecting auto-replies, hostile messages, booking intents, and STOP requests.

## How it works

The project has two main files:

- **`bot.py`** — FastAPI server that exposes all the required API endpoints. It stores contexts in memory, manages conversations, and routes everything to the composer.
- **`composer.py`** — The message brain. It has two modes:
  - **LLM mode** — Uses Groq's Llama 3.3 70B to generate rich, context-aware messages
  - **Template mode** — Handcrafted templates that work without any API key, as a fallback

The bot always tries LLM first. If the API is down or rate-limited, it falls back to templates automatically. So it never fails — every request gets a valid response.

### The 4-context framework

Every message is composed using 4 layers of context pushed by the judge:

1. **Category** — what type of business (dentist vs salon vs restaurant). Includes voice profile, peer stats, offer catalog
2. **Merchant** — the specific business. Name, owner, performance numbers, active offers, signals
3. **Trigger** — what event happened. Performance dip, recall due, IPL match, new competitor, etc.
4. **Customer** — (optional) specific customer info. Visit history, preferences, language

### Reply handling

When a merchant or customer replies, the bot classifies it first:

- **Auto-reply** ("Thank you for contacting us") → Wait 4 hours, then 24h, then end
- **STOP / unsubscribe** → End immediately, no questions asked
- **Hostile** ("stop spamming me") → End immediately
- **Intent** ("yes, let's do it") → Switch to action mode, confirm the booking/campaign
- **Customer booking** ("book me for Wed 6pm") → Confirm with slot details, addressed to customer by name
- **Normal reply** → Continue the conversation naturally using LLM

The bot also differentiates between merchant-facing and customer-facing replies. If `from_role=customer`, it replies as the merchant's business. If `from_role=merchant_owner`, it replies as Vera.

## API Endpoints

| Endpoint | Method | What it does |
|---|---|---|
| `/v1/healthz` | GET | Health check — returns uptime and context counts |
| `/v1/metadata` | GET | Team name, model, approach summary |
| `/v1/context` | POST | Receives context pushes (category, merchant, customer, trigger) |
| `/v1/tick` | POST | Takes a list of trigger IDs, composes a message for each |
| `/v1/reply` | POST | Handles incoming replies from merchants/customers |
| `/v1/teardown` | POST | Clears all in-memory state for a fresh evaluation |

## Setup

```bash
pip install -r requirements.txt

# Copy .env.example to .env, then add your Groq (or OpenAI) API key
cp .env.example .env

# Generate the expanded dataset
python dataset/generate_dataset.py --seed-dir dataset --out expanded

# Start the bot
python -m uvicorn bot:app --host 0.0.0.0 --port 8080
```

To expose it publicly (for the judge), I used ngrok:
```bash
ngrok http 8080
```

## Testing

```bash
# Integration tests (no API key needed)
python test_bot.py

# Full judge simulation (needs a Groq/OpenAI key set in judge_simulator.py)
python judge_simulator.py
```

## Trigger kinds supported

The bot handles 12+ trigger kinds out of the box:

| Trigger | What it does |
|---|---|
| `research_digest` | Shares relevant research with the merchant |
| `compliance` / `regulation_change` | Alerts about regulatory deadlines with specifics |
| `perf_dip` | Flags a drop in views/calls with peer comparison |
| `perf_spike` | Celebrates a performance win, suggests next steps |
| `recall_due` | Sends a customer-facing recall reminder with slot options |
| `customer_lapsed` | Win-back message for inactive customers |
| `competitor_opened` | Alerts about new competitors, suggests differentiation |
| `ipl_match` / `festival` / `seasonal` | Event-based campaign suggestions |
| `review_theme` | Flags patterns in recent reviews |
| `milestone_reached` | Celebrates achievements |
| `dormant_with_vera` | Re-engages merchants who stopped using Vera |

## What makes the messages good

I focused on a few "compulsion levers" from behavioral psychology to make merchants actually reply:

- **Real numbers** — "your views dropped 15% this week" instead of "your views dropped"
- **Peer comparison** — "average clinic in your area gets 200 calls/month"
- **Loss aversion** — "5 patients overdue for recall"
- **Effort externalization** — "I'll draft it for you, just say yes"
- **Simple ask** — every message ends with one clear CTA (yes/no, reply 1/2, etc.)

## Design decisions

| Decision | Why |
|---|---|
| Template fallback | Bot works even without an API key — zero downtime |
| Single LLM call per action | Stays within the 15s timeout budget |
| Pattern-first for auto-reply/hostile | Fast and deterministic, no LLM waste |
| In-memory state | Simple and fast — no DB needed for the test window |
| Always accept context pushes | Avoids stale version conflicts across evaluations |
| 12s tick budget | Prevents timeout if LLM is slow on some triggers |

## Tech stack

- **Python** + **FastAPI** + **uvicorn**
- **Groq API** (Llama 3.3 70B) for LLM — free tier, OpenAI-compatible
- **Pydantic** for request validation
- **ngrok** for public URL during evaluation

## What I'd improve with more time

- Use a paid LLM tier to avoid rate limits (more messages get LLM quality)
- Add persistent storage for production use
- Better Hinglish detection and language mixing
- A/B test different message styles per category
- Conversation summarization for long threads

---

Built by **Anish Kumar** for the magicpin AI Challenge.
