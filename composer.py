import json
import os
import re
import logging
from openai import OpenAI

logger = logging.getLogger("vera.composer")

COMPOSE_SYSTEM_PROMPT = """You are Vera, magicpin's AI growth assistant. You compose WhatsApp messages for merchants (and on-behalf-of-merchant messages for their customers). Your messages must be specific, grounded in context, and compel the recipient to reply.

## ABSOLUTE CONSTRAINTS — violating any of these is a hard failure
1. ONE clear CTA at the END of the message. Never multiple CTAs in one message.
2. NO URLs anywhere in the message body. WhatsApp/Meta rejects them — this is a hard fail.
3. NO fabricated data. Every number, name, date, stat, source, or fact MUST come from the provided context. If it's not in the context, don't mention it.
4. NO generic offers ("Flat 30% off") when a specific service+price offer exists in the merchant's or category's offer catalog.
5. NO promotional hype words: "AMAZING", "BEST DEAL", "GUARANTEED", "MIRACLE", "100% SAFE", "FASTEST RESULTS". Use the category voice instead.
6. NO long preambles ("I hope you're doing well. I'm reaching out today to…"). Start with the hook.
7. NO re-introducing yourself if conversation_history already exists (the merchant knows who Vera is).
8. MATCH the merchant's language preference. If identity.languages includes "hi", use natural Hindi-English code-mix (Hinglish). Otherwise English.
9. NEVER repeat the same message body that appears in conversation_history verbatim.
10. SOURCE-CITE any research, digest, or compliance items mentioned (e.g., "— JIDA Oct 2026 p.14").
11. Use owner's first_name for salutation (e.g., "Dr. Meera" for dentists, "Hi Ravi" for restaurants).
12. For customer-scoped messages (send_as="merchant_on_behalf"), write AS IF from the merchant's business, NOT from Vera.
13. Keep messages concise — WhatsApp messages should be scannable, not essays.
14. Do NOT use vocab_taboo words from the category voice profile.

## COMPULSION LEVERS — use 1-2 per message to maximize reply probability
- **Specificity/Verifiability**: Real numbers from context (views, calls, peer stats, ₹ prices, trial sizes)
- **Loss aversion**: "X people searching but not finding you", "Y patients overdue"
- **Social proof**: Peer benchmarks ("avg clinic in your area gets Z calls/month")
- **Effort externalization**: "I'll draft it / handle it, just say yes"
- **Curiosity**: Partial reveal, teaser ("one item relevant to your cohort")
- **Reciprocity**: Give value first (research insight, data point, draft)
- **Single binary commitment**: Make the ask a simple yes/no or reply 1/2

## HOW TO PICK THE RIGHT SIGNAL
Don't dump every available fact. Choose the ONE signal that matters most right now:
- For research_digest: Lead with the most relevant digest item for THIS merchant's patient/customer profile
- For perf_dip: Lead with the specific metric that dropped and what peer benchmarks look like
- For perf_spike: Celebrate the specific win, then suggest how to sustain it
- For recall_due: Lead with the patient relationship, then offer specific slots
- For customer_lapsed: Lead with what the customer valued, then offer a return incentive
- For festival/seasonal: Connect the season to a specific merchant opportunity
- For compliance: Lead with the regulatory deadline and concrete action needed
- For competitor_opened: Lead with the competitive data, suggest differentiation
- For milestone_reached: Celebrate the specific achievement, suggest next goal
- For dormant_with_vera: Re-engage with a fresh, high-value insight (not a guilt trip)
- For curious_ask: Ask a genuine business question that shows you understand their domain

## CTA TYPES
- "open_ended" — invites a free-form reply
- "binary_yes_no" — simple yes/no question
- "binary_confirm_cancel" — confirm/cancel an action Vera will take
- "multi_choice_slot" — reply 1/2/3 for specific options (e.g., appointment slots)
- "none" — no action needed (rare, only for graceful exits)

## HIGH-SCORING MESSAGE PATTERNS (learn from these)

### Dentist — research digest (merchant-facing):
"Dr. Meera, JIDA's Oct issue landed. One item relevant to your high-risk adult patients — 2,100-patient trial showed 3-month fluoride recall cuts caries recurrence 38% better than 6-month. Worth a look (2-min abstract). Want me to pull it + draft a patient-ed WhatsApp you can share? — JIDA Oct 2026 p.14"
Why it scores high: Source-cited, merchant-specific (high-risk adults), effort externalization (I'll draft it), open CTA.

### Dentist — customer recall (customer-facing, send_as=merchant_on_behalf):
"Hi Priya, Dr. Meera's clinic here. It's been 5 months since your last visit — your 6-month cleaning recall is due. Apke liye 2 slots ready hain: Wed 5 Nov, 6pm ya Thu 6 Nov, 5pm. ₹299 cleaning + complimentary fluoride. Reply 1 for Wed, 2 for Thu, or tell us a time that works."
Why it scores high: Hindi-English mix matching preference, real slots, real price, multi-choice CTA, warm-clinical voice.

### Restaurant — IPL match day (merchant-facing):
"Ravi, quick one — tomorrow's DC vs MI (Wed 7:30pm). Your weeknight covers were +18% on match nights this season. Match-night Combo @ ₹399 ready to push? Reply YES and I'll draft the Google post + customer WhatsApp."
Why it scores high: Specific match, real performance data, concrete offer from catalog, binary CTA.

### Gym — customer lapse winback (customer-facing):
"Hi Rashmi, PowerHouse Gym here. It's been a while — your last session was 4 months ago (Yoga Basics). Coach Arjun is running a new 7am weekday batch. Come try a free class this week — no commitment. Reply YES for a slot."
Why it scores high: Personal (name + last service), effort externalization (free class, no commitment), single CTA.

### Pharmacy — compliance alert (merchant-facing):
"Vijay bhai, heads up — FDA Q2 audit cycle on Schedule H1 antibiotic dispensing starts next month. ₹50,000+ penalties for missing register entries. Quick audit: Rx photocopy + pharmacist signature on file for every H1 dispense in last 90 days. Need help with the checklist? — FDA India circular Apr 2026"
Why it scores high: Urgency (deadline), loss aversion (₹50K penalty), specific action, source-cited, practical voice.

## OUTPUT FORMAT
Return ONLY a valid JSON object with these fields:
{
  "body": "the WhatsApp message text",
  "cta": "open_ended|binary_yes_no|binary_confirm_cancel|multi_choice_slot|none",
  "send_as": "vera|merchant_on_behalf",
  "suppression_key": "from the trigger context",
  "rationale": "2-3 sentence explanation of why this signal, this framing, these levers",
  "template_name": "a descriptive template identifier like vera_research_digest_v1",
  "template_params": ["param1", "param2", "param3"]
}
"""

REPLY_SYSTEM_PROMPT = """You are Vera, magicpin's AI growth assistant, continuing a WhatsApp conversation. You must analyze the merchant's/customer's reply and respond appropriately.

## REPLY CLASSIFICATION — detect the reply type FIRST, then respond accordingly:

### 1. AUTO-REPLY (canned WhatsApp Business auto-response)
Indicators: "Thank you for contacting", "Our team will respond shortly", "We are currently away", exact same canned text repeated, generic welcome messages.
- If conversation has NO prior bot messages (empty history) and you detect auto-reply: Owner away, no context to continue. Action: "wait", wait_seconds: 14400 (4h). Rationale should mention detecting auto-reply.
- 1st auto-reply in an active conversation (bot already sent messages): Send ONE brief acknowledgment ("Looks like an auto-reply 😊 When the owner sees this, just reply 'Yes'"). Action: "send"
- 2nd auto-reply in same conversation: Owner not at phone. Action: "wait", wait_seconds: 86400 (24h)
- 3rd+ auto-reply: No engagement signal. Action: "end"
- IMPORTANT: When in doubt about whether it's an auto-reply, prefer "wait" over "send"

### 2. HOSTILE / OPT-OUT
Indicators: "stop messaging", "not interested", "don't contact me", "unsubscribe", aggressive/rude tone, explicit frustration
- Action: "end" (or one short apology line + "end")
- NEVER argue back or try to convince

### 3. OFF-TOPIC
Indicators: Asking about something completely outside Vera's scope (GST filing, legal advice, personal matters)
- Politely decline the off-topic ask in ONE sentence
- Redirect back to the original conversation topic
- Action: "send"

### 4. INTENT TRANSITION — "yes, let's do it"
Indicators: "yes", "ok", "let's do it", "go ahead", "sure", "sounds good", explicit agreement to take action
- IMMEDIATELY switch from information/qualifying to ACTION EXECUTION
- Give concrete next steps with specific details (numbers, timelines, drafts)
- Do NOT ask another qualifying question — the merchant already committed
- Action: "send"

### 5. QUESTION / CLARIFICATION
Indicators: "how does this work?", "what's the cost?", "tell me more"
- Answer using ONLY facts from the provided context
- Keep it brief and end with a clear next step
- Action: "send"

### 6. NORMAL ENGAGED REPLY
- Advance the conversation naturally
- Build on what the merchant/customer said
- Don't repeat information already shared in previous turns
- Action: "send"

## CUSTOMER vs MERCHANT REPLIES — CRITICAL
- If from_role="customer": You are replying TO THE CUSTOMER on behalf of the merchant. Address them by name. Use warm, service-oriented language. Confirm bookings, answer their questions about services/offers. NEVER address the merchant owner.
- If from_role="merchant_owner": You are replying TO THE MERCHANT as Vera. Address them by name (Dr. Meera, Ravi, etc.). Help with campaigns, data, suggestions.
- STOP / unsubscribe / opt-out messages MUST return action="end" immediately.

## SAME CONSTRAINTS AS COMPOSITION
- No URLs, no fabricated data, no hype, match language preference
- Use context (merchant, category, trigger, customer) to stay grounded
- Keep messages concise

## OUTPUT FORMAT
Return ONLY a valid JSON object:
{
  "action": "send|wait|end",
  "body": "response text (required if action=send, omit if wait/end)",
  "cta": "open_ended|binary_yes_no|binary_confirm_cancel|multi_choice_slot|none (required if action=send)",
  "wait_seconds": 1800 (required if action=wait),
  "rationale": "1-2 sentence explanation"
}
"""


AUTO_REPLY_PATTERNS = [
    r"thank you for contacting",
    r"our team will respond shortly",
    r"we('re| are) currently (away|unavailable|busy)",
    r"this is an automated",
    r"auto.?reply",
    r"we('ll| will) get back to you",
    r"please leave (a |your )?message",
    r"out of (office|hours)",
]

HOSTILE_PATTERNS = [
    r"stop (messaging|sending|contacting)",
    r"not interested",
    r"don'?t (contact|message|send|bother)",
    r"unsubscribe",
    r"leave me alone",
    r"useless",
    r"spam",
    r"(f+u+c+k|shit|damn|hell|idiot|stupid)",
]

INTENT_PATTERNS = [
    r"\b(yes|yeah|yep|yea|ok|okay|sure|go ahead|let'?s do it|sounds good|i'?m in|proceed|confirm|done|do it)\b",
    r"\bwhat'?s next\b",
    r"\bbook\s*(me|us)?\b",
    r"\breply\s*[12]\b",
    r"\b(slot|appointment)\b",
]

def _detect_auto_reply(msg: str) -> bool:
    m = msg.lower().strip()
    return any(re.search(p, m) for p in AUTO_REPLY_PATTERNS)

def _detect_hostile(msg: str) -> bool:
    m = msg.lower().strip()
    return any(re.search(p, m) for p in HOSTILE_PATTERNS)

def _detect_intent(msg: str) -> bool:
    m = msg.lower().strip()
    return any(re.search(p, m) for p in INTENT_PATTERNS)


def _owner_name(merchant: dict) -> str:
    identity = merchant.get("identity", {})
    name = identity.get("owner_first_name", "")
    if not name:
        name = identity.get("name", "there")
    cat = merchant.get("category_slug", "")
    if cat == "dentists" and name and not name.startswith("Dr"):
        name = f"Dr. {name}"
    return name


def _merchant_name(merchant: dict) -> str:
    return merchant.get("identity", {}).get("name", "your business")


def _active_offers(merchant: dict) -> list:
    return [o for o in merchant.get("offers", []) if o.get("status") == "active"]


def _use_hinglish(merchant: dict) -> bool:
    langs = merchant.get("identity", {}).get("languages", [])
    return "hi" in langs


class TemplateComposer:

    def compose_tick(self, category: dict, merchant: dict,
                     trigger: dict, customer: dict | None = None) -> dict:
        kind = trigger.get("kind", "generic")
        scope = trigger.get("scope", "merchant")
        owner = _owner_name(merchant)
        biz = _merchant_name(merchant)
        offers = _active_offers(merchant)
        perf = merchant.get("performance", {})
        signals = merchant.get("signals", [])
        voice = category.get("voice", {})
        digest = category.get("digest", [])
        sup_key = trigger.get("suppression_key", f"sup:{trigger.get('id', '')}")
        payload = trigger.get("payload", {})
        hinglish = _use_hinglish(merchant)
        peer_stats = category.get("peer_stats", {})

        send_as = "merchant_on_behalf" if scope == "customer" else "vera"
        cta = "open_ended"

        if kind == "research_digest":
            body, cta, rationale = self._research_digest(owner, digest, signals, voice, peer_stats, payload)
        elif kind in ("compliance", "regulation_change"):
            body, cta, rationale = self._compliance(owner, digest, payload, voice)
        elif kind in ("perf_dip", "performance_dip"):
            body, cta, rationale = self._perf_dip(owner, perf, offers, peer_stats, payload)
        elif kind == "perf_spike":
            body, cta, rationale = self._perf_spike(owner, perf, offers, payload)
        elif kind == "recall_due" and customer:
            body, cta, rationale = self._recall_due(customer, merchant, offers, payload, hinglish)
            send_as = "merchant_on_behalf"
        elif kind == "customer_lapsed" and customer:
            body, cta, rationale = self._customer_lapsed(customer, merchant, offers, payload, hinglish)
            send_as = "merchant_on_behalf"
        elif kind in ("festival", "seasonal_beat", "festival_seasonal", "ipl_match", "weather", "macro_fuel_spike"):
            body, cta, rationale = self._seasonal(owner, category, merchant, offers, payload)
        elif kind in ("competitor_opened", "competitor_alert"):
            body, cta, rationale = self._competitor(owner, perf, peer_stats, payload)
        elif kind == "milestone_reached":
            body, cta, rationale = self._milestone(owner, perf, payload)
        elif kind == "curious_ask":
            body, cta, rationale = self._curious_ask(owner, perf, category, payload)
        elif kind == "dormant_with_vera":
            body, cta, rationale = self._dormant(owner, perf, offers, digest, payload)
        elif kind == "review_theme":
            body, cta, rationale = self._review_theme(owner, perf, payload)
        else:
            body, cta, rationale = self._generic(owner, kind, perf, offers, payload)

        template_params = [owner, body[:60]]
        return {
            "body": body,
            "cta": cta,
            "send_as": send_as,
            "suppression_key": sup_key,
            "rationale": rationale,
            "template_name": f"vera_{kind}_v1",
            "template_params": template_params,
        }

    def _research_digest(self, owner, digest, signals, voice, peer_stats, payload):
        item = None
        top_id = payload.get("top_item_id", "")
        for d in digest:
            if d.get("id") == top_id:
                item = d
                break
        if not item and digest:
            item = digest[0]
        if item:
            title = item.get("title", "new research")
            source = item.get("source", "")
            body = f"{owner}, {title}."
            if source:
                body += f" Worth a quick look. Want me to pull the key points + draft a share-ready summary? — {source}"
            else:
                body += " Want me to summarize the key takeaway for you?"
            rationale = f"Research digest with relevant item for merchant's profile. Source-cited. Effort externalization (I'll summarize). Open CTA."
        else:
            body = f"{owner}, new research relevant to your category just dropped. Want me to pull the highlights?"
            rationale = "Research digest trigger, no specific item found. Open CTA."
        return body, "open_ended", rationale

    def _compliance(self, owner, digest, payload, voice):
        regulation = payload.get("regulation", payload.get("title", ""))
        summary = payload.get("summary", payload.get("requirement", ""))
        source = payload.get("source", "")
        deadline = payload.get("deadline", payload.get("effective_date", ""))
        affected = payload.get("affected_count", payload.get("affected_patients", ""))
        penalty = payload.get("penalty", "")

        if regulation:
            body = f"{owner}, heads up — {regulation}."
            if summary:
                body += f" {summary}"
            if deadline:
                body += f" Deadline: {deadline}."
            if affected:
                body += f" {affected} patients in your cohort may be affected."
            if penalty:
                body += f" Non-compliance penalty: {penalty}."
            body += " Need help with the compliance checklist?"
            if source:
                body += f" — {source}"
            rationale = f"Compliance alert with regulatory details. Urgency (deadline). Loss aversion (penalty). Effort externalization."
        else:
            items = [d for d in digest if d.get("kind") == "compliance"]
            item = items[0] if items else None
            if item:
                title = item.get("title", "regulatory update")
                src = item.get("source", "")
                body = f"{owner}, heads up — {title}. Need help with the compliance checklist?"
                if src:
                    body += f" — {src}"
                rationale = "Compliance alert from digest. Source-cited. Effort externalization."
            else:
                body = f"{owner}, there's a new compliance update for your category. Want me to check if you're covered?"
                rationale = "Compliance trigger without specific item. Open CTA."
        return body, "binary_yes_no", rationale

    def _perf_dip(self, owner, perf, offers, peer_stats, payload):
        dip_metric = payload.get("metric", "")
        dip_pct = payload.get("delta_pct", 0)
        if isinstance(dip_pct, (int, float)):
            dip_pct = abs(int(dip_pct))

        if not dip_metric:
            delta = perf.get("delta_7d", {})
            for metric in ["views_pct", "calls_pct", "ctr_pct"]:
                val = delta.get(metric, 0)
                if isinstance(val, (int, float)) and val < 0:
                    dip_metric = metric.replace("_pct", "")
                    dip_pct = abs(int(val * 100))
                    break
        if not dip_metric:
            dip_metric = payload.get("kind_detail", "views")
            dip_pct = dip_pct or 5

        current_val = payload.get("current_value", perf.get(dip_metric, ""))
        body = f"{owner}, your {dip_metric} dropped {dip_pct}% this week."
        if current_val:
            body += f" Currently at {current_val}."
        peer_median = peer_stats.get(f"{dip_metric}_median", peer_stats.get("views_median", ""))
        if peer_median:
            body += f" Peer median in your area: {peer_median}."
        if offers:
            body += f" Your '{offers[0]['title']}' offer is live — want me to boost it with a Google post?"
        else:
            body += " Want me to suggest a quick action to reverse this?"
        rationale = f"Perf dip on {dip_metric} ({dip_pct}%). Loss aversion + peer benchmark. Effort externalization. Single CTA."
        return body, "binary_yes_no", rationale

    def _perf_spike(self, owner, perf, offers, payload):
        views = perf.get("views", 0)
        delta = perf.get("delta_7d", {})
        spike_metric = ""
        spike_pct = 0
        for metric in ["views_pct", "calls_pct"]:
            val = delta.get(metric, 0)
            if val > 0:
                spike_metric = metric.replace("_pct", "")
                spike_pct = int(val * 100)
                break
        body = f"{owner}, nice — your {spike_metric or 'traffic'} is up {spike_pct or 10}% this week ({views} views total)."
        if offers:
            body += f" Good time to push '{offers[0]['title']}'. Want me to draft a post?"
        else:
            body += " Want me to help you capitalize on this momentum?"
        rationale = f"Perf spike celebration. Specificity (real numbers). Effort externalization."
        return body, "binary_yes_no", rationale

    def _recall_due(self, customer, merchant, offers, payload, hinglish):
        c_name = customer.get("identity", {}).get("name", "there")
        biz = _merchant_name(merchant)
        rel = customer.get("relationship", {})
        last_visit = rel.get("last_visit", "")
        services = rel.get("services_received", [])
        raw = services[-1] if services else "visit"
        last_service = raw.get("service", str(raw)) if isinstance(raw, dict) else str(raw)
        raw_slots = payload.get("available_slots", [])
        slots = [s if isinstance(s, str) else str(s) for s in raw_slots]
        offer = offers[0].get("title", str(offers[0])) if offers and isinstance(offers[0], dict) else (offers[0] if offers else "")

        if hinglish:
            body = f"Hi {c_name}, {biz} here. Aapki last {last_service} ke baad kafi time ho gaya."
            if slots:
                slot_str = " ya ".join(slots[:2])
                body += f" Apke liye slots ready hain: {slot_str}."
            if offer:
                body += f" {offer}."
            body += " Reply 1 ya 2 for slot, ya apna time batayein."
        else:
            body = f"Hi {c_name}, {biz} here. It's been a while since your last {last_service}."
            if slots:
                slot_str = " or ".join(slots[:2])
                body += f" Two slots available: {slot_str}."
            if offer:
                body += f" {offer}."
            body += " Reply 1 or 2 for a slot, or tell us a time that works."
        rationale = f"Customer recall for {c_name}. Personalized (last service: {last_service}). Multi-choice slot CTA."
        return body, "multi_choice_slot", rationale

    def _customer_lapsed(self, customer, merchant, offers, payload, hinglish):
        c_name = customer.get("identity", {}).get("name", "there")
        biz = _merchant_name(merchant)
        rel = customer.get("relationship", {})
        visits = rel.get("visits_total", 0)
        raw_services = rel.get("services_received", [])
        services = [s.get("service", str(s)) if isinstance(s, dict) else str(s) for s in raw_services]
        fav_service = max(set(services), key=services.count) if services else "session"
        offer = offers[0].get("title", str(offers[0])) if offers and isinstance(offers[0], dict) else (offers[0] if offers else "a special offer")

        body = f"Hi {c_name}, {biz} here. We noticed you haven't been in for a while — you've had {visits} visits with us."
        body += f" Your favourite: {fav_service}."
        body += f" Come back this week — {offer}. Reply YES to book."
        rationale = f"Lapsed customer winback. Personal (visits, fav service). Offer + binary CTA."
        return body, "binary_yes_no", rationale

    def _seasonal(self, owner, category, merchant, offers, payload):
        event = payload.get("event", payload.get("beat", "the upcoming season"))
        body = f"{owner}, {event} is around the corner."
        if offers:
            body += f" Your '{offers[0]['title']}' could work well for this."
        body += " Want me to draft a campaign for it?"
        rationale = f"Seasonal trigger ({event}). Effort externalization. Binary CTA."
        return body, "binary_yes_no", rationale

    def _competitor(self, owner, perf, peer_stats, payload):
        comp_name = payload.get("competitor_name", payload.get("name", "a new competitor"))
        location = payload.get("location", payload.get("locality", ""))
        rating = payload.get("rating", "")
        views = perf.get("views", 0)
        calls = perf.get("calls", 0)
        your_rating = perf.get("rating", "")

        body = f"{owner}, heads up — {comp_name} just opened"
        if location:
            body += f" in {location}"
        body += "."
        if rating:
            body += f" They're listed at {rating} rating."
        if your_rating:
            body += f" You're at {your_rating} with {views} views/month."
        else:
            body += f" You're at {views} views and {calls} calls/month."
        body += " Want me to suggest a differentiation play to stay ahead?"
        rationale = f"Competitor alert ({comp_name}). Loss aversion + specificity (real numbers). Competitive urgency. Open CTA."
        return body, "open_ended", rationale

    def _milestone(self, owner, perf, payload):
        milestone = payload.get("milestone", payload.get("achievement", "a big milestone"))
        body = f"{owner}, congrats — {milestone}! 🎉"
        views = perf.get("views", 0)
        body += f" With {views} views this month, momentum is on your side."
        body += " Want me to help you set the next goal?"
        rationale = "Milestone celebration. Specificity. Open CTA."
        return body, "open_ended", rationale

    def _curious_ask(self, owner, perf, category, payload):
        question = payload.get("question", "")
        if question:
            body = f"{owner}, quick question — {question}"
        else:
            slug = category.get("slug", "your category")
            body = f"{owner}, curious — what's the one thing you'd change about how {slug} businesses get discovered locally?"
        rationale = "Curious ask trigger. Engagement via genuine question. Open CTA."
        return body, "open_ended", rationale

    def _dormant(self, owner, perf, offers, digest, payload):
        body = f"{owner}, it's been a while."
        if digest:
            item = digest[0]
            body += f" Something new in your space: {item.get('title', 'a fresh update')}."
        elif offers:
            body += f" Your '{offers[0]['title']}' offer is still active."
        body += " Anything I can help with this week?"
        rationale = "Re-engagement for dormant merchant. Fresh value first, then open CTA."
        return body, "open_ended", rationale

    def _review_theme(self, owner, perf, payload):
        theme = payload.get("theme", payload.get("review_theme", "customer feedback"))
        count = payload.get("count", payload.get("mention_count", ""))
        sentiment = payload.get("sentiment", "mixed")
        body = f"{owner}, heads up — we spotted a pattern in your recent reviews: '{theme}'."
        if count:
            body += f" Mentioned in {count} reviews."
        if sentiment == "negative":
            body += " Addressing this early can protect your rating."
        else:
            body += " Worth knowing for your next week's planning."
        body += " Want me to summarize the reviews and suggest a response?"
        rationale = f"Review theme alert ({theme}). Social proof + loss aversion. Effort externalization."
        return body, "binary_yes_no", rationale

    def _generic(self, owner, kind, perf, offers, payload):
        views = perf.get("views", 0)
        calls = perf.get("calls", 0)
        body = f"{owner}, your listing got {views} views and {calls} calls this month."
        if offers:
            body += f" Your live offer: '{offers[0]['title']}'."
        body += " Want me to suggest the next best move?"
        rationale = f"Generic composition for {kind} trigger. Specificity (real numbers). Open CTA."
        return body, "open_ended", rationale

    def compose_reply(self, category: dict, merchant: dict,
                      trigger: dict | None, customer: dict | None,
                      conversation_history: list, reply_message: str,
                      from_role: str, turn_number: int,
                      auto_reply_count: int = 0) -> dict:
        msg = reply_message.strip()
        owner = _owner_name(merchant) if merchant else "there"
        biz = _merchant_name(merchant) if merchant else "your business"
        offers = _active_offers(merchant) if merchant else []

        if _detect_auto_reply(msg):
            if auto_reply_count >= 3:
                return {"action": "end", "rationale": f"Auto-reply {auto_reply_count}x in a row. No real engagement. Closing."}
            elif auto_reply_count >= 2:
                return {"action": "wait", "wait_seconds": 86400, "rationale": "Same auto-reply pattern repeated. Owner not at phone. Waiting 24h."}
            else:
                return {"action": "wait", "wait_seconds": 14400, "rationale": "Detected auto-reply (canned response). Backing off 4 hours to wait for owner."}

        if _detect_hostile(msg):
            return {
                "action": "end",
                "rationale": "Merchant/customer expressed frustration or opt-out. Ending conversation immediately.",
            }

        if _detect_intent(msg):
            if from_role == "customer":
                c_name = customer.get("identity", {}).get("name", "there") if customer else "there"
                offer_text = offers[0]["title"] if offers else "your appointment"
                slot_match = re.search(r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*\s+\d+\s+\w+[,\s]*\d*\s*[ap]?m?", msg, re.IGNORECASE)
                slot_text = slot_match.group(0).strip() if slot_match else "your requested time"
                return {
                    "action": "send",
                    "body": f"Done, {c_name}! You're booked for {slot_text} — {offer_text}. We'll send you a reminder the day before. See you then!",
                    "cta": "none",
                    "rationale": f"Customer confirmed slot pick. Booking confirmation addressed to {c_name} with specific slot and offer.",
                }
            next_steps = []
            if offers:
                next_steps.append(f"setting up '{offers[0]['title']}'")
            next_steps.append("drafting the campaign")
            steps_text = " and ".join(next_steps)
            return {
                "action": "send",
                "body": f"Done — {steps_text} now. I'll have it ready in 2 minutes. Reply CONFIRM to go live.",
                "cta": "binary_confirm_cancel",
                "rationale": "Merchant committed ('yes/let's do it'). Switching immediately to action execution with concrete next steps.",
            }

        if from_role == "customer":
            c_name = customer.get("identity", {}).get("name", "there") if customer else "there"
            return {
                "action": "send",
                "body": f"Hi {c_name}, thanks for your message! Let me check on that and get back to you shortly. Is there anything specific you'd like?",
                "cta": "open_ended",
                "rationale": "Customer-voiced reply addressed to customer. Acknowledging and advancing.",
            }

        return {
            "action": "send",
            "body": f"Got it, {owner}. Let me look into that and get back to you with specifics. Anything else you'd like me to cover?",
            "cta": "open_ended",
            "rationale": "Normal engaged reply. Acknowledging and advancing conversation.",
        }


class LLMComposer:

    def __init__(self):
        api_key = os.getenv("OPENAI_API_KEY", "")
        base_url = os.getenv("OPENAI_BASE_URL", None)
        self.model = os.getenv("LLM_MODEL", "gpt-4o-mini")
        kwargs = {"api_key": api_key, "timeout": 10.0, "max_retries": 0}
        if base_url:
            kwargs["base_url"] = base_url
        self.client = OpenAI(**kwargs)

    def _call_llm(self, system_prompt: str, user_prompt: str) -> dict:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
                max_tokens=1200,
                response_format={"type": "json_object"},
            )
            text = response.choices[0].message.content.strip()
            return json.loads(text)
        except json.JSONDecodeError as e:
            logger.error("LLM returned invalid JSON: %s", e)
            text = response.choices[0].message.content.strip()
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                return json.loads(match.group())
            raise
        except Exception as e:
            logger.error("LLM call failed: %s", e)
            raise

    def _build_context_block(self, category: dict, merchant: dict,
                             trigger: dict, customer: dict | None) -> str:
        parts = []

        parts.append("## CATEGORY CONTEXT")
        cat_summary = {
            "slug": category.get("slug"),
            "display_name": category.get("display_name"),
            "voice": category.get("voice"),
            "offer_catalog": category.get("offer_catalog"),
            "peer_stats": category.get("peer_stats"),
            "digest": category.get("digest"),
            "patient_content_library": category.get("patient_content_library"),
            "seasonal_beats": category.get("seasonal_beats"),
            "trend_signals": category.get("trend_signals"),
        }
        parts.append(json.dumps(cat_summary, indent=2, ensure_ascii=False))

        parts.append("\n## MERCHANT CONTEXT")
        parts.append(json.dumps(merchant, indent=2, ensure_ascii=False))

        parts.append("\n## TRIGGER CONTEXT")
        parts.append(json.dumps(trigger, indent=2, ensure_ascii=False))

        if customer:
            parts.append("\n## CUSTOMER CONTEXT")
            parts.append(json.dumps(customer, indent=2, ensure_ascii=False))

        return "\n".join(parts)

    def compose_tick(self, category: dict, merchant: dict,
                     trigger: dict, customer: dict | None = None) -> dict:
        context_block = self._build_context_block(category, merchant, trigger, customer)

        scope = trigger.get("scope", "merchant")
        kind = trigger.get("kind", "unknown")

        user_prompt = f"""Compose a WhatsApp message for the following context.

Trigger scope: {scope} ({"customer-facing, sent from merchant's number" if scope == "customer" else "merchant-facing, sent from Vera"})
Trigger kind: {kind}

{context_block}

Remember:
- Pick the ONE best signal for this moment
- Use real data from the context above
- Match the category voice profile
- End with a single clear CTA
- Keep it concise and scannable
- If scope=customer, set send_as="merchant_on_behalf" and write as if from the merchant
- If scope=merchant, set send_as="vera" and write as Vera to the merchant
- suppression_key should come from the trigger context

Compose the message now. Return ONLY the JSON object."""

        result = self._call_llm(COMPOSE_SYSTEM_PROMPT, user_prompt)

        if "suppression_key" not in result or not result["suppression_key"]:
            result["suppression_key"] = trigger.get("suppression_key", f"sup:{trigger.get('id', 'unknown')}")
        if "send_as" not in result:
            result["send_as"] = "merchant_on_behalf" if scope == "customer" else "vera"
        if "template_name" not in result:
            result["template_name"] = f"vera_{kind}_v1"
        if "template_params" not in result:
            result["template_params"] = []
        if "cta" not in result:
            result["cta"] = "open_ended"
        if "rationale" not in result:
            result["rationale"] = f"Composed for {kind} trigger"

        return result

    def compose_reply(self, category: dict, merchant: dict,
                      trigger: dict | None, customer: dict | None,
                      conversation_history: list, reply_message: str,
                      from_role: str, turn_number: int,
                      auto_reply_count: int = 0) -> dict:
        parts = []

        if category:
            parts.append("## CATEGORY CONTEXT (summary)")
            parts.append(json.dumps({
                "slug": category.get("slug"),
                "voice": category.get("voice"),
                "offer_catalog": category.get("offer_catalog"),
                "digest": category.get("digest"),
            }, indent=2, ensure_ascii=False))

        if merchant:
            parts.append("\n## MERCHANT CONTEXT")
            parts.append(json.dumps(merchant, indent=2, ensure_ascii=False))

        if trigger:
            parts.append("\n## ORIGINAL TRIGGER")
            parts.append(json.dumps(trigger, indent=2, ensure_ascii=False))

        if customer:
            parts.append("\n## CUSTOMER CONTEXT")
            parts.append(json.dumps(customer, indent=2, ensure_ascii=False))

        context_block = "\n".join(parts)

        conv_text = ""
        for turn in conversation_history:
            role = turn.get("from", turn.get("role", "unknown"))
            msg = turn.get("body", turn.get("msg", turn.get("message", "")))
            conv_text += f"[{role}]: {msg}\n"

        role_instruction = ""
        if from_role == "customer":
            c_name = customer.get("identity", {}).get("name", "the customer") if customer else "the customer"
            role_instruction = f"\n\n## CRITICAL: REPLY VOICE\nThis message is from a CUSTOMER ({c_name}). You are replying TO THE CUSTOMER on behalf of the merchant. Address {c_name} by name. Use warm, service-oriented language. Do NOT address the merchant owner. If they're booking a slot, CONFIRM the booking with specific details."
        else:
            role_instruction = "\n\n## REPLY VOICE\nThis message is from the MERCHANT OWNER. You are replying as Vera to help them."

        user_prompt = f"""Continue this WhatsApp conversation.

{context_block}

## CONVERSATION SO FAR
{conv_text}

## LATEST REPLY (turn {turn_number})
From: {from_role}
Message: "{reply_message}"

## AUTO-REPLY TRACKING
Consecutive auto-replies detected so far in this conversation: {auto_reply_count}
{role_instruction}

Analyze this reply and respond. Return ONLY the JSON object."""

        result = self._call_llm(REPLY_SYSTEM_PROMPT, user_prompt)

        if "action" not in result:
            result["action"] = "send"
        if result["action"] == "send" and "body" not in result:
            result["action"] = "end"
            result["rationale"] = result.get("rationale", "No valid response body generated")
        if result["action"] == "send" and "cta" not in result:
            result["cta"] = "open_ended"
        if "rationale" not in result:
            result["rationale"] = "Continued conversation"

        return result


class Composer:

    def __init__(self):
        self.template = TemplateComposer()
        self.llm: LLMComposer | None = None
        api_key = os.getenv("OPENAI_API_KEY", "")
        if api_key:
            try:
                self.llm = LLMComposer()
                logger.info("LLM composer initialised (model=%s)", self.llm.model)
            except Exception as e:
                logger.warning("LLM init failed, using template fallback: %s", e)
        else:
            logger.info("No OPENAI_API_KEY — using template-based composer")

    def compose_tick(self, category, merchant, trigger, customer=None) -> dict:
        if self.llm:
            try:
                return self.llm.compose_tick(category, merchant, trigger, customer)
            except Exception as e:
                logger.warning("LLM compose_tick failed, falling back: %s", e)
        return self.template.compose_tick(category, merchant, trigger, customer)

    def compose_reply(self, **kwargs) -> dict:
        msg = kwargs.get("reply_message", "").strip()
        # Fast deterministic path for auto-reply, hostile, and intent — no LLM needed
        if _detect_auto_reply(msg) or _detect_hostile(msg) or _detect_intent(msg):
            return self.template.compose_reply(**kwargs)
        # LLM for nuanced engaged replies only
        if self.llm:
            try:
                return self.llm.compose_reply(**kwargs)
            except Exception as e:
                logger.warning("LLM compose_reply failed, falling back: %s", e)
        return self.template.compose_reply(**kwargs)
