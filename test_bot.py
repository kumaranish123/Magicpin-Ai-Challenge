"""Quick integration test for the bot — no LLM key needed for basic endpoint checks."""
import json
import sys
from pathlib import Path
try:
    import requests
except ImportError:
    from urllib import request as urlrequest
    class requests:
        @staticmethod
        def get(url):
            r = urlrequest.urlopen(url)
            return type('R', (), {'status_code': r.status, 'json': lambda: json.loads(r.read())})()
        @staticmethod
        def post(url, json=None):
            data = __import__('json').dumps(json).encode() if json else None
            req = urlrequest.Request(url, data=data, headers={"Content-Type": "application/json"})
            try:
                r = urlrequest.urlopen(req)
                return type('R', (), {'status_code': r.status, 'json': lambda: __import__('json').loads(r.read())})()
            except Exception as e:
                if hasattr(e, 'code'):
                    return type('R', (), {'status_code': e.code, 'json': lambda: __import__('json').loads(e.read())})()
                raise

BASE = "http://localhost:8080"
DATASET = Path(__file__).parent / "dataset"
passed = 0
failed = 0

def check(name, condition, detail=""):
    global passed, failed
    if condition:
        print(f"  [PASS] {name}")
        passed += 1
    else:
        print(f"  [FAIL] {name} — {detail}")
        failed += 1

print("\n=== ENDPOINT TESTS ===\n")

# 1. Healthz
r = requests.get(f"{BASE}/v1/healthz")
data = r.json()
check("GET /v1/healthz returns 200", r.status_code == 200)
check("healthz has status=ok", data.get("status") == "ok")
check("healthz has contexts_loaded", "contexts_loaded" in data)

# 2. Metadata
r = requests.get(f"{BASE}/v1/metadata")
data = r.json()
check("GET /v1/metadata returns 200", r.status_code == 200)
check("metadata has team_name", "team_name" in data)
check("metadata has model", "model" in data)

# 3. Context push — categories
for cat_file in (DATASET / "categories").glob("*.json"):
    cat = json.load(open(cat_file))
    slug = cat.get("slug", cat_file.stem)
    r = requests.post(f"{BASE}/v1/context", json={
        "scope": "category", "context_id": slug, "version": 1,
        "payload": cat, "delivered_at": "2026-04-29T10:00:00Z"
    })
    check(f"Push category/{slug}", r.json().get("accepted") == True)

# 4. Context push — merchants (first 5)
merchants_data = json.load(open(DATASET / "merchants_seed.json"))
merchants = merchants_data.get("merchants", [])
for m in merchants[:5]:
    mid = m["merchant_id"]
    r = requests.post(f"{BASE}/v1/context", json={
        "scope": "merchant", "context_id": mid, "version": 1,
        "payload": m, "delivered_at": "2026-04-29T10:00:00Z"
    })
    check(f"Push merchant/{mid[:20]}", r.json().get("accepted") == True)

# 5. Context push — idempotency (same version = 409)
r = requests.post(f"{BASE}/v1/context", json={
    "scope": "category", "context_id": "dentists", "version": 1,
    "payload": {}, "delivered_at": "2026-04-29T10:00:00Z"
})
check("Idempotency: same version returns 409", r.status_code == 409)

# 6. Context push — triggers
triggers_data = json.load(open(DATASET / "triggers_seed.json"))
triggers = triggers_data.get("triggers", [])
for t in triggers[:3]:
    tid = t["id"]
    r = requests.post(f"{BASE}/v1/context", json={
        "scope": "trigger", "context_id": tid, "version": 1,
        "payload": t, "delivered_at": "2026-04-29T10:00:00Z"
    })
    check(f"Push trigger/{tid[:25]}", r.json().get("accepted") == True)

# 7. Healthz with loaded contexts
r = requests.get(f"{BASE}/v1/healthz")
data = r.json()
ctx = data.get("contexts_loaded", {})
check("Healthz shows categories", ctx.get("category", 0) >= 5)
check("Healthz shows merchants", ctx.get("merchant", 0) >= 5)
check("Healthz shows triggers", ctx.get("trigger", 0) >= 3)

# 8. Tick (will fail LLM if no key, but should return 200 with actions or empty)
print("\n--- Tick test (requires OPENAI_API_KEY in .env) ---")
trigger_ids = [t["id"] for t in triggers[:2]]
r = requests.post(f"{BASE}/v1/tick", json={
    "now": "2026-04-26T10:35:00Z",
    "available_triggers": trigger_ids
})
data = r.json()
check("POST /v1/tick returns 200", r.status_code == 200)
check("tick response has actions", "actions" in data)
if data.get("actions"):
    a = data["actions"][0]
    check("action has body", bool(a.get("body")))
    check("action has cta", bool(a.get("cta")))
    check("action has rationale", bool(a.get("rationale")))
    check("action has conversation_id", bool(a.get("conversation_id")))
    check("action has merchant_id", bool(a.get("merchant_id")))
    check("action has trigger_id", bool(a.get("trigger_id")))
    check("action has send_as", bool(a.get("send_as")))
    check("action has suppression_key", bool(a.get("suppression_key")))
    print(f"\n  Message preview: \"{a['body'][:120]}...\"")
else:
    print("  (No actions — LLM key might be missing)")

# 9. Reply — auto-reply detection
print("\n--- Reply tests ---")
r = requests.post(f"{BASE}/v1/reply", json={
    "conversation_id": "conv_test_auto",
    "merchant_id": merchants[0]["merchant_id"],
    "from_role": "merchant",
    "message": "Thank you for contacting us! Our team will respond shortly.",
    "received_at": "2026-04-26T10:42:00Z",
    "turn_number": 2
})
data = r.json()
check("Auto-reply returns 200", r.status_code == 200)
check("Auto-reply action is wait/end", data.get("action") in ("wait", "end"))

# 10. Reply — hostile
r = requests.post(f"{BASE}/v1/reply", json={
    "conversation_id": "conv_test_hostile",
    "merchant_id": merchants[0]["merchant_id"],
    "from_role": "merchant",
    "message": "Stop messaging me. This is useless spam.",
    "received_at": "2026-04-26T10:42:00Z",
    "turn_number": 2
})
data = r.json()
check("Hostile returns 200", r.status_code == 200)
check("Hostile action is end (or send with apology)", data.get("action") in ("end", "send"))

# 11. Reply — intent transition
r = requests.post(f"{BASE}/v1/reply", json={
    "conversation_id": "conv_test_intent",
    "merchant_id": merchants[0]["merchant_id"],
    "from_role": "merchant",
    "message": "Ok lets do it. Whats next?",
    "received_at": "2026-04-26T10:42:00Z",
    "turn_number": 2
})
data = r.json()
check("Intent transition returns 200", r.status_code == 200)
check("Intent action is send", data.get("action") == "send")

print(f"\n=== RESULTS: {passed} passed, {failed} failed ===\n")
sys.exit(0 if failed == 0 else 1)
