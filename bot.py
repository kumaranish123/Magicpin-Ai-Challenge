import os
import re
import time
import uuid
import logging
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from composer import Composer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger("vera.bot")

app = FastAPI(title="Vera Bot")
START = time.time()

contexts: dict[tuple[str, str], dict] = {}
conversations: dict[str, dict] = {}
suppressed_keys: set[str] = set()
ended_conversations: set[str] = set()

_composer: Composer | None = None

def get_composer() -> Composer:
    global _composer
    if _composer is None:
        _composer = Composer()
    return _composer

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

STOP_PATTERNS = [
    r"^stop$", r"^unsubscribe$", r"^opt.?out$",
    r"stop (messaging|sending|contacting)",
    r"don'?t (contact|message|send|bother)",
    r"leave me alone", r"not interested",
]

def is_stop_message(message: str) -> bool:
    lower = message.lower().strip()
    return any(re.search(p, lower) for p in STOP_PATTERNS)

def is_auto_reply(message: str) -> bool:
    lower = message.lower().strip()
    return any(re.search(p, lower) for p in AUTO_REPLY_PATTERNS)

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

def _get_context(scope: str, cid: str) -> dict | None:
    entry = contexts.get((scope, cid))
    return entry["payload"] if entry else None

def _count_scope(scope: str) -> int:
    return sum(1 for (s, _) in contexts if s == scope)


@app.get("/v1/healthz")
async def healthz():
    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - START),
        "contexts_loaded": {
            "category": _count_scope("category"),
            "merchant": _count_scope("merchant"),
            "customer": _count_scope("customer"),
            "trigger": _count_scope("trigger"),
        }
    }


@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": "Vera Engine",
        "team_members": ["Anish Kumar"],
        "model": os.getenv("LLM_MODEL", "gpt-4o-mini"),
        "approach": "Single-prompt LLM composer with 4-context framework. Dispatch by trigger.kind with category voice matching, compulsion lever selection, and multi-turn conversation state tracking. Auto-reply detection via pattern matching + LLM classification.",
        "contact_email": "anish@example.com",
        "version": "1.0.0",
        "submitted_at": _now_iso(),
    }


class CtxBody(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: dict[str, Any]
    delivered_at: str


@app.post("/v1/context")
async def push_context(body: CtxBody):
    if body.scope not in ("category", "merchant", "customer", "trigger"):
        return JSONResponse(status_code=400, content={
            "accepted": False, "reason": "invalid_scope",
            "details": f"scope must be one of: category, merchant, customer, trigger. Got: {body.scope}"
        })

    key = (body.scope, body.context_id)
    contexts[key] = {"version": body.version, "payload": body.payload}
    logger.info("Stored context %s/%s v%d", body.scope, body.context_id, body.version)

    return {
        "accepted": True,
        "ack_id": f"ack_{body.context_id}_v{body.version}",
        "stored_at": _now_iso(),
    }


class TickBody(BaseModel):
    now: str
    available_triggers: list[str] = []


TICK_BUDGET_SECONDS = 12


@app.post("/v1/tick")
async def tick(body: TickBody):
    comp = get_composer()
    actions = []
    tick_start = time.time()

    for trg_id in body.available_triggers:
        elapsed = time.time() - tick_start
        if elapsed > TICK_BUDGET_SECONDS:
            logger.warning("Tick time budget exhausted after %.1fs, skipping remaining triggers", elapsed)
            break

        trg_payload = _get_context("trigger", trg_id)
        if not trg_payload:
            logger.warning("Trigger %s not found in context store", trg_id)
            continue

        sup_key = trg_payload.get("suppression_key", "")

        merchant_id = trg_payload.get("merchant_id")
        customer_id = trg_payload.get("customer_id")
        merchant = _get_context("merchant", merchant_id) if merchant_id else None
        if not merchant:
            merchant = {"identity": {"name": merchant_id or "Business", "owner_first_name": ""}, "category_slug": "", "performance": {}, "offers": [], "signals": []}

        category_slug = merchant.get("category_slug", "")
        category = _get_context("category", category_slug)
        if not category:
            category = {"slug": category_slug, "voice": {}, "peer_stats": {}, "digest": [], "offer_catalog": []}

        customer = _get_context("customer", customer_id) if customer_id else None

        try:
            result = comp.compose_tick(category, merchant, trg_payload, customer)
        except Exception as e:
            logger.error("Compose failed for trigger %s: %s", trg_id, e)
            continue

        conv_id = f"conv_{merchant_id}_{trg_id}_{uuid.uuid4().hex[:8]}"

        conversations[conv_id] = {
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "trigger_id": trg_id,
            "category_slug": category_slug,
            "turns": [
                {"from": "vera", "body": result.get("body", ""), "ts": body.now}
            ],
            "auto_reply_count": 0,
        }

        if sup_key:
            suppressed_keys.add(sup_key)

        actions.append({
            "conversation_id": conv_id,
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "send_as": result.get("send_as", "vera"),
            "trigger_id": trg_id,
            "template_name": result.get("template_name", f"vera_{trg_payload.get('kind', 'generic')}_v1"),
            "template_params": result.get("template_params", []),
            "body": result.get("body", ""),
            "cta": result.get("cta", "open_ended"),
            "suppression_key": result.get("suppression_key", sup_key),
            "rationale": result.get("rationale", ""),
        })

    logger.info("Tick completed: %d actions in %.1fs", len(actions), time.time() - tick_start)
    return {"actions": actions}


class ReplyBody(BaseModel):
    conversation_id: str
    merchant_id: str | None = None
    customer_id: str | None = None
    from_role: str
    message: str
    received_at: str
    turn_number: int


@app.post("/v1/reply")
async def reply(body: ReplyBody):
    conv = conversations.get(body.conversation_id)

    if body.conversation_id in ended_conversations:
        return {"action": "end", "rationale": "Conversation was already ended."}

    if not conv:
        conv = {
            "merchant_id": body.merchant_id,
            "customer_id": body.customer_id,
            "trigger_id": None,
            "category_slug": None,
            "turns": [],
            "auto_reply_count": 0,
        }
        conversations[body.conversation_id] = conv

    conv["turns"].append({
        "from": body.from_role,
        "body": body.message,
        "ts": body.received_at,
    })

    if is_stop_message(body.message):
        ended_conversations.add(body.conversation_id)
        return {"action": "end", "rationale": "User sent STOP/opt-out. Ending conversation immediately."}

    auto_detected = is_auto_reply(body.message)
    if auto_detected:
        conv["auto_reply_count"] = conv.get("auto_reply_count", 0) + 1
    else:
        conv["auto_reply_count"] = 0

    merchant_id = body.merchant_id or conv.get("merchant_id")
    customer_id = body.customer_id or conv.get("customer_id")
    trigger_id = conv.get("trigger_id")
    category_slug = conv.get("category_slug")

    merchant = _get_context("merchant", merchant_id) if merchant_id else None
    if merchant and not category_slug:
        category_slug = merchant.get("category_slug")

    category = _get_context("category", category_slug) if category_slug else None
    trigger = _get_context("trigger", trigger_id) if trigger_id else None
    customer = _get_context("customer", customer_id) if customer_id else None

    comp = get_composer()
    try:
        result = comp.compose_reply(
            category=category or {},
            merchant=merchant or {},
            trigger=trigger,
            customer=customer,
            conversation_history=conv["turns"],
            reply_message=body.message,
            from_role=body.from_role,
            turn_number=body.turn_number,
            auto_reply_count=conv.get("auto_reply_count", 0),
        )
    except Exception as e:
        logger.error("Reply compose failed for %s: %s", body.conversation_id, e)
        return {"action": "end", "rationale": f"Internal error: {str(e)}"}

    action = result.get("action", "send")

    if action == "send":
        conv["turns"].append({
            "from": "vera",
            "body": result.get("body", ""),
            "ts": _now_iso(),
        })
        response = {
            "action": "send",
            "body": result.get("body", ""),
            "cta": result.get("cta", "open_ended"),
            "rationale": result.get("rationale", ""),
        }
    elif action == "wait":
        response = {
            "action": "wait",
            "wait_seconds": result.get("wait_seconds", 1800),
            "rationale": result.get("rationale", ""),
        }
    else:
        ended_conversations.add(body.conversation_id)
        response = {
            "action": "end",
            "rationale": result.get("rationale", "Conversation ended."),
        }

    return response


@app.post("/v1/teardown")
async def teardown():
    contexts.clear()
    conversations.clear()
    suppressed_keys.clear()
    ended_conversations.clear()
    logger.info("Teardown complete — all state wiped")
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("BOT_PORT", "8080"))
    uvicorn.run("bot:app", host="0.0.0.0", port=port, log_level="info")
