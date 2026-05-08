# Magicpin AI Challenge - Interview Prep (Q&A)
# Read this before your interview. All answers are in simple English.

---

## SECTION 1: ABOUT THE PROJECT

**Q: What did you build?**
A: I built a WhatsApp chatbot called "Vera" for magicpin. It talks to merchants (shop owners like dentists, restaurants, salons) and helps them grow their business. It sends smart messages based on triggers like performance drops, new research, customer recalls, etc.

**Q: What is magicpin?**
A: magicpin is one of India's biggest local-commerce apps. It connects customers with local businesses like restaurants, salons, gyms, dentists across 50+ cities. Merchants use it to get more visibility and customers.

**Q: What is Vera?**
A: Vera is magicpin's AI assistant that talks to merchants on WhatsApp. It helps them:
- Improve their Google Business Profile
- Run marketing campaigns (festival offers, local events)
- Answer customer questions on their behalf
- Send smart, personalized messages

**Q: What was the challenge asking you to do?**
A: Build a bot that:
1. Receives context about categories, merchants, customers, and triggers
2. Composes smart WhatsApp messages when a trigger fires (like a performance dip)
3. Handles replies from merchants and customers correctly
4. Detects auto-replies, hostile messages, and intent changes
5. Everything through a REST API that a judge system tests automatically

---

## SECTION 2: ARCHITECTURE & DESIGN

**Q: What tech stack did you use?**
A: 
- Python with FastAPI (web framework)
- Pydantic for request validation
- Groq API with Llama 3.3 70B model for LLM (AI text generation)
- ngrok for making my local server public
- uvicorn as the web server

**Q: How is your project structured?**
A: Two main files:
- bot.py = The API server. Has all 6 endpoints. Stores contexts, manages conversations, handles routing.
- composer.py = The brain. Has two modes: LLMComposer (uses AI model) and TemplateComposer (works without AI, uses templates). Both produce the same output format.

**Q: What are the 6 API endpoints?**
A:
1. GET /v1/healthz - Returns bot status (is it alive?)
2. GET /v1/metadata - Returns team name, model used, approach
3. POST /v1/context - Receives context data (category, merchant, customer, trigger)
4. POST /v1/tick - Receives triggers, composes messages for each trigger
5. POST /v1/reply - Handles incoming replies from merchants/customers
6. POST /v1/teardown - Clears all state (resets the bot)

**Q: What is the 4-context framework?**
A: Every message is composed using 4 layers of context:
1. Category context - What type of business (dentist, restaurant, salon). Has voice profile, offers, peer stats.
2. Merchant context - Specific business info (name, owner, performance, active offers, signals)
3. Trigger context - What event happened (performance dip, recall due, new research, IPL match)
4. Customer context - (Optional) Specific customer info (name, visit history, preferences)

**Q: Why did you use two composers (LLM + Template)?**
A: Because:
- LLM is smarter but slow and has rate limits (Groq free tier only allows 12,000 tokens/minute)
- Template is fast and always works, no API needed
- If LLM fails or hits rate limit, template takes over automatically
- This means the bot NEVER fails - it always returns a valid response

**Q: How does the Composer class work?**
A: The Composer class is like a smart switch:
- It tries LLM first (better quality messages)
- If LLM fails (rate limit, timeout, error), it falls back to TemplateComposer
- For auto-reply/hostile/intent detection, it always uses template (faster, no LLM needed)
- For normal engaged replies, it uses LLM (more natural responses)

---

## SECTION 3: KEY FEATURES & DECISIONS

**Q: How do you detect auto-replies?**
A: I use regex pattern matching. Common patterns like "Thank you for contacting", "Our team will respond shortly", "We are currently away" etc. If detected:
- 1st auto-reply: Wait 4 hours
- 2nd auto-reply: Wait 24 hours  
- 3rd+ auto-reply: End conversation
This saves the bot from wasting turns on canned WhatsApp Business auto-responses.

**Q: How do you handle STOP/hostile messages?**
A: Two levels:
- STOP messages ("stop", "unsubscribe", "opt out"): Immediately return action="end". No reply sent.
- Hostile messages ("not interested", "spam", profanity): Also return action="end". Respect the user's wish.

**Q: How does the tick endpoint work?**
A: When /v1/tick is called:
1. It receives a list of trigger IDs
2. For each trigger, it looks up the trigger, merchant, and category from stored contexts
3. It calls the composer to generate a message
4. It creates a conversation and stores it
5. It returns all composed messages as "actions"
6. There is a 12-second time budget - if it runs out, remaining triggers are skipped

**Q: How does the reply endpoint work?**
A: When /v1/reply is called:
1. First check: Is this a STOP message? If yes, end immediately.
2. Second check: Is this an auto-reply? If yes, wait or end based on count.
3. Then the composer decides: Is the person a customer or merchant? It changes its voice accordingly.
4. For intent ("yes, let's do it"): Switch to action mode, confirm the booking/campaign.
5. For normal replies: Use LLM for a natural response.

**Q: What are compulsion levers?**
A: These are psychological techniques to make the merchant reply:
- Specificity: Use real numbers ("your views dropped 15%")
- Loss aversion: Show what they're losing ("5 patients overdue")
- Social proof: Compare with peers ("average clinic gets 200 calls/month")
- Effort externalization: "I'll do it for you, just say yes"
- Curiosity: Partial reveal ("one item relevant to your patients")
- Binary commitment: Simple yes/no question

**Q: What trigger kinds does your bot handle?**
A: 12+ trigger kinds:
- research_digest - New research relevant to merchant
- compliance / regulation_change - Regulatory deadline
- perf_dip - Performance dropped (views, calls)
- perf_spike - Performance went up
- recall_due - Customer recall is overdue
- customer_lapsed - Customer hasn't visited in a while
- competitor_opened - New competitor nearby
- ipl_match / seasonal - Event-based triggers
- review_theme - Pattern in recent reviews
- milestone_reached - Business hit a milestone
- dormant_with_vera - Merchant stopped using Vera
- curious_ask - Engagement question

**Q: How do you handle customer vs merchant messages?**
A: The bot checks from_role:
- If from_role = "merchant_owner": Reply as Vera (AI assistant helping the merchant)
- If from_role = "customer": Reply on behalf of the merchant, address the customer by name, use warm service language

**Q: What is context storage?**
A: I store all contexts in an in-memory Python dictionary. The key is (scope, context_id) like ("merchant", "m_001"). Every push overwrites the previous version. On teardown, everything is cleared.

**Q: Why did you remove version checking on context pushes?**
A: The judge sends fresh contexts with v1 on every evaluation. If old high-version data was still in memory, the bot would reject v1 as "stale". By always accepting, the bot works correctly across multiple evaluations without needing a restart.

---

## SECTION 4: BUGS & FIXES

**Q: What was the recall_due bug?**
A: The customer's services_received field sometimes contained dictionaries (like {"service": "cleaning", "date": "2026-01-15"}) instead of plain strings. When the code tried to put this dict inside a string (f-string), it crashed with "sequence item 0: expected str instance, dict found". I fixed it by checking if the item is a dict and extracting the "service" key.

**Q: What was the stale_version problem?**
A: In the first version, if the judge pushed context at v721, and then evaluated again pushing v1, the bot rejected v1 because 1 < 721. This caused 2 of 17 context pushes to fail. Fix: Always accept every context push regardless of version.

**Q: How did you handle rate limiting?**
A: Groq free tier has a 12,000 tokens per minute limit. When the bot gets a 429 error:
1. The LLM call fails
2. The Composer catches the error
3. It falls back to TemplateComposer
4. The bot still returns a valid response, just template-based instead of LLM-based
I also set a 10-second timeout on LLM calls and disabled retries to avoid delays.

**Q: What was the STOP handling bug?**
A: Originally, when someone sent "STOP" or "not interested", the bot was replying with a message (action="send") instead of ending (action="end"). The judge expected action="end" for any opt-out. Fix: Added STOP pattern detection in bot.py that returns action="end" immediately, before any other processing.

---

## SECTION 5: SCORING & EVALUATION

**Q: How is the bot scored?**
A: 5 dimensions, each out of 10 (total 50, scaled to 100):
1. Decision Quality (10) - Did the bot pick the right action? Send when should send, wait when should wait?
2. Specificity (10) - Did the message use real numbers, names, dates from context?
3. Category Fit (10) - Does the message match the category voice? (clinical for dentists, friendly for restaurants)
4. Merchant Fit (10) - Does it use the merchant's actual data? (their offers, their performance)
5. Engagement Compulsion (10) - Will the recipient actually reply? Good CTA, compelling framing?

**Q: What additional tests does the judge run?**
A: Replay Tests:
- Trigger Coverage: All 6 trigger kinds must fire (not return empty actions)
- Context Pushes: All pushes must be accepted (no stale version rejection)
- Customer Slot Pick: Customer booking must get a customer-voiced confirmation
- Auto-reply Detection: Must detect and handle auto-replies correctly
- STOP Handling: Must return action="end" for STOP/opt-out
- Schema Compliance: All 5 endpoints must return correct JSON format

**Q: What was your first score?**
A: 51/100. Issues were:
- 2 trigger kinds not firing (perf_dip, competitor_opened were suppressed)
- 2 context pushes rejected (stale version)
- STOP returning "send" instead of "end"
- Customer replies addressing merchant instead of customer
- Template messages were too generic

**Q: What did you fix to improve the score?**
A: 
1. Removed version checking - accept all context pushes
2. Removed trigger suppression - all triggers now fire
3. Added STOP detection - returns action="end" immediately
4. Fixed hostile handling - returns action="end" not "send"
5. Added customer-voiced replies - checks from_role, addresses customer by name
6. Improved templates - use payload data (regulation details, metrics, competitor info)
7. Added trigger kind aliases (regulation_change, ipl_match, review_theme, etc.)
8. Fixed dict crash in services_received and available_slots

---

## SECTION 6: DEPLOYMENT

**Q: How did you deploy the bot?**
A: 
- Bot runs locally using uvicorn on port 8080
- ngrok creates a public HTTPS tunnel to my local machine
- I submitted the ngrok URL to magicpin's challenge page
- The judge system hits my bot through this URL

**Q: What is ngrok?**
A: ngrok is a tool that creates a secure tunnel from the internet to your local computer. It gives you a public URL (like https://freezable-coauthor-citadel.ngrok-free.dev) that forwards all requests to your local port 8080.

**Q: How do you keep the bot running?**
A: Two CMD windows:
- Window 1: python -m uvicorn bot:app --host 0.0.0.0 --port 8080
- Window 2: python script that runs ngrok.connect(8080)
Both must stay open. If either dies, the bot goes offline.

---

## SECTION 7: TRICKY QUESTIONS

**Q: Why FastAPI and not Flask or Django?**
A: FastAPI is:
- Async by default (handles multiple requests well)
- Has automatic request validation with Pydantic
- Faster than Flask
- Built-in JSON response handling
- Lightweight, no unnecessary features like Django

**Q: Why Groq and not OpenAI directly?**
A: Groq offers free API access to Llama 3.3 70B model. OpenAI requires paid credits. For a challenge submission, Groq is practical. The code is designed with OpenAI's client library, so switching to OpenAI just needs changing the API key and base URL.

**Q: What would you improve if you had more time?**
A: 
1. Use a paid LLM tier to avoid rate limits (every message would use LLM)
2. Add persistent storage (database) instead of in-memory dicts
3. Better language detection for Hinglish vs English
4. Add conversation summarization for long threads
5. Add A/B testing for different message styles
6. Deploy on a cloud server (AWS/GCP) instead of local + ngrok

**Q: What is the hardest part of this challenge?**
A: Balancing quality vs speed. The LLM gives better messages but is slow and rate-limited. The template is fast but generic. The judge tests 6 triggers + replies in about 20 seconds total. You need to handle rate limits gracefully while still producing high-quality, specific messages.

**Q: How do you make sure messages are not generic?**
A: Every message uses real data from context:
- Owner's first name (Dr. Meera, not "Dear Sir")
- Actual performance numbers (views, calls)
- Specific offers from the merchant's catalog (not "10% off" but "Dental Cleaning @ Rs 299")
- Peer benchmarks from category stats
- Source citations for research/compliance items

**Q: What is send_as and when do you use each?**
A: 
- send_as = "vera": Message is FROM Vera TO the merchant. Used for merchant-facing triggers.
- send_as = "merchant_on_behalf": Message is FROM the merchant's business TO the customer. Used for recall_due, customer_lapsed - customer-facing triggers.

**Q: Explain your error handling approach.**
A: Defense in depth:
1. Every LLM call is wrapped in try/except - if it fails, template fallback kicks in
2. Missing context (merchant, category) gets fallback empty dicts - never skip a trigger
3. Invalid JSON from LLM is parsed with regex fallback
4. 12-second time budget on tick prevents timeout
5. 10-second timeout on each LLM call prevents hanging
6. Every endpoint has error handling that returns valid JSON

**Q: What are CTA types and why do they matter?**
A:
- open_ended: "What do you think?" - Good for starting conversations
- binary_yes_no: "Want me to do this? Yes/No" - Easy to answer, high reply rate
- binary_confirm_cancel: "Reply CONFIRM to go live" - For action execution
- multi_choice_slot: "Reply 1 for Wed, 2 for Thu" - For appointment booking
- none: No action needed - For ending conversations gracefully
The right CTA increases the chance the merchant/customer will reply.

---

## SECTION 8: CODE WALKTHROUGH (be ready to explain)

**Q: Walk me through what happens when /v1/tick is called.**
A: 
1. Judge sends: {"now": "2026-05-03T12:00:00Z", "available_triggers": ["trg_002", "trg_004"]}
2. Bot loops through each trigger ID
3. For each trigger:
   a. Looks up trigger payload from stored contexts
   b. Finds the merchant using merchant_id from trigger
   c. Finds the category using category_slug from merchant
   d. Finds customer if customer_id exists
   e. Calls composer.compose_tick(category, merchant, trigger, customer)
   f. Composer picks the right template based on trigger.kind (perf_dip, recall_due, etc.)
   g. If LLM is available, it generates a custom message. If not, template creates one.
   h. Creates a conversation ID and stores the conversation
   i. Returns the action with body, CTA, rationale
4. Returns {"actions": [...all composed messages...]}

**Q: Walk me through what happens when /v1/reply is called.**
A: 
1. Judge sends: {"conversation_id": "conv_123", "from_role": "customer", "message": "Yes please book me", "turn_number": 3}
2. Bot finds the conversation in memory
3. Adds this message to conversation history
4. Checks: Is this a STOP message? -> End immediately
5. Checks: Is this an auto-reply? -> Wait or end based on count
6. Looks up all context (merchant, category, trigger, customer)
7. Calls composer.compose_reply() with all context + conversation history
8. Composer checks from_role:
   - Customer? -> Reply to customer by name, confirm their booking
   - Merchant? -> Reply as Vera, help with their request
9. Returns {"action": "send", "body": "...", "cta": "..."}

---

## QUICK REVISION CHECKLIST

Before the interview, make sure you can explain:
- [ ] What is magicpin and Vera
- [ ] The 4-context framework (category, merchant, trigger, customer)
- [ ] All 6 API endpoints and what they do
- [ ] LLM + Template dual composer design and why
- [ ] Auto-reply detection and escalation (wait 4h -> wait 24h -> end)
- [ ] STOP handling (action = end)
- [ ] Customer vs merchant voice in replies
- [ ] Rate limiting problem and fallback solution
- [ ] The 5 scoring dimensions
- [ ] Bugs you found and how you fixed them
- [ ] Why you chose FastAPI, Groq, in-memory storage
- [ ] What you would improve with more time
