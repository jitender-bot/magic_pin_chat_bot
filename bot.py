"""
magicpin AI Challenge — Vera Merchant AI Assistant Bot (bot.py)
Exposes 5 required HTTP endpoints and implements the compose() interface.
"""

import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from fastapi import FastAPI, HTTPException, Request, Response, status
from pydantic import BaseModel

from composer import compose as compose_message
from conversation_handlers import ConversationHandler

app = FastAPI(title="Vera AI Merchant Assistant", version="1.0.0")
START_TIME = time.time()

# In-memory context store: (scope, context_id) -> {"version": int, "payload": dict}
contexts: Dict[Tuple[str, str], Dict[str, Any]] = {}
handler = ConversationHandler()


def compose(category: dict, merchant: dict, trigger: dict, customer: dict | None = None) -> dict:
    """
    Required canonical composition entry point (§7.1).
    Inputs: dicts loaded from JSON.
    Returns dict: {body, cta, send_as, suppression_key, rationale, ...}
    """
    return compose_message(category, merchant, trigger, customer)


@app.get("/v1/healthz")
async def healthz():
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for (scope, _), _ in contexts.items():
        if scope in counts:
            counts[scope] += 1

    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - START_TIME),
        "contexts_loaded": counts
    }


@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": "Vera Masters",
        "team_members": ["AI Assistant"],
        "model": "gemini-3.6-flash / composer-v1",
        "approach": "4-context structured composition engine with intent routing, auto-reply detection, and category-fit voice tuning",
        "contact_email": "vera-team@magicpin.in",
        "version": "1.0.0",
        "submitted_at": datetime.utcnow().isoformat() + "Z"
    }


class ContextPushRequest(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: Dict[str, Any]
    delivered_at: Optional[str] = None


@app.post("/v1/context")
async def push_context(body: ContextPushRequest, response: Response):
    key = (body.scope, body.context_id)
    cur = contexts.get(key)
    if cur and cur["version"] > body.version:
        response.status_code = status.HTTP_409_CONFLICT
        return {
            "accepted": False,
            "reason": "stale_version",
            "current_version": cur["version"]
        }

    if not cur or body.version >= cur["version"]:
        contexts[key] = {
            "version": body.version,
            "payload": body.payload
        }
    return {
        "accepted": True,
        "ack_id": f"ack_{body.context_id}_v{body.version}",
        "stored_at": datetime.utcnow().isoformat() + "Z"
    }


class TickRequest(BaseModel):
    now: str
    available_triggers: List[str] = []


@app.post("/v1/tick")
async def tick(body: TickRequest):
    actions = []
    for trg_id in body.available_triggers:
        trg_item = contexts.get(("trigger", trg_id))
        if not trg_item:
            continue
        trg = trg_item["payload"]

        merchant_id = trg.get("merchant_id")
        if not merchant_id:
            continue

        m_item = contexts.get(("merchant", merchant_id))
        if not m_item:
            continue
        merchant = m_item["payload"]

        cat_slug = merchant.get("category_slug", "dentists")
        c_item = contexts.get(("category", cat_slug))
        category = c_item["payload"] if c_item else {"slug": cat_slug}

        cust_id = trg.get("customer_id")
        customer = None
        if cust_id:
            cust_item = contexts.get(("customer", cust_id))
            if cust_item:
                customer = cust_item["payload"]

        # Call composer
        composed = compose(category, merchant, trg, customer)

        actions.append({
            "conversation_id": f"conv_{merchant_id}_{trg_id}",
            "merchant_id": merchant_id,
            "customer_id": cust_id,
            "send_as": composed["send_as"],
            "trigger_id": trg_id,
            "template_name": composed.get("template_name", "vera_generic_v1"),
            "template_params": composed.get("template_params", []),
            "body": composed["body"],
            "cta": composed["cta"],
            "suppression_key": composed["suppression_key"],
            "rationale": composed["rationale"]
        })

    return {"actions": actions}


class ReplyRequest(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str = "merchant"
    message: str
    received_at: Optional[str] = None
    turn_number: int = 2


@app.post("/v1/reply")
async def reply(body: ReplyRequest):
    merchant_ctx = None
    if body.merchant_id:
        m_item = contexts.get(("merchant", body.merchant_id))
        if m_item:
            merchant_ctx = m_item["payload"]

    res = handler.handle_reply(
        conv_id=body.conversation_id,
        merchant_id=body.merchant_id,
        customer_id=body.customer_id,
        from_role=body.from_role,
        message=body.message,
        turn_number=body.turn_number,
        merchant_context=merchant_ctx
    )
    return res


if __name__ == "__main__":
    import uvicorn, os
    port = int(os.getenv("PORT", 8080))
    uvicorn.run("bot:app", host="0.0.0.0", port=port, reload=False)
